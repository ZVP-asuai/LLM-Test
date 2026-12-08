#!/usr/bin/env python3
"""test_harness.py — автоматические тесты harness GPU LAB (MASTER TASK, п. 5).

Покрывает чистую логику стенда без GPU: охлаждение и его честность (reached), ожидание свободных карт,
защиту (температура, Power Limit, чужой процесс, набор карт), действительность запроса, разбор журнала
движка и dmon, счётчики replay по дельте, вердикт GSP, параметры запуска, запись результатов и схемы.

    python3 -I test_harness.py [-v]
"""
import contextlib
import importlib.util
import io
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
qt = load('quality_tasks')
rq = load('run_quality')
sq = load('summarize_quality')
ec = load('effort_check')
rv = load('run_variant')
rg = load('run_golden')
rqv = load('run_quality_variant')
cv = load('compare_variant')
pc = load('p2p_ceiling')
rf = load('run_facts')
gc = load('golden_compare')
gr = load('golden_report')
rd = load('run_dual')
rs = load('run_stability')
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


def gpu_row(core='40.0', mem='1', limit='320.00', bus='0'):
    row = dict(zip(rm.HEADER, ['0'] * len(rm.HEADER)))
    row.update(core_c=core, mem_used_mib=mem, limit_w=limit, power_w='30.0', util_pct='0', sm_mhz='210',
               throttle='0x0', gen='1', width='16', bus=bus)
    return row


def idle_rows():
    """Три карты стенда — каждая на своём PCI-адресе, свободны и холодны."""
    return {rm.UUID[s]: gpu_row(limit=f'{rm.LIMIT[s]}.00', bus=rm.BUS[s]) for s in rm.UUID}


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
        with Patched(rm, sample=lambda: {**idle_rows(), 'GPU-unknown': gpu_row()}):
            with self.assertRaisesRegex(RuntimeError, 'unexpected GPUs'):
                rm.run_session('pair', {})

    def test_precondition_only_for_cards_of_mode(self):
        rows = {U[0]: gpu_row(mem='9000', core='75', limit='300.00', bus=rm.BUS[1]), U[1]: gpu_row(limit='320.00', bus=rm.BUS[5]),
                U[2]: gpu_row(limit='320.00', bus=rm.BUS[6])}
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

    def test_precondition_refuses_card_outside_its_slot(self):
        """04.12: после загрузки HOST minor /dev/nvidiaN сместились, и контейнер получил другую карту. Карта считается
        картой слота, только если видна на его PCI-адресе; адрес сравнивается по последним 12 знакам без учёта регистра
        (старый драйвер печатал 16-значный домен)."""
        good = idle_rows()
        with Patched(rm, sample=lambda: dict(good), apps=lambda: [], ram_mib=lambda: 100000):
            for mode in rm.SLOTS:
                self.assertEqual(rm.precondition(mode), good)
            long_form = {u: dict(good[u], bus='00000000:' + rm.BUS[rm.SLOT_OF[u]][5:]) for u in good}
            with Patched(rm, sample=lambda: long_form):
                self.assertEqual(rm.precondition('pair'), long_form)
        moved = dict(good)
        moved[U[1]] = dict(good[U[1]], bus='00000000:81:00.0')          # карта слота 5 видна по чужому адресу (81:00.0 — слот 7, исключённая RTX 5060 Ti)
        with Patched(rm, sample=lambda: moved, apps=lambda: [], ram_mib=lambda: 100000):
            with self.assertRaisesRegex(RuntimeError, r'slot 5: card GPU-b7699725.* seen at 00000000:81:00\.0 \(expected 0000:C1:00\.0\)'):
                rm.precondition('3080s5')
            with self.assertRaisesRegex(RuntimeError, 'slot 5: card'):
                rm.precondition('pair')                                  # режим C зависит от обеих карт
            self.assertEqual(rm.precondition('3090'), moved)             # режим A картой слота 5 не пользуется
        swapped = dict(good)
        swapped[U[1]], swapped[U[2]] = dict(good[U[2]], limit='320.00'), dict(good[U[1]], limit='320.00')
        with Patched(rm, sample=lambda: swapped, apps=lambda: [], ram_mib=lambda: 100000):
            with self.assertRaisesRegex(RuntimeError, 'slot 5: card'):
                rm.precondition('pair')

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
        self.assertEqual(adu.gsp_verdict(open_kmd, {U[1]: '620.70.06'}, '620.70.06'), (True, True, True, 'b7699725: 620.70.06'))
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
        proc = {U[0]: ('0000:82:00.0', 0), U[1]: ('0000:c1:00.0', 1), U[2]: ('0000:01:00.0', 3)}     # шины и minor — как в CT128 с 05.12 12:18
        self.assertEqual(adu.passed_lab(proc, {'/dev/nvidia0', '/dev/nvidia2'}), {U[0]: True, U[1]: False, U[2]: False})
        self.assertEqual(adu.passed_lab(proc, set()), {U[0]: False, U[1]: False, U[2]: False})

    def test_excluded_card_absent_or_not_passed(self):
        """Карта слота 7 исключена из испытаний: контейнеру передана быть не должна. С 05.12 12:18 это RTX 5060 Ti (CT127):
        в /proc HOST она есть (minor 2 занят ею), узла в контейнере быть не должно. Отсутствие карты в HOST — тоже не отказ
        (05.12 08:36–12:18 слот 7 был пуст; прежняя проверка требовала карту в /proc и уронила driver-check)."""
        x = next(iter(adu.EXCLUDED))
        self.assertEqual((x, adu.EXCLUDED[x]), ('GPU-ffc92dbe-93ef-514a-7efe-f0330334c81f', ('слот 7, исключён', 'RTX 5060 Ti', 0x81)))
        nodes = {'/dev/nvidia0', '/dev/nvidia1', '/dev/nvidia3'}
        self.assertEqual(adu.excluded_check(x, {}, {}, nodes), (True, True, 'не видна в nvidia-smi', 'нет в /proc/driver/nvidia/gpus'))
        in_host = {x: ('0000:81:00.0', 2)}
        self.assertEqual(adu.excluded_check(x, {}, in_host, nodes)[:2], (True, True))               # в HOST есть, контейнеру не передана
        self.assertEqual(adu.excluded_check(x, {}, in_host, nodes | {'/dev/nvidia2'}),             # передана — отказ по узлу
                         (True, False, 'не видна в nvidia-smi', '0000:81:00.0, minor 2 → /dev/nvidia2, есть в контейнере'))
        row = dict(name='NVIDIA GeForce RTX 5060 Ti', bus='00000000:81:00.0')
        self.assertEqual(adu.excluded_check(x, {x: row}, in_host, nodes)[0], True)                 # видна — та же карта по тому же адресу
        self.assertEqual(adu.excluded_check(x, {x: dict(row, name='NVIDIA GeForce RTX 3080')}, in_host, nodes)[0], False)   # другая модель
        self.assertEqual(adu.excluded_check(x, {x: dict(row, bus='00000000:82:00.0')}, in_host, nodes)[0], False)           # чужой адрес
        self.assertEqual(adu.bus_num('0000:82:00.0'), adu.LAB[U[0]][2])                            # шина RTX 3090 вернулась после 12:18
        self.assertNotIn(0x81, {bus for _, _, bus in adu.LAB.values()})                            # 81:00.0 — только у исключённой карты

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

    def test_reasoning_effort_confirmed_text(self):
        """Подтверждение xhigh берётся из effort-check.json прогона; без файла — NOT AVAILABLE;
        негативный вердикт не выдаётся за подтверждение."""
        keep, sb.EFFORT = sb.EFFORT, None
        try:
            self.assertEqual(sb.effort_confirmed({}), 'NOT AVAILABLE')
            self.assertEqual(sb.effort_confirmed({'reasoning_effort_confirmed': 'x'}), 'x')
            sb.EFFORT = {'verdict': 'CONFIRMED', 'requests_checked': 72}
            self.assertTrue(sb.effort_confirmed({}).startswith('CONFIRMED: 72'))
            sb.EFFORT = {'verdict': 'NOT CONFIRMED', 'requests_checked': 72}
            self.assertTrue(sb.effort_confirmed({}).startswith('NOT CONFIRMED: 72'))
        finally:
            sb.EFFORT = keep

    def test_split_official_and_legacy(self):
        """Официальная матрица — только A / B / C; одиночный слот 6 уходит в отдельную сводку диагностики."""
        cell = lambda mode, case: {'configuration': mode, 'window_tokens': 32768, 'status': 'validated', 'case': case}   # noqa: E731
        full = {'date': '2026-12-04', 'run_id': 'r', 'cells': [cell(m, c) for m in sb.MODE for c in sb.CASES],
                'sessions': {m: {'letter': sb.MODE[m][0]} for m in sb.MODE}, 'reasoning_effort_check': {'verdict': 'CONFIRMED'}}
        abc, legacy = sb.split_summary(full)
        self.assertEqual((len(abc['cells']), sorted(abc['sessions'])), (9, ['3080s5', '3090', 'pair']))
        self.assertEqual([o['id'] for o in abc['official_configurations']], ['A', 'B', 'C'])
        self.assertEqual([sb.MODE[m][0] for m in sb.MODE], ['A', 'B', 'B2', 'C'])
        self.assertTrue(abc['complete'] and abc['reasoning_effort_confirmed'])
        self.assertEqual([c['configuration'] for c in legacy['cells']], ['3080s6'] * 3)
        self.assertEqual((legacy['classification'], legacy['official_configuration']), ('auxiliary_legacy_diagnostic_only', False))
        abc2, legacy2 = sb.split_summary(dict(full, cells=[c for c in full['cells'] if c['configuration'] != '3080s6'],
                                              sessions={m: s for m, s in full['sessions'].items() if m != '3080s6'},
                                              reasoning_effort_check=None))
        self.assertEqual((legacy2['cells'], legacy2['sessions'], abc2['reasoning_effort_confirmed']), ([], {}, False))

    def test_main_writes_official_and_legacy_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run = self.make_run(root, 'split-test', {'3090': {'32k': (5, 0)}, '3080s6': {'32k': (5, 0)}})
            prev = root / 'prev'
            prev.mkdir()
            out = root / 'out'
            self.summarize(run, out, prev)
            self.assertEqual(sorted(p.name for p in out.glob('*.json')),
                             ['summary-ABC-split-test.json', 'summary-legacy-slot6-diagnostic-2026-12-04.json', 'summary-split-test.json', 'summary.json'])
            self.assertEqual([c['letter'] for c in json.loads((out / 'summary-ABC-split-test.json').read_text(encoding='utf-8'))['cells']], ['A'])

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

    def test_run_id_from_run_summary(self):
        """Run ID и имена сводок — из run_dir в summary.json прогона, а не из имени каталога, куда положена копия."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run = self.make_run(root, 'baseline-real-id', {'3090': {'32k': (5, 0)}})
            copy = root / 'copy-of-run'
            run.rename(copy)
            prev = root / 'prev'
            prev.mkdir()
            out = root / 'out'
            self.summarize(copy, out, prev)
            self.assertEqual(json.loads((out / 'summary.json').read_text(encoding='utf-8'))['run_id'], 'baseline-real-id')
            self.assertEqual(sorted(p.name for p in out.glob('summary*')), ['summary-ABC-baseline-real-id.json', 'summary-baseline-real-id.json',
                                                                           'summary.json'])
            rec = json.loads((out / '3090' / '32k-001.json').read_text(encoding='utf-8'))
            self.assertEqual((rec['run_id'], rec['raw_result'].endswith('/baseline-raw-real-id/3090/measure.jsonl')), ('baseline-real-id', True))

    def test_slot5_card_follows_the_session(self):
        """После замены карт владельцем 04.12 запись описывает фактическую карту прогона (session.json → uuids),
        а не текущую таблицу слотов: история не переписывается под новый состав."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            former = sb.SLOT5_FORMER
            run = self.make_run(root, 'before-swap', {'3080s5': {'32k': (5, 0)}, '3090': {'32k': (5, 0)}})
            for mode, slots in (('3080s5', [5]), ('3090', [1])):          # прогон до замены: в слоте 5 стояла прежняя карта
                p = run / mode / 'session.json'
                s = json.loads(p.read_text(encoding='utf-8'))
                s['uuids'] = [former if slot == 5 else rm.UUID[slot] for slot in slots]
                s['started'] = '2026-12-04T15:14:01+03:00'
                p.write_text(json.dumps(s), encoding='utf-8')
            p = run / '3080s5' / 'measure.jsonl'
            p.write_text(p.read_text(encoding='utf-8').replace(rm.UUID[5], former), encoding='utf-8')
            out = root / 'out'
            self.summarize(run, out, root / 'prev')
            rec = json.loads((out / '3080s5' / '32k-001.json').read_text(encoding='utf-8'))
            self.assertEqual(rec['hardware']['uuid'], [former])
            self.assertEqual(rec['label'], 'RTX 3080 20 GB · слот 5 (PCIe x8)')
            self.assertIn('Gen4 x8 link', rec['limitations'][2])
            self.assertEqual(set(rec['metrics']['pcie_rx_mib_median']), {former[-12:]})
            a = json.loads((out / '3090' / '32k-001.json').read_text(encoding='utf-8'))
            self.assertIn('Gen4 x8 link', a['limitations'][2])            # тот же прогон — та же линия слота 5
            run2 = self.make_run(root, 'after-swap', {'3080s5': {'32k': (5, 0)}})
            out2 = root / 'out2'
            self.summarize(run2, out2, root / 'prev')
            rec2 = json.loads((out2 / '3080s5' / '32k-001.json').read_text(encoding='utf-8'))
            self.assertEqual((rec2['hardware']['uuid'], rec2['label']), ([rm.UUID[5]], 'RTX 3080 20 GB · слот 5 (PCIe x16)'))
            self.assertIn('replaced by the owner', rec2['limitations'][2])
            self.assertEqual((sb.slot5_card({'started': '2026-12-04T15:00:00+03:00'}), sb.slot5_card({'started': '2026-12-04T18:00:00+03:00'})),
                             (former, rm.UUID[5]))

    def test_card_tables_agree_across_harness(self):
        """Во всех модулях стенда — один и тот же состав слотов. 04.12: после замены карт владельцем устаревшая
        таблица в части стенда обвалила driver-check, тогда как остальные проверки прошли."""
        import ast
        table = {}                                                     # run_vram читает argv при импорте — разбираем текст
        for node in ast.parse((HERE / 'run_vram.py').read_text(encoding='utf-8')).body:
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id in ('UUID', 'FOREIGN'):
                table[node.targets[0].id] = ast.literal_eval(node.value)
        self.assertEqual(table, {'UUID': rm.UUID, 'FOREIGN': rm.FOREIGN})
        self.assertEqual(sb.UUID, rm.UUID)
        self.assertEqual({int(slot.split()[-1]): u for u, (slot, _, _) in adu.LAB.items()}, rm.UUID)
        self.assertEqual(set(adu.EXCLUDED), rm.FOREIGN)
        self.assertEqual({int(slot.split()[-1]): f'0000:{bus:02X}:00.0' for _, (slot, _, bus) in adu.LAB.items()}, sb.BUS)
        self.assertEqual(rm.BUS, sb.BUS)
        self.assertEqual(rm.BUS, {1: '0000:82:00.0', 5: '0000:C1:00.0', 6: '0000:01:00.0'})       # шина RTX 3090 вернулась после 05.12 12:18
        self.assertEqual(sb.BUS_BEFORE, {1: '0000:82:00.0', 5: '0000:C1:00.0', 6: '0000:01:00.0'})  # до 05.12 08:36
        self.assertEqual(sb.RENUM, {'2026-12-05T08:36': '0000:81:00.0', '2026-12-05T12:18': '0000:82:00.0'})
        self.assertEqual(pc.BUS, {v.lower(): k for k, v in rm.BUS.items()})                       # 81:00.0 — исключённая карта, не слот 1
        self.assertFalse(set(rm.FOREIGN) & set(rm.UUID.values()))                                # исключённая карта — не лабораторная

    def test_pci_bus_follows_telemetry_and_date(self):
        """05.12: HOST перезагружался дважды: 08:36 — RTX 3090 (слот 1) получила шину 81:00.0 вместо 82:00.0, 12:18 —
        вернулась на 82:00.0. Адрес в записи — из телеметрии прогона; без телеметрии — по времени запуска (bus_at)."""
        self.assertEqual([sb.bus_at(t)[1] for t in ('2026-12-04T19:00:00+03:00', '2026-12-05T09:00:00+03:00', '2026-12-05T13:00:00+03:00', '')],
                         ['0000:82:00.0', '0000:81:00.0', '0000:82:00.0', '0000:82:00.0'])
        self.assertEqual(sb.bus_at('2026-12-05T13:00:00+03:00'), sb.BUS)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run = self.make_run(root, 'buses', {'3090': {'32k': (5, 0)}})
            out = root / 'out'
            self.summarize(run, out, root / 'prev')                       # времени старта нет, телеметрии нет — как сейчас
            rec = json.loads((out / '3090' / '32k-001.json').read_text(encoding='utf-8'))
            self.assertEqual(rec['hardware']['pci_bus_id'], ['0000:82:00.0'])
            p = run / '3090' / 'session.json'
            eras = (('2026-12-04T19:00:00+03:00', '0000:82:00.0'), ('2026-12-05T09:00:00+03:00', '0000:81:00.0'),
                    ('2026-12-05T13:00:00+03:00', '0000:82:00.0'))
            for i, (started, want) in enumerate(eras):
                s = json.loads(p.read_text(encoding='utf-8'))
                s['started'] = started
                p.write_text(json.dumps(s), encoding='utf-8')
                out = root / f'out-{i}'
                self.summarize(run, out, root / 'prev')
                rec = json.loads((out / '3090' / '32k-001.json').read_text(encoding='utf-8'))
                self.assertEqual(rec['hardware']['pci_bus_id'], [want])
            tel = json.dumps({'t': 0.2, 'wall': 1.0, 'gpu': {rm.UUID[1]: {'bus': '00000000:81:00.0'}}}) + '\n'
            (run / '3090' / 'telemetry.jsonl').write_text(tel, encoding='utf-8')     # адрес — из телеметрии сеанса
            out = root / 'out-tel'
            self.summarize(run, out, root / 'prev')
            rec = json.loads((out / '3090' / '32k-001.json').read_text(encoding='utf-8'))
            self.assertEqual(rec['hardware']['pci_bus_id'], ['0000:81:00.0'])      # телеметрия сеанса важнее времени (сеанс после 12:18)
            self.assertEqual(sb.run_buses({'started': ''}, [5], [rm.UUID[5]], ['not json', '']), ['0000:C1:00.0'])
            self.assertEqual(sb.run_buses({'started': '2026-12-04T19:00:00+03:00'}, [5, 6], [sb.SLOT5_FORMER, rm.UUID[6]], None),
                             ['0000:C1:00.0', '0000:01:00.0'])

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
                        for name in ('measure-row', 'session', 'summary', 'after-driver-update', 'quality-request',
                                     'quality-result', 'quality-summary')}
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

    @staticmethod
    def q_request(task='arithmetic', thinking=True, finish='stop', effort='xhigh', cap=qt.CAP, roles=None):
        return {'task': task, 'rep': 0, 'step': 1, 'content': '{}', 'reasoning': 'думаем' if thinking else '',
                'reasoning_chars': 6 if thinking else 0, 'tool_calls': None, 'finish': finish,
                'usage': {'prompt_tokens': 201, 'completion_tokens': 150}, 'total_s': 4.2, 'answer_sha256': 'a' * 64,
                't_start': 12.5, 't_end': 16.7, 'wall_start': 1700000000.0, 'wall_end': 1700000004.2,
                'whole': {'samples': 8, 'gpu': {U[1]: {'core_max_c': 50.5}}, 'energy_j': {U[1]: 900.0}},
                'cooldown': Schemas.cool(), 'engine': {'lines': [], 'suspicious': []}, 'request_sha256': 'b' * 64,
                'request_file': f'prompts/{task}-r0-s1.json',
                'roles': roles or ['user'], 'max_tokens': cap, 'thinking': thinking, 'tools_defined': False,
                'tool_choice': None, 'reasoning_effort_requested': effort}

    def test_quality_request(self):
        self.assertValid('quality-request', self.q_request())
        self.assertValid('quality-request', self.q_request(task='tool-call', finish='tool_calls',
                                                           roles=['user', 'assistant', 'tool', 'user'], effort='xhigh'))
        self.assertValid('quality-request', self.q_request(task='warmup', thinking=False, effort='none', cap=32))
        self.assertInvalid('quality-request', self.q_request(effort='none'), 'xhigh')       # рассуждение ⇒ xhigh
        self.assertInvalid('quality-request', self.q_request(thinking=False, effort='xhigh'), 'none')
        self.assertInvalid('quality-request', self.q_request(task='warmup', thinking=False, effort='none', cap=4096))
        self.assertInvalid('quality-request', self.q_request(effort='high'), 'reasoning_effort_requested')
        broken = self.q_request()
        del broken['cooldown']['reached']
        self.assertInvalid('quality-request', broken, 'reached')
        self.assertInvalid('quality-request', dict(self.q_request(), request_file='prompts/Bad.json'), 'request_file')
        self.assertValid('quality-request', dict(self.q_request(), cooldown=self.cool(False)))   # не достигнуто — но записано

    def test_quality_result(self):
        good = {'task': 'code-rules', 'context': 'short', 'rep': 0, 'passed': True, 'detail': {'check': {'passed': 288}},
                'requests': 1, 'total_s': 5.0, 'wall_start': 1700000000.0, 'finished': '2026-12-04T17:00:00+03:00'}
        self.assertValid('quality-result', good)
        self.assertValid('quality-result', dict(good, passed=False, task='long-order', context='long'))
        self.assertInvalid('quality-result', dict(good, context='medium'), 'context')
        self.assertInvalid('quality-result', dict(good, requests=0))
        no_detail = dict(good)
        del no_detail['detail']
        self.assertInvalid('quality-result', no_detail, 'detail')

    def test_quality_summary(self):
        task = {'task': 'arithmetic', 'context': 'short', 'rep': 0, 'passed': False, 'why': 'wrong answer',
                'requests': 1, 'prompt_tokens': [201], 'completion_tokens': [150], 'finish': ['stop']}
        mode = {'mode': '3090', 'letter': 'A', 'label': 'RTX 3090', 'slots': [1], 'uuids': [U[1]], 'passed': 0, 'total': 1,
                'requests_planned': 1, 'requests_done': 1, 'missing': [], 'complete': True, 'tasks': [task]}
        base = {'run_id': 'quality-20261204', 'engine': {'name': 'Strata', 'sha256': 'c' * 64},
                'model': {'name': 'Qwen3.8 Flash Next', 'variant': 'UD-Q4_K_XL'}, 'modes': [mode], 'score': {'A': '0/1'},
                'matrix': {'arithmetic': {'A': False}}, 'complete': True,
                'manifest': {'tasks': [{'id': 'arithmetic', 'context': 'short', 'requests': 1}],
                             'prompt_sha256': {'arithmetic': 'd' * 64}, 'long_archives': {}}}
        self.assertValid('quality-summary', base)
        passed = dict(mode, passed=1, tasks=[dict(task, passed=True, why=None)])
        self.assertValid('quality-summary', dict(base, modes=[passed], score={'A': '1/1'}))
        self.assertInvalid('quality-summary', dict(base, modes=[dict(mode, tasks=[dict(task, passed=True)])]), 'why')  # сдано ⇒ why = null
        self.assertInvalid('quality-summary', dict(base, modes=[dict(mode, tasks=[dict(task, why=None)])]), 'why')
        self.assertInvalid('quality-summary', dict(base, modes=[dict(mode, missing=['table/r0'])]), 'missing')
        self.assertInvalid('quality-summary', dict(base, modes=[dict(mode, error="RuntimeError('x')")]), 'not')
        self.assertValid('quality-summary', dict(base, modes=[dict(mode, complete=False, missing=['table/r0'],
                                                                 error='guard: RAM')], complete=False))                # оборванный режим: есть missing и error
        self.assertInvalid('quality-summary', dict(base, score={'A': '10 из 10'}), 'score.A')


