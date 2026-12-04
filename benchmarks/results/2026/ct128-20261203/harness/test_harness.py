#!/usr/bin/env python3
"""test_harness.py — автоматические тесты harness GPU LAB (MASTER TASK, п. 5).

Покрывает чистую логику стенда без GPU: охлаждение и его честность (reached), ожидание свободных карт,
защиту (температура, Power Limit, чужой процесс, набор карт), действительность запроса, разбор журнала
движка и dmon, счётчики replay по дельте, вердикт GSP, параметры запуска, запись результатов и схемы.

    python3 -I test_harness.py [-v]
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.modules.setdefault('fcntl', types.ModuleType('fcntl'))     # Windows: модуль есть только на Linux


def load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / f'{name}.py')
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def repo_file(*parts):
    """Путь внутри репозитория, если harness лежит в нём (benchmarks/results/<год>/<кампания>/harness);
    вне репозитория — None, проверка по этому файлу пропускается."""
    parents = HERE.parents
    return parents[4].joinpath(*parts) if len(parents) > 4 else None


rm = load('run_matrix')
adu = load('after_driver_update')
sb = load('summarize_baseline')
U = list(rm.UUID.values())          # [3090, слот 5, слот 6]


class Clock:
    """Виртуальные часы: sleep продвигает время и вызывает on_tick."""

    def __init__(self, start=1000.0):
        self.t, self.ticks, self.on_tick = start, 0, None

    def monotonic(self):
        return self.t

    def time(self):
        return 1_700_000_000.0 + self.t - 1000.0

    def sleep(self, seconds):
        self.t += seconds
        self.ticks += 1
        if self.on_tick:
            self.on_tick()


class FakeThread:
    def __init__(self, alive=True):
        self.alive = alive

    def is_alive(self):
        return self.alive


class FakeMonitor:
    def __init__(self, temps, guard=None, alive=True, samples=None, cpus=(0, 1, 2, 63)):
        self.set_temps(temps)
        self.guard, self.thread = guard, FakeThread(alive)
        self.samples = samples or []
        self.cpus = list(cpus)

    def set_temps(self, temps):
        if temps:
            self.latest = {u: {'core_c': str(t)} for u, t in temps.items()}

    def period(self):
        return rm.SAMPLE_S if len(self.samples) < 2 else 0.5


class Patched:
    """Подмена атрибутов модуля на время теста."""

    def __init__(self, obj, **attrs):
        self.obj, self.attrs = obj, attrs

    def __enter__(self):
        self.saved = {k: getattr(self.obj, k) for k in self.attrs}
        for k, v in self.attrs.items():
            setattr(self.obj, k, v)
        return self

    def __exit__(self, *exc):
        for k, v in self.saved.items():
            setattr(self.obj, k, v)


def gpu_row(core='40.0', mem='1', limit='320.00'):
    row = dict(zip(rm.HEADER, ['0'] * len(rm.HEADER)))
    row.update(core_c=core, mem_used_mib=mem, limit_w=limit, power_w='30.0', util_pct='0', sm_mhz='210',
               throttle='0x0', gen='1', width='16')
    return row


def make_monitor(mode='3090', present=None):
    m = rm.Monitor.__new__(rm.Monitor)
    m.unit_name = rm.unit(mode) + '.service'
    m.mine = [rm.UUID[s] for s in rm.SLOTS[mode]]
    m.expected = set(U if present is None else present)
    m.limit = {rm.UUID[s]: rm.LIMIT[s] for s in rm.SLOTS[mode]}
    m.foreign_other = []
    return m


class FakeProcPath:
    """/proc/<pid>/cgroup: процесс 4242 принадлежит юниту режима, остальных «нет»."""

    def __init__(self, *parts):
        self.parts = parts

    def read_text(self):
        if len(self.parts) == 3 and self.parts[1] == '4242':
            return '0::/user.slice/user-1000.slice/user@1000.service/app.slice/ct128-gpulab-3080s5.service\n'
        raise OSError('no such process')


class Cooldown(unittest.TestCase):
    def run_cooldown(self, temps_by_tick, start, max_s=100.0):
        clock, monitor = Clock(), FakeMonitor(start)
        temps = iter(temps_by_tick)
        clock.on_tick = lambda: monitor.set_temps(next(temps, None))
        with Patched(rm.time, monotonic=clock.monotonic, time=clock.time, sleep=clock.sleep):
            return rm.cooldown(monitor, [U[1]], 50.0, max_s), clock

    def test_reached_records_start_final_and_wait(self):
        # 62 -> по 2 градуса за тик (2 с): 50 достигается через 6 тиков = 12 с
        info, clock = self.run_cooldown([{U[1]: 60}, {U[1]: 58}, {U[1]: 56}, {U[1]: 54}, {U[1]: 52}, {U[1]: 50}], {U[1]: 62})
        self.assertTrue(info['reached'])
        self.assertEqual(info['start_core_c'], {U[1]: 62.0})      # температура на ВХОДЕ, а не на выходе
        self.assertEqual(info['final_core_c'], {U[1]: 50.0})
        self.assertEqual(info['wait_s'], 12.0)
        self.assertEqual(clock.ticks, 6)

    def test_not_reached_is_flagged_and_timed(self):
        info, clock = self.run_cooldown([], {U[1]: 60}, max_s=20)
        self.assertFalse(info['reached'])
        self.assertGreater(info['wait_s'], 20)
        self.assertEqual(info['start_core_c'], {U[1]: 60.0})
        self.assertEqual(info['target_c'], 50.0)

    def test_cold_card_waits_nothing(self):
        info, clock = self.run_cooldown([], {U[1]: 30})
        self.assertTrue(info['reached'])
        self.assertEqual((info['wait_s'], clock.ticks), (0.0, 0))

    def test_stops_on_guard(self):
        clock, monitor = Clock(), FakeMonitor({U[1]: 60}, guard='CORE 68 C')
        with Patched(rm.time, monotonic=clock.monotonic, time=clock.time, sleep=clock.sleep):
            with self.assertRaisesRegex(RuntimeError, 'guard'):
                rm.cooldown(monitor, [U[1]], 50.0, 20)

    def test_stops_when_monitor_thread_dead(self):
        clock, monitor = Clock(), FakeMonitor({U[1]: 60}, alive=False)
        with Patched(rm.time, monotonic=clock.monotonic, time=clock.time, sleep=clock.sleep):
            with self.assertRaisesRegex(RuntimeError, 'monitor thread died'):
                rm.cooldown(monitor, [U[1]], 50.0, 20)

    def test_waits_until_all_cards_of_mode_are_cool(self):
        clock, monitor = Clock(), FakeMonitor({U[1]: 45, U[2]: 60})
        temps = iter([{U[1]: 45, U[2]: 55}, {U[1]: 45, U[2]: 50}])
        clock.on_tick = lambda: monitor.set_temps(next(temps))
        with Patched(rm.time, monotonic=clock.monotonic, time=clock.time, sleep=clock.sleep):
            info = rm.cooldown(monitor, [U[1], U[2]], 50.0, 100)
        self.assertTrue(info['reached'])
        self.assertEqual(info['start_core_c'], {U[1]: 45.0, U[2]: 60.0})


class WaitFree(unittest.TestCase):
    def test_reached_immediately_when_free(self):
        clock = Clock()
        rows = {U[1]: gpu_row(mem='1', limit='320.00'), U[2]: gpu_row(mem='1', limit='320.00')}
        with Patched(rm, time=types.SimpleNamespace(monotonic=clock.monotonic, sleep=clock.sleep), sample=lambda: rows, apps=lambda: []):
            info = rm.wait_free([U[1], U[2]], timeout=30)
        self.assertTrue(info['reached'])
        self.assertEqual(info['wait_s'], 0.0)
        self.assertEqual(info['start']['apps'], [])

    def test_timeout_is_flagged_not_silently_passed(self):
        clock, rows = Clock(), {U[1]: gpu_row(mem='5000', limit='320.00'), U[2]: gpu_row(mem='1', limit='320.00')}
        with Patched(rm, time=types.SimpleNamespace(monotonic=clock.monotonic, sleep=clock.sleep), sample=lambda: rows, apps=lambda: [['x', '1', 'proc', '10']]):
            info = rm.wait_free([U[1], U[2]], timeout=10)
        self.assertFalse(info['reached'])
        self.assertEqual(info['final']['vram_mib'][U[1]], 5000.0)
        self.assertGreater(info['wait_s'], 10)

    def test_foreign_card_is_ignored(self):
        clock = Clock()
        rows = {U[0]: gpu_row(mem='9000', core='75'), U[1]: gpu_row(mem='1'), U[2]: gpu_row(mem='1')}

        def wait(apps):
            with Patched(rm, time=types.SimpleNamespace(monotonic=clock.monotonic, sleep=clock.sleep),
                         sample=lambda: dict(rows), apps=lambda: apps):
                return rm.wait_free([U[1], U[2]], timeout=10)

        self.assertTrue(wait([[U[0], '777', 'proc', '4000']])['reached'])      # чужая карта занята и горяча — не мешает
        self.assertFalse(wait([[U[1], '778', 'proc', '4000']])['reached'])    # процесс на карте режима
        self.assertTrue(wait([])['reached'])

    def test_too_warm_card_is_not_accepted(self):
        clock = Clock()
        rows = {U[1]: gpu_row(mem='1', core='55'), U[2]: gpu_row(mem='1')}
        with Patched(rm, time=types.SimpleNamespace(monotonic=clock.monotonic, sleep=clock.sleep),
                     sample=lambda: rows, apps=lambda: []):
            info = rm.wait_free([U[1], U[2]], timeout=5)
        self.assertFalse(info['reached'])
        self.assertEqual(info['final']['core_c'][U[1]], 55.0)


class Guard(unittest.TestCase):
    def check(self, mode, rows, ram=100000, n=0, apps=None, present=None):
        monitor = make_monitor(mode, present=present or rows.keys())
        with Patched(rm, apps=lambda: apps or []):
            return monitor.check(rows, ram, n)

    def test_all_good(self):
        rows = {u: gpu_row(core='60', limit='300.00' if u == U[0] else '320.00') for u in U}
        self.assertIsNone(self.check('3090', rows))
        self.assertIsNone(self.check('pair', rows))

    def test_continue_only_after_card_local_guard(self):
        self.assertEqual(rm.next_after_error({'mode': '3090', 'guard': 'CORE 68.0 C >= 68.0 on slot 1'})[0], True)
        self.assertEqual(rm.next_after_error({'mode': '3080s5', 'guard': 'POWER_LIMIT slot 5: 290.0 (expected 320.0)'})[0], True)
        for guard in ('RAM_AVAILABLE 9000 MiB < 10240', 'GPU_SET difference [x]', 'FOREIGN_PROCESS [...]',
                      'FOREIGN_PROCESS [...] (pid outside this container)', None):
            self.assertEqual(rm.next_after_error({'mode': '3090', 'guard': guard})[0], False, guard)
        self.assertEqual(rm.next_after_error({'mode': '3090', 'error': "RuntimeError('incomplete API stream')"})[0], False)

    def test_core_limit_on_card_of_mode(self):
        rows = {u: gpu_row(core='67.9', limit='300.00' if u == U[0] else '320.00') for u in U}
        self.assertIsNone(self.check('3090', rows))
        rows[U[0]] = gpu_row(core='68.0', limit='300.00')
        self.assertIn('CORE 68.0 C >= 68.0 on slot 1', self.check('3090', rows))

    def test_foreign_card_heat_does_not_stop_our_engine(self):
        # карта 3090 занята production и греется; режим — одна RTX 3080
        rows = {U[0]: gpu_row(core='75', mem='9000', limit='300.00'), U[1]: gpu_row(core='50'), U[2]: gpu_row(core='40')}
        self.assertIsNone(self.check('3080s5', rows))
        self.assertIn('CORE 75.0 C', self.check('3090', rows))

    def test_power_limit_mismatch_on_card_of_mode_only(self):
        rows = {U[0]: gpu_row(limit='290.00'), U[1]: gpu_row(), U[2]: gpu_row()}
        self.assertIsNone(self.check('3080s5', rows))
        self.assertIn('POWER_LIMIT slot 1: 290.00 (expected 300)', self.check('3090', rows))

    def test_gpu_set_change(self):
        rows = {U[0]: gpu_row(limit='300.00'), U[1]: gpu_row(), U[2]: gpu_row()}
        self.assertIn('GPU_SET', self.check('3080s5', {k: v for k, v in rows.items() if k != U[2]}, present=U))
        extra = {**rows, 'GPU-new': gpu_row()}
        self.assertIn('GPU_SET', self.check('3080s5', extra, present=U))

    def test_ram_available(self):
        rows = {u: gpu_row(limit='300.00' if u == U[0] else '320.00') for u in U}
        self.assertIn('RAM_AVAILABLE 9000 MiB', self.check('pair', rows, ram=9000))

    def test_foreign_process_in_other_cgroup(self):
        rows = {U[0]: gpu_row(limit='300.00'), U[1]: gpu_row(), U[2]: gpu_row()}
        mine = [[U[1], '4242', 'proc', '10']]                      # наш юнит
        other = [[U[1], '5', 'proc', '10']]                        # чужой pid: /proc/5/cgroup не читается
        with Patched(rm, Path=FakeProcPath):
            self.assertIsNone(self.check('3080s5', rows, n=10, apps=mine))
            self.assertIn('FOREIGN_PROCESS', self.check('3080s5', rows, n=10, apps=other))

    def test_foreign_process_outside_namespace_is_caught(self):
        # процесс чужого контейнера: PID не виден — раньше молча пропускался
        rows = {U[0]: gpu_row(limit='300.00'), U[1]: gpu_row(), U[2]: gpu_row()}
        with Patched(rm, Path=FakeProcPath):
            self.assertIn('pid outside this container', self.check('3090', rows, n=10, apps=[[U[0], '999999', 'proc', '4000']]))

    def test_process_on_other_gpu_is_recorded_not_stopping(self):
        rows = {U[0]: gpu_row(limit='300.00'), U[1]: gpu_row(), U[2]: gpu_row()}
        with Patched(rm, Path=FakeProcPath):
            self.assertIsNone(self.check('3080s5', rows, n=10, apps=[[U[0], '777', 'proc', '4000']]))
        monitor = make_monitor('3080s5', present=rows.keys())
        with Patched(rm, Path=FakeProcPath, apps=lambda: [[U[0], '777', 'proc', '4000']]):
            monitor.check(rows, 100000, 10)
        self.assertEqual(monitor.foreign_other, [{'uuid': U[0], 'pid': '777'}])

    def test_apps_checked_every_ten_samples(self):
        rows = {u: gpu_row(limit='300.00' if u == U[0] else '320.00') for u in U}
        with Patched(rm, apps=lambda: (_ for _ in ()).throw(AssertionError('must not query apps'))):
            self.assertIsNone(self.check('pair', rows, n=9))


class Validity(unittest.TestCase):
    def test_all_conditions(self):
        cool = {'reached': True}
        self.assertEqual(rm.validity(True, True, True, True, cool, 100.0), (True, []))
        self.assertEqual(rm.validity(False, True, True, True, cool, 100.0), (False, ['quality']))
        self.assertEqual(rm.validity(True, True, True, True, {'reached': False}, 100.0), (False, ['cooldown_not_reached']))
        self.assertEqual(rm.validity(True, True, True, False, cool, 100.0), (False, ['cache_reuse']))
        self.assertEqual(rm.validity(True, False, False, True, cool, 79.9), (False, ['input_window', 'no_reasoning', 'telemetry_loss']))
        self.assertEqual(rm.validity(True, True, True, True, cool, None), (False, ['telemetry_loss']))
        self.assertEqual(rm.validity(True, True, True, True, cool, 80.0), (True, []))


class WindowStats(unittest.TestCase):
    @staticmethod
    def sample_row(t, power, busy=(50.0, None, 1.0, 2.0)):
        g = gpu_row()
        g['power_w'] = str(power)
        return {'t': t, 'gpu': {U[1]: g}, 'cpu_busy_pct': list(busy), 'ram_avail_mib': 90000}

    def test_energy_coverage_and_per_core(self):
        samples = [self.sample_row(round(i * 0.5, 2), 100 + 10 * i) for i in range(4)]   # 4 отсчёта по 0.5 с
        out = rm.window_stats(FakeMonitor({}, samples=samples), 0.0, 1.5, [U[1]], [0])
        self.assertEqual(out['samples'], 4)
        self.assertEqual(out['coverage_pct'], 100.0)
        self.assertEqual(out['energy_j'], {U[1]: (100 + 110 + 120 + 130) * 0.5})
        self.assertEqual(out['cpu_mean_per_core_pct'], [50.0, None, 1.0, 2.0])
        self.assertEqual(out['cpu_mean_pct'], {'pool': 50.0, 'cpu0': 50.0, 'cpu63': 2.0})
        self.assertEqual(out['gpu'][U[1]]['power_max_w'], 130.0)
        self.assertEqual(out['gpu'][U[1]]['links'], {'x16g1': 4})

    def test_coverage_reports_gaps(self):
        # окно 10 с, отсчёты только в первые 1.5 с — покрытие 20 %, запрос недействителен
        samples = [self.sample_row(round(i * 0.5, 2), 100) for i in range(4)]
        out = rm.window_stats(FakeMonitor({}, samples=samples), 0.0, 10.0, [U[1]], [0])
        self.assertEqual(out['coverage_pct'], 20.0)
        self.assertEqual(rm.validity(True, True, True, True, {'reached': True}, out['coverage_pct']), (False, ['telemetry_loss']))

    def test_empty_window(self):
        out = rm.window_stats(FakeMonitor({}), 0.0, 1.0, [U[1]], [0])
        self.assertEqual(out['samples'], 0)
        self.assertEqual(out['gpu'], {U[1]: {'samples': 0}})
        self.assertNotIn('coverage_pct', out)

    def test_optional_sensors(self):
        r = {'t': 0.0, 'gpu': {U[1]: dict(gpu_row(), mem_c='45.0', fan_pct='30')}, 'cpu_busy_pct': [1.0] * 4, 'ram_avail_mib': 1}
        out = rm.window_stats(FakeMonitor({}, samples=[r]), 0.0, 1.0, [U[1]], [0])
        self.assertEqual(out['gpu'][U[1]]['mem_max_c'], 45.0)
        self.assertEqual(out['gpu'][U[1]]['fan_max_pct'], 30.0)
        self.assertNotIn('mem_clock_min_mhz', out['gpu'][U[1]])


class Parsing(unittest.TestCase):
    def test_engine_delta(self):
        log = ('strata session is up\n'
               'strata prompt 32779 tokens = 0 reused + 32779 read in 11715 ms (2798.0 tok/s), 150 generated in 1200 ms (125.0 tok/s), drafts accepted 51 of 56\n'
               'decode expert cache hit rate: 79.9% (1200 hits / 1502 lookups)\n'
               'KV streaming: 63.2% of 1000 block reads hit VRAM, 12.5 MiB read from RAM\n'
               'CUDA error 700: illegal memory access\n')
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'engine.log'
            path.write_bytes(log.encode('utf-8'))
            out, offset = rm.engine_delta(path, 0)
            self.assertEqual(offset, len(log.encode()))
            second, _ = rm.engine_delta(path, offset)
        self.assertEqual(out['prompt']['tokens'], 32779)
        self.assertEqual(out['prompt']['prompt_tps'], 2798.0)
        self.assertEqual(out['prompt']['drafts'], 56)
        self.assertEqual(out['hit_rate'], {'pct': 79.9, 'hits': 1200, 'lookups': 1502})
        self.assertEqual(out['kv_stream']['ram_mib'], 12.5)
        self.assertEqual(len(out['suspicious']), 1)
        self.assertEqual(second.get('prompt'), None)

    def test_engine_delta_missing_file(self):
        out, offset = rm.engine_delta(Path('nonexistent.log'), 10)
        self.assertEqual((out, offset), ({'lines': [], 'suspicious': []}, 10))

    def test_dmon_traffic(self):
        def line(day, hms, idx, rx, tx):
            return f'{day} {hms[:2]}:{hms[2:4]}:{hms[4:]} {idx} 100 50 40 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 T4x16 {rx} {tx}\n'
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'dmon.txt'
            path.write_bytes(('#Date Time gpu pwr gtemp mtemp sm mem enc dec mclk pclk fb bar1 rxpci txpci\n'
                            + line('20261204', '120000', '2', '1000', '2000')
                            + line('20261204', '120001', '2', '3000', '2000')
                            + line('20261204', '120002', '2', '5000', '2000')
                            + line('20261204', '120003', '2', '9999', '2000')
                            + line('20261204', '120002', '1', '9999', '9999')
                            + '20261204 1200').encode('utf-8'))
            import datetime as dt
            base = dt.datetime(2026, 12, 4, 12, 0, 1).timestamp()
            row = {'wall_start': base, 'wall_end': base + 20}
            out = rm.dmon_traffic(path, [U[1]], {'2': U[1]}, row)
        self.assertEqual(out[U[1]]['seconds'], 4)                 # 120000..120003 (окно ±1 с), индекс 1 — чужая карта
        self.assertEqual(out[U[1]]['rx_mib'], round((1000 + 3000 + 5000 + 9999) / 1.048576, 1))
        self.assertEqual(out[U[1]]['tx_mib'], round(4 * 2000 / 1.048576, 1))
        self.assertEqual(rm.dmon_traffic(Path(d) / 'absent.txt', [U[1]], {}, row)[U[1]], {'rx_mib': 0.0, 'tx_mib': 0.0, 'seconds': 0})

    def test_replays_parse_and_delta(self):
        text = (f'GPU UUID: {U[1]}\n    Replays Since Reset: 0\n    Replay Number Since Rollover: 0\n'
                f'GPU UUID: {U[2]}\n    Replays Since Reset: 4\n')
        parsed = rm.parse_replays(text)
        self.assertEqual(parsed, {U[1]: 0, U[2]: 4})
        self.assertEqual(rm.replay_delta({U[1]: 0}, {U[1]: 0, U[2]: 4}), {U[1]: 0, U[2]: None})

    def test_parse_reply(self):
        self.assertEqual(rm.parse_reply('{"a": 1}'), {'a': 1})
        self.assertEqual(rm.parse_reply('Sure: {"a": 1} done'), {'a': 1})
        self.assertIsNone(rm.parse_reply('no json here'))

    def test_parse_args(self):
        positional, opts = rm.parse_args(['/out', '3090,pair', '/var', '--cool-max-s=600', '--pl=5:320,6:320', '--top-up=2'])
        self.assertEqual(positional, ['/out', '3090,pair', '/var'])
        self.assertEqual((opts['reps'], opts['cool_max_s'], opts['top_up'], opts['pl']), (5, 600.0, 2, {5: 320.0, 6: 320.0}))
        self.assertEqual(rm.parse_args(['/o', 'pair', '/v', '5'])[1]['reps'], 5)
        for bad in (['/o', 'pair', '/v', '--bogus=1'], ['/o', 'pair', '/v', '--cases=64k'], ['/o', 'pair', '/v', '0'], ['/o', 'pair']):
            with self.assertRaises(SystemExit):
                rm.parse_args(bad)


class Feature(unittest.TestCase):
    def setUp(self):
        self.saved = (rm.FEATURE, rm.HEADER, list(rm.SENSORS_UNAVAILABLE))

    def tearDown(self):
        rm.FEATURE, rm.HEADER, rm.SENSORS_UNAVAILABLE = self.saved[0], self.saved[1], self.saved[2]

    def test_unsupported_field_falls_back_and_reports(self):
        def fail(*args, **kwargs):
            raise subprocess.CalledProcessError(9, args[0], output='Field "temperature.memory" is not a valid field to query.')
        with Patched(rm, command=fail):
            rm.pick_feature()
        self.assertEqual(rm.FEATURE, rm.BASE_FEATURE)
        self.assertEqual(rm.HEADER, tuple(rm.BASE_HEADER))
        self.assertIn('mem_c', rm.SENSORS_UNAVAILABLE)
        self.assertIn('hotspot', rm.SENSORS_UNAVAILABLE)

    def test_supported_field_kept_and_na_dropped(self):
        raw = (','.join(['1', U[1], '00000000:C1:00.0', '40', '1', '30.0', '320.00', '0', '210', '0x0', '1', '16', '0', '5000', '[N/A]']) + '\n'
               + ','.join(['2', U[2], '00000000:01:00.0', '40', '1', '30.0', '320.00', '0', '210', '0x0', '1', '16', '30', '5000', '[N/A]']) + '\n')
        with Patched(rm, command=lambda *a, **k: raw):
            rm.pick_feature()
        self.assertEqual(rm.FEATURE, rm.BASE_FEATURE + ',fan.speed,clocks.current.memory')
        self.assertEqual(rm.HEADER[-2:], ('fan_pct', 'mem_mhz'))
        self.assertIn('mem_c', rm.SENSORS_UNAVAILABLE)
        self.assertNotIn('fan_pct', rm.SENSORS_UNAVAILABLE)


class Storage(unittest.TestCase):
    def test_record_appends_and_write_json_is_atomic(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'measure.jsonl'
            rm.record(path, {'a': 1})
            rm.record(path, {'b': 'тест'})
            self.assertEqual([json.loads(x) for x in path.read_text(encoding='utf-8').splitlines()], [{'a': 1}, {'b': 'тест'}])
            target = Path(d) / 'session.json'
            rm.write_json(target, {'complete': False})
            rm.write_json(target, {'complete': True})
            self.assertEqual(json.loads(target.read_text(encoding='utf-8')), {'complete': True})
            self.assertEqual(sorted(os.listdir(d)), ['measure.jsonl', 'session.json'])   # без остатков .tmp

    def test_session_skips_mode_whose_card_is_absent(self):
        # карта не передана контейнеру: режим пропускается, а не роняет остальные
        rows = {U[1]: gpu_row(), U[2]: gpu_row()}
        with Patched(rm, sample=lambda: dict(rows)):
            out = rm.run_session('3090', {})
        self.assertEqual(out['mode'], '3090')
        self.assertIn('skipped', out)
        self.assertEqual(out['visible_slots'], [5, 6])

    def test_session_refuses_unknown_gpu(self):
        with Patched(rm, sample=lambda: {**{u: gpu_row() for u in U}, 'GPU-unknown': gpu_row()}):
            with self.assertRaisesRegex(RuntimeError, 'unexpected GPUs'):
                rm.run_session('pair', {})

    def test_precondition_only_for_cards_of_mode(self):
        rows = {U[0]: gpu_row(mem='9000', core='75', limit='300.00'), U[1]: gpu_row(limit='320.00'), U[2]: gpu_row(limit='320.00')}
        with Patched(rm, sample=lambda: dict(rows), apps=lambda: [], ram_mib=lambda: 100000):
            self.assertEqual(rm.precondition('pair'), rows)            # чужая карта занята и горяча — режиму не мешает
            with self.assertRaisesRegex(RuntimeError, 'VRAM busy'):
                rm.precondition('3090')
        with Patched(rm, sample=lambda: {**rows, 'GPU-unknown': gpu_row()}, apps=lambda: [], ram_mib=lambda: 100000):
            with self.assertRaisesRegex(RuntimeError, 'unexpected GPUs'):
                rm.precondition('pair')
        with Patched(rm, sample=lambda: dict(rows), apps=lambda: [[U[1], '5', 'proc', '10']], ram_mib=lambda: 100000):
            with self.assertRaisesRegex(RuntimeError, 'GPU processes present'):
                rm.precondition('3080s5')

    def test_stop_unit_waits_then_sigkill(self):
        calls = []

        def run(cmd, **kwargs):
            calls.append(cmd[:2])

        fake, sleep = types.SimpleNamespace(run=run), types.SimpleNamespace(sleep=lambda s: None)
        loaded = iter([True, True])
        with Patched(rm, subprocess=fake, time=sleep, unit_loaded=lambda name: next(loaded, False)):
            self.assertEqual(rm.stop_unit('ct128-gpulab-pair.service', wait_s=30), 'stopped')
        self.assertEqual(calls, [['systemctl', 'stop']])
        calls.clear()
        with Patched(rm, subprocess=fake, time=sleep, unit_loaded=lambda name: True):
            self.assertEqual(rm.stop_unit('ct128-gpulab-pair.service', wait_s=2), 'still_running')
        self.assertEqual(calls, [['systemctl', 'stop'], ['systemctl', 'kill']])   # зависший юнит добивается SIGKILL


class AfterDriverUpdate(unittest.TestCase):
    def test_gsp_mismatch_is_critical_when_gsp_in_use(self):
        open_kmd = 'NVIDIA UNIX Open Kernel Module 620.70.06  Release Build'
        self.assertEqual(adu.gsp_verdict(open_kmd, {U[1]: '620.70.06'}, '620.70.06'), (True, True, True, 'aa42097d: 620.70.06'))
        in_use, ok, critical, detail = adu.gsp_verdict(open_kmd, {U[1]: '620.70.06'}, '620.70.10')
        self.assertEqual((in_use, ok, critical), (True, False, True))

    def test_open_module_without_gsp_data_is_a_failure_not_a_pass(self):
        in_use, ok, critical, detail = adu.gsp_verdict('NVIDIA UNIX Open Kernel Module 620.70.06', {U[1]: 'N/A'}, '620.70.06')
        self.assertEqual((in_use, ok, critical), (None, False, True))

    def test_proprietary_module_without_gsp_is_informational(self):
        in_use, ok, critical, detail = adu.gsp_verdict('NVIDIA UNIX x86_64 Kernel Module 620.70.06', {U[1]: 'N/A'}, '620.70.06')
        self.assertEqual((in_use, ok, critical), (False, True, False))

    def test_verdict_ignores_skip_and_na_but_not_fail(self):
        def c(name, status, ok, critical=True):
            return {'check': name, 'status': status, 'ok': ok, 'critical': critical, 'skip': status == 'SKIP', 'detail': ''}
        good = [c('модуль ядра', 'OK', True), c('GPU слот 1', 'SKIP', None), c('GSP firmware', 'N.A.', None),
                c('устаревшие библиотеки', 'WARN', False, critical=False)]
        self.assertEqual(adu.verdict(good), 'PASS')                    # проприетарный модуль без GSP, 3090 не передана
        self.assertEqual(adu.verdict(good + [c('GSP firmware', 'FAIL', False)]), 'FAIL')
        self.assertEqual(adu.verdict(good + [c('Replays', 'FAIL', False)]), 'FAIL')
        self.assertEqual(adu.verdict([c('модуль ядра', 'SKIP', None)]), 'FAIL')   # ни одной выполненной проверки

    def test_replays_checked_by_delta(self):
        before = {U[1]: 40, U[2]: 0}
        self.assertEqual(adu.replay_verdict(before, {U[1]: 40, U[2]: 0}, [U[1], U[2]])[0], True)      # непулевой исходный — норма
        self.assertEqual(adu.replay_verdict(before, {U[1]: 41, U[2]: 0}, [U[1], U[2]])[:2], (False, True))
        ok, critical, detail = adu.replay_verdict({}, {}, [U[1]])
        self.assertEqual((ok, critical), (True, False))
        self.assertIn('NOT AVAILABLE', detail)

    def test_passed_lab(self):
        proc = {U[0]: ('0000:82:00.0', 2), U[1]: ('0000:c1:00.0', 0), U[2]: ('0000:01:00.0', 3)}
        self.assertEqual(adu.passed_lab(proc, {'/dev/nvidia0', '/dev/nvidia3'}), {U[0]: False, U[1]: True, U[2]: True})
        self.assertEqual(adu.passed_lab(proc, set()), {U[0]: False, U[1]: False, U[2]: False})

    def test_parse_smi_q(self):
        text = f'GPU UUID: {U[1]}\n    GSP Firmware Version: 620.70.06\n    Replays Since Reset: 0\n    Serial Number: 12345\n'
        gsp, replays = adu.parse_smi_q(text)
        self.assertEqual((gsp, replays), ({U[1]: '620.70.06'}, {U[1]: 0}))


ms = load('minischema')


class Summarizer(unittest.TestCase):
    """Сводка baseline на синтетическом прогоне: статус по числу действительных повторов,
    недействительные не влияют на медиану, история записей не перезаписывается."""

    def measured(self, mode, case, rep, valid=True, prefill=2800.0):
        uuids = [rm.UUID[s] for s in sb.MODE[mode][2]]
        good_cool = {'target_c': 50.0, 'max_s': 900.0, 'start_core_c': {u: 48.0 for u in uuids},
                     'final_core_c': {u: 48.0 for u in uuids}, 'wait_s': 30.0, 'reached': True}
        bad_cool = dict(good_cool, final_core_c={u: 58.0 for u in uuids}, wait_s=900.0, reached=False)
        gpu = {u: {'samples': 80, 'core_max_c': 61.5, 'power_max_w': 300.0, 'power_mean_w': 250.0, 'vram_max_mib': 18000.0,
                   'util_mean_pct': 98.0, 'sm_clock_min_mhz': 1900.0, 'sm_clock_max_mhz': 1950.0,
                   'links': {'x16g4': 80}, 'throttle': {'0x0': 80}} for u in uuids}
        whole = {'samples': 80, 'gpu': gpu, 'coverage_pct': 100.0, 'energy_j': {u: 8000.0 for u in uuids},
                 'cpu_mean_per_core_pct': [50.0], 'cpu_mean_pct': {'pool': 50.0, 'cpu0': 10.0, 'cpu63': 5.0}, 'ram_min_mib': 190000}
        pre = {'samples': 20, 'gpu': gpu, 'coverage_pct': 100.0, 'energy_j': {u: 3000.0 for u in uuids},
               'cpu_mean_per_core_pct': [70.0], 'cpu_mean_pct': {'pool': 70.0}, 'ram_min_mib': 190000}
        return {'usage': {'prompt_tokens': 32786, 'completion_tokens': 120}, 'finish': 'stop', 'ttft': 11.7, 'visible_s': 30.0,
                'total_s': 40.0, 'reasoning_chars': 900,
                'timings': {'prompt_per_second': prefill, 'predicted_per_second': 120.0, 'prompt_ms': 11700.0,
                            'predicted_ms': 28000.0, 'draft_n_accepted': 40, 'draft_n': 56, 'cache_n': 0},
                'answer_sha256': 'a' * 64, 't_start': 1.0, 't_first': 12.7, 't_end': 41.0, 'wall_start': 1700000000.0,
                'wall_end': 1700000040.0, 'case': case, 'rep': rep, 'variant_seed': None if rep == 0 else 111 * rep,
                'prompt_sha256': 'b' * 64, 'expected_sha256': 'c' * 64, 'quality_pass': valid, 'input_window_ok': True,
                'reasoning_present': True, 'reasoning_effort_requested': 'xhigh', 'reuse_zero': True,
                'reuse': {'cached_tokens': 0, 'cache_n': 0, 'engine_reused': 0}, 'valid': valid,
                'invalid_reasons': [] if valid else ['cooldown_not_reached'],
                'cooldown': good_cool if valid else bad_cool, 'engine': {'lines': [], 'suspicious': [],
                                                                          'hit_rate': {'pct': 79.9, 'hits': 1, 'lookups': 2}},
                'reply': '{"x": 1}', 'whole': whole, 'prefill_phase': pre, 'decode_phase': whole,
                'pcie_traffic': {u: {'rx_mib': 10.0, 'tx_mib': 2.0, 'seconds': 41} for u in uuids}}

    def make_run(self, root, name, plan):
        """plan: {mode: {case: (действительных, недействительных)}}; возвращает каталог запуска."""
        run = root / name
        modes = []
        for mode, cases in plan.items():
            d = run / mode
            d.mkdir(parents=True)
            rows = [{'usage': {'prompt_tokens': 2, 'completion_tokens': 1}, 'finish': 'stop', 'case': 'warmup', 'rep': -1}]
            for case, (n_good, n_bad) in cases.items():
                rows.append(self.measured(mode, case, 0))
                rows += [self.measured(mode, case, rep, prefill=2800.0 + rep) for rep in range(1, n_good + 1)]
                rows += [self.measured(mode, case, n_good + 1 + k, valid=False, prefill=9999.0) for k in range(n_bad)]
            (d / 'measure.jsonl').write_text(chr(10).join(json.dumps(r) for r in rows) + chr(10), encoding='utf-8')
            uuids = [rm.UUID[s] for s in sb.MODE[mode][2]]
            session = {'mode': mode, 'slots': list(sb.MODE[mode][2]), 'uuids': uuids, 'complete': True, 'started': 's', 'finished': 'f',
                       'wait_free': {'wait_s': 1.0, 'timeout_s': 300, 'reached': True},
                       'power_limit_w': {str(s): float(rm.LIMIT[s]) for s in sb.MODE[mode][2]},
                       'sensors_unavailable': ['hotspot', 'memory_junction'], 'kmd_version': '620.70.06',
                       'engine_args': ['--max-context', '262144', '--kv', 'int8', '--kv-resident', '32768', '--draft', 'dflash2',
                                       '--spec', '8', '--draft-cap', '16', '--draft-conf', '0.85', '--vram-reserve-mib', '2048'],
                       'limits': {'context_tokens': 262144, 'max_output_tokens': 2048, 'thermal_stop_c': 68,
                                  'cooldown_target_c': 50, 'cooldown_max_s': 900.0, 'coverage_min_pct': 80},
                       'replays_before': {u: 3 for u in uuids}, 'replays_delta': {u: 0 for u in uuids}, 'telemetry_errors': 0,
                       'guard': None, 'engine_stop': 'stopped', 'after': {}, 'cold_start': {'api_up_s': 20.0, 'cold_start_s': 45.0}}
            (d / 'session.json').write_text(json.dumps(session), encoding='utf-8')
            modes.append(session)
        (run / 'summary.json').write_text(json.dumps({'run_dir': name, 'harness_sha256': 'e' * 64, 'modes': modes,
                                                     'complete': True, 'started': 's', 'finished': 'f'}), encoding='utf-8')
        return run

    def summarize(self, run, out, prev, *rest):
        import contextlib
        import io
        argv = [str(run), str(out), str(prev), '2026-12-04'] + list(rest)
        with contextlib.redirect_stdout(io.StringIO()) as captured:
            sb.main(argv)
        return captured.getvalue()

    def test_records_status_and_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run = self.make_run(root, 'baseline-test', {'3090': {'32k': (5, 1), '128k': (3, 0)}, 'pair': {'32k': (5, 0)}})
            prev = root / 'prev'
            prev.mkdir()
            (prev / 'measure-3090-single.jsonl').write_text(json.dumps({'case': '32k', 'timings': {'prompt_per_second': 2500.0,
                                                                                                  'predicted_per_second': 100.0}}) + chr(10), encoding='utf-8')
            out = root / 'out'
            report = self.summarize(run, out, prev, '5')
            first = out / '3090' / '32k-001.json'
            self.assertTrue(first.exists(), sorted(str(p) for p in out.rglob('*.json')))
            rec = json.loads(first.read_text(encoding='utf-8'))
            self.assertEqual(rec['id'], '2026-12-04-qwen38-udq4-gpulab-3090-32k-001')
            self.assertEqual(rec['status'], 'validated')
            self.assertEqual(rec['metrics']['prefill_tokens_per_second'], 2803.0)       # медиана 2801..2805
            self.assertEqual(rec['metrics']['prefill_max'], 2805.0)                     # 9999 недействительного повтора не участвует
            self.assertEqual((rec['runtime']['reps_valid'], rec['runtime']['reps_warm']), (5, 6))
            self.assertEqual(rec['runtime']['reps_invalid_reasons'], ['cooldown_not_reached'])
            self.assertEqual(rec['runtime']['rep0_original_fixture']['rep'], 0)
            self.assertEqual(rec['runtime']['kv_dtype'], 'int8')
            self.assertEqual(rec['hardware']['driver'], 'NVIDIA kernel module 620.70.06')
            self.assertEqual(rec['hardware']['power_limit_w'], [300.0])
            self.assertEqual(rec['reference_0312_single_run'], {'prefill_tok_s': 2500.0, 'decode_tok_s': 100.0})
            self.assertEqual(rec['run_id'], 'baseline-test')
            self.assertIn('2803.0 (2801.0–2805.0)', report)
            self.assertEqual(json.loads((out / '3090' / '128k-001.json').read_text(encoding='utf-8'))['status'], 'exploratory')
            self.assertEqual(json.loads((out / 'pair' / '32k-001.json').read_text(encoding='utf-8'))['hardware']['power_limit_w'], [320.0, 320.0])
            self.assertTrue((out / 'summary.json').exists() and (out / 'summary-baseline-test.json').exists())
            schema = repo_file('benchmarks', 'schema', 'benchmark.schema.json')
            if schema and schema.exists():             # запись соответствует общей схеме репозитория
                self.assertEqual(ms.validate(json.loads(schema.read_text(encoding='utf-8')), rec), [])
            before = first.read_bytes()
            self.summarize(run, out, prev, '5')
            self.assertEqual(first.read_bytes(), before)     # история не перезаписывается
            self.assertTrue((out / '3090' / '32k-002.json').exists())
            self.assertEqual(json.loads((out / '3090' / '32k-002.json').read_text(encoding='utf-8'))['id'],
                             '2026-12-04-qwen38-udq4-gpulab-3090-32k-002')

    def test_all_invalid_cell_is_failed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run = self.make_run(root, 'r', {'3080s5': {'253k': (0, 2)}})
            out = root / 'out'
            self.summarize(run, out, root, '5')
            rec = json.loads((out / '3080s5' / '253k-001.json').read_text(encoding='utf-8'))
            self.assertEqual((rec['status'], rec['metrics'], rec['runtime']['reps_valid']), ('failed', {}, 0))


class Schemas(unittest.TestCase):
    """Схемы JSON: обязательные поля и правило «действителен ⇒ охлаждение достигнуто».
    Проверка идёт минимальным проверящим и, если установлен пакет jsonschema, ещё и им."""

    def setUp(self):
        self.schemas = {name: json.loads((HERE / 'schema' / f'{name}.schema.json').read_text(encoding='utf-8'))
                        for name in ('measure-row', 'session', 'summary', 'after-driver-update')}
        try:
            import jsonschema
        except ImportError:
            jsonschema = None
        self.jsonschema = jsonschema

    def errors(self, name, obj):
        errs = ms.validate(self.schemas[name], obj)
        if self.jsonschema:
            errs += [f'jsonschema: {e.message} в {list(e.absolute_path)}'
                     for e in self.jsonschema.iter_errors(obj, self.schemas[name])]
        return errs

    def assertValid(self, name, obj):
        self.assertEqual(self.errors(name, obj), [])

    def assertInvalid(self, name, obj, needle=None):
        errs = self.errors(name, obj)
        self.assertTrue(errs, 'ожидалась ошибка схемы')
        if needle:
            self.assertTrue(any(needle in e for e in errs), errs)

    @staticmethod
    def cool(reached=True):
        return {'target_c': 50.0, 'max_s': 900.0, 'start_core_c': {U[1]: 62.0},
                'final_core_c': {U[1]: 50.0 if reached else 58.0}, 'wait_s': 120.5, 'reached': reached}

    @staticmethod
    def telemetry():
        return {'samples': 80, 'gpu': {U[1]: {'samples': 80, 'core_max_c': 61.5, 'power_max_w': 310.0, 'power_mean_w': 250.2,
                                             'vram_max_mib': 18000.0, 'util_mean_pct': 98.0, 'sm_clock_min_mhz': 1900.0,
                                             'sm_clock_max_mhz': 1950.0, 'links': {'x16g4': 80}, 'throttle': {'0x0': 80}}},
                'coverage_pct': 100.0, 'energy_j': {U[1]: 9000.0}, 'cpu_mean_per_core_pct': [50.0, None],
                'cpu_mean_pct': {'pool': 50.0}, 'ram_min_mib': 190000}

    def row(self, reached=True, valid=None, reasons=None, case='32k', rep=1):
        valid = reached if valid is None else valid
        return {'usage': {'prompt_tokens': 32786, 'completion_tokens': 120}, 'finish': 'stop', 'ttft': 11.7, 'visible_s': 30.0,
                'total_s': 40.0, 'reasoning_chars': 900, 'timings': {'prompt_per_second': 2800.0, 'cache_n': 0},
                'answer_sha256': 'a' * 64, 't_start': 1.0, 't_first': 12.7, 't_end': 41.0,
                'wall_start': 1700000000.0, 'wall_end': 1700000040.0, 'case': case, 'rep': rep, 'variant_seed': 260,
                'prompt_sha256': 'b' * 64, 'expected_sha256': 'c' * 64, 'quality_pass': True, 'input_window_ok': True,
                'reasoning_present': True, 'reasoning_effort_requested': 'xhigh', 'reuse_zero': True,
                'reuse': {'cached_tokens': 0, 'cache_n': 0, 'engine_reused': 0}, 'valid': valid,
                'invalid_reasons': reasons if reasons is not None else ([] if valid else ['cooldown_not_reached']),
                'cooldown': self.cool(reached), 'engine': {'lines': [], 'suspicious': []}, 'reply': '{"a": 1}',
                'whole': self.telemetry(), 'prefill_phase': self.telemetry(), 'decode_phase': self.telemetry(),
                'pcie_traffic': {U[1]: {'rx_mib': 1.0, 'tx_mib': 2.0, 'seconds': 41}}}

    @staticmethod
    def session(complete=True, error='guard: CORE 68.0 C on slot 5'):
        base = {'mode': '3080s5', 'slots': [5], 'uuids': [U[1]], 'unit': 'ct128-gpulab-3080s5', 'port': 18205,
                'started': '2026-12-04T14:00:00+03:00', 'wait_free': {'wait_s': 1.0, 'timeout_s': 300, 'reached': True,
                'start': None, 'final': None}, 'power_limit_w': {'5': 320.0}, 'visible_slots': [1, 5, 6],
                'sensors_unavailable': ['hotspot', 'memory_junction'], 'replays_before': {U[1]: None},
                'cold_start': {'api_up_s': 20.0, 'cold_start_s': 45.0}, 'runs': ['32k/r0', '32k/r1'], 'options':
                {'reps': 5, 'cases': ['32k', '128k', '253k'], 'cool_max_s': 900.0, 'top_up': 3}, 'complete': complete}
        if complete:
            base.update(finished='2026-12-04T14:10:00+03:00', engine_stop='stopped', after={'gpu': {}},
                        telemetry_errors=0, replays_delta={U[1]: 0}, guard=None)
        else:
            base['error'] = error
        return base

    @staticmethod
    def driver_check(name, status):
        return {'check': name, 'status': status, 'ok': {'OK': True, 'FAIL': False, 'WARN': False, 'SKIP': None, 'N.A.': None}[status],
                'critical': status in ('OK', 'FAIL'), 'skip': status == 'SKIP', 'detail': ''}

    def driver(self, verdict, checks):
        return {'check': 'after_driver_update', 'expected_version': None, 'kmd_version': '620.70.06', 'libcuda_sha256': 'a' * 64,
                'cuda_driver_version_line': 'cuda_driver_version 13010', 'gsp_in_use': True, 'verdict': verdict,
                'checks': checks, 'raw': {}}

    def test_valid_row(self):
        self.assertValid('measure-row', self.row())
        self.assertValid('measure-row', self.row(case='253k', rep=0))

    def test_invalid_request_is_still_a_valid_record(self):
        row = self.row(reached=False, valid=False, reasons=['cooldown_not_reached', 'quality'])
        row['quality_pass'] = False
        self.assertValid('measure-row', row)

    def test_valid_flag_lies_if_cooldown_not_reached(self):
        self.assertInvalid('measure-row', self.row(reached=False, valid=True, reasons=[]))

    def test_valid_requires_empty_reasons_and_invalid_requires_them(self):
        self.assertInvalid('measure-row', self.row(valid=True, reasons=['quality']), 'invalid_reasons')
        self.assertInvalid('measure-row', self.row(valid=False, reasons=[]), 'invalid_reasons')

    def test_cooldown_reached_is_mandatory(self):
        row = self.row()
        del row['cooldown']['reached']
        self.assertInvalid('measure-row', row, 'reached')
        row = self.row()
        row['cooldown']['start_core_c'] = {'GPU-x': 'warm'}
        self.assertInvalid('measure-row', row, 'start_core_c')

    def test_reasoning_effort_is_xhigh(self):
        row = self.row()
        row['reasoning_effort_requested'] = 'high'
        self.assertInvalid('measure-row', row, 'reasoning_effort_requested')

    def test_warmup_row(self):
        warm = {k: v for k, v in self.row().items() if k in ('usage', 'finish', 'ttft', 'total_s', 'reasoning_chars', 'timings',
                'answer_sha256', 't_start', 't_first', 't_end', 'wall_start', 'wall_end', 'case', 'rep')}
        warm.update(case='warmup', rep=-1)
        self.assertValid('measure-row', warm)
        warm['valid'] = True                       # запись не может быть одновременно прогревом и измерением
        self.assertInvalid('measure-row', warm, 'oneOf')
        self.assertInvalid('measure-row', self.row(case='warmup'), 'oneOf')

    def test_session_complete(self):
        self.assertValid('session', self.session())
        row = self.row()
        del row['engine']                          # measured row обязана содержать разбор журнала движка
        self.assertInvalid('measure-row', row, 'engine')

    def test_session_incomplete_needs_error(self):
        self.assertValid('session', self.session(complete=False))
        broken = self.session(complete=False)
        del broken['error']
        self.assertInvalid('session', broken, 'error')
        lying = self.session()
        lying['guard'] = 'CORE 68.0 C'
        self.assertInvalid('session', lying, 'guard')       # сработавшая защита несовместима с complete=true

    def test_session_wait_free_reached_is_mandatory(self):
        broken = self.session()
        del broken['wait_free']['reached']
        self.assertInvalid('session', broken, 'reached')
        self.assertValid('session', {'mode': '3090', 'skipped': 'GPU not passed to CT128: slot(s) [1]', 'complete': True, 'visible_slots': [5, 6]})
        self.assertInvalid('session', {'mode': '3090', 'skipped': 'x'})

    def test_summary(self):
        done, skipped, failed = self.session(), {'mode': '3090', 'skipped': 'GPU not passed to CT128: slot(s) [1]', 'complete': True, 'visible_slots': [5, 6]}, {'mode': 'pair', 'error': "RuntimeError('x')"}
        base = {'run_dir': '2026-12-04-qwen38-udq4-gpulab-baseline-001', 'started': '2026-12-04T14:00:00+03:00',
                'finished': '2026-12-04T22:00:00+03:00', 'harness_sha256': 'd' * 64, 'feature_fields': 'index,uuid',
                'sensors_unavailable': ['hotspot'], 'options': {'reps': 5, 'cases': ['32k'], 'cool_max_s': 900.0, 'top_up': 3},
                'power_limit_expected': {'1': 300, '5': 320.0}}
        self.assertValid('summary', dict(base, modes=[done, skipped], complete=True))
        self.assertValid('summary', dict(base, modes=[done, skipped, failed], complete=False))
        self.assertInvalid('summary', dict(base, modes=[done, skipped, failed], complete=True), 'complete')
        no_finish = dict(base, modes=[done, skipped], complete=True)
        del no_finish['finished']
        self.assertInvalid('summary', no_finish, 'finished')
        self.assertInvalid('summary', dict(base, modes=[dict(failed, runs=['32k/r0'])], complete=False), 'oneOf')

    def test_after_driver_update(self):
        passing = self.driver('PASS', [self.driver_check('модуль ядра', 'OK'), self.driver_check('GPU слот 1', 'SKIP'),
                                       self.driver_check('GSP firmware', 'N.A.'), self.driver_check('прочее', 'WARN')])
        self.assertValid('after-driver-update', passing)
        failing = self.driver('FAIL', passing['checks'][:1] + [self.driver_check('GSP firmware', 'FAIL')])
        self.assertValid('after-driver-update', failing)
        self.assertInvalid('after-driver-update', self.driver('PASS', failing['checks']))
        self.assertInvalid('after-driver-update', self.driver('FAIL', passing['checks']))
        no_checks = self.driver('PASS', [])
        no_checks.pop('checks')
        self.assertInvalid('after-driver-update', no_checks, 'checks')


if __name__ == '__main__':
    unittest.main()