class QualityTasks(unittest.TestCase):
    """Задания качества: решение единственно, ожидаемые ответы выводятся из самих текстов,
    проверки принимают эталонный ответ и отклоняют неверный, ответ без рассуждения или обрезанный."""
    GOOD = ('def route(zone, load, temp, state):\n'
            '    if not zone.startswith("Z"):\n'
            '        return "skip"\n'
            '    if state == "OFF":\n'
            '        return "down"\n'
            '    if temp >= 85:\n'
            '        return "alarm"\n'
            '    if load > 70 and temp >= 70:\n'
            '        return "shed"\n'
            '    if load > 70 or temp >= 70:\n'
            '        return "warn"\n'
            '    return "ok"\n')

    @staticmethod
    def reply(content, finish='stop', calls=None):
        return dict(content=content, reasoning_chars=20, tool_calls=calls, finish=finish, usage={}, total_s=0.0)

    @staticmethod
    def fixture(task_id):
        return qt.long_fixture(qt.LONG_SEEDS[task_id])

    def reference(self, task):
        j = lambda x: json.dumps(x, ensure_ascii=False)      # noqa: E731
        call = [{'id': 'c1', 'type': 'function', 'function': {'name': 'get_metric', 'arguments': '{"site": "NORTH-2", "hour": 17}'}}]
        if task.id in qt.LONG_SEEDS:                         # у каждого длинного задания свой журнал
            fx = self.fixture(task.id)[1]
            return {'long-multihop': [self.reply(j(fx['multihop_expected']))],
                    'long-order': [self.reply(j(fx['order_expected']))],
                    'conversation-followup': [self.reply(j(fx['multihop_expected'])), self.reply(j(fx['followup_expected']))],
                    }[task.id]
        return {
            'code-rules': [self.reply('```python\n' + self.GOOD + '```')],
            'arithmetic': [self.reply(j(qt.MATH_EXPECTED))],
            'tool-call': [self.reply(None, 'tool_calls', call), self.reply(j({'value': 63, 'unit': 'kW'}))],
            'extract': [self.reply(j(qt.EXTRACT_EXPECTED))],
            'format': [self.reply('\n'.join([f'{i}. {v} л/мин' for i, v in enumerate(qt.FORMAT_VALUES, 1)] + ['TOTAL: 60.9 л/мин']))],
            'logic-order': [self.reply(j({'order': qt.LOGIC_SOLUTION}))],
            'table': [self.reply(j(qt.table_expected()))],
        }[task.id]

    def wrong(self):
        j = lambda x: json.dumps(x, ensure_ascii=False)      # noqa: E731
        call = [{'id': 'c', 'type': 'function', 'function': {'name': 'get_metric', 'arguments': '{"site": "NORTH-2", "hour": 18}'}}]
        return {
            'code-rules': [self.reply('def route(zone, load, temp, state):\n    return "ok"')],
            'arithmetic': [self.reply(j(dict(qt.MATH_EXPECTED, a_final=1)))],
            'tool-call': [self.reply(None, 'tool_calls', call), self.reply(j({'value': 63, 'unit': 'kW'}))],
            'extract': [self.reply(j(dict(qt.EXTRACT_EXPECTED, shift='day')))],
            'format': [self.reply('1. 12.4 л/мин\n2. 7.9 л/мин\n3. 15.6 л/мин\n4. 3.2 л/мин\n5. 21.8 л/мин\nИтого: 60.9 л/мин')],
            'logic-order': [self.reply(j({'order': list(reversed(qt.LOGIC_SOLUTION))}))],
            'table': [self.reply(j(dict(qt.table_expected(), above_50=['К-2', 'К-3', 'К-5', 'К-7', 'К-8'])))],
            'long-multihop': [self.reply('{}')], 'long-order': [self.reply('{}')],
            'conversation-followup': [self.reply('{}'), self.reply('{}')],
        }

    def run_task(self, task, replies):
        queue, seen = list(replies), []

        def request(messages, cap=None, thinking=True, tools=None, tool_choice=None):
            seen.append(dict(messages=len(messages), tools=tools is not None, tool_choice=tool_choice, cap=cap))
            return queue.pop(0)
        return task.run(request), seen, len(queue)

    def test_logic_and_table_expected(self):
        self.assertEqual(qt.logic_solutions(), [qt.LOGIC_SOLUTION])
        self.assertEqual(qt.table_expected(), {'max_station': 'К-7', 'max_value': 66.8, 'avg_active': 54.78,
                                              'above_50': ['К-3', 'К-5', 'К-7']})

    def test_long_archive_expected_from_text(self):
        bodies = set()
        for name, seed in qt.LONG_SEEDS.items():
            text, fx = qt.long_fixture(seed)
            rows, marks = qt.archive_index(text)
            self.assertEqual((len(rows), len(marks)), (qt.LONG_ROWS, qt.LONG_MARKS), name)
            bodies.add(fx['multihop']['prompt_sha256'])
            ids = fx['ids']
            self.assertEqual(len(set(ids)), 3)
            self.assertEqual(fx['multihop_expected']['sum_values'], sum(rows[i]['value'] for i in ids), name)
            first = fx['order_expected']['first_id']
            second = next(i for i in fx['order_pair'] if i != first)
            self.assertEqual(fx['order_pair'][0], second)                 # в вопросе первым назван более поздний якорь
            segment = text[text.index(f'id={first}|'):text.index(f'id={second}|')]
            self.assertEqual(len(qt.ROW_RE.findall(segment)), fx['order_expected']['between'], name)
            self.assertEqual([m['id'] for m in marks], [a['id'] for a in fx['followup_expected']['anchors']])
        self.assertEqual(len(bodies), len(qt.LONG_SEEDS))                # журналы заданий различаются
        manifest = qt.quality_manifest()
        self.assertEqual(manifest['prompt_sha256']['long-multihop'],
                         qt.sha(qt.multihop_prompt(qt.LONG_SEEDS['long-multihop'])))
        self.assertIn('rows', qt.multihop_prompt(qt.LONG_SEEDS['long-multihop'])[-900:])

    def test_json_helpers(self):
        self.assertEqual(qt.json_object('```json\n{"a": 1}\n```'), {'a': 1})
        self.assertEqual(qt.json_object('Ответ: {"a": [1, 2]} конец'), {'a': [1, 2]})
        self.assertIsNone(qt.json_object('no json here'))
        self.assertIsNone(qt.json_object(None))
        self.assertTrue(qt.same({'a': 1.0, 'b': 'x'}, {'a': 1, 'b': 'x'}))
        self.assertFalse(qt.same({'a': True}, {'a': 1}))
        self.assertFalse(qt.same({'a': [1, 2]}, {'a': [2, 1]}))
        self.assertFalse(qt.same({'a': '1'}, {'a': 1}))
        self.assertFalse(qt.same(None, {'a': 1}))

    def test_pure_function_checker(self):
        cases = qt.code_cases()
        self.assertEqual(len(cases), 288)
        self.assertEqual(qt.run_pure_function(self.GOOD, qt.CODE_NAME, qt.CODE_ARGS, cases),
                         {'valid': True, 'passed': 288, 'total': 288})
        missing_rule = self.GOOD.replace('    if temp >= 85:\n        return "alarm"\n', '')
        check = qt.run_pure_function(missing_rule, qt.CODE_NAME, qt.CODE_ARGS, cases)
        self.assertTrue(check['valid'] and check['passed'] < check['total'])
        for bad in ('import os\n' + self.GOOD, 'def route(zone, load, temp, state):\n    while True:\n        pass',
                    'def route(x):\n    return 1', 'def route(zone, load, temp, state):\n    return open(zone)',
                    'def route(zone, load, temp, state):\n    return zone[0] != "Z"'):
            self.assertFalse(qt.run_pure_function(bad, qt.CODE_NAME, qt.CODE_ARGS, cases)['valid'], bad)

    def test_every_task_accepts_reference(self):
        self.assertEqual([t.id for t in qt.build_tasks()], ['code-rules', 'arithmetic', 'tool-call', 'extract', 'format',
                                                           'logic-order', 'table', 'long-multihop', 'long-order',
                                                           'conversation-followup'])
        for task in qt.build_tasks():
            (passed, detail), seen, left = self.run_task(task, self.reference(task))
            self.assertTrue(passed, (task.id, detail))
            self.assertEqual((len(seen), left), (task.asks, 0), task.id)
        tool_calls = self.run_task(qt.build_tasks()[2], self.reference(qt.build_tasks()[2]))[1]
        self.assertEqual([c['tool_choice'] for c in tool_calls], ['auto', None])

    def test_arithmetic_reference_follows_the_text(self):
        # насос A работает 12 + 5 минут, насос B — 12 + 7 + 5 минут (A стоит 7 минут, B продолжает работать);
        # первый запуск набора (quality-20261204) выявил дефект: эталон считал B работающим только 17 минут
        self.assertEqual(qt.MATH_EXPECTED,
                         {'a_before_transfer': 558, 'b_before_transfer': 264, 'a_final': 598, 'b_final': 224})
        self.assertIn('насос B в это время продолжает работать', qt.MATH_PROMPT)

    def test_every_task_rejects_wrong_answer(self):
        wrong = self.wrong()
        for task in qt.build_tasks():
            (passed, detail), seen, left = self.run_task(task, wrong[task.id])
            self.assertFalse(passed, (task.id, detail))

    def test_reasoning_required_and_truncated_answer_fails(self):
        no_reason = dict(content=json.dumps(qt.MATH_EXPECTED), reasoning_chars=0, tool_calls=None, finish='stop',
                         usage={}, total_s=0.0)
        for reply in (no_reason, dict(no_reason, reasoning_chars=5, finish='length')):
            queue = [reply]
            self.assertFalse(qt.build_tasks()[1].run(lambda *a, **k: queue.pop(0))[0])
        self.assertEqual(len(qt.ROW_RE.findall(qt.telemetry_archive(4107, 100)[0])), 100)   # rows читается при вызове


class QualityRunner(unittest.TestCase):
    """Чистая логика run_quality.py: тело запроса, разбор ответа без потока, перехват промптов, аргументы."""

    def test_payload(self):
        p = rq.payload_for([{'role': 'user', 'content': 'x'}], None, True)
        self.assertEqual((p['max_tokens'], p['temperature'], p['stream']), (qt.CAP, 0, False))
        self.assertEqual(p['chat_template_kwargs'], {'enable_thinking': True, 'reasoning_effort': 'xhigh'})
        self.assertNotIn('tools', p)
        self.assertNotIn('tool_choice', p)
        p = rq.payload_for([], 32, False, qt.TOOLS, 'auto')
        self.assertEqual((p['max_tokens'], p['tools'], p['tool_choice']), (32, qt.TOOLS, 'auto'))
        self.assertEqual(p['chat_template_kwargs'], {'enable_thinking': False, 'reasoning_effort': 'none'})

    def test_save_request_creates_prompts_dir(self):            # каталог режима отдаёт make_profile; prompts/ в нём нет
        with tempfile.TemporaryDirectory() as tmp:
            name = rq.save_request(Path(tmp), 'prompts/warmup-r0-s1.json', {'messages': [{'role': 'user', 'content': 'PONG?'}]})
            self.assertEqual(name, 'prompts/warmup-r0-s1.json')
            saved = json.loads((Path(tmp) / name).read_text(encoding='utf-8'))
            self.assertEqual(saved['messages'][0]['content'], 'PONG?')
            rq.save_request(Path(tmp), 'prompts/table-r0-s1.json', {'a': 1})              # второй запрос — каталог уже есть
            self.assertEqual(len(list((Path(tmp) / 'prompts').iterdir())), 2)

    def run_fake_session(self, tmp, replies, tasks=('boom', 'fine', 'boom2'), suspicious=None, api_down=None, shared=None):
        """run_session на подменённых стенде и сервере: replies — {текст запроса: ответ | исключение | функция}.
        Движок и dmon не запускаются, охлаждение настоящее (карты холодные), журнал движка — счётчик смещений;
        shared['monitor'] — созданный монитор (для установки защиты изнутри ответа сервера)."""

        class Task:
            def __init__(self, task_id, text):
                self.id, self.context, self.text = task_id, 'short', text

            def run(self, request):
                answer = request([qt.user(self.text)])
                return answer['content'] == 'OK', {'got': answer['content']}

        class Monitor(FakeMonitor):
            def __init__(self, directory, mode, present, stop_event):
                super().__init__({u: 40 for u in U})
                self.errors, self.foreign_other = [], []
                self.thread = types.SimpleNamespace(start=lambda: None, join=lambda timeout=0: None)
                if shared is not None:
                    shared['monitor'] = self

        offsets = []

        def delta(path, offset):
            offsets.append(offset)
            return {'lines': [], 'suspicious': list(suspicious or []), 'prompt': {'reused': 0}}, offset + 10

        def fetch(port, path, timeout=5):
            if api_down and api_down():
                raise OSError('connection refused')
            return {'max_context': rm.CONTEXT}

        def make_profile(mode, initial):
            directory = Path(tmp) / mode
            directory.mkdir(exist_ok=True)
            config = directory / 'config.json'
            rm.write_json(config, {'args': ['--pool-cores', '0,1'], 'env': {}})
            return directory, config

        class Response:
            def __init__(self, body):
                self.body = body

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self):
                return json.dumps(self.body).encode()

        def urlopen(req, timeout=0):
            reply = replies[json.loads(req[1])['messages'][0]['content']]
            if callable(reply):
                reply = reply()
            if isinstance(reply, Exception):
                raise reply
            return Response({'choices': [{'message': {'content': reply}, 'finish_reason': 'stop'}],
                            'usage': {'prompt_tokens': 5, 'completion_tokens': 1}})

        dmon = types.SimpleNamespace(terminate=lambda: None, wait=lambda timeout=0: None)
        fake_sub = types.SimpleNamespace(Popen=lambda *a, **k: dmon, STDOUT=subprocess.STDOUT)
        net = types.SimpleNamespace(Request=lambda url, data, headers: (url, data.decode(), headers), urlopen=urlopen)
        with Patched(rm, sample=lambda: {u: {'core_c': '40.0', 'mem_used_mib': '1'} for u in U},
                       wait_free=lambda uuids: {'reached': True}, replays=lambda: {},
                       precondition=lambda mode, present: {u: {'index': i, 'limit_w': 320.0} for i, u in enumerate(U)},
                       make_profile=make_profile, server_start=lambda *a: None, Monitor=Monitor, fetch=fetch,
                       engine_delta=delta, window_stats=lambda *a: {'gpu': {u: {'core_max_c': 40.0} for u in U}},
                       dmon_traffic=lambda *a: {}, stop_unit=lambda name: 'stopped', replay_delta=lambda a, b: {},
                       ram_mib=lambda: 50000, kmd_version=lambda: '620.70.06', cpus=lambda: list(range(64))), \
                Patched(rq, subprocess=fake_sub, urllib=types.SimpleNamespace(request=net)), \
                Patched(rm.time, sleep=lambda seconds: None):
            session = rq.run_session('3090', {'reps': 1, 'cool_max_s': 900, 'pl': {}},
                                     [Task(task_id, 'FAIL' if task_id.startswith('boom') else 'OK?') for task_id in tasks])
        path = Path(tmp) / '3090' / 'results.jsonl'
        results = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()] if path.exists() else []
        return session, results, offsets

    def test_failed_request_fails_task_not_session(self):
        """Ошибка сервера на задании — незачёт этого задания с записью ошибки, остальные задания выполняются."""
        from urllib.error import HTTPError
        http_error = HTTPError('http://lab', 500, 'Internal Server Error', {}, None)
        replies = {'Reply exactly PONG.': 'PONG', 'FAIL': http_error, 'OK?': 'OK'}
        with tempfile.TemporaryDirectory() as tmp:
            session, results, offsets = self.run_fake_session(tmp, replies)
        self.assertTrue(session['complete'] and 'error' not in session, session.get('error'))
        self.assertEqual([(r['task'], r['passed']) for r in results], [('boom', False), ('fine', True), ('boom2', False)])
        self.assertEqual(results[0]['detail'], {'error': 'HTTPError: HTTP Error 500: Internal Server Error', 'requests': 1})
        self.assertEqual(session['results'], ['boom/r0 FAIL', 'fine/r0', 'boom2/r0 FAIL'])
        self.assertEqual(offsets, [0, 0, 10, 20, 30])            # журнал неудачного запроса пропущен до следующего

    def test_two_failed_requests_in_row_stop_mode(self):
        replies = {'Reply exactly PONG.': 'PONG', 'FAIL': OSError('timed out'), 'OK?': 'OK'}
        with tempfile.TemporaryDirectory() as tmp:
            session, results, _ = self.run_fake_session(tmp, replies, tasks=('boom', 'boom2', 'fine'))
        self.assertFalse(session['complete'])
        self.assertIn('2 request failures in a row, last: OSError: timed out', session['error'])
        self.assertEqual([(r['task'], r['passed']) for r in results], [('boom', False), ('boom2', False)])   # оба сбоя записаны

    def test_mode_stops_when_api_dead_suspicious_or_guard_after_failure(self):
        """После сбоя запроса режим останавливается, если API не отвечает, журнал подозрителен или сработала защита."""
        flag, shared = [], {}
        fail = lambda: (flag.append('CUDA error: out of memory'), OSError('reset'))[1]        # noqa: E731  сбой, после которого «что-то не так»
        guard_fail = lambda: (setattr(shared['monitor'], 'guard', 'CORE 68.0 C >= 68.0 on slot 1'), OSError('reset'))[1]   # noqa: E731
        cases = {'down': (fail, {'api_down': lambda: bool(flag)}, 'model API is down after a failed request', False),
                 'suspicious': (fail, {'suspicious': flag}, 'suspicious engine log', False),
                 'guard': (guard_fail, {}, 'guard: CORE 68.0 C >= 68.0 on slot 1', True)}
        for name, (reply_fail, extra, needle, guarded) in cases.items():
            replies = {'Reply exactly PONG.': 'PONG', 'FAIL': reply_fail, 'OK?': 'OK'}
            with tempfile.TemporaryDirectory() as tmp:
                session, results, _ = self.run_fake_session(tmp, replies, tasks=('boom', 'fine'), shared=shared, **extra)
            self.assertFalse(session['complete'], name)
            self.assertIn(needle, session['error'], name)
            self.assertEqual([r['task'] for r in results], ['boom'], name)
            self.assertEqual(session['guard'] is not None, guarded, name)
            flag.clear()

    def test_text_of(self):
        self.assertEqual(rq.text_of(None), '')
        self.assertEqual(rq.text_of('abc'), 'abc')
        self.assertEqual(rq.text_of([{'type': 'text', 'text': 'a'}, 'b']), 'ab')

    def test_parse_response(self):
        now = rm.time.monotonic
        body = {'choices': [{'message': {'content': '{"a": 1}', 'reasoning_content': 'думаем'}, 'finish_reason': 'stop'}],
                'usage': {'prompt_tokens': 10, 'completion_tokens': 5}}
        row = rq.parse_response(body, now(), rm.time.time())
        self.assertEqual((row['content'], row['reasoning_chars'], row['finish'], row['usage']['prompt_tokens']),
                         ('{"a": 1}', 6, 'stop', 10))
        self.assertEqual(row['answer_sha256'], qt.sha('{"a": 1}'))
        tool = {'id': 'c1', 'type': 'function', 'function': {'name': 'f', 'arguments': '{}'}}
        body['choices'][0] = {'message': {'content': None, 'reasoning': 'x', 'tool_calls': [tool]},
                              'finish_reason': 'tool_calls'}
        row = rq.parse_response(body, now(), rm.time.time())
        self.assertEqual((row['content'], row['tool_calls'], row['finish'], row['reasoning_chars']), ('', [tool], 'tool_calls', 1))
        for bad in ({'error': 'boom'}, {}, {'choices': [], 'usage': {}},
                    {'choices': [{'message': {}, 'finish_reason': 'stop'}], 'usage': {}},
                    {'choices': [{'message': {}, 'finish_reason': None}], 'usage': {}}):
            with self.assertRaises(RuntimeError):
                rq.parse_response(bad, now(), rm.time.time())

    def test_first_messages(self):
        for task in qt.build_tasks():
            messages, tools = rq.first_messages(task)
            self.assertEqual(messages[0]['role'], 'user', task.id)
            self.assertEqual(tools is not None, task.id == 'tool-call', task.id)
            self.assertGreater(len(messages[0]['content']), 10, task.id)
        long_text = {t.id: rq.first_messages(t)[0][0]['content'] for t in qt.build_tasks() if t.context == 'long'}
        self.assertEqual(len(set(long_text.values())), 3)                    # три разных журнала
        self.assertTrue(all(text.startswith('Log TL-') for text in long_text.values()))
        self.assertEqual(long_text['conversation-followup'], qt.multihop_prompt(qt.LONG_SEEDS['conversation-followup']))

    def test_parse_args(self):
        positional, opts = rq.parse_args(['/tmp/q', '3090,pair', '--reps=2', '--cool-max-s=300.5', '--pl=5:310',
                                          '--tasks=arithmetic,table'])
        self.assertEqual(positional, ['/tmp/q', '3090,pair'])
        self.assertEqual((opts['reps'], opts['cool_max_s'], opts['pl'], opts['tasks']),
                         (2, 300.5, {5: 310.0}, ['arithmetic', 'table']))
        positional, opts = rq.parse_args(['--count-tokens', '/tmp/tokens.json'])
        self.assertTrue(opts['count_tokens'] and opts['rows'] == qt.LONG_ROWS and positional == ['/tmp/tokens.json'])
        positional, opts = rq.parse_args(['--count-tokens', '/tmp/tokens.json', '--rows=5000'])
        self.assertTrue(opts['count_tokens'] and opts['rows'] == 5000 and positional == ['/tmp/tokens.json'])
        for argv in (['--reps'], ['--bogus=1'], ['--pl=5']):
            with self.assertRaises((SystemExit, ValueError)):
                rq.parse_args(argv)


class QualitySummary(unittest.TestCase):
    """Сводка набора качества на синтетическом прогоне: счёт, причина незачёта, невыполненные задания."""

    def make_run(self, root, name, plan):
        """plan: {режим: [(задание, сдано, finish)]} — файлы прогона в том же виде, что пишет run_quality.py."""
        run = root / name
        run.mkdir(parents=True)
        modes = []
        for mode, items in plan.items():
            d = run / mode
            d.mkdir()
            uuids = [rm.UUID[s] for s in rm.SLOTS[mode]]
            gpu = {u: {'core_max_c': 55.0, 'power_max_w': 280.0, 'vram_max_mib': 18000.0} for u in uuids}
            reqs = [{'task': 'warmup', 'rep': 0, 'content': 'PONG', 'finish': 'stop', 'usage': {}, 'thinking': False,
                     'reasoning_chars': 0}]
            results = []
            for task, passed, finish in items:
                t = next(x for x in qt.build_tasks() if x.id == task)
                for step in range(t.asks):
                    reqs.append({'task': task, 'rep': 0, 'step': step + 1, 'finish': finish, 'thinking': True,
                                 'reasoning_chars': 120, 'usage': {'prompt_tokens': 200 + len(task), 'completion_tokens': 300},
                                 'engine': {'prompt': {'reused': 0, 'prompt_tps': 2500.0, 'gen_tps': 100.0}},
                                 'cooldown': {'reached': True}, 'total_s': 3.5,
                                 'whole': {'gpu': gpu, 'energy_j': {u: 900.0 for u in uuids}}})
                results.append({'task': task, 'context': t.context, 'rep': 0, 'passed': passed, 'detail': {'x': 1},
                                'requests': t.asks, 'total_s': 7.0, 'finished': 'f'})
            (d / 'requests.jsonl').write_text(chr(10).join(json.dumps(r) for r in reqs) + chr(10), encoding='utf-8')
            (d / 'results.jsonl').write_text(chr(10).join(json.dumps(r) for r in results) + chr(10), encoding='utf-8')
            session = {'mode': mode, 'slots': list(rm.SLOTS[mode]), 'uuids': uuids, 'complete': True, 'reps': 1,
                       'cold_start': {'cold_start_s': 40.0, 'health': {'max_context': 262144}}, 'started': 's', 'finished': 'f'}
            (d / 'session.json').write_text(json.dumps(session), encoding='utf-8')
            modes.append(session)
        (run / 'summary.json').write_text(json.dumps({'run_dir': name, 'started': 's', 'finished': 'f', 'complete': True,
                                                      'harness_sha256': {'run_quality.py': 'a' * 64}, 'options': {'reps': 1},
                                                      'modes': modes}), encoding='utf-8')
        (run / 'manifest.json').write_text(json.dumps(qt.quality_manifest() | {'prompt_tokens': None}), encoding='utf-8')
        return run

    def test_summary_and_markdown(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as tmp:
            run = self.make_run(Path(tmp), 'quality-test',
                                {'3090': [('code-rules', True, 'stop'), ('arithmetic', False, 'stop'), ('tool-call', False, 'length')],
                                 'pair': [('code-rules', True, 'stop'), ('arithmetic', True, 'stop'),
                                          ('tool-call', True, 'tool_calls')]})
            out = Path(tmp) / 'out'
            with contextlib.redirect_stdout(io.StringIO()) as captured:
                sq.main([str(run), str(out)])
            text = json.loads((out / 'quality.json').read_text(encoding='utf-8'))
            self.assertEqual((out / 'quality-quality-test.json').exists(), True)
            self.assertEqual(text['score'], {'A': '1/3', 'C': '3/3'})
            a, c = text['modes']
            self.assertEqual([t['why'] for t in a['tasks']], [None, 'wrong answer', 'output budget exhausted (finish=length)'])
            self.assertEqual([t['why'] for t in c['tasks']], [None, None, None])
            self.assertEqual((a['requests_done'], a['requests_planned'], a['energy_j']), (4, 12, 3600.0))
            self.assertEqual(a['passed'], 1)
            self.assertEqual((a['core_max_c'], a['max_context'], a['warmup_ok']), (55.0, 262144, True))
            self.assertEqual(len(a['missing']), 7)                        # в плане три задания из десяти
            self.assertEqual(text['matrix']['code-rules'], {'A': True, 'C': True})
            self.assertEqual(text['manifest']['tasks'][0], {'id': 'code-rules', 'context': 'short', 'requests': 1})
            report = captured.getvalue()
            self.assertIn('| A | 1/3 | 4/12 | 40.0 |', report)
            self.assertIn('| arithmetic (короткий) | нет | да | 210 | wrong answer |', report)          # токены — своего задания
            self.assertIn('| tool-call (короткий) | нет | да | 209 → 209 | output budget exhausted (finish=length) |', report)
            self.assertEqual(text['effort_check'], None)                                                # файла проверки в прогоне нет
            self.assertNotIn('Уровень рассуждения', report)
            self.assertEqual((a['request_seconds'], a['draft_accept_pct'], c['request_seconds']), (14.0, None, 14.0))
            self.assertIn('| code-rules (короткий) | 3.5 (300) | 3.5 (300) |', report)                 # время без ожидания охлаждения
            self.assertIn('| tool-call (короткий) | 7.0 (600) | 7.0 (600) |', report)                  # сумма шагов задания
            self.assertIn('| Сумма запросов | 14.0 | 14.0 |', report)

    def test_effort_check_in_summary(self):
        """Вердикт effort_check.py попадает в сводку и в таблицу, если в прогоне есть effort-check.json;
        Run ID и имя сводки — из run_dir в summary.json прогона, а не из имени каталога-копии."""
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run = self.make_run(root, 'quality-effort', {'3090': [('code-rules', True, 'stop')]})
            (run / 'effort-check.json').write_text(json.dumps({'verdict': 'CONFIRMED', 'requests_checked': 3, 'requests_mismatched': 0,
                                                               'run_kind': 'quality', 'requests': []}), encoding='utf-8')
            text = sq.summarize(run)
            self.assertEqual(text['effort_check'], {'verdict': 'CONFIRMED', 'requests_checked': 3, 'requests_mismatched': 0,
                                                    'run_kind': 'quality', 'template_sha256': None, 'instruction_xhigh': None})
            self.assertIn('Уровень рассуждения (effort_check.py): CONFIRMED — 3 из 3 запросов', sq.markdown(text))
            copy = root / 'copy-of-run'
            run.rename(copy)
            out = root / 'out'
            with contextlib.redirect_stdout(io.StringIO()):
                sq.main([str(copy), str(out)])
            self.assertEqual(json.loads((out / 'quality.json').read_text(encoding='utf-8'))['run_id'], 'quality-effort')
            self.assertEqual([p.name for p in out.glob('*.json')], ['quality-quality-effort.json', 'quality.json'])

    def test_why_failed(self):
        step = lambda finish='stop', reasoning=120, thinking=True: {'finish': finish, 'reasoning_chars': reasoning, 'thinking': thinking}   # noqa: E731
        self.assertEqual(sq.why_failed({'passed': False}, [step()]), 'wrong answer')
        self.assertEqual(sq.why_failed({'passed': False}, [step(), step('length')]), 'output budget exhausted (finish=length)')
        self.assertEqual(sq.why_failed({'passed': False}, [step(reasoning=0)]), 'no reasoning')
        self.assertEqual(sq.why_failed({'passed': False}, [step('error')]), 'abnormal finish: error')
        self.assertEqual(sq.why_failed({'passed': False, 'detail': {'error': 'HTTPError: HTTP Error 500', 'requests': 1}}, []),
                         'request failed: HTTPError: HTTP Error 500')


class EffortCheck(unittest.TestCase):
    """Проверка reasoning effort на подделанных шаблоне и токенизаторе: вердикт и разбор запросов набора качества."""

    class Template:                                   # рендер кодирует уровень, флаг рассуждения и наличие tools
        def render(self, messages, tools=None, enable_thinking=True, reasoning_effort='xhigh'):
            return f'<{reasoning_effort}|{enable_thinking}|{tools is not None}>' + messages[0]['content'] + \
                   ''.join(str(m.get('content') or '') for m in messages[1:])

    class Tok:
        @staticmethod
        def encode(text, parse_special=True):
            return list(range(len(text)))

    def counts(self, content, thinking=True, tools=False):
        return ec.message_counts(self.Tok(), self.Template(), [{'role': 'user', 'content': content}], [{'x': 1}] if tools else None,
                                 thinking)

    def test_verdict(self):
        ok = lambda thinking=True, **kw: dict(thinking=thinking, matches=['xhigh'] if thinking else ['none'], **kw)   # noqa: E731
        self.assertEqual(ec.verdict_of([ok(), ok(False)]), 'CONFIRMED')
        self.assertEqual(ec.verdict_of([]), 'NOT CONFIRMED')
        self.assertEqual(ec.verdict_of([ok(), dict(thinking=True, matches=['xhigh', 'medium'])]), 'NOT CONFIRMED')
        self.assertEqual(ec.verdict_of([dict(thinking=True, matches=['medium'])]), 'NOT CONFIRMED')
        self.assertEqual(ec.verdict_of([dict(thinking=True, matches=[])]), 'NOT CONFIRMED')
        self.assertEqual(ec.verdict_of([ok(), dict(thinking=False, matches=['xhigh', 'none'])]), 'NOT CONFIRMED')

    def test_message_counts_distinguish_levels(self):
        with_tools = self.counts('вопрос', True, True)
        self.assertEqual(list(with_tools), ['xhigh', 'medium', 'low'])
        self.assertGreater(with_tools['xhigh'], with_tools['low'])                # инструкция xhigh длиннее инструкции low
        self.assertEqual(abs(with_tools['xhigh'] - self.counts('вопрос')['xhigh']), 1)   # tools меняют рендер
        self.assertEqual(list(self.counts('вопрос', False)), ['none'])

    def test_quality_requests_from_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp) / 'quality-test'
            d = run / '3090'
            (d / 'prompts').mkdir(parents=True)
            rows = []
            for name, messages, tools, thinking, delta in (
                    ('warmup-r0-s1.json', [{'role': 'user', 'content': 'PONG?'}], None, False, 0),
                    ('table-r0-s1.json', [{'role': 'user', 'content': 'x' * 50}], None, True, 0),
                    ('tool-call-r0-s1.json', [{'role': 'user', 'content': 'вызови'}], [{'x': 1}], True, 0),
                    ('tool-call-r0-s2.json', [{'role': 'user', 'content': 'вызови'}, {'role': 'assistant', 'content': '{}'},
                                              {'role': 'tool', 'content': '{"v":1}'}], None, True, 3)):   # 3 — «чужой» промпт
                (d / 'prompts' / name).write_text(json.dumps({'messages': messages, 'tools': tools, 'thinking': thinking}), encoding='utf-8')
                live = len(self.Template().render(messages, tools, thinking, 'xhigh' if thinking else 'none')) + delta
                rows.append({'task': name.split('-r')[0], 'rep': 0, 'step': int(name[-6]), 'request_file': 'prompts/' + name,
                             'request_sha256': name, 'usage': {'prompt_tokens': live}})
            (d / 'requests.jsonl').write_text(chr(10).join(json.dumps(r) for r in rows) + chr(10), encoding='utf-8')
            got = ec.quality_requests(run, self.Tok(), self.Template())
            self.assertEqual([g['matches'] for g in got], [['none'], ['xhigh'], ['xhigh'], []])
            self.assertEqual(ec.verdict_of(got), 'NOT CONFIRMED')
            self.assertEqual([g['mode'] for g in got], ['3090'] * 4)
            (d / 'prompts/tool-call-r0-s2.json').write_text(json.dumps({'messages': [{'role': 'user', 'content': 'вызови'},
                                                                                    {'role': 'assistant', 'content': '{}'},
                                                                                    {'role': 'tool', 'content': '{"v":1}'}],
                                                                        'tools': None, 'thinking': True}), encoding='utf-8')
            rows[3]['usage']['prompt_tokens'] -= 3                 # запись исправлена — всё совпадает
            (d / 'requests.jsonl').write_text(chr(10).join(json.dumps(r) for r in rows) + chr(10), encoding='utf-8')
            self.assertEqual(ec.verdict_of(ec.quality_requests(run, self.Tok(), self.Template())), 'CONFIRMED')

    def test_request_view_follows_server(self):
        """Сообщения для шаблона готовит функция сервера (аргументы инструмента — объект), thinking — из chat_template_kwargs."""
        seen = []

        def to_messages(payload):                               # заглушка openai_to_messages: тело уходит в неё как записано
            seen.append(payload['messages'][1]['tool_calls'][0]['function']['arguments'])
            return [{'role': 'user', 'content': 'ok'}], [{'x': 1}], {'reasoning_effort': 'xhigh'}
        payload = {'messages': [{'role': 'user', 'content': 'вызови'},
                                {'role': 'assistant', 'tool_calls': [{'function': {'name': 'f', 'arguments': '{"a":1}'}}]}],
                   'tools': [{'x': 1}], 'chat_template_kwargs': {'enable_thinking': True, 'reasoning_effort': 'xhigh'}}
        self.assertEqual(ec.request_view(payload, to_messages), ([{'role': 'user', 'content': 'ok'}], [{'x': 1}], True))
        self.assertEqual(seen, ['{"a":1}'])
        off = dict(payload, chat_template_kwargs={'enable_thinking': False, 'reasoning_effort': 'none'})
        self.assertEqual(ec.request_view(off, to_messages)[2], False)
        plain = {'messages': [{'role': 'user', 'content': 'x'}], 'tools': None, 'thinking': True}
        self.assertEqual(ec.request_view(plain), (plain['messages'], None, True))
        self.assertEqual(ec.request_view({'messages': plain['messages']})[2], True)      # флага нет — рассуждение включено


class VariantRunner(unittest.TestCase):
    """Обёртка одного фактора: правка аргументов и окружения, правило одного фактора, поле variant в итогах."""

    CFG = {'exe': '/x/strata', 'args': ['--kv', 'int8', '--kv-grow', '--spec', '8', '--draft-cap', 16,
                                        '--pool-cores', '4,18', '--pool-workers', '18', '--draft-fallback', 'none'],
           'user_args': ['--spec', '8', '--draft-cap', 16, '--draft-conf', 0.85],
           'env': {'STRATA_HC_Q8': '1', 'CUDA_VISIBLE_DEVICES': 'GPU-x'}, 'gpu': 0, 'port': 18201,
           'layer_split': 'auto'}

    @staticmethod
    def control_merge(args, user):                    # strata_control/user_args.py: merge — группы user_args поверх args
        def groups(a):
            out = []
            for t in a:
                if str(t).startswith('--') or not out:
                    out.append([str(t)])
                else:
                    out[-1].append(str(t))
            return out
        mine = {g[0] for g in groups(user)}
        return [t for g in groups(args) if g[0] not in mine for t in g] + [t for g in groups(user) for t in g]

    def arg(self, args, flag):
        return args[args.index(flag) + 1]

    def test_args_replace_add_drop(self):
        out, d = rv.apply_variant(self.CFG, {'id': 'cap', 'hypothesis': 'шире окно', 'args': {'--draft-cap': 24}})
        self.assertEqual(self.arg(out['args'], '--draft-cap'), '24')
        self.assertEqual(d['args'], [{'flag': '--draft-cap', 'old': '16', 'new': '24'}])   # 16 в config.json записано числом
        self.assertEqual(d['id'], 'cap')
        self.assertEqual(d['hypothesis'], 'шире окно')
        out, d = rv.apply_variant(self.CFG, {'id': 'new', 'args': {'--kv-resident': 65536}})
        self.assertEqual(out['args'][-2:], ['--kv-resident', '65536'])        # нового флага не было — добавлен в конец
        self.assertEqual(d['args'][0]['old'], None)
        out, _ = rv.apply_variant(self.CFG, {'id': 'bare', 'args': {'--no-trim-stage-weights': True}})
        self.assertEqual(out['args'][-1], '--no-trim-stage-weights')          # true — флаг без значения
        self.assertEqual(rv.apply_variant(self.CFG, {'id': 'b', 'args': {'--kv-grow': True}})[0]['args'],
                         [str(a) for a in self.CFG['args']])
        out, d = rv.apply_variant(self.CFG, {'id': 'drop', 'args': {'--kv-grow': None}})
        self.assertNotIn('--kv-grow', out['args'])
        self.assertEqual(len(out['args']), len(self.CFG['args']) - 1)
        self.assertEqual(d['args'], [{'flag': '--kv-grow', 'old': None, 'new': None}])
        out, _ = rv.apply_variant(self.CFG, {'id': 'drop2', 'args': {'--draft-fallback': False}})
        self.assertEqual(out['args'][-2:], ['--pool-workers', '18'])
        out, _ = rv.apply_variant(self.CFG, {'id': 'unvalue', 'args': {'--kv': True}})
        self.assertEqual(out['args'][:2], ['--kv', '--kv-grow'])              # у флага убрано значение
        with self.assertRaises(rv.VariantError):
            rv.apply_variant(self.CFG, {'id': 'x', 'args': {'--absent': None}})
        with self.assertRaises(rv.VariantError):
            rv.apply_variant(self.CFG, {'id': 'x', 'args': {'kv': 'fp16'}})

    def test_env_and_config(self):
        out, d = rv.apply_variant(self.CFG, {'id': 'env', 'env': {'STRATA_NEW': 1}})
        self.assertEqual(out['env'], {'STRATA_HC_Q8': '1', 'CUDA_VISIBLE_DEVICES': 'GPU-x', 'STRATA_NEW': '1'})
        self.assertEqual(d['env'], [{'name': 'STRATA_NEW', 'old': None, 'new': '1'}])
        out, d = rv.apply_variant(self.CFG, {'id': 'env2', 'env': {'STRATA_HC_Q8': None}})
        self.assertEqual(out['env'], {'CUDA_VISIBLE_DEVICES': 'GPU-x'})
        self.assertEqual(d['env'][0]['old'], '1')
        out, d = rv.apply_variant(self.CFG, {'id': 'cfg', 'config': {'layer_split': '20,28'}})
        self.assertEqual(out['layer_split'], '20,28')
        self.assertEqual(d['config'], [{'key': 'layer_split', 'old': 'auto', 'new': '20,28'}])
        for key in ('gpu', 'port', 'args', 'user_args', 'exe'):
            with self.assertRaises(rv.VariantError, msg=key):
                rv.apply_variant(self.CFG, {'id': 'x', 'config': {key: 5}})
        with self.assertRaises(rv.VariantError):                              # карты режима варианту менять нельзя
            rv.apply_variant(self.CFG, {'id': 'x', 'env': {'CUDA_VISIBLE_DEVICES': 'GPU-y'}})
        out, _ = rv.apply_variant(self.CFG, {'id': 'x', 'args': {'--spec': 12}})
        self.assertEqual(self.arg(out['args'], '--spec'), '12')
        self.assertEqual(self.CFG['args'][4], '8')                                # вход не изменён

    def test_user_args_follow_args(self):
        # Control кладёт user_args поверх args при каждом старте: флаг, правленный только в args, вернулся бы к старому значению
        out, d = rv.apply_variant(self.CFG, {'id': 'cap', 'args': {'--draft-cap': 24}})
        self.assertEqual(out['user_args'], ['--spec', '8', '--draft-cap', '24', '--draft-conf', '0.85'])
        self.assertEqual(d['user_args_synced'], ['--draft-cap'])
        effective = self.control_merge(out['args'], out['user_args'])
        self.assertEqual(effective[effective.index('--draft-cap') + 1], '24')
        out, d = rv.apply_variant(self.CFG, {'id': 'new', 'args': {'--kv-resident': 65536}})
        self.assertEqual(out['user_args'], self.CFG['user_args'])                 # нового флага в user_args нет
        self.assertEqual(d['user_args_synced'], [])
        out, _ = rv.apply_variant(self.CFG, {'id': 'drop', 'args': {'--draft-conf': None}})
        self.assertNotIn('--draft-conf', out['user_args'] + out['args'])
        effective = self.control_merge(self.CFG['args'], self.CFG['user_args'])  # сам по себе merge меняет порядок групп
        self.assertEqual(self.arg(effective, '--draft-cap'), '16')

    def test_one_factor_rule(self):
        pool = {'id': 'pool', 'args': {'--pool-cores': '4,18,48', '--pool-workers': 19}}
        with self.assertRaises(rv.VariantError):
            rv.apply_variant(self.CFG, pool)
        pool['factors'] = 2
        out, d = rv.apply_variant(self.CFG, pool)
        self.assertEqual(self.arg(out['args'], '--pool-workers'), '19')
        self.assertEqual(len(d['args']), 2)
        same = rv.apply_variant(self.CFG, {'id': 'same', 'args': {'--spec': 8}})[1]      # то же значение — контрольный повтор
        self.assertEqual(same['args'], [{'flag': '--spec', 'old': '8', 'new': '8'}])
        self.assertFalse(same['effective'])
        self.assertTrue(d['effective'])
        with self.assertRaises(rv.VariantError):
            rv.apply_variant(self.CFG, {'id': 'e', 'factors': 2, 'args': {'--spec': 12}})   # заявлено 2, изменено 1

    def test_profile_factors_auto(self):
        """Профиль GOLDEN из нескольких правок: factors='auto' — число не задаётся, а фиксируется; ноль правок — отказ."""
        profile = {'id': 'golden', 'factors': 'auto', 'hypothesis': 'профиль',
                   'args': {'--pool-cores': '4,18,48', '--pool-workers': 19, '--spec': 12}, 'env': {'STRATA_DOT_X4': 1},
                   'config': {'vision': {'gpu': True}}}
        out, d = rv.apply_variant(self.CFG, profile)
        self.assertEqual(d['changes'], 5)                                    # 3 флага + переменная + ключ (значение то же — всё равно правка)
        self.assertEqual(self.arg(out['args'], '--spec'), '12')
        self.assertEqual(out['env']['STRATA_DOT_X4'], '1')
        with self.assertRaises(rv.VariantError):
            rv.apply_variant(self.CFG, {'id': 'empty', 'factors': 'auto'})
        self.assertEqual(rv.apply_variant(self.CFG, {'id': 'one', 'args': {'--spec': 12}})[1]['changes'], 1)

    def test_load_variant_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'v.json'
            path.write_text(json.dumps({'id': 'a', 'extra': 1}), encoding='utf-8')
            with self.assertRaises(rv.VariantError):
                rv.load_variant(path)
            path.write_text(json.dumps({'args': {}}), encoding='utf-8')
            with self.assertRaises(rv.VariantError):
                rv.load_variant(path)
            path.write_text(json.dumps({'id': 'ok', 'args': {'--spec': 12}}), encoding='utf-8')
            self.assertEqual(rv.load_variant(path)['id'], 'ok')

    def test_make_profile_patch_and_tagged_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            file = directory / 'config.json'
            file.write_text(json.dumps(self.CFG), encoding='utf-8')
            original = lambda mode, s: (directory, file)   # noqa: E731
            make = rv.variant_make_profile(original, {'id': 'cap', 'args': {'--draft-cap': 24}})
            self.assertIs(make('3090', {})[1], file)
            self.assertEqual(self.arg(json.loads(file.read_text())['args'], '--draft-cap'), '24')
            written = {}
            write = rv.tagged_write_json(lambda path, obj: written.setdefault(Path(path).name, obj), {'id': 'cap'})
            session, summary, other = {'mode': '3090'}, {'modes': []}, {'x': 1}
            write(directory / 'session.json', session)
            write(directory / 'summary.json', summary)
            write(directory / 'health-after-load.json', other)
            self.assertEqual(session['variant'], {'id': 'cap'})
            self.assertEqual(summary['variant'], {'id': 'cap'})
            self.assertNotIn('variant', other)
            self.assertIs(written['summary.json'], summary)

    def test_engine_only_variant_survives_make_profile(self):
        """04.12 23:04: смоук этапа 2 упал на make_profile — вариант «только версия движка» проверялся там без правок
        движка и не проходил правило одного фактора (0 изменений); в скрининге таких вариантов не было."""
        eng = {'control': '/new/control', 'exe': '/new/build/strata', 'sha256': 'A' * 64, 'lib_dirs': ['/new/build']}
        variant = {'id': 'e', 'engine': eng}
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / 'config.json'
            file.write_text(json.dumps({**self.CFG, 'exe': eng['exe'], 'cwd': eng['control']}), encoding='utf-8')
            original = lambda mode, s: (Path(tmp), file)   # noqa: E731
            with self.assertRaises(rv.VariantError):
                rv.variant_make_profile(original, variant)('3090', {})
            _, diff = rv.engine_change(self.CFG, eng, None)
            rv.variant_make_profile(original, variant, diff)('3090', {})
            cfg = json.loads(file.read_text())
            self.assertEqual((cfg['exe'], cfg['cwd'], cfg['args']),
                             (eng['exe'], eng['control'], [str(a) for a in self.CFG['args']]))   # аргументы — текстом, как у Control

    def test_diff_mode(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as tmp:
            variant, config = Path(tmp) / 'v.json', Path(tmp) / 'config.json'
            variant.write_text(json.dumps({'id': 'cap', 'hypothesis': 'окно', 'args': {'--draft-cap': 24}}), encoding='utf-8')
            config.write_text(json.dumps(self.CFG), encoding='utf-8')
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(rv.main([str(variant), '--diff', '--config=' + str(config)]), 0)
            self.assertEqual(out.getvalue().splitlines()[:2],
                             ['variant cap: окно', '  arg  --draft-cap: 16 -> 24'])

    def test_engine_section_is_one_factor(self):
        eng = {'control': '/new/control', 'exe': '/new/build/strata', 'sha256': 'A' * 64, 'lib_dirs': ['/new/build', '/opt/nvidia-host']}
        with self.assertRaises(rv.VariantError):                       # exe через config по-прежнему нельзя — только через engine
            rv.apply_variant(self.CFG, {'id': 'x', 'config': {'exe': '/new/strata'}})
        old = {**self.CFG, 'cwd': '/old/control', 'lib_dirs': ['/old/build', '/opt/nvidia-host']}
        cfg, diff = rv.engine_change(old, eng, 'B' * 64)
        self.assertEqual((cfg['exe'], cfg['cwd'], cfg['lib_dirs']), ('/new/build/strata', '/new/control', ['/new/build', '/opt/nvidia-host']))
        self.assertEqual(old['exe'], '/x/strata')                          # вход не изменён
        self.assertEqual([(d['key'], d['old'], d['new']) for d in diff][:3],
                         [('control', '/old/control', '/new/control'), ('exe', '/x/strata', '/new/build/strata'), ('sha256', 'B' * 64, 'a' * 64)])
        for bad in ({'control': '/c', 'exe': '/e'}, {**eng, 'sha256': 'abc'}, {**eng, 'gpu': 0}, {**eng, 'lib_dirs': []}, 'x'):
            with self.assertRaises(rv.VariantError, msg=bad):
                rv.engine_change(self.CFG, bad, None)
        self.assertIsNone(rv.engine_change(self.CFG, {k: v for k, v in eng.items() if k != 'lib_dirs'}, None)[0].get('lib_dirs'))
        with self.assertRaises(rv.VariantError):                           # правки движка не переданы — изменений нет
            rv.apply_variant(self.CFG, {'id': 'e', 'engine': eng})
        out, d = rv.apply_variant(self.CFG, {'id': 'e', 'engine': eng}, diff)
        self.assertEqual(out['exe'], '/x/strata')                         # сам config.json режима их уже содержит
        self.assertEqual((len(d['engine']), d['effective']), (4, True))
        two = {'id': 'e', 'engine': eng, 'args': {'--spec': 12}}
        with self.assertRaises(rv.VariantError):                           # движок + флаг = две правки, заявлена одна
            rv.apply_variant(self.CFG, two, diff)
        self.assertEqual(rv.apply_variant(self.CFG, {**two, 'factors': 2}, diff)[1]['args'][0]['new'], '12')

    def test_install_engine_patches_harness_without_touching_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            control, build = root / 'control-0.1.73', root / 'build'
            (control / 'python/bin').mkdir(parents=True)
            (control / 'serve').mkdir()
            (control / 'python/bin/python3.12').write_text('', encoding='utf-8')
            build.mkdir()
            (build / 'strata').write_text('bin', encoding='utf-8')
            base = root / 'config-tested.json'
            base.write_text(json.dumps({**self.CFG, 'cwd': '/old/control'}), encoding='utf-8')
            keep = (rv.rm.CONFIG, rv.rm.CONTROL, rv.rm.HASH)
            rv.rm.CONFIG, rv.rm.CONTROL, rv.rm.HASH = base, Path('/old/control'), 'B' * 64
            try:
                eng = {'control': str(control), 'exe': str(build / 'strata'), 'sha256': 'A' * 64}
                self.assertEqual(rv.engine_of(json.loads(base.read_text()), {'engine': eng}, json.loads(base.read_text()))[1][2],
                                 {'key': 'sha256', 'old': 'B' * 64, 'new': 'a' * 64})   # хеш прежнего файла — из harness
                self.assertEqual(rv.engine_of(json.loads(base.read_text()), {'id': 'plain'})[1], [])   # раздела нет — правок нет
                self.assertEqual(rv.install_engine({'id': 'plain'}), ([], None))
                diff, temp = rv.install_engine({'id': 'e', 'engine': eng})
                self.assertTrue(temp and Path(temp).exists())
                self.assertEqual((rv.rm.CONTROL, rv.rm.HASH, rv.rm.CONFIG), (control, 'a' * 64, Path(temp)))
                patched = json.loads(Path(temp).read_text(encoding='utf-8'))
                self.assertEqual((patched['exe'], patched['cwd'], patched['args']), (str(build / 'strata'), str(control), self.CFG['args']))
                self.assertEqual(json.loads(base.read_text())['exe'], '/x/strata')      # исходный файл не тронут
                os.unlink(temp)
                rv.rm.CONFIG = base                                                  # как после прогона: следующий вариант от исходного файла
                with self.assertRaises(rv.VariantError):                             # не пакет Control
                    rv.install_engine({'id': 'e', 'engine': {**eng, 'control': str(root)}})
                with self.assertRaises(rv.VariantError):                             # файла движка нет
                    rv.install_engine({'id': 'e', 'engine': {**eng, 'exe': str(root / 'nope')}})
                self.assertEqual([p.name for p in root.glob('config-tested-e-*')], [])   # отказ до запуска — временных файлов не оставил
            finally:
                rv.rm.CONFIG, rv.rm.CONTROL, rv.rm.HASH = keep

    def test_quality_variant_passes_engine_changes_to_make_profile(self):
        """05.12: набор качества с версией движка (этап 2) падал бы на make_profile той же ошибкой, что смоук этапа 2
        в run_variant.py 04.12 23:04 — правки движка не передавались в обёртку профиля."""
        import contextlib
        import io
        import sys
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            control, build = root / 'control', root / 'build'
            (control / 'python/bin').mkdir(parents=True)
            (control / 'serve').mkdir()
            (control / 'python/bin/python3.12').write_text('', encoding='utf-8')
            build.mkdir()
            exe = build / 'strata'
            exe.write_text('bin', encoding='utf-8')
            base = root / 'config-tested.json'
            base.write_text(json.dumps(self.CFG), encoding='utf-8')
            variant = root / 'v.json'
            variant.write_text(json.dumps({'id': 'e', 'factors': 1, 'engine': {
                'control': str(control), 'exe': str(exe), 'sha256': 'A' * 64}}), encoding='utf-8')
            file = root / 'mode' / 'config.json'
            file.parent.mkdir()
            file.write_text(json.dumps({**self.CFG, 'exe': str(exe), 'cwd': str(control)}), encoding='utf-8')   # как make_profile из temp
            original = lambda mode, sample: (file.parent, file)   # noqa: E731
            seen = {}

            def fake_quality_main():
                seen['cfg'] = json.loads(rv.rm.make_profile('3090', {})[1].read_text())
            keep = (rv.rm.CONFIG, rv.rm.CONTROL, rv.rm.HASH, rv.rm.make_profile, rv.rm.write_json, sys.argv)
            rv.rm.CONFIG, rv.rm.CONTROL, rv.rm.HASH = base, Path('/old/control'), 'B' * 64
            try:
                quiet, plain = contextlib.redirect_stdout(io.StringIO()), lambda p, o: None
                with quiet, Patched(rq, main=fake_quality_main), Patched(rv.rm, make_profile=original, write_json=plain):
                    self.assertEqual(rqv.main([str(variant), str(root / 'out'), '3090']), 0)
                self.assertEqual((seen['cfg']['exe'], seen['cfg']['cwd']), (str(exe), str(control)))
                self.assertEqual(sorted(p.name for p in root.glob('config-tested-e-*')), [])   # временный config удалён
            finally:
                rv.rm.CONFIG, rv.rm.CONTROL, rv.rm.HASH, rv.rm.make_profile, rv.rm.write_json, sys.argv = keep


class VariantCompare(unittest.TestCase):
    """Сравнение варианта с контролем: порог 3 %, воспроизводимость по повторам, одинаковость ответов, недействительные."""

    @staticmethod
    def row(case, rep, prefill, decode, ttft, total, valid=True, sha='a', reason=None):
        return {'case': case, 'rep': rep, 'valid': valid, 'invalid_reasons': [reason] if reason else [], 'answer_sha256': sha,
                'timings': {'prompt_per_second': prefill, 'predicted_per_second': decode}, 'ttft': ttft, 'total_s': total,
                'usage': {'prompt_tokens': 1000, 'completion_tokens': 500},
                'engine': {'hit_rate': {'pct': 60.0}, 'prompt': {'drafts': 10, 'drafts_accepted': 8}},
                'pcie_traffic': {'u': {'rx_mib': 100.0}},
                'whole': {'energy_j': {'u': 500.0}, 'gpu': {'u': {'core_max_c': 55.0}}}}

    def control(self, n=3):
        return [self.row('32k', r, 2000.0, 100.0, 10.0, 20.0) for r in range(1, n + 1)]

    def test_status_threshold(self):
        self.assertEqual([cv.status(x) for x in (3.0, 2.99, -3.0, -2.9, 0.0, None)],
                         ['gain', 'neutral', 'loss', 'neutral', 'neutral', 'NOT AVAILABLE'])

    def test_cell_gain_loss_reproducible(self):
        variant = [self.row('32k', r, 2100.0, d, 9.5, 19.0) for r, d in zip((1, 2, 3), (104.0, 106.0, 105.0))]
        cell = cv.compare_cell(self.control(), variant)
        m = cell['metrics']
        self.assertEqual((m['prefill_tok_s']['delta_pct'], m['decode_tok_s']['delta_pct']), (5.0, 5.0))
        self.assertEqual((m['ttft_s']['delta_pct'], m['ttft_s']['status']), (-5.0, 'gain'))        # меньше — лучше
        self.assertEqual(m['decode_tok_s']['control_median'], 100.0)
        self.assertTrue(m['decode_tok_s']['reproducible'])
        self.assertEqual((cell['answers']['identical'], cell['answers']['different'], cell['verdict']), (3, 0, 'gain'))
        self.assertEqual((m['draft_accept_pct']['variant_median'], m['core_max_c']['variant_median']), (80.0, 55.0))
        variant[0].update(timings={'prompt_per_second': 2100.0, 'predicted_per_second': 90.0})    # один повтор ниже медианы контроля
        m = cv.compare_cell(self.control(), variant)['metrics']
        self.assertEqual(m['decode_tok_s']['status'], 'gain')                                     # медиана всё ещё +5 %
        self.assertFalse(m['decode_tok_s']['reproducible'])
        variant[1].update(answer_sha256='b')
        cell = cv.compare_cell(self.control(), variant)
        self.assertEqual((cell['answers']['identical'], cell['answers']['different']), (2, 1))
        slow = [self.row('32k', r, 2000.0, 96.0, 10.0, 21.0) for r in (1, 2, 3)]
        cell = cv.compare_cell(self.control(), slow)
        self.assertEqual((cell['verdict'], cell['metrics']['decode_tok_s']['status']), ('loss', 'loss'))

    def test_invalid_excluded_and_counted(self):
        variant = [self.row('32k', 1, 2100.0, 105.0, 9.5, 19.0), self.row('32k', 2, 2100.0, 105.0, 9.5, 19.0),
                   self.row('32k', 3, 1500.0, 50.0, 9.5, 19.0, valid=False, reason='cooldown not reached')]
        cell = cv.compare_cell(self.control(), variant)
        self.assertEqual((cell['control_valid'], cell['variant_valid'], cell['variant_invalid']), (3, 2, 1))
        self.assertEqual(cell['variant_invalid_reasons'], ['cooldown not reached'])
        self.assertEqual(cell['metrics']['decode_tok_s']['delta_pct'], 5.0)
        empty = cv.compare_cell(self.control(), [])
        self.assertEqual(empty['verdict'], 'neutral')
        self.assertEqual(empty['metrics']['decode_tok_s']['delta_pct'], None)
        self.assertEqual(empty['metrics']['decode_tok_s']['status'], 'NOT AVAILABLE')

    def test_compare_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            runs = []
            for name, rows, modes in (('control', self.control(), ('3090', 'pair')),
                                      ('variant', [self.row('32k', r, 2100.0, 104.0, 9.5, 19.0) for r in (1, 2, 3)], ('3090',))):
                run = Path(tmp) / name
                for mode in modes:
                    (run / mode).mkdir(parents=True)
                    (run / mode / 'measure.jsonl').write_text(
                        chr(10).join(json.dumps(r) for r in rows) + chr(10), encoding='utf-8')
                (run / 'summary.json').write_text(json.dumps({'harness_sha256': name, 'complete': True, 'variant': {'id': 'x'}}), encoding='utf-8')
                runs.append(run)
            out = cv.compare(*runs)
            self.assertEqual((out['verdict'], out['verdict_strict']), ('gain', 'gain'))            # один контроль — строгий итог равен обычному
            self.assertEqual(out['modes_not_compared'], ['pair'])
            self.assertEqual(out['control_harness_sha256'], 'control')
            self.assertEqual(out['variant']['id'], 'x')
            self.assertIsNone(out['modes']['3090']['32k']['metrics']['decode_tok_s']['noise_pct'])
            text = cv.markdown(out)
            self.assertIn('| 3090 | 32k | 3/3 | +5.0 % | +4.0 % | -5.0 % | -5.0 % | н/д | 60.0 | 80.0 | 3/0 | gain | gain |', text)
            self.assertIn('Итог: gain; строгий итог', text)

    def write_run(self, tmp, name, decode, described=None):
        """Прогон из трёх одинаковых по скорости warm-повторов 32k в режиме 3090."""
        run = Path(tmp) / name
        (run / '3090').mkdir(parents=True)
        rows = [self.row('32k', r, 2000.0, d, 10.0, 20.0) for r, d in zip((1, 2, 3), decode)]
        (run / '3090' / 'measure.jsonl').write_text(chr(10).join(json.dumps(r) for r in rows) + chr(10), encoding='utf-8')
        summary = {'harness_sha256': name, 'complete': True} | ({'variant': described} if described else {})
        (run / 'summary.json').write_text(json.dumps(summary), encoding='utf-8')
        return run

    def test_pooled_control_noise_and_strict_verdict(self):
        """Повтор контроля (04.12, A): decode между запусками одной конфигурации расходится до 7 % — прирост в этих
        пределах строгим итогом не засчитывается, prefill с малым разбросом — засчитывается."""
        repeat = {'id': 'control-repeat', 'effective': False}
        with tempfile.TemporaryDirectory() as tmp:
            base = self.write_run(tmp, 'base', (100.0, 100.0, 100.0))
            rep = self.write_run(tmp, 'repeat', (93.0, 93.0, 93.0), repeat)
            small = self.write_run(tmp, 'small', (100.0, 100.0, 100.0), {'id': 'x', 'effective': True})       # +3,6 % к объединённому контролю
            clear = self.write_run(tmp, 'clear', (105.0, 105.0, 105.0), {'id': 'y', 'effective': True})       # +8,8 %
            out = cv.compare(f'{base},{rep}', small)
            m = out['modes']['3090']['32k']['metrics']['decode_tok_s']
            self.assertEqual((out['control_run'], m['control_median'], m['control_values']), ('base,repeat', 96.5, [100.0, 100.0, 100.0, 93.0, 93.0, 93.0]))
            self.assertEqual((m['delta_pct'], m['status'], m['noise_pct']), (3.63, 'gain', 7.53))    # |100 − 93| / 93
            self.assertEqual((out['modes']['3090']['32k']['verdict'], out['modes']['3090']['32k']['verdict_strict'], out['verdict_strict']),
                             ('gain', 'neutral', 'neutral'))                                         # обычный итог — gain, но decode в пределах разброса контроля
            self.assertFalse(m['separated'])                                                        # повтор 100,0 внутри разброса контроля 93…100
            self.assertEqual([r['run'] for r in out['control_runs']], ['base', 'repeat'])
            out = cv.compare(f'{base},{rep}', clear)
            m = out['modes']['3090']['32k']['metrics']['decode_tok_s']
            self.assertEqual((m['delta_pct'], out['verdict'], out['verdict_strict']), (8.81, 'gain', 'gain'))
            self.assertTrue(m['separated'])                                                          # все три повтора выше 100 (max контроля)
            with self.assertRaises(SystemExit):                                                     # изменённая конфигурация контролем быть не может
                cv.main([str(small), str(clear)])

    def test_same_named_control_runs_in_different_dirs(self):
        """Два прогона контроля с одинаковым именем каталога в разных каталогах (control-repeat скрининга и этапа 2):
        оба входят в оценку разброса — ключ прогона путь, а не имя каталога (иначе разброс обнуляется молча)."""
        with tempfile.TemporaryDirectory() as tmp:
            base = self.write_run(Path(tmp) / 'screen', 'control-repeat', (100.0, 100.0, 100.0))
            rep = self.write_run(Path(tmp) / 'stage2', 'control-repeat', (93.0, 93.0, 93.0))
            var = self.write_run(tmp, 'variant', (100.0, 100.0, 100.0), {'id': 'x', 'effective': True})
            out = cv.compare(f'{base},{rep}', var)
            m = out['modes']['3090']['32k']['metrics']['decode_tok_s']
            self.assertEqual([r['run'] for r in out['control_runs']], ['control-repeat', 'control-repeat'])
            self.assertEqual((m['control_values'], m['delta_pct'], m['noise_pct']), ([100.0, 100.0, 100.0, 93.0, 93.0, 93.0], 3.63, 7.53))
            self.assertEqual(out['modes']['3090']['32k']['verdict_strict'], 'neutral')


class PhaseStats(unittest.TestCase):
    """Разбор мощности и пауз по фазам (phase_stats.py): доля проб под потолком мощности, голова и хвост prefill
    из телеметрии (05.12: A упирается в 300 Вт в обеих фазах; «отставание prefill» в 64K — пауза перед первым токеном)."""

    def setUp(self):
        import phase_stats as ps
        self.ps = ps
        self.bus, self.uuid = '00000000:82:00.0', 'GPU-test'
        # телеметрия: шаг 0,5 с; карта занята с 1,0 с по 11,0 с, до и после — простой
        self.tel = [{'t': i * 0.5, 'wall': 1000.0 + i * 0.5,
                     'gpu': {self.uuid: {'bus': self.bus, 'uuid': self.uuid, 'util_pct': '100' if 1.0 <= i * 0.5 <= 11.0 else '0',
                                         'sm_mhz': '1800', 'power_w': '290'}}} for i in range(31)]
        gpu = lambda mean, mx, th: {'power_mean_w': mean, 'power_max_w': mx, 'util_mean_pct': 95.0, 'sm_clock_min_mhz': 1500.0, 'sm_clock_max_mhz': 1900.0, 'throttle': th}  # noqa: E731
        self.row = {'case': '32k', 'rep': 1, 'wall_start': 1000.0, 'wall_end': 1016.0, 't_start': 200.0, 't_first': 212.0,
                    't_end': 216.0, 'timings': {'prompt_n': 24000, 'prompt_ms': 12000, 'prompt_per_second': 2000.0,
                                                 'predicted_per_second': 100.0},
                    'prefill_phase': {'gpu': {self.uuid: gpu(290.0, 299.0, {'0x0000000000000004': 3, '0x0000000000000000': 1})}},
                    'decode_phase': {'gpu': {self.uuid: gpu(285.0, 298.0, {'0x0000000000000404': 2, '0x0000000000000004': 2})}}}

    def test_phase_view_cap_share(self):
        p = self.ps.phase_view(self.row, 'prefill_phase')
        self.assertEqual((p['power_mean_w'], p['cap_share'], p['samples']), (290.0, 0.75, 4))
        self.assertEqual(self.ps.phase_view(self.row, 'decode_phase')['cap_share'], 1.0)   # 0x404 содержит бит 0x4
        self.assertIsNone(self.ps.phase_view({'x': 1}, 'decode_phase')['cap_share'])

    def test_gap_split_head_and_tail(self):
        g = self.ps.gap_split(self.row, self.tel, {self.bus})
        self.assertEqual((g['head_s'], g['tail_s'], g['samples']), (1.0, 1.0, 25))
        self.assertEqual(g['clean_tok_s'], 2400.0)                                      # 24000 токенов за 10 с чистой обработки
        idle = self.ps.gap_split(dict(self.row, t_first=200.5), self.tel, {self.bus})
        self.assertEqual((idle['head_s'], idle['tail_s'], idle['clean_tok_s'], idle['samples']), (None, None, None, 2))

    def test_buses_and_telemetry_phase(self):
        self.assertEqual(self.ps.buses_of([self.row], self.tel), {self.bus})
        self.assertEqual(self.ps.windows(self.row), (('prefill', 0.0, 12.0), ('decode', 12.0, 16.0)))
        sm, pw = self.ps.telemetry_phase(self.tel, {self.bus}, 1000.0, 0.0, 12.0)
        self.assertEqual((len(sm), sum(sm) / len(sm), sum(pw) / len(pw)), (21, 1800.0, 290.0))
        self.assertEqual(self.ps.telemetry_phase(self.tel, {'00000000:01:00.0'}, 1000.0, 0.0, 12.0), ([], []))

    def test_cli_accepts_comma_list(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as d:
            for spec in ('a', 'b'):                         # сырьё: каталог прогона / режим / measure.jsonl + telemetry.jsonl
                mode = Path(d) / spec / '3090'
                mode.mkdir(parents=True)
                (mode / 'measure.jsonl').write_text(json.dumps(self.row) + '\n', encoding='utf-8')
                (mode / 'telemetry.jsonl').write_text('\n'.join(json.dumps(x) for x in self.tel) + '\n', encoding='utf-8')
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.ps.main(['phase_stats.py', d, 'a,b'])  # оба каталога в одном аргументе через запятую
                self.ps.main(['phase_stats.py', d, 'a', 'b'])   # и отдельными аргументами
            self.assertEqual(out.getvalue().count('== a/3090'), 2)
            self.assertEqual(out.getvalue().count('== b/3090'), 2)


class RunFacts(unittest.TestCase):
    """Ресурсы ячейки: сумма по картам, медианы, загрузка CPU по фазам из window_stats."""

    @staticmethod
    def row(**over):
        phase = lambda host, pool, aux: {'cpu_mean_pct': {'cpu0': host, 'pool': pool, 'cpu63': aux}}   # noqa: E731
        row = {'case': '128k', 'rep': 1, 'valid': True, 't_start': 60.0, 't_first': 72.0, 't_end': 82.0,
               'usage': {'prompt_tokens': 131090, 'completion_tokens': 1000},
               'whole': {'coverage_pct': 98.0, 'energy_j': {'u1': 10000.0, 'u2': 5000.0}, 'ram_min_mib': 80000,
                         'cpu_mean_pct': {'pool': 50.0, 'cpu0': 80.0}},
               'pcie_traffic': {'u1': {'rx_mib': 1000, 'tx_mib': 100}, 'u2': {'rx_mib': 500, 'tx_mib': 50}},
               'cooldown': {'reached': True, 'wait_s': 4.0}, 'engine': {'hit_rate': {'pct': 70.0}, 'kv_stream': {'hit_vram_pct': 12.0},
                                                                      'prompt': {'drafts': 10, 'drafts_accepted': 9}},
               'prefill_phase': phase(99.0, 3.0, 93.0), 'decode_phase': phase(99.0, 99.0, 6.0)}
        row.update(over)
        return row

    def test_cell_and_phases(self):
        c = rf.cell([self.row(), self.row(cooldown={'reached': True, 'wait_s': 8.0})])
        self.assertEqual((c['n'], c['tokens'], c['energy_kj'], c['energy_kj_min'], c['energy_kj_max']), (2, 132090, 15.0, 15.0, 15.0))
        self.assertEqual((c['pcie_rx_gib'], c['pcie_tx_gib']), (1.46, 0.15))                    # 1500 / 150 МиБ на обеих картах
        self.assertEqual((c['cooldown_wait_s'], c['cooldown_wait_max_s'], c['cooldown_reached']), (6.0, 8.0, True))
        self.assertEqual(c['draft_accept_pct'], 90.0)
        self.assertEqual(c['phases'], {'prefill': {'host_pct': 99.0, 'pool_pct': 3.0, 'aux_pct': 93.0, 'seconds': 12.0},
                                       'decode': {'host_pct': 99.0, 'pool_pct': 99.0, 'aux_pct': 6.0, 'seconds': 10.0}})

    def test_load_skips_warmup_cold_and_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            for mode, rows in (('3090', [dict(case='warmup', rep=0, valid=True), dict(case='32k', rep=0, valid=True),
                                         dict(case='32k', rep=1, valid=True), dict(case='32k', rep=2, valid=False)]),
                               ('pair', [dict(case='32k', rep=1, valid=True)])):
                (run / mode).mkdir()
                (run / mode / 'measure.jsonl').write_text(chr(10).join(json.dumps(r) for r in rows) + chr(10), encoding='utf-8')
            got = rf.load(run)
        self.assertEqual({m: {c: [r['rep'] for r in rs] for c, rs in cs.items()} for m, cs in got.items()},
                         {'3090': {'32k': [1]}, 'pair': {'32k': [1]}})
        text = rf.markdown({'run': 'x', 'modes': {'3090': {'32k': rf.cell([self.row()])}},
                            'totals': {'3090': {'requests': 18, 'energy_mj': 0.345, 'tokens': 2565743, 'seconds': 1207.4, 'tok_s': 2125.0}}})
        self.assertIn('| 3090 | 32k | 99.0 / 93.0 / 3.0 | 12.00 | 99.0 / 6.0 / 99.0 | 10.00 |', text)
        self.assertIn('| 3090 | 18 | 0.345 | 2565743 | 1207.4 | 2125.0 |', text)
        self.assertIn('15.00 (15.00–15.00)', text)


class P2PCeiling(unittest.TestCase):
    """Потолок P2P для C: перевод полосы (ГБ/с → КиБ/с), шаги decode, доля времени переходов."""

    ROW = {'timings': {'prompt_ms': 12000.0, 'predicted_ms': 2000.0, 'prompt_n': 32779, 'predicted_n': 1000},
           'engine': {'prompt': {'drafts_accepted': 800}}}

    def test_cell_arithmetic(self):
        cell = pc.cell([dict(self.ROW)], 8192, 5.68, 20)               # 8192 ток. × 20 КиБ = 160 МиБ за переход
        self.assertAlmostEqual(cell['handoff_prefill_us'], 160 * 1024 / (5.68 * 1e9 / 1024) * 1e6 + 20, places=1)   # ≈29.6 мс
        self.assertEqual((cell['chunks'], cell['decode_steps'], cell['tokens_per_step'], cell['step_ms']), (5, 200, 5.0, 10.0))
        self.assertAlmostEqual(cell['handoff_decode_us'], 38.0, places=1)                        # 5 ток. × 20 КиБ + 20 мкс
        self.assertAlmostEqual(cell['share_prefill_pct'], 100 * cell['chunks'] * cell['handoff_prefill_us'] / 1000 / 12000, places=3)
        self.assertAlmostEqual(cell['share_decode_pct'], 100 * 200 * cell['handoff_decode_us'] / 1000 / 2000, places=3)
        share = (cell['handoff_time_ms']['prefill'] + cell['handoff_time_ms']['decode']) / 14000
        self.assertAlmostEqual(cell['ceiling_gain_pct'], 100 * share / (1 - share), places=2)
        self.assertTrue(1.0 < cell['ceiling_gain_pct'] < 1.5, cell['ceiling_gain_pct'])             # 5 переходов по 29.6 мс из 14 с
        slower = pc.cell([dict(self.ROW)], 8192, 1.0, 20)                                       # медленный путь — граница выше
        self.assertGreater(slower['ceiling_gain_pct'], cell['ceiling_gain_pct'])
        self.assertEqual(pc.cell([dict(self.ROW)], 32768, 5.68, 20)['chunks'], 2)               # кусок 32768: переходов вдвое меньше

    def test_pair_bandwidths(self):
        probe = {'pairs': [{'a': '0000:c1:00.0', 'b': '0000:01:00.0', 'can_access_peer': 0, 'via_host_64m': {'med_gbps': 5.678},
                            'peer_copy_64m': {'med_gbps': 7.654}},
                           {'a': '0000:01:00.0', 'b': '0000:82:00.0', 'via_host_64m': {'med_gbps': 1.0}},
                           {'a': '0000:01:00.0', 'b': '0000:c1:00.0', 'via_host_64m': {'med_gbps': 6.111}, 'peer_copy_64m': {'med_gbps': 7.941}}]}
        got = pc.pair_bandwidths(probe)                                                           # только пара слот 5 ↔ слот 6
        self.assertEqual(got, {'5->6': {'via_host_gbps': 5.678, 'driver_staged_gbps': 7.654, 'can_access_peer': 0},
                               '6->5': {'via_host_gbps': 6.111, 'driver_staged_gbps': 7.941, 'can_access_peer': None}})
        self.assertEqual(pc.pair_bandwidths({}), {})
        self.assertEqual(pc.BUS, {'0000:82:00.0': 1, '0000:c1:00.0': 5, '0000:01:00.0': 6})   # шина RTX 3090 82:00.0; 81:00.0 — слот 7, не лабораторная
        new = {'pairs': [dict(probe['pairs'][0], a='0000:81:00.0')]}
        self.assertEqual(list(pc.pair_bandwidths(new)), [])                                     # пара с адресом слота 7 (в т.ч. 3090 08:36–12:18 05.12) не учитывается


class ScreenTables(unittest.TestCase):
    """screen_tables.py: таблица README скрининга строится только из compare-*.json; режим --readme меняет только блок
    между маркерами (04.12: числа первой таблицы набирались вручную и разошлись с JSON)."""

    def setUp(self):
        self.st = load('screen_tables')
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        root = Path(self.d.name)

        def metric(cm, vm, d):
            return {'control_median': cm, 'variant_median': vm, 'delta_pct': d, 'reproducible': True, 'separated': False}

        for vid, eff, mode, prefill in (('b-variant', True, '3090', -18.4), ('a-variant', False, 'pair', 15.5)):
            cells = {'32k': {'control_valid': 8, 'variant_valid': 3, 'verdict': 'loss', 'verdict_strict': 'gain',
                             'metrics': {'prefill_tok_s': metric(2618.0, 2136.4, prefill), 'decode_tok_s': metric(120.05, 121.8, 1.46),
                                         'ttft_s': metric(50.19, 61.481, 22.5), 'total_s': metric(59.8, 71.9, 20.3)}}}
            (root / f'compare-{vid}.json').write_text(json.dumps(
                {'variant': {'effective': eff}, 'modes': {mode: cells}}), encoding='utf-8')
        self.root = root

    def test_rows_follow_item_order_and_come_from_json(self):
        rows = self.st.rows(self.root, ['a-variant', 'b-variant', 'missing'])
        self.assertEqual([r[0] for r in rows], ['`a-variant` (повтор контроля)', '`b-variant`'])
        self.assertEqual([r[1] for r in rows], ['C', 'A'])                          # режим — буквой матрицы
        self.assertEqual(rows[1][4], '−18,4 %* 2136,4')
        self.assertEqual(rows[0][8], 'ухудшение (прирост)')                          # строгий итог отличается — в скобках

    def test_readme_block_is_replaced_and_rest_is_untouched(self):
        readme = self.root / 'README.md'
        before, after = '## Результаты\n\n' + self.st.BEGIN + '\n| старая |\n' + self.st.END + '\n\n### 1. Текст\n', ''
        readme.write_text(before, encoding='utf-8')
        self.assertTrue(self.st.in_place(readme, self.root, ['b-variant']))
        text = readme.read_text(encoding='utf-8')
        self.assertNotIn('старая', text)
        self.assertIn('| `b-variant` | A | 32K | 3 / 8 |', text)
        self.assertTrue(text.startswith('## Результаты\n\n' + self.st.BEGIN + '\n| Пункт |'))
        self.assertTrue(text.endswith(self.st.END + '\n\n### 1. Текст\n'))
        self.assertFalse(self.st.in_place(readme, self.root, ['b-variant']))         # повтор — без записи
        self.assertEqual(text, readme.read_text(encoding='utf-8'))

    def test_readme_needs_exactly_one_block(self):
        for bad in ('без маркеров', self.st.BEGIN + '\n' + self.st.BEGIN + '\n' + self.st.END):
            with self.assertRaises(ValueError):
                self.st.in_readme(bad, '| x |\n')


class ScreenEntry(unittest.TestCase):
    """screen_entry.py: публикация пункта скрининга меняет README, файл состояния, status.json и журнал только целиком
    (каждый якорь найден ровно один раз — иначе ни один файл не записан). 04.12: в status.json остался сам шаблон
    поиска «[Сс]крининг» — такие записи исправляются при следующей публикации."""

    def setUp(self):
        self.se = load('screen_entry')
        self.st = load('screen_tables')
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.repo = Path(self.d.name)
        rel = self.rel = 'benchmarks/results/2026/ct128-20261203'
        scr = self.repo / rel / 'screen-20261204a'
        scr.mkdir(parents=True)
        metric = lambda cm, vm, d: {'control_median': cm, 'variant_median': vm, 'delta_pct': d, 'reproducible': False, 'separated': False}
        (scr / 'compare-x.json').write_text(json.dumps({'variant': {'effective': True}, 'modes': {'3090': {'32k': {
            'control_valid': 8, 'variant_valid': 3, 'verdict': 'gain', 'verdict_strict': 'gain',
            'metrics': {'prefill_tok_s': metric(2781.05, 2796.4, 0.55), 'decode_tok_s': metric(121.05, 128.4, 6.07),
                        'ttft_s': metric(11.84, 11.771, -0.58), 'total_s': metric(21.379, 20.965, -1.94)}}}}}), encoding='utf-8')
        readme = scr / 'README-RU.md'
        readme.write_text('## Результаты\n\n' + self.st.BEGIN + '\n| старая |\n' + self.st.END + '\n\n## Файлы\n', encoding='utf-8')
        state = self.repo / 'docs/plans/state.md'
        state.parent.mkdir(parents=True)
        state.write_text(
            '# Состояние\n\n> **Последняя проверка: 2026-12-04 21:30 MSK** — С 19:47:12 выполняется скрининг 18 вариантов по одному фактору '
            '(`screen-20261204a`, обработаны пункты 1–7: старая сводка). Обновление драйвера — BLOCKED (окно владельца).\n\n'
            '| Когда | Что | Итог |\n|---|---|---|\n'
            '| 04.12 21:01:48–21:09:30 | Скрининг вариантов, пункт 7: A, штатный — [compare-7.json](../../' + rel + '/screen-20261204a/compare-7.json) |\n'
            '| 04.12 с 21:09:30 | Скрининг вариантов, пункты 8–18 — на A (run `screen-20261204a`) | выполняется; конец ориентировочно 23:15 |\n\n'
            '| 04.12 21:30 | Публикация: пункты скрининга 6–7 — сырьё | [журнал](../../journal/j.md), коммит этого этапа |\n\n'
            '## 12. Итоги\n\n- скрининг вариантов `screen-20261204a` — с 19:47:12, обработаны пункты 1–7 (старая сводка)\n', encoding='utf-8')
        status = self.repo / rel / 'status.json'
        status.write_text(json.dumps({
            'updated': '2026-12-04', 'updated_time_msk': '21:30',
            'stages': [{'id': '3–10', 'summary': 'старый текст',
                        'open': 'Завершить [Сс]крининг screen-20261204a (пункты 5–18, на A) → второй пакет'}],
            'next_actions': ['[Сс]крининг screen-20261204a (пункты 5–18): выгрузка', 'Другое действие'],
            'not_measured': ['Эффект вариантов оптимизации: обработаны пункты 1–7 (старая сводка)'],
            'sources': [['journal/j.md', 'журнал'], ['x', 'y']], 'dashboard_note': 'старая заметка'}, ensure_ascii=False), encoding='utf-8')
        journal = self.repo / 'journal/j.md'
        journal.parent.mkdir(parents=True)
        journal.write_text('# Журнал\n\n## Скрининг вариантов: результаты по пунктам\n\n| № | Время | Режим | Вариант | Итог |\n|---|---|---|---|---|\n'
                           '| 7 | 21:01:48–21:09:30 | A | `prefill-32768` | штатное |\n\n'
                           '## Что дальше\n\n1. Скрининг `screen-20261204a` (пункты 8–18, на A).\n', encoding='utf-8')
        self.files = [readme, state, status, journal]
        self.spec = {'repo': str(self.repo), 'results_rel': rel, 'state_file': 'docs/plans/state.md', 'journal_file': 'journal/j.md',
                     'id': 'x', 'n': 8, 'title': 'заголовок', 'readme': 'Текст пункта.', 'table_order': ['x'],
                     'start': '21:09:30', 'end': '21:25:41', 'time_msk': '21:35', 'next_n': 9, 'next_start': '21:25:41', 'eta': '23:15',
                     'pub_range': '8', 'tests': 118, 'prev_commit': 'abc1234 (21:00)',
                     'summary_short': 'новая сводка', 'state_row': 'A, резерв', 'status_line': 'Пункт 8: текст.',
                     'processed_short': 'один кандидат', 'journal_row': '| 8 | 21:09:30–21:25:41 | A | `x` | прирост |',
                     'dashboard': 'новая заметка панели'}

    def test_all_four_files_follow_the_spec(self):
        out = self.se.apply(self.spec, write=False)
        self.assertEqual(sorted(out), sorted(self.files))
        readme, state, status, journal = (out[q] for q in self.files)
        self.assertLess(readme.index('### 8. `x` — заголовок (21:09:30–21:25:41)\n\nТекст пункта.'), readme.index('## Файлы'))
        self.assertIn('| `x` | A | 32K | 3 / 8 |', readme)
        self.assertNotIn('старая', readme)
        link = '[compare-x.json](../../' + self.rel + '/screen-20261204a/compare-x.json)'
        for needle in ('Последняя проверка: 2026-12-04 21:35 MSK**', 'обработаны пункты 1–8: новая сводка)', 'пункт 8: A, резерв — ' + link,
                       'пункты 9–18 — на A (run `screen-20261204a`) | выполняется; конец ориентировочно 23:15 |',
                       'обработаны пункты 1–8 (новая сводка)', 'Публикация: пункты скрининга 6–7 — сырьё | [журнал](../../journal/j.md), коммит `abc1234 (21:00)` |',
                       '| 04.12 21:35 | Публикация: пункт скрининга 8 — сырьё с манифестами SHA-256, сверки, README скрининга, `status.json`, страница, панель; 118 тестов | '
                       '[журнал](../../journal/j.md), коммит этого этапа |'):
            self.assertIn(needle, state)
        self.assertNotIn('пункты 8–18 — на A', state)
        d = json.loads(status)
        stage = d['stages'][0]
        self.assertEqual(stage['open'], 'Завершить скрининг screen-20261204a (пункты 9–18, на A) → второй пакет')
        self.assertEqual(stage['summary'], 'старый текст Пункт 8: текст.')
        self.assertEqual(d['next_actions'][:2], ['скрининг screen-20261204a (пункты 9–18): выгрузка', 'Другое действие'])
        self.assertEqual(d['not_measured'], ['Эффект вариантов оптимизации: обработаны пункты 1–8 (один кандидат)'])
        self.assertIn([self.rel + '/screen-20261204a/compare-x.json', 'Скрининг: x против контроля'], d['sources'])
        self.assertEqual(d['sources'][-1], ['x', 'y'])                        # вставка перед журналом, остальное на месте
        self.assertEqual((d['dashboard_note'], d['updated_time_msk']), ('новая заметка панели', '21:35'))
        self.assertIn('| 7 | 21:01:48–21:09:30 | A | `prefill-32768` | штатное |\n| 8 | 21:09:30–21:25:41 | A | `x` | прирост |\n', journal)
        self.assertIn('(пункты 9–18, на A)', journal)

    def test_broken_anchor_writes_nothing(self):
        p = self.files[1]
        p.write_text(p.read_text(encoding='utf-8').replace('21:30 | Публикация', '21:30 | Запись'), encoding='utf-8')
        before = [q.read_text(encoding='utf-8') for q in self.files]
        with self.assertRaises(SystemExit):
            self.se.apply(self.spec)
        self.assertEqual([q.read_text(encoding='utf-8') for q in self.files], before)

    def test_last_item_drops_running_row_and_keeps_numbering(self):
        spec = dict(self.spec, n=18, next_n=None, no_pub_row=True)
        state, status = (self.se.apply(spec, write=False)[q] for q in self.files[1:3])
        self.assertNotIn('пункты 18–18', state)
        self.assertIn('| 04.12 21:09:30–21:25:41 | Скрининг вариантов, пункт 18: A, резерв — ', state)
        self.assertNotIn('| выполняется; конец ориентировочно', state)
        self.assertEqual(json.loads(status)['stages'][0]['open'], 'Завершить скрининг screen-20261204a (пункты 5–18, на A) → второй пакет')

    def test_summary_with_inner_parentheses_leaves_no_leftovers(self):
        """04.12 23:00: сводка с вложенными скобками «(decode +6,1 %)» обрывала якорь на первой из них — остаток прежней
        сводки оставался в шапке и §12, и с каждой публикацией накапливались повторы."""
        spec = dict(self.spec, summary_short='три без эффекта; кандидат (decode +6,1 %); разброс до 7 %')
        state = self.se.apply(spec, write=False)[self.files[1]]
        self.assertIn('обработаны пункты 1–8: три без эффекта; кандидат (decode +6,1 %); разброс до 7 %). Обновление драйвера', state)
        self.assertIn('обработаны пункты 1–8 (три без эффекта; кандидат (decode +6,1 %); разброс до 7 %)\n', state)
        self.assertEqual(state.count('старая сводка'), 0)
        self.files[1].write_text(state, encoding='utf-8')                      # следующая публикация — по уже записанному файлу
        again = self.se.apply(dict(spec, n=9, next_n=10, summary_short='вторая сводка (x)'), write=False)[self.files[1]]
        self.assertIn('обработаны пункты 1–9: вторая сводка (x)). Обновление драйвера', again)
        self.assertIn('обработаны пункты 1–9 (вторая сводка (x))\n', again)
        self.assertNotIn('decode +6,1', again)

    def test_screen_done_names_the_screening_finished(self):
        spec = dict(self.spec, n=18, next_n=None, no_pub_row=True, screen_done='04.12 22:53:51')
        state = self.se.apply(spec, write=False)[self.files[1]]
        self.assertIn('Скрининг 18 вариантов по одному фактору завершён 04.12 22:53:51 (`screen-20261204a`, обработаны пункты 1–18: новая сводка). '
                      'Обновление драйвера', state)
        self.assertIn('скрининг вариантов `screen-20261204a` — завершён 04.12 22:53:51, обработаны пункты 1–18 (новая сводка)\n', state)
        self.assertNotIn('с 19:47:12', state)


class Golden(unittest.TestCase):
    """run_golden.py: аргументы, фактическая командная строка движка, timings из потока, окно без исходной фикстуры,
    пакет одновременных запросов, сводка."""

    NATIVE = '/mnt/models/Qwen 3.8V Flash Next/Qwen 3.8V Flash (Q4) U/Qwen3.8-Flash-Next-UD-Q4_K_XL-00001-of-00004.gguf'
    ARGS = ['--serve', '--pack', '/var/lib/strata-data/packs/x', '--native', NATIVE, '--expert-profile', '/p.bin',
            '--kv', 'int8', '--vision', '--kv-resident', '32768', '--lookup-max-t', '8', '--lookup-sizes', '7,8']
    LINE = ' '.join(ARGS) + ' --batch 3 --extra-kv --kv-resident 16384'       # Control добавил --batch и сменил kv-resident

    def test_args_defaults_and_limits(self):
        positional, opts = rg.parse_args(['p.json', '/out', '3090', '/variants'])
        self.assertEqual((positional, opts['reps'], opts['cases'], opts['parts'], opts['parallel']),
                         (['p.json', '/out', '3090', '/variants'], 5, ('32k', '64k', '128k', '253k'), rg.PARTS, (2, 3, 4)))
        _, opts = rg.parse_args(['p.json', '/out', 'pair', '/variants', '3', '--parts=matrix,prefix', '--cases=64k,253k', '--parallel=4'])
        self.assertEqual((opts['reps'], opts['parts'], opts['cases'], opts['parallel']), (3, ('matrix', 'prefix'), ('64k', '253k'), (4,)))
        for bad in ('--parallel=5', '--cases=360k', '--parts=golden', '--parallel=', '--reps'):
            with self.assertRaises(SystemExit, msg=bad):
                rg.parse_args(['p.json', '/out', '3090', '/variants', bad])
        _, opts = rg.parse_args(['p.json', '/out', '3090', '/variants', '--parts=matrix,parallel'])
        self.assertEqual(opts['parallel'], (2, 3, 4))                                  # уровни по умолчанию — все три
        self.assertEqual(rg.PARALLEL_MAX, 4)

    def test_engine_flags_and_what_control_changed(self):
        f = rg.engine_flags(self.LINE)
        self.assertEqual(f['--native'], self.NATIVE)                 # значение с пробелами — до следующего флага
        self.assertIs(f['--vision'], True)
        self.assertIs(f['--extra-kv'], True)
        self.assertEqual((f['--batch'], f['--kv-resident'], f['--lookup-sizes']), ('3', '16384', '7,8'))
        self.assertEqual(rg.flag_changes(self.ARGS, ' '.join(self.ARGS)), [])
        self.assertEqual(rg.flag_changes(self.ARGS, self.LINE),
                         [{'flag': '--batch', 'config': None, 'engine': '3'}, {'flag': '--extra-kv', 'config': None, 'engine': True},
                          {'flag': '--kv-resident', 'config': '32768', 'engine': '16384'}])
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(rg.started_line(Path(d)))
            (Path(d) / 'engine.log').write_text('[strata] 2026-12-04 23:11:11 engine started: /opt/strata --serve --kv int8\nrest\n', encoding='utf-8')
            self.assertEqual(rg.started_line(Path(d)), '/opt/strata --serve --kv int8')

    def test_page_cache_state(self):
        with tempfile.TemporaryDirectory() as d:
            meminfo, stat = Path(d) / 'meminfo', Path(d) / 'memory.stat'
            meminfo.write_text('MemTotal: 209715200 kB\nMemFree: 30000000 kB\nMemAvailable: 96000000 kB\nCached: 101000000 kB\n'
                               'SwapFree: 0 kB\n', encoding='utf-8')
            stat.write_text('anon 81875263488\nfile 101750226944\ninactive_file 67746811904\nactive_file 236879872\nslab 1\n',
                            encoding='utf-8')
            s = rg.page_cache_state(meminfo, stat)
            self.assertEqual(s['meminfo'], {'memtotal_mib': 204800, 'memfree_mib': 29297, 'memavailable_mib': 93750,
                                            'cached_mib': 98633})
            self.assertEqual(s['cgroup'], {'anon_mib': 78082, 'file_mib': 97037, 'inactive_file_mib': 64608,
                                           'active_file_mib': 226})
            none = rg.page_cache_state(Path(d) / 'none', Path(d) / 'none')
            self.assertEqual((none['meminfo'], none['cgroup']), ({'error': 'meminfo unavailable'},
                                                                {'error': 'memory.stat unavailable'}))

    def test_cold_cache(self):
        with tempfile.TemporaryDirectory() as d:
            pack = Path(d) / 'pack'
            (pack / 'a').mkdir(parents=True)
            (pack / 'a' / 'w2.bin').write_bytes(b'y' * 300)
            (pack / 'a' / 'w1.bin').write_bytes(b'x' * 1000)
            native = Path(d) / 'm.gguf'
            native.write_bytes(b'z' * 500)
            args = ['--pack', str(pack), '--native', str(native), '--draft-model', str(Path(d) / 'none'), '--pool-cores', '4']
            self.assertEqual(rg.rm.weight_files(args), [pack / 'a' / 'w1.bin', pack / 'a' / 'w2.bin', native])
            natural = rg.rm.prepare_cold_cache(args, 'natural')
            self.assertEqual((natural['cache_policy'], 'prewarm' in natural, 'page_cache_before' in natural),
                             ('natural', False, True))
            warm = rg.rm.prepare_cold_cache(args, 'warm')
            self.assertEqual((warm['cache_policy'], warm['prewarm']['files'], warm['prewarm']['bytes']), ('warm', 3, 1800))
            self.assertIn('page_cache_after', warm['prewarm'])
            self.assertGreaterEqual(warm['prewarm']['seconds'], 0.0)

    def test_cold_cache_option(self):
        base = ['p', 'out', '3090', 'var']
        self.assertEqual(rg.parse_args(base)[1]['cold_cache'], 'natural')
        self.assertEqual(rg.parse_args(base + ['--cold-cache=warm'])[1]['cold_cache'], 'warm')
        self.assertEqual(rg.parse_args(base + ['--cold-cache=natural'])[1]['cold_cache'], 'natural')
        with self.assertRaises(SystemExit) as cm:
            rg.parse_args(base + ['--cold-cache=hot'])
        self.assertIn('--cold-cache must be natural or warm', str(cm.exception))

    def test_weight_files_shards(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            (base / 's-00001-of-00003.gguf').write_bytes(b'a' * 100)
            (base / 's-00003-of-00003.gguf').write_bytes(b'c' * 300)
            (base / 's-00002-of-00003.gguf').write_bytes(b'b' * 500)
            (base / 't-00002-of-00003.gguf').write_bytes(b'x' * 99999)     # другая модель — не читается
            (base / 's-00002-of-00004.gguf').write_bytes(b'y' * 99999)     # другое число частей
            (base / 's-00002-of-00003.gguf.md5').write_bytes(b'm' * 16)
            args = ['--native', str(base / 's-00001-of-00003.gguf'), '--pool-cores', '4']
            self.assertEqual(rg.rm.weight_files(args), [base / f's-0000{i}-of-00003.gguf' for i in (1, 2, 3)])
            warm = rg.rm.prepare_cold_cache(args, 'warm')
            self.assertEqual((warm['prewarm']['files'], warm['prewarm']['bytes']), (3, 900))
            (base / 'plain.gguf').write_bytes(b'z' * 7)
            self.assertEqual(rg.rm.weight_files(['--native', str(base / 'plain.gguf')]), [base / 'plain.gguf'])
            self.assertEqual(rg.rm.weight_files(['--native', str(base / 'absent.gguf')]), [])

    @staticmethod
    def stream(*chunks, done=True):
        class Response:
            def __iter__(self):
                lines = [b'data: ' + json.dumps(c, ensure_ascii=False).encode('utf-8') + b'\n' for c in chunks]
                return iter(lines + ([b'data: [DONE]\n'] if done else []))

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False
        return Response()

    def ask(self, *chunks, **kw):
        with Patched(rg.urllib.request, urlopen=lambda req, timeout: self.stream(*chunks, **kw)), Patched(rm, T0=0.0):
            return rg.ask_request(18201, [dict(role='user', content='hi')], 32, True)

    FINAL = {'id': '1', 'choices': [{'index': 0, 'delta': {}, 'finish_reason': 'stop'}],
             'usage': {'prompt_tokens': 10, 'completion_tokens': 7, 'total_tokens': 17,
                       'prompt_tokens_details': {'cached_tokens': 4}, 'completion_tokens_details': {'reasoning_tokens': 3}},
             'timings': {'cache_n': 4, 'prompt_n': 6, 'prompt_ms': 100.0, 'prompt_per_second': 60.0, 'predicted_n': 7,
                         'predicted_ms': 70.0, 'predicted_per_second': 100.0, 'draft_n': 10, 'draft_n_accepted': 9}}

    def test_timings_come_from_the_final_chunk(self):
        row, text = self.ask({'choices': [{'index': 0, 'delta': {'reasoning': 'think'}}]},
                             {'choices': [{'index': 0, 'delta': {'content': '{"a":'}}]},
                             {'choices': [{'index': 0, 'delta': {'content': '1}'}}]}, self.FINAL)
        self.assertEqual((text, row['finish'], row['timings']['cache_n']), ('{"a":1}', 'stop', 4))   # свой timings у каждого запроса
        self.assertEqual((row['reasoning_tokens'], row['visible_tokens']), (3, 4))
        self.assertEqual((row['answer_sha256'], row['t_end'] >= row['t_start']), (rm.sha('{"a":1}'), True))
        with self.assertRaises(RuntimeError):
            self.ask({'error': {'message': 'the engine refused the slot'}})
        with self.assertRaises(RuntimeError):
            self.ask({'choices': [{'index': 0, 'delta': {'content': 'x'}}]}, self.FINAL, done=False)

    def test_dist_nearest_rank(self):
        self.assertEqual(rg.dist([1, 2, 3, 4, 100]), {'n': 5, 'p50': 3, 'min': 1, 'max': 100, 'mean': 22.0, 'p95': 100})
        self.assertEqual(rg.dist(range(1, 21))['p95'], 19)
        self.assertIsNone(rg.dist([None, None]))
        self.assertEqual(rg.dist([None, 2.0])['n'], 1)

    def test_first_request_of_a_window_without_a_heldout_fixture(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            held, variants = root / 'heldout', root / 'variants'
            held.mkdir()
            variants.mkdir()
            (held / 'prompt-32k.txt').write_text('p0', encoding='utf-8')
            (held / 'expected-32k.json').write_text('[1]', encoding='utf-8')
            (variants / 'prompt-32k-v1.txt').write_text('p1', encoding='utf-8')
            (variants / 'expected-32k-v1.json').write_text('[1]', encoding='utf-8')
            (variants / 'manifest.json').write_text(json.dumps({'cases': [{'name': '64k', 'variants': [{'rep': r, 'seed': 100 + r} for r in range(1, 9)]}],
                                                                 'cases32': []}), encoding='utf-8')
            for rep in range(1, 9):
                (variants / f'prompt-64k-v{rep}.txt').write_text(f'p{rep}', encoding='utf-8')
                (variants / f'expected-64k-v{rep}.json').write_text('[2]', encoding='utf-8')
            absent = not hasattr(rm, 'VARIANTS')                               # VARIANTS появляется только в main()
            if absent:
                rm.VARIANTS = None
            try:
                with Patched(rm, FIXTURES=held, VARIANTS=variants):
                    load, exists = rg.golden_tasks(rm.load_task, rm.variant_exists)
                    self.assertEqual(load('64k', 0), ('p8', [2], 108))      # первый после загрузки запрос — последний вариант (его seed из manifest)
                    self.assertFalse(exists('64k', 8))                    # и он же не становится тёплым повтором
                    self.assertTrue(exists('64k', 7))
                    self.assertEqual(load('64k', 3)[0], 'p3')
                    self.assertEqual(load('32k', 0)[0], 'p0')              # у окна с исходной фикстурой всё как раньше
                    self.assertTrue(exists('32k', 1))
            finally:
                if absent:
                    del rm.VARIANTS
                self.assertEqual(rg.batch_variants(3, 2), [4, 5, 6])

    @staticmethod
    def fake_row(tokens=100, t0=1.0, text='{"a": 1}'):
        t1 = t0 + 20.0
        return dict(usage={'prompt_tokens': 32000, 'completion_tokens': tokens, 'prompt_tokens_details': {'cached_tokens': 0}},
                    finish='stop', ttft=2.0, visible_s=9.0, total_s=20.0, reasoning_chars=500, reasoning_tokens=400,
                    visible_tokens=tokens - 400,
                    timings={'cache_n': 0, 'prompt_n': 32000, 'prompt_ms': 1900.0, 'prompt_per_second': 16000.0, 'predicted_n': tokens,
                             'predicted_ms': 8000.0, 'predicted_per_second': 12.5, 'draft_n': 90, 'draft_n_accepted': 80},
                    answer_sha256=rm.sha(text), t_start=t0, t_first=t0 + 2, t_end=t1, wall_start=1000.0 + t0, wall_end=1000.0 + t1), text

    def session(self, d):
        samples = [WindowStats.sample_row(round(i * 0.5, 2), 100) for i in range(80)]       # 40 c телеметрии
        return rg.Session('3090-parallel2', Path(d), 18201, 2, [U[1]], [0], FakeMonitor({}, samples=samples), {'0': U[1]}, 900)

    def test_batch_runs_requests_together_and_aggregates(self):
        seen = []

        def fake(port, messages, cap, thinking):
            seen.append(messages[0]['content'])
            if messages[0]['content'] == 'bad':
                raise RuntimeError('HTTP Error 500: out of memory')
            return self.fake_row()
        with tempfile.TemporaryDirectory() as d:
            with Patched(rg, ask_request=fake):
                rows, batch = self.session(d).batch('32k', 1, [(1, 'one', {'a': 1}, 11), (2, 'two', {'a': 1}, 12)],
                                                    {'reached': True, 'wait_s': 1.0})
                bad, batch2 = self.session(d).batch('32k', 2, [(3, 'good', {'a': 1}, 13), (4, 'bad', {'a': 1}, 14)], {'reached': True})
            self.assertEqual(len(rg.read_rows(Path(d) / 'measure.jsonl')), 4)                    # четыре строки четырёх запросов
            self.assertEqual(sorted(seen), ['bad', 'good', 'one', 'two'])
        self.assertEqual((batch['requests'], batch['valid'], batch['errors']), (2, 2, 0))
        self.assertEqual((batch['output_tokens'], batch['wall_s'], batch['aggregate_output_tok_s']), (200, 20.0, 10.0))
        self.assertEqual([(r['slot'], r['variant'], r['scenario']) for r in rows], [(0, 1, 'parallel'), (1, 2, 'parallel')])
        self.assertEqual((batch2['valid'], batch2['errors'], batch2['output_tokens']), (1, 1, 100))
        self.assertEqual(([r['invalid_reasons'] for r in bad if 'error' in r], bad[1]['valid']), ([['error']], False))
        self.assertIn('out of memory', bad[1]['error'])

    def test_parallel_launch_is_the_control_launch(self):
        calls = []
        with Patched(rm.subprocess, run=lambda call, **kw: calls.append(list(call))):
            rm.server_start('3090', Path('/d'), Path('/d/config.json'))
            rg.server_start_parallel('3090', Path('/d'), Path('/d/config.json'), 3)
        one, three = calls
        i = one.index('--lazy') - 1
        self.assertEqual((one[i], three[i]), ('1', '3'))
        self.assertEqual(one[:i] + one[i + 1:], three[:i] + three[i + 1:])

    def test_summary_cells(self):
        def row(case, rep, scenario, valid=True, cached=0, ttft=10.0, tokens=100, t0=1.0, **extra):
            r, text = self.fake_row(tokens=tokens, t0=t0)
            r['ttft'] = ttft
            r.update(case=case, rep=rep, scenario=scenario, valid=valid, reuse={'cached_tokens': cached, 'cache_n': cached}, reply=text,
                     whole={'energy_j': {U[1]: 600.0}, 'ram_min_mib': 90000, 'coverage_pct': 100.0}, cooldown={'reached': True})
            r.update(extra)
            return r

        def write(path, rows):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(''.join(json.dumps(r) + '\n' for r in rows), encoding='utf-8')
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            write(out / '3090' / 'measure.jsonl', [row('32k', 0, 'matrix', tokens=90), row('32k', 1, 'matrix'),
                                                   row('32k', 2, 'matrix'), row('32k', 3, 'matrix', valid=False)])
            write(out / '3090-prefix' / '3090' / 'measure.jsonl',
                  [row('32k', 1, 'base'), row('32k', 1, 'repeat', cached=30000, ttft=1.0, answer_restored=True),
                   row('32k', 1, 'dialogue', cached=20000, ttft=1.5, answer_restored=True),
                   row('matched', 1, 'matched'), row('matched', 2, 'matched'),
                   row('matched-ru', 1, 'matched-ru', reply=' '.join(['слово'] * 420))])
            write(out / '3090-parallel2' / '3090' / 'measure.jsonl', [row('32k', 1, 'parallel', t0=1.0), row('32k', 1, 'parallel', t0=1.2)])
            write(out / '3090-parallel2' / '3090' / 'batches.jsonl',
                  [{'case': '32k', 'rep': 1, 'parallel': 2, 'valid': 2, 'requests': 2, 'errors': 0, 'aggregate_output_tok_s': 9.9,
                    'wall_s': 20.2, 'output_tokens': 200, 'whole': {'energy_j': {U[1]: 1200.0}}}])
            (out / '3090-parallel2' / '3090' / 'session.json').write_text(json.dumps({'error': None, 'engine_flag_changes': [
                {'flag': '--batch', 'config': None, 'engine': '2'}]}), encoding='utf-8')
            opts = {'cases': ('32k',), 'reps': 5, 'parallel': (2,)}
            cells = rg.matrix_cells(out, '3090', opts)
            self.assertEqual(((cells[0]['reps_warm'], cells[0]['reps_valid'], cells[0]['status'], cells[0]['decode_tok_s']['p50'],
                              cells[0]['energy_j_per_1k_output_tokens']['p50'], cells[0]['first_request']['output_tokens'])),
                             ((3, 2, 'exploratory', 12.5, 6000.0, 90)))
            prefix = rg.prefix_cells(out, '3090', opts)[0]
            self.assertEqual((prefix['base']['cached_tokens']['p50'], prefix['repeat']['cached_tokens']['p50'],
                              prefix['repeat']['ttft_s']['p50'], prefix['dialogue']['answer_restored']), (0, 30000, 1.0, 1))
            matched = rg.matched_cell(out, '3090')
            self.assertEqual((matched['valid'], matched['distinct_answers']), (2, 1))
            ru = rg.matched_cell(out, '3090', 'matched-ru')
            self.assertEqual((ru['valid'], ru['cyrillic_words']), (1, [420]))
            self.assertIsNone(rg.matched_cell(out, '3090', 'nothing'))
            level = rg.parallel_cells(out, '3090', opts)[0]
            case = level['cases'][0]
            self.assertEqual((case['batches_all_valid'], case['aggregate_output_tok_s']['p50'], case['per_request']['ttft_s']['n'],
                              case['wait_outside_prefill_s']['p50'], case['batch_energy_j_per_1k_output_tokens']['p50']),
                             (1, 9.9, 2, 8.1, 6000.0))
            self.assertEqual((level['engine_flag_changes'][0]['flag'], level['parallel']), ('--batch', 2))

    def test_matched_has_a_russian_prose_scenario(self):
        self.assertFalse(rg.ru_prose_ok('Короткий текст.', {'finish': 'stop'}))
        self.assertFalse(rg.ru_prose_ok(' '.join(['слово'] * 450), {'finish': 'length'}))
        self.assertTrue(rg.ru_prose_ok(' '.join(['слово'] * 450), {'finish': 'stop'}))
        self.assertGreater(rg.MATCHED_RU_CAP, rg.MATCHED_CAP)
        calls = []

        class Ctx:
            def cooldown(self):
                return {'reached': True}

            def one(self, scenario, *rest, **kw):
                calls.append(scenario)
                return {'answer_sha256': scenario}, ''

        self.assertEqual(rg.scenario_matched(Ctx(), {'matched_reps': 2}),
                         {'matched_answers': 1, 'matched_reps': 2, 'matched_ru_answers': 1, 'matched_ru_reps': 2})
        self.assertEqual(calls, ['matched', 'matched', 'matched-ru', 'matched-ru'])


def gdist(p50, n):
    """Распределение golden-summary.json с одним и тем же значением во всех точках."""
    return {'n': n, 'p50': p50, 'min': p50, 'max': p50, 'mean': p50, 'p95': p50}


def gstat(ttft, total, decode, n):
    """Сводка сценария (base / repeat / dialogue) — как request_stats() в run_golden.py, без лишних полей."""
    return dict(valid=n, ttft_s=gdist(ttft, n), total_s=gdist(total, n), decode_tok_s=gdist(decode, n),
                cached_tokens=gdist(32000, n), prompt_tokens=gdist(32786, n), first_visible_s=gdist(6.0, n),
                prefill_tok_s=gdist(2800, n), output_tokens=gdist(1000, n), answer_restored=n, core_max_c=60.0)


def gsummary():
    """Малый golden-summary.json: матрица 32K (5 повторов), prefix, matched / matched-ru, параллельность 2."""
    d = gdist
    session = {'started': '2026-12-05T14:00:00.000000+03:00', 'finished': '2026-12-05T14:03:00.000000+03:00', 'complete': True,
               'error': None, 'guard': None, 'engine_stop': 'stopped', 'telemetry_errors': 0,
               'replays_delta': {'GPU-c09aac19-fd84-407a-8c4c-064b2b6eb6f2': 0}, 'cold_start': {'cold_start_s': 75.5}}
    cell = dict(case='32k', window_tokens=32768, reps_warm=5, reps_valid=5, status='validated', valid=5,
                prefill_tok_s=d(2800.0, 5), decode_tok_s=d(120.0, 5), ttft_s=d(11.5, 5), total_s=d(20.0, 5),
                expert_hit_rate_pct=d(70.0, 5), draft_acceptance_pct=90.0, core_max_c=61.2, power_max_w=299.5,
                energy_j_per_1k_output_tokens=d(5000.0, 5),
                first_request=dict(valid=True, prefill_tok_s=2810.5, decode_tok_s=128.0, ttft_s=11.6, first_visible_s=19.2,
                                   total_s=21.4, output_tokens=1300, cached_tokens=0))
    return {
        'profile': 'variants/s3-ctrl.json', 'profile_sha256': '0123456789abcdef0123456789abcdef', 'mode': '3090',
        'started': session['started'], 'finished': session['finished'], 'complete': True, 'stop': None,
        'variant': {'id': 's3-ctrl', 'effective': False},
        'matrix': {'complete': True, 'interrupted': None, 'sessions': [session], 'cells': [cell]},
        'parts': {'matrix': {'complete': True, 'interrupted': None}, 'prefix': dict(session, part='prefix', parallel=1)},
        'prefix': [{'case': '32k', 'base': gstat(11.7, 21.2, 117.0, 3), 'repeat': gstat(0.12, 8.0, 125.0, 4),
                    'dialogue': gstat(0.8, 5.0, 124.0, 4)}],
        'matched': dict(valid=3, decode_tok_s=d(200.0, 3), total_s=d(4.0, 3), ttft_s=d(0.5, 3), output_tokens=d(800, 3),
                        distinct_answers=1, core_max_c=59.0),
        'matched_ru': dict(valid=3, decode_tok_s=d(150.0, 3), total_s=d(6.0, 3), ttft_s=d(0.5, 3), output_tokens=d(900, 3),
                           distinct_answers=3, cyrillic_words=[430, 455, 441], core_max_c=60.5),
        'parallel': [{'parallel': 2, 'session': session,
                      'cases': [{'case': '32k', 'batches': 2, 'batches_all_valid': 2, 'errors': 0,
                                 'aggregate_output_tok_s': d(100.0, 2), 'batch_wall_s': d(50.0, 2),
                                 'batch_output_tokens': d(5000, 2), 'batch_energy_j_per_1k_output_tokens': d(6000.0, 2),
                                 'wait_outside_prefill_s': d(3.0, 4),
                                 'per_request': {'decode_tok_s': d(50.0, 4), 'ttft_s': d(10.0, 4), 'total_s': d(49.0, 4),
                                                 'output_tokens': d(1000, 4)}}]}],
    }


class GoldenCompare(unittest.TestCase):
    """golden_compare.py: сверка двух golden-summary.json — prefix, matched, parallel, итоги частей, выходные файлы."""

    def get(self, rows, label, metric):
        return [r for r in rows if r['label'] == label and r['metric'] == metric][0]

    def test_gain_sign_and_guards(self):
        self.assertEqual(gc.gain(8.0, 6.4, False), 20.0)            # время: меньше — лучше
        self.assertEqual(gc.gain(100.0, 110.0, True), 10.0)         # скорость: больше — лучше
        self.assertEqual(gc.gain(100.0, 110.0, False), -10.0)
        self.assertEqual((gc.gain(0, 1, True), gc.gain(5.0, None, False), gc.gain(None, 1, True)), (None, None, None))

    def test_rows_and_part_verdicts(self):
        v = gsummary()
        v['prefix'][0]['repeat']['ttft_s'] = gdist(0.10, 4)                # быстрее на 16,67 %
        v['prefix'][0]['dialogue']['total_s'] = gdist(5.5, 4)              # дольше на 10 %
        v['parallel'][0]['cases'][0]['aggregate_output_tok_s'] = gdist(110.0, 2)
        v['parallel'][0]['cases'][0]['batch_wall_s'] = gdist(55.0, 2)
        out = gc.compare(gsummary(), v)
        r = self.get(out['rows'], '32k repeat', 'ttft_s')
        self.assertEqual((r['delta_pct'], r['status'], r['n'], r['control'], r['variant']), (16.67, 'gain', [4, 4], 0.12, 0.1))
        self.assertEqual(self.get(out['rows'], '32k dialogue', 'total_s')['status'], 'loss')
        self.assertEqual(self.get(out['rows'], '32k repeat', 'cached_tokens')['delta_pct'], None)      # только значения
        self.assertEqual(self.get(out['rows'], '32k × 2', 'aggregate_output_tok_s')['delta_pct'], 10.0)
        self.assertEqual(self.get(out['rows'], '32k × 2', 'batch_wall_s')['delta_pct'], -10.0)
        self.assertEqual(self.get(out['rows'], '32k × 2 / запрос', 'decode_tok_s')['n'], [4, 4])
        self.assertEqual(self.get(out['rows'], '32k × 2', 'batches_all_valid / batches')['control'], '2 / 2')
        self.assertEqual((out['notes'], out['threshold_pct']), ([], cv.THRESHOLD))
        self.assertEqual(out['verdict'], {'prefix': 'loss', 'matched': 'neutral', 'parallel': 'loss'})

    def test_base_not_in_prefix_verdict(self):
        v = gsummary()
        v['prefix'][0]['base']['decode_tok_s'] = gdist(100.0, 3)           # только база медленнее — не проигрыш
        v['prefix'][0]['repeat']['decode_tok_s'] = gdist(130.0, 4)         # повтор быстрее — выигрыш
        self.assertEqual(gc.compare(gsummary(), v)['verdict']['prefix'], 'gain')
        only = gc.compare({'parallel': gsummary()['parallel']}, {'parallel': gsummary()['parallel']})
        self.assertEqual(only['verdict'], {'prefix': '—', 'matched': '—', 'parallel': 'neutral'})

    def test_few_reps_and_missing_pieces(self):
        v = gsummary()
        v['prefix'][0]['repeat']['ttft_s'] = gdist(0.10, 1)                # один повтор — ориентировочно
        v['prefix'].append({'case': '64k', 'repeat': gstat(0.2, 9.0, 110.0, 4)})
        del v['matched_ru']
        v['parallel'][0]['cases'].append({'case': '64k', 'batches': 1, 'batches_all_valid': 1, 'errors': 0,
                                          'aggregate_output_tok_s': gdist(90.0, 1)})
        out = gc.compare(gsummary(), v)
        self.assertEqual(self.get(out['rows'], '32k repeat', 'ttft_s')['status'], 'n<2')
        self.assertEqual(sorted(out['notes']), ['matched-ru: часть есть только в контроле',
                                                'parallel 2: окно 64k нет в контроле', 'prefix: окно 64k нет в контроле'])
        self.assertEqual([r for r in out['rows'] if r['label'] == 'matched' and r['metric'] == 'cyrillic_words'], [])   # нет с обеих сторон
        only = gc.compare({'prefix': [{'case': '32k', 'repeat': gstat(0.12, 8.0, 125.0, 1)}]},
                          {'prefix': [{'case': '32k', 'repeat': gstat(0.12, 8.0, 130.0, 1)}]})
        self.assertEqual((only['verdict']['prefix'], only['rows'][0]['status']), ('n<2', 'n<2'))
        self.assertIsNone(gc.p50({'n': 0, 'p50': 5}))
        self.assertEqual(gc.n_of({'n': 3}), 3)

    def test_main_writes_json_and_markdown(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as tmp:
            a, b, j, m = (Path(tmp) / x for x in ('a.json', 'b.json', Path('out') / 'c.json', 'c.md'))
            v = gsummary()
            v['parallel'][0]['cases'][0]['aggregate_output_tok_s'] = gdist(110.0, 2)
            a.write_text(json.dumps(gsummary()), encoding='utf-8')
            b.write_text(json.dumps(v), encoding='utf-8')
            with contextlib.redirect_stdout(io.StringIO()) as captured:
                self.assertEqual(gc.main([str(a), str(b), f'--json={j}', f'--markdown={m}']), 0)
            text = captured.getvalue()
            self.assertIn('| Часть | Ряд | Показатель | Контроль | Вариант | % | n (к/в) | Статус |', text)
            self.assertIn('| parallel | 32k × 2 | aggregate_output_tok_s | 100 | 110 | 10 | 2/2 | gain |', text)
            saved = json.loads(j.read_text(encoding='utf-8'))
            self.assertEqual((saved['verdict']['parallel'], saved['control_profile'], saved['variant_profile']),
                             ('gain', 's3-ctrl', 's3-ctrl'))
            self.assertEqual(m.read_text(encoding='utf-8'), text)
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
                gc.main([str(a)])                                               # нет второго прогона — справка
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
                gc.main([str(a), str(b), '--out=x'])                            # неизвестный ключ — справка


class GoldenReport(unittest.TestCase):
    """golden_report.py: таблицы одного golden-summary.json — формат чисел, разделы, выходной файл."""

    def test_number_formatting(self):
        self.assertEqual((gr.f(12.5), gr.f(3.0), gr.f(None), gr.f(0.1267), gr.f(59.16, 1), gr.f(4096)),
                         ('12.5', '3', '—', '0.127', '59.2', '4096'))
        self.assertEqual((gr.f(299.5, 0), gr.f(300.0, 0), gr.f(0.0, 0)), ('300', '300', '0'))   # целые нули не срезаются
        self.assertEqual((gr.d({'n': 3, 'p50': 100.0}), gr.d({'n': 0, 'p50': 5}), gr.d(None)), ('100 (3)', '—', '—'))
        self.assertEqual(gr.table(['A', 'B'], []), '| A | B |\n|---|---|\n| — | — |\n')

    def test_sections(self):
        text = gr.report(gsummary())
        self.assertIn('- профиль `variants/s3-ctrl.json` (sha256 `0123456789abcdef…`), режим `3090`, вариант `s3-ctrl`', text)
        self.assertIn('| 32K | 32768 | 5 / 5 | 2800 (5) | 120 (5) | 11.5 (5) | 20 (5) | 70 (5) | 90 | 61.2 | 300 | 5000 (5) | validated |',
                      text)
        self.assertIn('| 32K | 2810.5 | 128 | 11.6 | 19.2 | 21.4 | 1300 | 0 | да |', text)
        self.assertIn('| 32K | повтор того же промпта | 4 | 32000 (4) | 0.12 (4) | 6 (4) | 125 (4) | 8 (4) | 4 / 4 | 60 |', text)
        self.assertIn('| 32K | база (новая фикстура) | 3 | 32000 (3) | 11.7 (3) | 6 (3) | 117 (3) | 21.2 (3) | — | 60 |', text)
        self.assertEqual(len([l for l in text.splitlines() if l.startswith('| 32K | продолжение диалога |')]), 1)
        self.assertIn('| matched-ru (русский текст) | 3 | 150 (3) | 0.5 (3) | 6 (3) | 900 (3) | 3 | 430 | 60.5 |', text)
        self.assertIn('| matched (числа) | 3 | 200 (3) | 0.5 (3) | 4 (3) | 800 (3) | 1 | — | 59 |', text)
        self.assertIn('| 2 | 32K | 2 / 2 | 100 (2) | 50 (2) | 5000 (2) | 50 (4) | 10 (4) | 3 (4) | 1000 (4) | 6000 (2) | 0 |', text)
        rows = [l for l in text.splitlines() if l.startswith('| матрица |') or l.startswith('| параллельность 2 |')
                or l.startswith('| prefix + matched |')]
        self.assertEqual((len(rows), rows[0].startswith('| матрица | 2026-12-05 14:00:00 | 2026-12-05 14:03:00 | да | stopped | нет | — | 75.5 | 0 |')),
                         (3, True))
        for title in ('Матрица одиночных запросов', 'Prefix', 'Matched', 'Параллельность', 'Сеансы'):
            self.assertIn(f'### {title}', text)                                   # title — начало заголовка раздела

    def test_empty_parts_and_main(self):
        import contextlib
        import io
        text = gr.report({'profile': 'p', 'mode': '3090', 'matrix': {'cells': []}, 'parallel': []})
        self.assertIn('| Запросов | Окно | Пакетов без ошибок / всего | Суммарно, ток/с | Пакет, с | Ответ, ток. | На запрос decode, ток/с | '
                      'На запрос до первого токена, с | Ожидание вне prefill, с | На запрос ответ, ток. | Энергия, Дж / 1к ток. ответа | Ошибок |',
                      text.splitlines())
        self.assertIn('| — | — | — |', text)                                        # пустая матрица — прочерки
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp) / 's.json', Path(tmp) / 'x' / 'r.md'
            src.write_text(json.dumps(gsummary()), encoding='utf-8')
            with contextlib.redirect_stdout(io.StringIO()) as captured:
                self.assertEqual(gr.main([str(src), f'--out={out}']), 0)
            self.assertEqual(out.read_text(encoding='utf-8'), captured.getvalue())
            self.assertEqual(captured.getvalue(), gr.report(gsummary()))
            with contextlib.redirect_stdout(io.StringIO()):
                for bad in ([], [str(src), str(src)], [str(src), '--json=x']):
                    with self.assertRaises(SystemExit):
                        gr.main(bad)


class DualRunner(unittest.TestCase):
    """run_dual.py (A + C одновременно, направление 31): профили инстансов и половины пула, потолки памяти,
    защита второго инстанса, одновременные пакеты, dual против соло. Запуск движков — только на стенде."""

    def setUp(self):
        import contextlib
        import io
        import time
        self.contextlib, self.io, self.time = contextlib, io, time

    POOL = [4, 18, 19, 20, 22, 42, 43, 44, 46, 47, 49, 53, 56, 58, 59, 60, 61, 62]
    ARENA = '/dev/shm/ct128-gpulab-arena.bin'
    CFG = {'exe': '/x/strata', 'args': ['--kv', 'int8', '--pool-cores', ','.join(map(str, POOL)), '--pool-workers', '18',
                                        '--conversation-cache-mib', 16384, '--aux-cpus', '63'],
           'user_args': ['--pool-cores', '4,18'], 'env': {'STRATA_HC_Q8': '1'}, 'parallel': 1}
    VAR = {'id': 'v', 'hypothesis': 'тест', 'args': {'--draft-cap': 24}, 'factors': 1}

    class Ticks:
        """Event: wait() возвращает False ещё free раз (поток работает), дальше True (останов); set() — стоп сейчас."""

        def __init__(self, free=0):
            self.free = free

        def wait(self, seconds):
            if self.free > 0:
                self.free -= 1
                return False
            return True

        def set(self):
            self.free = 0

        def is_set(self):
            return self.free <= 0

    @staticmethod
    def opts(*argv):
        return rd.parse_args(['a.json', 'c.json', '/out', '/var', 'solo-3090,solo-pair,dual', *argv])[1]

    def test_parse_args(self):
        _, o = rd.parse_args(['a.json', 'c.json', '/out', '/var', 'dual'])
        self.assertEqual((o['case'], o['batches'], o['parallel'], o['cold_cache'], o['memory_max_creator']),
                         ('32k', 2, 2, 'warm', '120G'))
        self.assertEqual(o['pool'], rd.POOL)
        self.assertEqual(o['memory_max'], {'3090': '72G', 'pair': '72G'})
        self.assertEqual(sorted([*o['pool']['3090'], *o['pool']['pair']]), self.POOL)       # пул профиля делится целиком
        _, o = rd.parse_args(['a.json', 'c.json', '--pool-a=1,2', '--pool-c=3,4'], diff=True)   # --diff убирает main
        self.assertEqual(o['pool'], {'3090': (1, 2), 'pair': (3, 4)})
        for argv in (['a', 'c', '/out', '/var', 'run'],                                # неизвестный этап
                     ['a', 'c', '/out', '/var', 'dual,dual'],                          # этап повторяется
                     ['a', 'c', '/out', '/var', 'dual', ''],                           # пустой этап
                     ['a', 'c', '/out', '/var'],                                       # мало позиционных
                     ['a', 'c', '/out', '/var', 'dual', '--case=64x'],
                     ['a', 'c', '/out', '/var', 'dual', '--cold-cache=hot'],
                     ['a', 'c', '/out', '/var', 'dual', '--arena=/tmp/x.bin'],          # не tmpfs: арена читалась бы с диска
                     ['a', 'c', '/out', '/var', 'dual', '--memory-max=3090:110G'],     # без второго инстанса
                     ['a', 'c', '/out', '/var', 'dual', '--memory-max=3090:110G,pair:110G,pair:72G'],
                     ['a', 'c', '/out', '/var', 'dual', '--pool-c=4,22'],               # общее ядро с pool-a
                     ['a', 'c', '/out', '/var', 'dual', '--pool-c=20,x'],
                     ['a', 'c', '/out', '/var', 'dual', '--parallel=5'],
                     ['a', 'c', '/out', '/var', 'dual', '--batches=0'],
                     ['a', 'c', '/out', '/var', 'dual', '--max-batch-s=0'],
                     ['a', 'c', '/out', '/var', 'dual', '--unknown=1'],
                     ['a', 'c', '/out', '/var', 'dual', '--parallel']):
            with self.assertRaises(SystemExit, msg=' '.join(argv)):
                rd.parse_args(argv)
        self.assertEqual((rd.size_bytes('110G'), rd.size_bytes('512M'), rd.size_bytes('8192K'), rd.size_bytes('4096')),
                         (110 * 2 ** 30, 512 * 2 ** 20, 8192 * 2 ** 10, 4096))
        self.assertIsNone(rd.size_bytes('infinity'))
        self.assertEqual(rd.size_bytes('50 %', total=200), 100)
        for bad in ('110GB', 'G', '', '-5G'):
            with self.assertRaises(ValueError, msg=bad):
                rd.size_bytes(bad)
        with self.assertRaises(ValueError):
            rd.size_bytes('50 %')

    def test_configs_from(self):
        prepared = rd.configs_from(self.CFG, {'3090': self.VAR, 'pair': dict(self.VAR, id='c', args={'--draft-cap': 16})},
                                  self.opts(), 2)
        a, c = prepared['3090'], prepared['pair']
        half_a, half_c = ','.join(map(str, rd.POOL['3090'])), ','.join(map(str, rd.POOL['pair']))
        self.assertEqual(a[0]['args'], ['--kv', 'int8', '--pool-cores', half_a, '--pool-workers', '9', '--conversation-cache-mib',
                                        '4096', '--aux-cpus', '63', '--draft-cap', '24', '--shared-expert-arena', self.ARENA])
        self.assertEqual(c[0]['args'][3], half_c)
        self.assertEqual((a[0]['parallel'], c[0]['parallel']), (2, 2))
        self.assertEqual(a[2], [{'flag': '--shared-expert-arena', 'old': None, 'new': self.ARENA},
                                {'flag': '--pool-cores', 'old': ','.join(map(str, self.POOL)), 'new': half_a},
                                {'flag': '--pool-workers', 'old': '18', 'new': '9'},
                                {'flag': '--conversation-cache-mib', 'old': '16384', 'new': '4096'}])
        self.assertEqual(a[0]['user_args'], ['--pool-cores', half_a])                  # тот же флаг — и в user_args
        self.assertEqual(len([d for d in a[2] if d['flag'] == '--pool-cores']), 1)     # в правках одна запись
        self.assertEqual((a[1]['id'], c[1]['id'], a[1]['args'][0]['new'], c[1]['args'][0]['new']), ('v', 'c', '24', '16'))
        self.assertEqual(self.CFG['args'][3], ','.join(map(str, self.POOL)))            # вход не изменён
        text = rd.diff_report(prepared, self.opts())
        self.assertIn('instance 3090 — v: тест', text)
        self.assertIn(f'  dual     --shared-expert-arena: None -> {self.ARENA}', text)
        self.assertIn('  variant  --draft-cap: None -> 24', text)
        for other in ('4,18,19,42,43,49,56,58,60', '4,18,19,42,43,49,56,58,59,0'):     # не половина пула профиля
            with self.assertRaises(SystemExit, msg=other), self.contextlib.redirect_stdout(self.io.StringIO()):
                rd.configs_from(self.CFG, {'3090': self.VAR, 'pair': self.VAR}, self.opts(f'--pool-a={other}'), 2)
        self.assertEqual(rd.pool_indices('3090', self.opts('--pool-a=4,19'), cpus=[0, 4, 18, 19]), [1, 3])

    def test_diff_main(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = root / 'config.json'
            cfg.write_text(json.dumps(self.CFG), encoding='utf-8')
            for name, cap in (('a', 24), ('c', 16)):
                (root / f'{name}.json').write_text(json.dumps(dict(self.VAR, id=name, args={'--draft-cap': cap})),
                                                   encoding='utf-8')
            with self.contextlib.redirect_stdout(self.io.StringIO()) as captured:
                self.assertEqual(rd.main([str(root / 'a.json'), str(root / 'c.json'), '--diff', f'--config={cfg}']), 0)
            text = captured.getvalue()
            self.assertEqual((text.count('instance 3090'), text.count('instance pair')), (1, 1))
            self.assertIn('--shared-expert-arena', text)
            self.assertEqual(sorted(p.name for p in root.iterdir()), ['a.json', 'c.json', 'config.json'])   # ничего не запущено
            with self.contextlib.redirect_stdout(self.io.StringIO()), self.assertRaises(SystemExit):                  # нет базового config
                rd.main([str(root / 'a.json'), str(root / 'c.json'), '--diff', f'--config={root}/absent.json'])

    def test_memory_readers(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / 'memory.stat').write_text('anon 1073741824\nfile 2147483648\nshmem 536870912\nother 1\n', encoding='utf-8')
            self.assertEqual(rd.read_memory_stat(p / 'memory.stat'), {'anon': 1.0, 'file': 2.0, 'shmem': 0.5})
            self.assertEqual(rd.read_memory_stat(p / 'absent'), {})
            (p / 'meminfo').write_text('MemTotal:       209715200 kB\nMemAvailable:    83886080 kB\nOther: 1 kB\n',
                                       encoding='utf-8')
            self.assertEqual(rd.read_meminfo(p / 'meminfo'), {'MemTotal': 204800, 'MemAvailable': 81920})
            self.assertEqual(rd.read_meminfo(p / 'absent'), {})
            self.assertIsNone(rd.disk_read_bytes(p / 'absent'))
            (p / 'io.stat').write_text('', encoding='utf-8')
            self.assertEqual(rd.disk_read_bytes(p / 'io.stat'), 0)
            (p / 'io.stat').write_text('8:0 rbytes=1048576 wbytes=1 rios=4\n259:2 rbytes=2097152 wios=1\n', encoding='utf-8')
            self.assertEqual(rd.disk_read_bytes(p / 'io.stat'), 3145728)
            (p / 'bad').write_text('8:0 rbytes=x\n', encoding='utf-8')
            self.assertIsNone(rd.disk_read_bytes(p / 'bad'))
            arena = p / 'arena.bin'
            self.assertEqual(rd.remove_arena(arena), {'path': str(arena), 'existed': False})
            arena.write_bytes(b'x' * 1024)
            self.assertEqual(rd.remove_arena(arena), {'path': str(arena), 'bytes': 1024, 'existed': True, 'removed': True})
            arena.mkdir()
            self.assertEqual(rd.remove_arena(arena)['removed'], False)                 # не обычный файл — не трогает

    def test_limits_and_arena_verdict(self):
        good = {'memory_max': str(110 * 2 ** 30), 'memory_swap_max': '0'}
        self.assertEqual(rd.limit_errors(good, '110G'), [])
        self.assertEqual(rd.limit_errors(good, '72G'), [f'memory.max {110 * 2 ** 30}, expected {72 * 2 ** 30} (72G)'])
        self.assertEqual(rd.limit_errors(dict(good, memory_swap_max='max'), '110G'), ['memory.swap.max max, expected 0'])
        self.assertEqual(rd.limit_errors(dict(good, memory_max='max'), '110G'), [f'memory.max max, expected {110 * 2 ** 30} (110G)'])
        self.assertEqual(rd.limit_errors(dict(good, memory_max='max'), 'infinity'), [])
        self.assertEqual(rd.limit_errors(good, 'infinity'), [f"memory.max {110 * 2 ** 30}, expected unlimited"])
        self.assertEqual(rd.limit_errors(None, '110G'), ['unit cgroup not found'])

        def memory(anon, arena=84.9, mode='pair'):
            return {'arena_gib': arena, 'units': {mode: {'stat_gib': {'anon': anon, 'shmem': 4.6}, 'current_gib': 100.0,
                                                          'events': {'oom_kill': 0}}}}
        self.assertEqual(rd.arena_verdict(memory(12.5), 'pair'),
                         {'anon_gib': 12.5, 'shmem_gib': 4.6, 'current_gib': 100.0, 'arena_gib': 84.9, 'oom_kill': 0, 'shared': True})
        self.assertEqual([rd.arena_verdict(memory(*args), 'pair')['shared']
                         for args in ((88.0, 84.9), (12.5, None), (12.5, 0))], [False, False, False])   # своя арена / файла нет
        self.assertFalse(rd.arena_verdict(memory(12.5), '3090')['shared'])             # юнита инстанса нет
        self.assertIsNone(rd.arena_verdict({'units': None}, 'pair')['anon_gib'])

    def test_mate_guard(self):
        units = ['ct128-gpulab-3090.service', 'ct128-gpulab-pair.service']
        pair = [rm.UUID[5], rm.UUID[6]]
        guard = rd.MateGuard(FakeMonitor({}), self.Ticks(), units, pair, 'ct128-gpulab-pair.service')
        guard.n = 1                                                   # как в потоке: первая выборка
        good = {rm.UUID[s]: {'core_c': '40.0', 'limit_w': f'{rm.LIMIT[s]}.00'} for s in (5, 6)}
        self.assertIsNone(guard.check(good))
        hot = dict(good, **{rm.UUID[5]: dict(good[rm.UUID[5]], core_c='68.0')})
        self.assertEqual(guard.check(hot), f'CORE 68.0 C >= {rm.STOP_C} on slot 5')
        self.assertTrue(guard.check({rm.UUID[5]: good[rm.UUID[5]]}).startswith('GPU_SET slot 6 missing'))
        lim = dict(good, **{rm.UUID[6]: dict(good[rm.UUID[6]], limit_w='300.00')})
        self.assertEqual(guard.check(lim), 'POWER_LIMIT slot 6: 300.00 (expected 320)')
        guard.n = 19
        with Patched(rm, apps=lambda: (_ for _ in ()).throw(AssertionError('apps раз в 20 выборок'))):
            self.assertIsNone(guard.check(good))
        guard.n = 20
        with Patched(rm, apps=lambda: [[rm.UUID[5], '4242', 'strata', '1000']]), Patched(rd, Path=FakeProcPath):
            self.assertTrue(guard.check(good).startswith('FOREIGN_PROCESS'))          # юнит 3080s5 на картах пары — чужой
            guard.own = 'ct128-gpulab-3080s5.service'
            self.assertIsNone(guard.check(good))
        with Patched(rm, apps=lambda: [[rm.UUID[5], '7777', 'x', '1']]), Patched(rd, Path=FakeProcPath):
            self.assertTrue(guard.check(good).startswith('FOREIGN_PROCESS'))          # PID не виден в контейнере

        hot = {rm.UUID[5]: {'core_c': '70.0', 'limit_w': '320'}, rm.UUID[6]: {'core_c': '40.0', 'limit_w': '320'}}
        calls, quiet = [], dict(flush=True)
        with Patched(rd, stop_units=calls.append), self.contextlib.redirect_stdout(self.io.StringIO()):
            m = FakeMonitor({})
            m.latest = hot
            g = rd.MateGuard(m, self.Ticks(1), units, list(hot), 'ct128-gpulab-pair.service')
            g.run()
            self.assertEqual((g.guard[:4], g.n, calls), ('CORE', 1, [units]))          # своя проверка — оба юнита
            calls.clear()
            m = FakeMonitor({rm.UUID[5]: 40.0}, guard='RAM_AVAILABLE 20000 MiB < 24576')
            g = rd.MateGuard(m, self.Ticks(0), units[:1], list(hot), 'ct128-gpulab-pair.service')
            g.run()
            self.assertEqual((g.guard, calls), ('monitor guard on the first instance: RAM_AVAILABLE 20000 MiB < 24576', [units[:1]]))
            calls.clear()
            g = rd.MateGuard(FakeMonitor({rm.UUID[5]: 40.0}), self.Ticks(0), units[:1], list(hot), 'x.service')
            g.run()
            self.assertEqual((g.guard, g.n, calls), (None, 0, []))                      # штатный конец — движки останавливает этап
            state, event = {}, self.Ticks(1)
            rd.start_watchdog(0.05, units[:1], event, state)                           # пакет не кончился — оба... один юнит здесь
            self.time.sleep(0.3)
            self.assertEqual((state['fired'], event.is_set(), calls), ('BATCH_WALL > 0.05 s', True, [units[:1]]))
            timer = rd.start_watchdog(60, units, self.Ticks(1), state)                  # отменённый таймер не срабатывает
            timer.cancel()

    def test_lockstep(self):
        class Ctx:
            def __init__(self, name, t_start, t_end, tokens, fail=False):
                self.name, self.fail = name, fail
                self.row = {'label': name, 'case': '32k', 'rep': 1, 'parallel': 2, 'variants': [1, 2], 't_start': t_start,
                            't_end': t_end, 'wall_s': round(t_end - t_start, 3), 'output_tokens': tokens,
                            'aggregate_output_tok_s': round(tokens / (t_end - t_start), 2), 'requests': 2, 'valid': 2,
                            'errors': 0, 'cooldown': {'wait_s': 0.0}}

            def batch(self, case, rep, tasks, cool):
                assert [t[0] for t in tasks] == [1, 2] and tasks[0][1:] == ('p', {'e': 1}, 7), tasks
                if self.fail:
                    raise RuntimeError('guard: CORE 70.0 C')
                return [{'variant': 1, 'answer_sha256': 'ab', 'valid': True},
                        {'variant': 2, 'answer_sha256': None}], self.row

        a, c = Ctx('dual-3090', 10.0, 20.0, 1000), Ctx('dual-pair', 10.5, 22.0, 900)
        with Patched(rm, load_task=lambda case, v: ('p', {'e': 1}, 7)):
            done, errors, answers = rd.lockstep({'3090': a, 'pair': c}, '32k', 1, [1, 2], {'3090': {}, 'pair': {}})
            self.assertEqual((errors, sorted(done)), ({}, ['3090', 'pair']))               # порядок записи — потоков
            self.assertEqual(answers, {'3090': {1: ['ab', True], 2: [None, False]},
                                       'pair': {1: ['ab', True], 2: [None, False]}})
            done, errors, answers = rd.lockstep({'3090': a, 'pair': Ctx('x', 0, 1, 0, fail=True)}, '32k', 1, [1, 2],
                                                 {'3090': {}, 'pair': {}})
            self.assertEqual((sorted(done), errors['pair'].startswith('RuntimeError')), (['3090'], True))   # отказ одного — второй записан
            self.assertEqual(answers['pair'] if 'pair' in answers else None, None)          # отказавший инстанс ответов не дал
            self.assertEqual(rd.combine(done), {'output_tokens': 1000, 'wall_s': 10.0, 'start_skew_s': 0.0,
                                                'aggregate_output_tok_s': 100.0, 'sum_tok_s': 100.0})
        self.assertEqual(rd.combine({}), None)
        both = {'3090': a.row, 'pair': c.row}
        self.assertEqual(rd.combine(both), {'output_tokens': 1900, 'wall_s': 12.0, 'start_skew_s': 0.5,
                                            'aggregate_output_tok_s': 158.33, 'sum_tok_s': 178.26})
        self.assertEqual(rd.combine({'3090': a.row, 'pair': None}), dict(rd.combine({'3090': a.row}),
                                                                         output_tokens=1000, wall_s=10.0, start_skew_s=0.0,
                                                                         aggregate_output_tok_s=100.0, sum_tok_s=100.0))
        self.assertEqual(rd.short_batch(dict(a.row, extra=1)),
                         {'t_start': 10.0, 't_end': 20.0, 'wall_s': 10.0, 'output_tokens': 1000, 'prompt_tokens': None,
                          'aggregate_output_tok_s': 100.0, 'requests': 2, 'valid': 2, 'errors': 0, 'variants': [1, 2]})

    def test_compare_stages(self):
        def stage(name, complete=True, answers=None, **rows):
            return {'stage': name, 'complete': complete, 'batches': [{'rep': 1, 'variants': [1, 2], 'answers': answers,
                                                                      'instances': {m: {'wall_s': 10.0, 'output_tokens': t,
                                                                                        'valid': 2, 'errors': 0,
                                                                                        'aggregate_output_tok_s': t / 10.0}
                                                                                        for m, t in rows.items()}}]}

        solo_a, solo_c = stage('solo-3090', **{'3090': 1200}), stage('solo-pair', **{'pair': 800})
        dual = stage('dual', **{'3090': 900, 'pair': 560})
        self.assertEqual(rd.throughput(solo_a, '3090'), 120.0)
        self.assertEqual(rd.throughput(solo_a, 'pair'), None)
        self.assertEqual(rd.throughput(None, '3090'), None)
        self.assertEqual(rd.compare_stages({'solo-3090': solo_a}), None)
        none = {'identical': 0, 'compared': 0}
        self.assertEqual(rd.compare_stages({'solo-3090': solo_a, 'dual': dual}),
                         {'3090': {'solo_tok_s': 120.0, 'dual_tok_s': 90.0, 'ratio': 0.75, 'answers': none},
                          'pair': {'solo_tok_s': None, 'dual_tok_s': 56.0, 'ratio': None, 'answers': none}})
        cmp_ = rd.compare_stages({'solo-3090': solo_a, 'solo-pair': solo_c, 'dual': dual})
        self.assertEqual(cmp_['pair'], {'solo_tok_s': 80.0, 'dual_tok_s': 56.0, 'ratio': 0.7, 'answers': none})
        # ответы dual против соло: тот же повтор и вариант; совпавший, не совпавший и отсутствующий в соло
        def with_answers(f, mode, first, second=None):
            return dict(f, batches=[dict(f['batches'][0], answers={mode: {1: [first, True], 2: [second or 'zz', True]}})])
        both = with_answers(dual, '3090', 'ab', 'ef')
        both['batches'][0]['answers']['pair'] = {1: ['xy', True], 2: ['zz', True]}
        cmp_ = rd.compare_stages({'solo-3090': with_answers(solo_a, '3090', 'ab', 'cd'),
                                  'solo-pair': with_answers(solo_c, 'pair', 'xy'), 'dual': both})
        self.assertEqual((cmp_['3090']['answers'], cmp_['pair']['answers']),
                         ({'identical': 1, 'compared': 2}, {'identical': 2, 'compared': 2}))   # на C одинаковые, на A второй ответ другой
        self.assertEqual(rd.answer_agreement(solo_a, dual, '3090'), none)              # ответов нет — не сравнивали
        self.assertEqual(rd.answer_agreement(None, dual, '3090'), none)
        missing = with_answers(solo_a, '3090', 'ab')
        missing['batches'][0]['answers']['3090'][2] = [None, False]
        self.assertEqual(rd.answer_agreement(missing, both, '3090'), {'identical': 1, 'compared': 1})   # без ответа в соло — не сравнивается
        self.assertEqual(cmp_['total'], {'solo_tok_s': 200.0, 'dual_tok_s': 146.0, 'ratio': 0.73})
        self.assertEqual(rd.stop_reason({'stage': 'dual', 'complete': True}), None)
        self.assertEqual(rd.stop_reason({'stage': 'dual', 'complete': False, 'interrupted': 'x'}), 'dual: interrupted by signal')
        self.assertEqual(rd.stop_reason({'stage': 'dual', 'complete': False, 'guard': 'CORE 70'}), 'dual: guard CORE 70')
        self.assertEqual(rd.stop_reason({'stage': 'dual', 'complete': False, 'error': 'e'}), 'dual: e')
        self.assertEqual(rd.stop_reason({'stage': 'dual'}), 'dual: incomplete')
        summary = {'options': {'case': '32k', 'parallel': 2, 'batches': 2, 'arena': self.ARENA}}
        halted = dict(stage('solo-pair', complete=False, **{'pair': 800}), guard='CORE 70 C')
        text = rd.report(summary, {'solo-3090': solo_a, 'solo-pair': halted,
                                   'dual': dict(dual, memory={'loaded-3090': {
            'units': {'3090': {'current_gib': 100.0, 'stat_gib': {'anon': 12.5, 'shmem': 85.0}}},
            'container': {'anon': 20.0, 'file': 1.0}, 'arena_gib': 85.0, 'meminfo_mib': {'MemAvailable': 51200}}})})
        self.assertIn('## solo-3090 — завершён', text)
        self.assertIn('## solo-pair — ОСТАНОВЛЕН: CORE 70 C', text)
        self.assertIn('| r1 | 3090 | 120.0 | 10.0 | 1200 | 2/0 | None | None |', text)
        self.assertIn('| r1 | 3090 | 90.0 | 10.0 | 900 | 2/0 | None | None |', text)
        self.assertIn('| loaded-3090 | 100.0 / 12.5 / 85.0 | — | 20.0 / 1.0 / None | 85.0 | 51200 |', text)
        self.assertEqual((text.count('## dual против соло'), text.count('| 3090 | 120.0 | 90.0 | 0.75 | 0/0 |'),
                          text.count('| pair | 80.0 | 56.0 | 0.7 | 0/0 |')), (1, 1, 1))
        self.assertIn('| total | 200.0 | 146.0 | 0.73 | — |', text)

    def test_server_start_and_wait_api(self):
        both = []
        with Patched(subprocess, run=lambda call, **kw: both.append(list(call))):
            rd.server_start('pair', Path('/d'), Path('/d/config.json'), 2, '110G')
            rg.server_start_parallel('pair', Path('/d'), Path('/d/config.json'), 2)
        mine, ref = both
        self.assertEqual((mine[0], mine.count('MemoryMax=110G'), mine[mine.index('MemoryMax=110G') + 2],
                          mine[mine.index('--parallel') + 1]), ('systemd-run', 1, 'MemorySwapMax=0', '2'))
        memory = ('-p', 'MemoryMax=110G', '-p', 'MemorySwapMax=0')
        self.assertEqual(mine[:9] + mine[13:], ref)                          # без потолка памяти — как в GOLDEN
        self.assertEqual(mine[9:13], list(memory))
        info, tries = {}, []

        def fetch(port, path, timeout=7):
            tries.append(path)
            if len(tries) < 3:
                raise OSError('refused')
            return {}
        ctx = types.SimpleNamespace(label='dual-3090', port=18201)
        with Patched(rm, fetch=fetch, unit_loaded=lambda name: True), Patched(rd.time, sleep=lambda s: None):
            rd.wait_api(ctx, 'u.service', info, rd.time.monotonic() - 1.5)
            self.assertEqual((tries, info['api_up_s'] >= 1.5), (['/v1/models'] * 3, True))
            info = {}
            refused = lambda *a: (_ for _ in ()).throw(OSError('refused'))       # noqa: E731
            with Patched(rm, fetch=refused, unit_loaded=lambda name: False), \
                    Patched(subprocess, run=lambda call, **kw: types.SimpleNamespace(stdout='Result=exit-code\n')):
                with self.assertRaises(RuntimeError) as caught:
                    rd.wait_api(ctx, 'u.service', info, rd.time.monotonic())
        self.assertIn('dual-3090: no model API in 0 s', str(caught.exception))      # юнит исчез — не ждать 300 с
        self.assertIn('Result=exit-code', info['unit_result'])
        self.assertEqual(len(tries), 3)


class Stability(unittest.TestCase):
    """run_stability.py (длительный прогон, этап 5): аргументы, ротация фикстур, план циклов и бюджет времени,
    запись прогресса при ошибке, половины прогона, вердикт, сводка."""

    @staticmethod
    def row(case, rep, decode, scenario='soak', valid=True, **extra):
        """Строка запроса вида Session.build — без стенда, с теми полями, что читает request_stats()."""
        row = dict(case=case, rep=rep, scenario=scenario, valid=valid, invalid_reasons=[] if valid else ['quality'],
                   quality_pass=valid, answer_restored=True,
                   usage={'prompt_tokens': 32786, 'completion_tokens': 1000, 'prompt_tokens_details': {'cached_tokens': 0}},
                   timings={'prompt_per_second': 2500.0, 'predicted_per_second': decode, 'prompt_ms': 12000.0,
                            'draft_n': 100, 'draft_n_accepted': 90},
                   ttft=12.5, visible_s=14.0, total_s=20.0, reasoning_chars=500, reasoning_tokens=300,
                   reuse={'cached_tokens': 0, 'cache_n': 0, 'engine_reused': 0}, cooldown={'reached': True},
                   engine={'hit_rate': {'pct': 70.0}},
                   whole={'energy_j': {U[0]: 6000.0}, 'ram_min_mib': 90000, 'coverage_pct': 100.0,
                          'cpu_mean_pct': {'pool': 80.0},
                          'gpu': {U[0]: {'core_max_c': 61.0, 'power_max_w': 299.0, 'vram_max_mib': 23000}}})
        row.update(extra)
        return row

    class Ctx:
        """Сеанс без стенда: запрос длится step секунд виртуальных часов; на fail_at-м запросе — защитная остановка."""

        def __init__(self, directory, clock, step=10.0, fail_at=None):
            self.directory, self.clock, self.step, self.calls, self.fail_at = directory, clock, step, [], fail_at
            self.monitor = types.SimpleNamespace(latest={U[0]: {'core_c': '55.0'}})
            self.uuids, self.pool, self.cooldowns = [U[0]], [0, 1], 0

        def cooldown(self):
            self.cooldowns += 1
            return {'reached': True}

        def one(self, scenario, case, rep, messages, *rest, **kw):
            self.calls.append((scenario, case, rep))
            self.clock.t += self.step
            if len(self.calls) == self.fail_at:
                raise RuntimeError('guard: 68.0 C')
            return {'answer_sha256': 'sha' + str(rep)}, ''

    def scenario(self, directory, clock, step, opts, fail_at=None):
        stats = {'gpu': {U[0]: {'core_max_c': 60.0, 'power_mean_w': 250.0, 'throttle': {'0x0': 40}}}, 'coverage_pct': 100.0}
        ctx = self.Ctx(Path(directory), clock, step, fail_at)
        with Patched(rm, T0=900.0, variant_exists=lambda c, n: 1 <= n <= 8,
                     load_task=lambda c, n: (f'p{c}{n}', {'a': 1}, n), window_stats=lambda *a: dict(stats)):
            if fail_at:
                with self.assertRaises(RuntimeError):
                    rs.scenario_soak(ctx, opts, now=lambda: clock.t)
            else:
                notes = rs.scenario_soak(ctx, opts, now=lambda: clock.t)
        return ctx, (json.loads((Path(directory) / 'soak-notes.json').read_text(encoding='utf-8')))

    def test_args(self):
        positional, opts = rs.parse_args(['v.json', '/out', '3090', '/var'])
        self.assertEqual((positional, opts['minutes'], opts['cool'], opts['cases'], opts['cold_cache']),
                         (['v.json', '/out', '3090', '/var'], 30.0, 'none', rg.CASES, 'warm'))
        _, opts = rs.parse_args(['v.json', '/out', 'pair', '/var', '--minutes=45', '--cool=50', '--cases=32k,128k', '--pl=5:310,6:310'])
        self.assertEqual((opts['minutes'], opts['cool'], opts['cases'], opts['pl']), (45.0, '50', ('32k', '128k'), {5: 310.0, 6: 310.0}))
        for argv in (['v.json', '/out', '3090'], ['v.json', '/out', '3090', '/var', '--cool=60'],
                     ['v.json', '/out', '3090', '/var', '--minutes=0'], ['v.json', '/out', '3090', '/var', '--minutes=241'],
                     ['v.json', '/out', '3090', '/var', '--cases=64k,x'], ['v.json', '/out', '3090', '/var', '--cold-cache=hot'],
                     ['v.json', '/out', '3090', '/var', '--hours=1']):
            with self.subTest(argv=argv), self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()):
                rs.parse_args(argv)

    def test_rotation(self):
        numbers = {'32k': [1, 2, 3], '64k': [5, 6]}
        self.assertEqual([rs.rotation(numbers, c) for c in (0, 1, 6)],
                         [{'32k': 1, '64k': 5}, {'32k': 2, '64k': 6}, {'32k': 1, '64k': 5}])
        self.assertEqual(rs.cycle_gpu({'gpu': {U[0]: {'core_max_c': 61.0, 'power_mean_w': 290.0, 'vram_max_mib': 23000}},
                                       'coverage_pct': 99.0}), {U[0]: {'core_max_c': 61.0, 'power_mean_w': 290.0}})
        self.assertEqual(rs.cycle_gpu(None), {})

    def test_scenario_budget_and_continuous_load(self):
        """Бюджет 100 с, запрос 30 с: цикл обрывается на границе бюджета, повтор — только после первой фикстуры цикла;
        пауз на охлаждение нет — в строках cooldown.policy = continuous."""
        clock, allc = types.SimpleNamespace(t=1000.0), ('32k', '64k', '128k', '253k')
        with tempfile.TemporaryDirectory() as d:
            ctx, notes = self.scenario(d, clock, 30.0, {'cases': allc, 'minutes': 100 / 60, 'cool': 'none'})
            plan = rg.read_rows(Path(d) / 'plan.jsonl')
        self.assertEqual(ctx.calls, [('soak', '32k', 1), ('repeat', '32k', 2), ('soak', '64k', 3), ('soak', '128k', 4)])
        self.assertEqual([(p['cycle'], p['case'], p['variant'], p['scenario']) for p in plan],
                         [(0, c, 1, s) for c, s in (('32k', 'soak'), ('32k', 'repeat'), ('64k', 'soak'), ('128k', 'soak'))])
        self.assertEqual((ctx.cooldowns, notes['stopped'], notes['requests'], notes['cooldown_policy']), (0, 'budget', 4, 'continuous'))
        self.assertEqual((len(notes['cycles']), notes['cycles'][0]['requests'], notes['cycles'][0]['t_start'], notes['cycles'][0]['t_end'],
                          notes['cycles'][0]['gpu'][U[0]]['power_mean_w'], notes['whole']['gpu'][U[0]]['core_max_c']),
                         (1, 4, 100.0, 220.0, 250.0, 60.0))
        self.assertEqual(notes['fixtures'], {c: list(range(1, 9)) for c in allc})

    def test_scenario_rotation_and_standard_cooldown(self):
        """Одно окно, цикл 20 с, бюджет 180 с: девять циклов, фикстуры идут по кругу 1–8 и снова 1; с --cool=50 перед
        каждой парой «запрос + повтор» — обычное охлаждение (одна пауза на группу, как в сценарии prefix)."""
        clock = types.SimpleNamespace(t=1000.0)
        with tempfile.TemporaryDirectory() as d:
            ctx, notes = self.scenario(d, clock, 10.0, {'cases': ('32k',), 'minutes': 3, 'cool': '50'})
            plan = rg.read_rows(Path(d) / 'plan.jsonl')
        self.assertEqual(len(ctx.calls), 18)
        self.assertEqual([p['variant'] for p in plan if p['scenario'] == 'soak'], [1, 2, 3, 4, 5, 6, 7, 8, 1])
        self.assertEqual([c['cycle'] for c in notes['cycles']], list(range(9)))
        self.assertEqual((ctx.cooldowns, notes['cooldown_policy'], notes['stopped']), (9, 'standard', 'budget'))

    def test_scenario_keeps_progress_on_error(self):
        """Отказ на третьем запросе (первый запрос второго цикла): завершённый цикл и счётчик запросов записаны,
        незавершённый цикл в notes не попадает."""
        clock = types.SimpleNamespace(t=1000.0)
        with tempfile.TemporaryDirectory() as d:
            ctx, notes = self.scenario(d, clock, 10.0, {'cases': ('32k',), 'minutes': 5, 'cool': 'none'}, fail_at=3)
            self.assertEqual(len(rg.read_rows(Path(d) / 'plan.jsonl')), 3)             # третья строка записана до отказа
        self.assertEqual((len(ctx.calls), notes['stopped'], notes['requests'], len(notes['cycles']), notes['cycles'][0]['requests']),
                         (3, 'error', 2, 1, 2))

    def test_halves_and_verdict(self):
        clean = {'error': None, 'guard': None, 'interrupted': None, 'telemetry_errors': 0, 'replays_delta': {U[0]: 0}, 'suspicious': []}
        slow = [self.row('32k', i, 120.0 if i <= 4 else 100.0) for i in range(1, 9)] + [self.row('64k', i, 110.0) for i in range(1, 7)]
        trend = rs.halves(slow)
        self.assertEqual([(h['case'], h['first_n'], h['second_n'], h['decode_tok_s_change_pct'], h['ttft_s_change_pct']) for h in trend],
                         [('32k', 4, 4, -16.67, 0.0), ('64k', 3, 3, 0.0, 0.0)])
        cells = rs.soak_cells(slow, [])
        self.assertEqual(rs.verdict(clean, cells, trend), ('FAIL', ['32k: decode_tok_s second half -16.7 %']))
        good = [self.row('32k', i, 120.0) for i in range(1, 9)]
        cells = rs.soak_cells(good, [{'case': '32k', 'rep': i, 'scenario': 'soak', 'variant': (i - 1) % 8 + 1} for i in range(1, 9)])
        self.assertEqual((cells[0]['requests'], cells[0]['valid'], cells[0]['fixtures'], cells[0]['decode_tok_s']['p50'],
                          cells[0]['core_max_c'], cells[0]['invalid']), (8, 8, list(range(1, 9)), 120.0, 61.0, []))
        self.assertEqual(rs.verdict(clean, cells, rs.halves(good)), ('PASS', []))
        self.assertEqual(rs.verdict(dict(clean, guard='CORE 68.1 C'), cells), ('GUARD_STOP', ['guard: CORE 68.1 C']))
        state, reasons = rs.verdict(dict(clean, error='guard: x', telemetry_errors=2, replays_delta={U[0]: 1},
                                        suspicious=['CUDA error']), [])
        self.assertEqual((state, reasons), ('FAIL', ['session error: guard: x', 'telemetry errors: 2',
                                                    f'GPU replay counters changed: {U[0]}: 1', 'suspicious engine log: CUDA error']))
        bad = [self.row('32k', 1, 120.0), self.row('32k', 2, 120.0, valid=False)]
        self.assertEqual(rs.verdict(clean, rs.soak_cells(bad, [])), ('FAIL', ['32k r2: quality']))
        repeats = [self.row('32k', i, 125.0, scenario='repeat', answer_restored=i == 1) for i in (1, 2)]
        cell = rs.repeat_cell(repeats)
        self.assertEqual((cell['requests'], cell['answer_restored'], cell['cache_misses'], cell['decode_tok_s']['p50']), (2, 1, 2, 125.0))
        self.assertIsNone(rs.repeat_cell(good))
        self.assertEqual(rs.verdict(clean, [], (), cell),
                         ('FAIL', ['repeat from the conversation cache: restored 1 of 2, cache misses 2, invalid 0']))
        missed = [dict(self.row('32k', i, 125.0, scenario='repeat'), reuse={'cached_tokens': 30000, 'engine_reused': 30000}) for i in (1, 2)]
        self.assertEqual(rs.verdict(clean, [], (), rs.repeat_cell(missed)), ('PASS', []))

    def test_summarize(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            directory = out / '3090-stability' / '3090'
            directory.mkdir(parents=True)
            rows = [self.row('32k', i, 120.0) for i in range(1, 7)]
            rows += [dict(self.row('32k', i, 125.0, scenario='repeat'), reuse={'cached_tokens': 32000, 'engine_reused': 32000})
                     for i in range(1, 4)]
            (directory / 'measure.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in rows), encoding='utf-8')
            (directory / 'plan.jsonl').write_text(''.join(json.dumps({'case': '32k', 'rep': i, 'variant': i, 'scenario': 'soak'}) + '\n'
                                                           for i in range(1, 7)), encoding='utf-8')
            (directory / 'session.json').write_text(json.dumps({'part': 'stability', 'complete': True, 'guard': None, 'error': None,
                                                                'telemetry_errors': 0, 'replays_delta': {U[0]: 0}}), encoding='utf-8')
            (directory / 'soak-notes.json').write_text(json.dumps({
                'stopped': 'budget', 'cycles': [{'cycle': 0, 't_start': 10.0, 't_end': 70.0, 'requests': 2,
                                                 'gpu': {U[0]: {'core_max_c': 61.5, 'power_mean_w': 290.0}}}],
                'whole': {'gpu': {U[0]: {'core_max_c': 61.5, 'power_mean_w': 285.0, 'power_max_w': 301.0, 'vram_max_mib': 23000,
                                         'sm_clock_min_mhz': 1695, 'sm_clock_max_mhz': 1815, 'throttle': {'0x0': 700},
                                         'mem_max_c': 78.0, 'fan_max_pct': 60.0}}}}), encoding='utf-8')
            summary = {'mode': '3090'}
            with contextlib.redirect_stdout(io.StringIO()) as captured:
                rs.summarize(out, '3090', {'minutes': 30, 'cool': 'none'}, summary)
            saved = json.loads((out / 'stability-summary.json').read_text(encoding='utf-8'))
        self.assertEqual((saved['verdict'], saved['cells'][0]['requests'], saved['cells'][0]['fixtures'], saved['repeat']['answer_restored'],
                          saved['repeat']['cached_tokens']['p50'], saved['cycles'][0]['seconds'], saved['cycles'][0]['core_max_c'],
                          saved['stalls_over_s'], saved['wait_outside_prefill_s']['p50'], saved['output_tokens'], saved['useful_tok_s'],
                          saved['session']['part'], saved['whole']['gpu'][U[0]]['mem_max_c']),
                         ({'state': 'PASS', 'reasons': []}, 6, [1, 2, 3, 4, 5, 6], 3, 32000, 60.0, {U[0][-12:]: 61.5}, [], 0.5, 9000, 50.0,
                          'stability', 78.0))
        text = captured.getvalue()
        self.assertIn('Вердикт: PASS', text)
        self.assertIn('непрерывная нагрузка', text)
        self.assertIn('78.0 °C', text)


class VariantTables(unittest.TestCase):
    """Таблицы вариантов этапов 3 и 4 (`harness/variants/stage*-variants.json`): уникальные id, один движок S3,
    factors = версия движка + число правок (столько же насчитывает run_variant.py, иначе запись не запускается)."""

    def test_stage_tables(self):
        exe = '/var/lib/strata-data/ct128-lab-20261204/stage2/s3-four/build/strata'
        ids = {}
        for name in ('stage3-variants.json', 'stage4-variants.json'):
            table = json.loads((HERE / 'variants' / name).read_text(encoding='utf-8'))
            ids[name] = [v['id'] for v in table]
            self.assertEqual(len(ids[name]), len(set(ids[name])), name)
            for v in table:
                with self.subTest(table=name, id=v['id']):
                    self.assertEqual(v['exe'], exe)
                    self.assertTrue(v['hypothesis'].strip())
                    if 'factors' in v:
                        self.assertEqual(v['factors'], 1 + len(v.get('args') or {}) + len(v.get('env') or {}))
        self.assertFalse(set(ids['stage3-variants.json']) & set(ids['stage4-variants.json']))   # id этапов не пересекаются


class PageBuild(unittest.TestCase):
    """build_page.py на реальном корне результатов (только внутри репозитория): сборка должна проходить целиком.
    04.12 два дефекта собрались бы в упавшую страницу: раздел скрининга затирал список ячеек baseline (`cells`),
    а суммарная строка по энергии падала на режиме, которого нет в totals."""

    def test_builds_from_real_results(self):
        root = repo_file('benchmarks', 'results', '2026', 'ct128-20261203')
        if root is None or not (root / 'status.json').exists():
            self.skipTest('корня результатов нет (стенд)')
        status = json.loads((root / 'status.json').read_text(encoding='utf-8'))
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / 'page.html'
            r = subprocess.run([sys.executable, '-I', '-X', 'utf8', str(HERE / 'build_page.py'), str(root), str(out)],
                               capture_output=True, text=True, encoding='utf-8', errors='replace')
            page = out.read_text(encoding='utf-8') if out.exists() else ''
        self.assertEqual(r.returncode, 0, r.stderr[-3000:])
        if status.get('baseline_facts') and (root / status['baseline_facts']).exists():
            self.assertIn('Суммарно по режиму', page)                             # строка энергии по режимам — после раздела скрининга
        dirs = [s for s in status.get('screening_dirs') or [] if (root / s).is_dir() and list((root / s).glob('compare-*.json'))]
        self.assertEqual(page.count('Скрининг вариантов — по одному фактору'), len(dirs))
        for sdir in dirs:
            for p in (root / sdir).glob('compare-*.json'):                       # каждый итог сверки — на странице
                self.assertIn(f'{sdir}/{p.name}', page)


class EvidenceTracked(unittest.TestCase):
    """Сырьё в репозитории не должно оставаться вне git. До 04.12 20:45 правило `*.log` в .gitignore исключало журналы
    движка и стенда из всех опубликованных прогонов, а README ссылались на строки этих журналов."""

    def test_no_ignored_files_under_results(self):
        root = repo_file('benchmarks', 'results', '2026', 'ct128-20261203')
        if root is None or not (root / 'status.json').exists():
            self.skipTest('корня результатов нет (стенд)')
        r = subprocess.run(['git', 'status', '--ignored', '--short', '--', str(root)], cwd=str(root),
                           capture_output=True, text=True, encoding='utf-8', errors='replace')
        if r.returncode != 0:
            self.skipTest('git недоступен')
        ignored = [line[3:] for line in r.stdout.splitlines() if line.startswith('!! ')]
        allowed = ('__pycache__/', '.tmp')                                     # не данные: артефакты интерпретатора и атомарной записи
        self.assertEqual([x for x in ignored if not x.endswith(allowed)], [])


if __name__ == '__main__':
    unittest.main()
