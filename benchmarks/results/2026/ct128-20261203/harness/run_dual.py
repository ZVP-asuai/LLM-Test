#!/usr/bin/env python3
"""run_dual.py — два инстанса движка одновременно: A + C (GPU LAB, этап 4, направление 31).

Один ограниченный опыт, не профиль. Инстанс A (RTX 3090, слот 1) и инстанс C (пара RTX 3080, слоты 5 + 6) — два
независимых сервера Control: свои карты (CUDA_VISIBLE_DEVICES по UUID), порты 18201 / 18207, юниты
ct128-gpulab-3090 / ct128-gpulab-pair и непересекающиеся половины пула ядер (9 + 9 вместо 18). Host-поток (CPU 0)
и aux (CPU 63) у обоих как в профиле — общие.

Память. Инстансу обычного профиля нужно ≈93 ГиБ приватной памяти (05.12: в юните движка 88 ГиБ анонимной — из них
арена экспертов 71,7 ГиБ, строка журнала «loaded 71.73 GiB», и ≈16 ГиБ буферов — и 4,6 ГиБ shmem); ещё ≈27 ГиБ —
заблокированная таблица PLE, общая для всех читателей. Двум таким инстансам нужно ≈240 ГиБ при 200 ГиБ у контейнера.
Поэтому арена экспертов одна на оба: `--shared-expert-arena FILE` — файл в /dev/shm (tmpfs): его пишет первый движок,
второй отображает тот же файл и регистрирует его страницы сам (docs/SPLIT_SERVE.md v0.2.26). Кэш разговоров каждого
инстанса уменьшен. Памятью движок распоряжается по meminfo (memory guard: 200 ГиБ у обоих инстансов), потолок юнита
его не меняет.

Защита. Каждый юнит — под MemoryMax и MemorySwapMax=0: инстанс, которому не хватило памяти или который не разделил
арену, убивается внутри своего юнита, а не останавливает контейнер (автор файла арены получает больший потолок: на
его юнит начисляются страницы tmpfs). Защита harness та же (68 °C, Power Limit, чужой процесс, набор карт, RAM
< 24 ГиБ) и общая на оба инстанса — сработала, останавливаются оба юнита. Второй nvidia-smi не запускается: карты
второго инстанса проверяются по тем же выборкам монитора (иначе растянется период опроса и сорвётся правило 80 %
покрытия). Пакет дольше --max-batch-s — останов (обмен с диском вместо decode). После опыта файл арены удаляется
(tmpfs — это RAM).

Этапы (каждый — свой запуск движков и каталог <каталог>/<этап>/; одни и те же фикстуры окна — пакеты сравнимы):
  solo-3090  A один, создаёт файл арены
  solo-pair  C один, отображает готовую арену
  dual       A и C вместе, пакеты стартуют одновременно

    taskset -c 52 python3 -I run_dual.py <вариант_A.json> <вариант_C.json> <каталог> <каталог_вариантов> <этапы через запятую>
        [--case=32k] [--batches=2] [--parallel=2] [--cold-cache=warm] [--arena=/dev/shm/ct128-gpulab-arena.bin]
        [--conversation-cache-mib=4096] [--pool-a=4,18,…] [--pool-c=20,22,…]
        [--memory-max=3090:72G,pair:72G] [--memory-max-creator=120G] [--cool-max-s=900] [--max-batch-s=900]
    run_dual.py <вариант_A.json> <вариант_C.json> --diff [--config=<config.json>] — только правки профилей, без запуска

Варианты — файлы run_variant.py с одним и тем же разделом engine. Итог этапа — <каталог>/<этап>.json, общая сводка —
<каталог>/dual-summary.json. Числа опыта (2 пакета на этап) — разведка, не квалификация профиля.
"""
import json
import re
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))      # -I: каталог harness не в пути
import run_golden as rg                                          # noqa: E402
import run_matrix as rm                                          # noqa: E402
import run_variant as rv                                         # noqa: E402

A, C = '3090', 'pair'          # инстанс A — RTX 3090 (слот 1); инстанс C — пара RTX 3080 (слоты 5 + 6)
MODES = (A, C)
STAGES = ('solo-3090', 'solo-pair', 'dual')
STAGE_MODES = {'solo-3090': (A,), 'solo-pair': (C,), 'dual': MODES}
# пул профиля (18 ядер) делится пополам без общих ядер; 18 и 20 делят физическое ядро с dmon (50) и harness (52) — по одному
POOL = {A: (4, 18, 19, 42, 43, 49, 56, 58, 59), C: (20, 22, 53, 44, 46, 47, 60, 61, 62)}
RAM_STOP_DUAL_MIB = 24576      # в матрице 10240; здесь память делят два инстанса и арена
ARENA_MIN_FREE_GIB = 90        # меньше — файл арены (71,7 ГиБ экспертов + заголовок) может не поместиться в /dev/shm
MAX_BATCH_S = 900              # пакет дольше — останов: обмен с диском вместо decode
PRIVATE_GIB = 60               # анонимной памяти больше — инстанс не разделил арену (своей у него ≈88 ГиБ)
STAT_KEYS = ('anon', 'file', 'shmem', 'file_mapped', 'kernel_stack', 'pagetables', 'unevictable', 'mlocked')
MEMINFO_KEYS = ('MemTotal', 'MemAvailable', 'Cached', 'Shmem', 'Mlocked', 'Unevictable', 'SwapFree')
SIZE = re.compile(r'^(\d+(?:\.\d+)?)\s*(K|M|G|%)?$')   # запись лимита systemd: 72G, 512M, 8192K, 90 %
ARENA_LINE = re.compile(r'arena', re.I)


# ---------- аргументы и профили

def parse_args(argv, diff=False):
    """Позиционные: вариант A, вариант C, [каталог, каталог_вариантов, этапы]; именованные — см. docstring."""
    positional, opts = [], {'case': '32k', 'batches': 2, 'parallel': 2, 'cool_max_s': rm.COOL_MAX_S,
                            'cold_cache': 'warm', 'arena': '/dev/shm/ct128-gpulab-arena.bin',
                            'conversation_cache_mib': 4096, 'pool': dict(POOL),
                            'memory_max': {A: '72G', C: '72G'}, 'memory_max_creator': '120G',
                            'max_batch_s': float(MAX_BATCH_S), 'config': None}
    for a in argv:
        if not a.startswith('--'):
            positional.append(a)
            continue
        key, _, value = a[2:].partition('=')
        key = key.replace('-', '_')
        if not value:
            raise SystemExit(f'option {a} needs a value')
        try:
            if key in ('pool_a', 'pool_c'):
                opts['pool'][A if key == 'pool_a' else C] = tuple(int(x) for x in value.split(','))
            elif key == 'memory_max':
                limits, items = {}, value.split(',')
                for item in items:
                    mode, sep, size = item.partition(':')
                    if not sep:
                        raise ValueError(f'bad memory limit {item!r}: expected <инстанс>:<размер>')
                    limits[mode] = size
                if len(limits) != len(items):
                    raise ValueError(f'memory limit names one instance twice: {value!r}')
                opts[key] = limits
            elif key in ('batches', 'parallel', 'conversation_cache_mib'):
                opts[key] = int(value)
            elif key in ('cool_max_s', 'max_batch_s'):
                opts[key] = float(value)
            elif key in ('case', 'arena', 'config', 'memory_max_creator'):
                opts[key] = value
            else:
                raise SystemExit(f'unknown option {a}')
        except ValueError as exc:
            raise SystemExit(str(exc)) from None
    if len(positional) != (2 if diff else 5):
        raise SystemExit(__doc__)
    stages = tuple(positional[4].split(',')) if not diff else ()
    bad = [s for s in stages if s not in STAGES]
    if bad or (not stages and not diff):
        raise SystemExit(f'unknown stages {bad}; known: {STAGES}')
    if len(set(stages)) != len(stages):
        raise SystemExit(f'stages repeat: {stages}')
    if opts['case'] not in rg.CASES:
        raise SystemExit(f'unknown case {opts["case"]}; known: {rg.CASES}')
    if opts['cold_cache'] not in ('natural', 'warm'):
        raise SystemExit('--cold-cache must be natural or warm')
    if not 1 <= opts['parallel'] <= rg.PARALLEL_MAX or opts['batches'] < 1:
        raise SystemExit(f'parallel must be 1..{rg.PARALLEL_MAX}, batches >= 1')
    if opts['cool_max_s'] <= 0 or opts['max_batch_s'] <= 0 or opts['conversation_cache_mib'] < 0:
        raise SystemExit('bad cool-max-s / max-batch-s / conversation-cache-mib')
    bad = [v for v in [*opts['memory_max'].values(), opts['memory_max_creator']] if v != 'infinity' and not SIZE.match(v)]
    if bad or sorted(opts['memory_max']) != sorted(MODES):
        raise SystemExit(f'memory limits must be {A}:72G,{C}:72G (K, M, G or infinity); bad: {bad}')
    if not opts['arena'].startswith('/dev/shm/'):
        raise SystemExit('the arena must be a file under /dev/shm (tmpfs)')
    bad = [c for c in [*opts['pool'][A], *opts['pool'][C]] if c < 0]
    if bad or not opts['pool'][A] or not opts['pool'][C]:
        raise SystemExit(f'bad pool halves: {opts["pool"]}')
    if set(opts['pool'][A]) & set(opts['pool'][C]):
        raise SystemExit(f'pool halves overlap: {sorted(set(opts["pool"][A]) & set(opts["pool"][C]))}')
    return positional, opts


def size_bytes(text, total=None):
    """Запись лимита systemd (72G, 512M, 8192K, 90 %) → байты; infinity → None."""
    if text in ('infinity', 'max'):
        return None
    m = SIZE.match(str(text).strip())
    if not m:
        raise ValueError(f'bad size {text!r}')
    unit = m.group(2) or ''
    if unit == '%':
        if not total:
            raise ValueError('a percentage needs the total')
        return float(m.group(1)) * total / 100
    return float(m.group(1)) * {'': 1, 'K': 2 ** 10, 'M': 2 ** 20, 'G': 2 ** 30}[unit]


def dual_changes(mode, opts):
    """Аргументы «двойного» профиля инстанса: общая арена экспертов, своя половина пула, меньший кэш разговоров."""
    pool = opts['pool'][mode]
    return {'--shared-expert-arena': opts['arena'], '--pool-cores': ','.join(map(str, pool)),
            '--pool-workers': len(pool), '--conversation-cache-mib': opts['conversation_cache_mib']}


def instance_config(cfg, mode, opts, parallel):
    """config.json инстанса с правками двойного профиля → (cfg, правки аргументов).
    Те же флаги правятся и в user_args, если они там есть (Control кладёт user_args поверх args)."""
    out, changes = dict(cfg), dual_changes(mode, opts)
    user = [str(a) for a in cfg.get('user_args') or []]
    synced = {f: v for f, v in changes.items() if f in user}
    out['args'], diff = rv.apply_args([str(a) for a in cfg.get('args') or []], changes)
    if synced:
        out['user_args'], user_diff = rv.apply_args(user, synced)
        known = {d['flag'] for d in diff}
        diff += [d for d in user_diff if d['flag'] not in known]
    out['parallel'] = parallel
    return out, diff


def dual_applied(cfg, mode, opts):
    """Каждая правка двойного профиля стоит в config.json инстанса (args или user_args) с нужным значением."""
    args = [str(a) for a in (cfg.get('args') or []) + (cfg.get('user_args') or [])]
    want = dual_changes(mode, opts)
    got = {flag: args[i + 1] for i, flag in enumerate(args[:-1]) if flag in want}
    return {flag: got.get(flag) == value for flag, value in want.items()}


def check_pools(args, opts):
    """Половины пула вместе равны пулу профиля; иначе отказ до запуска (SystemExit)."""
    control = sorted(int(x) for x in args[args.index('--pool-cores') + 1].split(','))
    a, c = sorted(opts['pool'][A]), sorted(opts['pool'][C])
    if sorted(a + c) != control:
        raise SystemExit(f'pool halves must split the profile pool {control}; got {a} and {c}')


def pool_indices(mode, opts, cpus=None):
    """Половина пула инстанса — индексы ядер в cpuset контейнера (так их ждут телеметрия и Session)."""
    cpus = rm.cpus() if cpus is None else cpus
    return [cpus.index(c) for c in opts['pool'][mode]]


def configs_from(base, variants, opts, parallel):
    """config.json обоих инстансов из базового (проверок файлов нет — годится и для --diff на любой машине):
    {режим: (cfg, описание варианта, правки двойного профиля)}."""
    out = {}
    for m in MODES:
        patched, engine_diff = rv.engine_of(base, variants[m], base)
        cfg, description = rv.apply_variant(patched, variants[m], engine_diff)
        check_pools([str(a) for a in cfg['args']], opts)        # здесь ещё пул профиля — половины сверяются с ним
        cfg, changes = instance_config(cfg, m, opts, parallel)
        out[m] = (cfg, description, changes)
    return out


def diff_report(prepared, opts):
    """Строки --diff: правки обоих инстансов относительно базового config.json."""
    lines = [f'dual profile: parallel {opts["parallel"]}, arena {opts["arena"]}, conversation cache '
             f'{opts["conversation_cache_mib"]} MiB, memory max {opts["memory_max"][A]} / {opts["memory_max"][C]} '
             f'(arena creator {opts["memory_max_creator"]})']
    for m in MODES:
        cfg, description, changes = prepared[m]
        lines.append(f'instance {m} — {description["id"]}: {description["hypothesis"]}')
        lines += [f'  variant  {d["flag"]}: {d["old"]} -> {d["new"]}' for d in description['args']]
        lines += [f'  variant  env {d["name"]}: {d["old"]} -> {d["new"]}' for d in description['env']]
        lines += [f'  dual     {d["flag"]}: {d["old"]} -> {d["new"]}' for d in changes]
    return '\n'.join(lines)


# ---------- память

def read_memory_stat(path):
    """memory.stat cgroup → {ключ: ГиБ (2 знака)}; файла нет — {}."""
    if not path.exists():
        return {}
    out = {}
    for line in path.read_text().splitlines():
        key, _, value = line.partition(' ')
        if key in STAT_KEYS:
            out[key] = round(int(value) / 2 ** 30, 2)
    return out


def read_meminfo(path=Path('/proc/meminfo')):
    """/proc/meminfo контейнера (lxcfs) → {MemTotal, MemAvailable, …} в МиБ; файла нет — {}."""
    if not path.exists():
        return {}
    out = {}
    for line in path.read_text().splitlines():
        key, _, value = line.partition(':')
        if key in MEMINFO_KEYS:
            out[key] = int(value.split()[0]) // 1024
    return out


def disk_read_bytes(path=Path('/sys/fs/cgroup/io.stat')):
    """Прочитано с диска контейнером с его старта (байты, сумма rbytes cgroup io.stat); файла нет — None."""
    try:
        return sum(int(f.split('=')[1]) for line in path.read_text().splitlines() for f in line.split()[1:]
                   if f.startswith('rbytes='))
    except (OSError, ValueError, IndexError):
        return None


def unit_dir(name):
    """Каталог cgroup юнита (systemctl ControlGroup); юнита нет — None."""
    cg = subprocess.run(['systemctl', 'show', '-p', 'ControlGroup', '--value', name],
                        capture_output=True, text=True, timeout=12).stdout.strip()
    return Path('/sys/fs/cgroup' + cg) if cg else None


def unit_memory(name):
    """Память юнита: лимиты (cgroup и как их видит systemd), current / peak, memory.stat, события (oom_kill).
    Юнита нет — None."""
    d = unit_dir(name)
    if d is None:
        return None

    def read(file):
        p = d / file
        return p.read_text().strip() if p.exists() else None

    def gib(file):
        raw = read(file)
        return round(int(raw) / 2 ** 30, 2) if raw is not None and raw.isdigit() else None

    events = {}
    for line in (read('memory.events') or '').splitlines():
        key, _, value = line.partition(' ')
        events[key] = int(value)
    props = subprocess.run(['systemctl', 'show', '-p', 'MemoryMax', '-p', 'MemorySwapMax', name],
                           capture_output=True, text=True, timeout=12).stdout
    return {'cgroup': str(d), 'memory_max': read('memory.max'), 'memory_swap_max': read('memory.swap.max'),
            'systemd': dict(line.split('=', 1) for line in props.splitlines() if '=' in line),
            'current_gib': gib('memory.current'), 'peak_gib': gib('memory.peak'),
            'swap_current_gib': gib('memory.swap.current'), 'stat_gib': read_memory_stat(d / 'memory.stat'),
            'events': events}


def memory_facts(units, arena):
    """Память обоих юнитов, контейнера и файла арены в данный момент."""
    out = {'container': read_memory_stat(Path('/sys/fs/cgroup/memory.stat')), 'meminfo_mib': read_meminfo(),
           'units': {m: unit_memory(u) for m, u in units.items()}}
    try:
        usage = shutil.disk_usage('/dev/shm')
        out['dev_shm'] = {'total_gib': round(usage.total / 2 ** 30, 2), 'used_gib': round(usage.used / 2 ** 30, 2)}
    except OSError as exc:
        out['dev_shm'] = {'error': repr(exc)}
    out['arena_gib'] = round(arena.stat().st_size / 2 ** 30, 2) if arena.exists() else None
    return out


def limit_errors(memory, memory_max):
    """Расхождения фактического лимита юнита с заданным (systemd мог не суметь выставить предел в контейнере)."""
    if memory is None:
        return ['unit cgroup not found']
    want, got = size_bytes(memory_max), memory.get('memory_max')
    out = []
    if want is None:
        if got not in (None, 'max'):
            out.append(f'memory.max {got}, expected unlimited')
    elif got != str(int(want)):
        out.append(f'memory.max {got}, expected {int(want)} ({memory_max})')
    if memory.get('memory_swap_max') != '0':
        out.append(f'memory.swap.max {memory.get("memory_swap_max")}, expected 0')
    return out


def arena_verdict(memory, mode, private_gib=PRIVATE_GIB):
    """Инстанс разделил арену? По памяти его юнита: не разделивший строит свою — анонимной памяти одной ≈88 ГиБ."""
    unit = (memory.get('units') or {}).get(mode) or {}
    stat = unit.get('stat_gib') or {}
    return {'anon_gib': stat.get('anon'), 'shmem_gib': stat.get('shmem'), 'current_gib': unit.get('current_gib'),
            'arena_gib': memory.get('arena_gib'), 'oom_kill': (unit.get('events') or {}).get('oom_kill'),
            'shared': stat.get('anon') is not None and stat['anon'] < private_gib and bool(memory.get('arena_gib'))}


def remove_arena(arena):
    """Удаляет файл арены (tmpfs — это RAM) и возвращает факт; не обычный файл — не трогает."""
    if not arena.exists():
        return {'path': str(arena), 'existed': False}
    if not arena.is_file() or arena.is_symlink():
        return {'path': str(arena), 'existed': True, 'removed': False, 'why': 'not a regular file'}
    size = arena.stat().st_size
    arena.unlink()
    return {'path': str(arena), 'bytes': size, 'existed': True, 'removed': not arena.exists()}


# ---------- защита второго инстанса и одновременные пакеты

def stop_units(units):
    """Останавливает юниты обоих инстансов, не дожидаясь (systemctl stop --no-block)."""
    for name in units:
        subprocess.run(['systemctl', 'stop', '--no-block', name], timeout=12, check=False)


class MateGuard(threading.Thread):
    """Защита карт второго инстанса по выборкам того же монитора (второй nvidia-smi растянул бы период опроса
    и сорвал правило 80 % покрытия): температура, Power Limit, чужой процесс. Сработала своя проверка или защита
    монитора — останавливаются оба юнита."""

    def __init__(self, monitor, stop_event, units, uuids, own):
        super().__init__(daemon=True)
        self.monitor, self.stop_event, self.units, self.uuids, self.own = monitor, stop_event, units, uuids, own
        self.guard, self.n = None, 0

    def check(self, s):
        """Причина остановки или None — как Monitor.check, для карт второго инстанса."""
        for u in self.uuids:
            r = s.get(u)
            if r is None:
                return f'GPU_SET slot {rm.SLOT_OF[u]} missing'
            if float(r['core_c']) >= rm.STOP_C:
                return f'CORE {float(r["core_c"])} C >= {rm.STOP_C} on slot {rm.SLOT_OF[u]}'
            if float(r['limit_w']) != rm.LIMIT[rm.SLOT_OF[u]]:
                return f'POWER_LIMIT slot {rm.SLOT_OF[u]}: {r["limit_w"]} (expected {rm.LIMIT[rm.SLOT_OF[u]]})'
        if self.n % 20 == 0:                                        # раз в ≈10 с, как в мониторе
            for row in rm.apps():
                if row[0].strip() not in self.uuids:
                    continue
                try:
                    location = Path('/proc', row[1].strip(), 'cgroup').read_text()
                except OSError:
                    return f'FOREIGN_PROCESS {row} (pid outside this container)'
                if self.own not in location:
                    return f'FOREIGN_PROCESS {row}'
        return None

    def run(self):
        while not self.stop_event.wait(rm.SAMPLE_S):
            if self.monitor.latest and self.guard is None:
                self.n += 1
                self.guard = self.check(self.monitor.latest)
                if self.guard is not None:
                    print('GUARD_STOP ' + self.guard, flush=True)
                    break
        if self.guard is None and self.monitor.guard is not None:
            self.guard = 'monitor guard on the first instance: ' + self.monitor.guard   # RAM, набор карт — общие
        if self.guard is not None:
            stop_units(self.units)


def start_watchdog(seconds, units, stop_event, state):
    """Таймер останова обоих юнитов, если пакет идёт дольше seconds (обмен с диском вместо decode)."""
    def fire():
        state['fired'] = f'BATCH_WALL > {seconds} s'
        print('GUARD_STOP ' + state['fired'], flush=True)
        stop_units(units)
        stop_event.set()
    timer = threading.Timer(seconds, fire)
    timer.daemon = True
    timer.start()
    return timer


def answer_map(rows):
    """{номер варианта: [sha256 ответа, действительность]} — ответы инстанса за пакет."""
    return {r.get('variant'): [r.get('answer_sha256'), bool(r.get('valid'))] for r in rows or []}


def lockstep(ctxs, case, rep, numbers, cools):
    """Пакет на каждом инстансе одновременно (общий барьер перед запросами каждого).
    Возвращает ({режим: строка пакета}, {режим: ошибка инстанса}, {режим: ответы варианта})."""
    tasks = {m: [(v,) + tuple(rm.load_task(case, v)) for v in numbers] for m in ctxs}
    gate = threading.Barrier(len(ctxs))
    done, errors, answers = {}, {}, {}

    def one(mode):
        try:
            gate.wait(timeout=60)
            rows, done[mode] = ctxs[mode].batch(case, rep, tasks[mode], cools[mode])
            answers[mode] = answer_map(rows)
        except Exception as exc:                                  # noqa: BLE001 - отказ инстанса записывается, второй идёт дальше
            errors[mode] = repr(exc)[:300]

    threads = [threading.Thread(target=one, args=(m,)) for m in ctxs]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return done, errors, answers


def combine(batches):
    """Пакеты инстансов вместе: время от первого старта до последнего конца, токены, ток/с, сдвиг стартов."""
    live = [b for b in batches.values() if b and b.get('t_start') is not None and b.get('t_end') is not None]
    if not live:
        return None
    t0, t1 = min(b['t_start'] for b in live), max(b['t_end'] for b in live)
    tokens = sum(b['output_tokens'] for b in live)
    return {'output_tokens': tokens, 'wall_s': round(t1 - t0, 3), 'start_skew_s': round(max(b['t_start'] for b in live) - t0, 3),
            'aggregate_output_tok_s': round(tokens / (t1 - t0), 2) if t1 > t0 else None,
            'sum_tok_s': round(sum(b['aggregate_output_tok_s'] for b in live if b['aggregate_output_tok_s'] is not None), 2)}


def short_batch(batch):
    return {k: batch.get(k) for k in ('t_start', 't_end', 'wall_s', 'output_tokens', 'prompt_tokens', 'aggregate_output_tok_s',
                                      'requests', 'valid', 'errors', 'variants')}


# ---------- этап

def server_start(mode, directory, config, n, memory_max):
    """Запуск Control, как run_golden.server_start_parallel, плюс потолок памяти юнита (MemoryMax) и запрет
    подкачки (MemorySwapMax=0): не разделивший арену инстанс убивается в своём юните."""
    call = ['systemd-run', '--unit=' + rm.unit(mode), '--collect',
            '-p', 'User=strata', '-p', 'Group=strata', '-p', 'LimitMEMLOCK=infinity',
            '-p', f'MemoryMax={memory_max}', '-p', 'MemorySwapMax=0',
            '-p', 'RuntimeMaxSec=43200', '-p', 'TimeoutStopSec=6',
            '-p', 'WorkingDirectory=' + str(rm.CONTROL),
            '-p', 'StandardOutput=append:' + str(directory / 'server.log'),
            '-p', 'StandardError=append:' + str(directory / 'server.log'),
            '-E', 'HOME=/opt/strata-0221', '-E', 'CUDA_DEVICE_ORDER=PCI_BUS_ID',
            str(rm.CONTROL / 'python/bin/python3.12'), '-m', 'serve.server', '--engine', 'strata',
            '--config', str(config), '--tokenizer', rm.TOKENIZER, '--host', '127.0.0.1',
            '--port', str(rm.PORT[mode]), '--parallel', str(n), '--lazy', '--offline', '--no-fit-max-tokens']
    subprocess.run(call, check=True, timeout=12)


def arena_lines(directory, limit=40):
    """Строки журналов инстанса об арене экспертов (что движок выбрал на самом деле)."""
    out = []
    for name in ('engine.log', 'server.log'):
        path = directory / name
        if path.exists():
            with path.open('rb') as f:
                text = f.read(2 << 20).decode('utf-8', 'replace')
            out += [line[:400] for line in text.splitlines() if ARENA_LINE.search(line)][:limit]
    return out


def wait_api(ctx, unit, info, t0, timeout=300):
    """Ждёт API инстанса (до timeout); юнит исчез (предел памяти, отказ запуска) — сразу ошибка с итогом юнита.
    Юнит проверяется раз в 5 с: каждый вызов systemctl — нагрузка на ядро harness."""
    for i in range(int(timeout / 0.5)):
        try:
            rm.fetch(ctx.port, '/v1/models', 2)
            info['api_up_s'] = round(time.monotonic() - t0, 2)
            return
        except (OSError, ValueError):
            pass
        if (i + 1) % 10 == 0 and not rm.unit_loaded(unit):
            break
        time.sleep(0.5)
    info['unit_result'] = subprocess.run(['systemctl', 'show', '-p', 'Result', '-p', 'ExecMainStatus', '-p', 'MemoryMax',
                                          '-p', 'MemorySwapMax', unit], capture_output=True, text=True, timeout=12).stdout
    raise RuntimeError(f'{ctx.label}: no model API in {round(time.monotonic() - t0)} s\n{info["unit_result"]}')


def start_instance(mode, stage, parent, initial, opts, variants, engine_diffs, prepared, units, arena, monitor, facts):
    """Запускает инстанс этапа и ждёт готовности; факты — в facts['engines'][mode]. Возвращает Session.
    Инстанс, не разделивший арену, — ошибка этапа: второй движок с своей ареной не запускается."""
    creator = not arena.exists()
    directory, config_path = rv.variant_make_profile(rg.BASE_PROFILE, variants[mode], engine_diffs[mode])(mode, initial)
    cfg, changes = instance_config(json.loads(config_path.read_text()), mode, opts, opts['parallel'])
    applied = dual_applied(cfg, mode, opts)
    if not all(applied.values()):
        raise RuntimeError(f'{mode}: dual profile not applied to config.json: {applied}')
    config_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2))   # тот же файл: владелец и права сохраняются
    (directory / 'dmon.txt').symlink_to(parent / 'dmon.txt')
    ctx = rg.Session(f'{stage}-{mode}', directory, rm.PORT[mode], opts['parallel'], [rm.UUID[s] for s in rm.SLOTS[mode]],
                     pool_indices(mode, opts), monitor, {initial[u]['index']: u for u in initial}, opts['cool_max_s'])
    limit = opts['memory_max_creator'] if creator else opts['memory_max'][mode]
    info = facts['engines'][mode] = {'directory': str(directory), 'variant': prepared[mode][1], 'args': cfg['args'],
                                     'env': cfg.get('env'), 'dual_changes': changes, 'arena_creator': creator,
                                     'memory_max': limit}
    t0 = time.monotonic()
    server_start(mode, directory, config_path, opts['parallel'], limit)
    wait_api(ctx, units[mode], info, t0)
    row, reply = rg.ask_request(ctx.port, [dict(role='user', content='Reply exactly PONG.')], 32, False)
    rm.record(ctx.measure, dict(row, case='warmup', rep=-1, scenario='warmup'))
    if 'PONG' not in reply.upper():
        raise RuntimeError(f'{ctx.label}: warmup incorrect: {reply!r}')
    health = rm.fetch(ctx.port, '/health')
    (directory / 'health-after-load.json').write_text(json.dumps(health, ensure_ascii=False, indent=2))
    load_lines, ctx.offset = rm.engine_delta(directory / 'engine.log', 0)
    info.update(warmup_ttft_s=row['ttft'], cold_start_s=row['t_end'], max_context=health.get('max_context'),
                suspicious=load_lines['suspicious'],
                load_lines=[line for line in load_lines['lines'] if any(k in line for k in rm.LOAD_KEYS)],
                arena_lines=arena_lines(directory), effective_argv=rg.started_line(directory),
                engine_flag_changes=rg.flag_changes(cfg['args'], rg.started_line(directory) or ''),
                memory_limit=unit_memory(units[mode]))
    print(f'{ctx.label} ready api_up={info["api_up_s"]} s cold_start={row["t_end"]} s', flush=True)
    bad = limit_errors(info['memory_limit'], limit)
    if bad:
        raise RuntimeError(f'{ctx.label}: memory limit not applied: {bad}')
    if load_lines['suspicious']:
        raise RuntimeError('suspicious engine log: ' + load_lines['suspicious'][0])
    memory = memory_facts(units, arena)
    info['arena'] = arena_verdict(memory, mode)
    print(f'ARENA {ctx.label} creator={creator} {info["arena"]}', flush=True)
    if not info['arena']['shared']:
        raise RuntimeError(f'{ctx.label}: expert arena is not shared (anon {info["arena"]["anon_gib"]} GiB, '
                           f'arena file {memory["arena_gib"]} GiB)')
    return ctx


def run_stage(stage, out, opts, variants, engine_diffs, prepared):
    """Один этап: инстансы запускаются по очереди (первый создаёт файл арены), пакеты — одновременно.
    Любой исход — движки остановлены. Возвращает словарь этапа (также <каталог>/<этап>.json)."""
    modes = STAGE_MODES[stage]
    arena = Path(opts['arena'])
    units = {m: rm.unit(m) + '.service' for m in MODES}
    uuids = {m: [rm.UUID[s] for s in rm.SLOTS[m]] for m in MODES}
    all_uuids = uuids[A] + uuids[C]
    facts = {'stage': stage, 'instances': list(modes), 'started': datetime.now().astimezone().isoformat(),
             'case': opts['case'], 'parallel': opts['parallel'], 'arena': str(arena), 'arena_existed': arena.exists(),
             'memory': {}, 'engines': {}, 'batches': [], 'complete': False}
    present = set(rm.sample())
    waited = rm.wait_free(all_uuids)
    facts['wait_free'] = waited
    if not waited['reached']:
        raise RuntimeError(f'cards did not become free in {waited["timeout_s"]} s: {waited["final"]}')
    initial = rm.precondition(A, present)
    rm.precondition(C, present)
    if arena.exists() and not (arena.is_file() and not arena.is_symlink()):
        raise RuntimeError(f'{arena} is not a regular file')
    if not arena.exists() and shutil.disk_usage('/dev/shm').free < ARENA_MIN_FREE_GIB * 2 ** 30:
        raise RuntimeError(f'less than {ARENA_MIN_FREE_GIB} GiB free in /dev/shm for the expert arena')
    facts['replays_before'] = {u: v for u, v in rm.replays().items() if u in all_uuids}
    facts['cold_start'] = rm.prepare_cold_cache(prepared[modes[0]][0]['args'], opts['cold_cache'])
    directory = out / stage
    rm.OUT = directory
    directory.mkdir()
    stop_event = threading.Event()
    monitor = mate = dmon = dmon_log = None
    ctxs, watch = {}, {}
    try:
        dmon_log = (directory / 'dmon.txt').open('w')
        dmon = subprocess.Popen(['taskset', '-c', '50', 'nvidia-smi', 'dmon', '-s', 'pucvmet', '-d', '1', '-o', 'DT'],
                                stdout=dmon_log, stderr=subprocess.STDOUT)
        rm.T0 = time.monotonic()
        monitor = rm.Monitor(directory, A, present, stop_event)      # карты инстанса A, набор карт и RAM — общий монтор
        mate = MateGuard(monitor, stop_event, list(units.values()), uuids[C], units[C])
        monitor.thread.start()
        mate.start()
        for m in modes:
            ctxs[m] = start_instance(m, stage, directory, initial, opts, variants, engine_diffs, prepared, units, arena,
                                     monitor, facts)
        for rep in range(1, opts['batches'] + 1):
            numbers = rg.batch_variants(opts['parallel'], rep)
            if not all(rm.variant_exists(opts['case'], v) for v in numbers):
                print(f'SKIP {stage} r{rep}: no fixtures v{numbers}', flush=True)
                continue
            facts['memory'][f'before-r{rep}'] = memory_facts(units, arena)
            cools = {m: ctx.cooldown() for m, ctx in ctxs.items()}
            if stop_event.is_set() or monitor.guard or mate.guard:
                raise RuntimeError(f'guard: {monitor.guard or mate.guard}')
            read = disk_read_bytes()
            timer = start_watchdog(opts['max_batch_s'], list(units.values()), stop_event, watch)
            try:
                results, errors, answers = lockstep(ctxs, opts['case'], rep, numbers, cools)
            finally:
                timer.cancel()
            reason = monitor.guard or mate.guard or watch.get('fired')
            if reason or stop_event.is_set():                      # защита общая: сработала — этап закончен
                raise RuntimeError(f'guard: {reason or "stop event"}')
            facts['batches'].append({'rep': rep, 'variants': numbers, 'cooldown_wait_s': {m: c['wait_s'] for m, c in cools.items()},
                                     'instances': {m: short_batch(b) for m, b in results.items()}, 'combined': combine(results),
                                     'errors': errors, 'answers': answers})
            after = disk_read_bytes()
            facts['batches'][-1]['disk_read_mib'] = round((after - read) / 2 ** 20, 1) if read is not None and after is not None else None
            facts['memory'][f'after-r{rep}'] = memory_facts(units, arena)
    except KeyboardInterrupt:
        facts['error'] = facts['interrupted'] = 'interrupted by signal'
        print(f'STAGE_INTERRUPTED {stage}', flush=True)
    except Exception as exc:                                      # noqa: BLE001 - причина в итогах этапа
        facts['error'] = repr(exc)
        print(f'STAGE_ERROR {stage} {exc!r}', flush=True)
    finally:
        stop_event.set()
        stopped = {m: rm.stop_unit(u) for m, u in units.items()}
        if monitor is not None:
            monitor.thread.join(timeout=20)
        if mate is not None:
            mate.join(timeout=15)
        if dmon is not None:
            dmon.terminate()
            dmon.wait(timeout=10)
        if dmon_log is not None:
            dmon_log.close()
        facts['engine_stop'] = stopped
        if 'still_running' in stopped.values():
            facts['error'] = facts.get('error') or f'engine unit still running after SIGKILL: {stopped}'
        for m, ctx in ctxs.items():                                # и после сбоя: что инстанс успел показать
            try:
                facts['engines'][m]['requests'] = rg.request_stats(rg.valid(rg.read_rows(ctx.measure)))
                facts['engines'][m]['log_notes'] = rg.session_notes(ctx.directory)
            except Exception as exc:                              # noqa: BLE001
                facts['engines'][m]['requests_error'] = repr(exc)
        time.sleep(3)
        try:
            final = rm.sample()
            facts['after'] = {'gpu': {u: {'core_c': final[u]['core_c'], 'mem_used_mib': final[u]['mem_used_mib']}
                                      for u in all_uuids},
                              'replays': {u: v for u, v in rm.replays().items() if u in all_uuids},
                              'ram_avail_mib': rm.ram_mib()}
            facts['replays_delta'] = rm.replay_delta(facts['replays_before'], facts['after']['replays'])
        except Exception as exc:                                  # noqa: BLE001
            facts['after'] = {'error': repr(exc)}
        facts['memory']['after-stop'] = memory_facts(units, arena)
        facts.update(telemetry_errors=monitor.errors if monitor else None,
                     guard=(monitor.guard if monitor else None) or (mate.guard if mate else None) or watch.get('fired'),
                     finished=datetime.now().astimezone().isoformat())
        facts['complete'] = 'error' not in facts
        rm.write_json(directory / f'{stage}.json', facts)
    return facts


def stop_reason(facts):
    """None — к следующему этапу; иначе причина останова (сбой, защита или прерванный этап)."""
    stage = facts['stage']
    if facts.get('interrupted'):
        return f'{stage}: interrupted by signal'
    if facts.get('guard'):
        return f'{stage}: guard {facts["guard"]}'
    if facts.get('error'):
        return f'{stage}: {facts["error"]}'
    return None if facts.get('complete') else f'{stage}: incomplete'


# ---------- сводка

def throughput(facts, mode):
    """Суммарный вывод инстанса за этап: токены / сумма времени его пакетов, ток/с (None — пакетов нет)."""
    live = [b['instances'][mode] for b in (facts or {}).get('batches', [])
            if mode in b.get('instances', {}) and b['instances'][mode].get('wall_s')]
    tokens, wall = sum(b['output_tokens'] for b in live), sum(b['wall_s'] for b in live)
    return round(tokens / wall, 2) if wall else None


def answer_agreement(solo, dual, mode):
    """Ответы инстанса в dual против соло (тот же повтор и вариант): {identical, compared}."""
    same = total = 0
    for d in (dual or {}).get('batches', []):
        s = next((b for b in (solo or {}).get('batches', []) if b['rep'] == d['rep']), None)
        for v in d.get('variants', []):
            a = ((d.get('answers') or {}).get(mode) or {}).get(v)
            b = ((s.get('answers') or {}).get(mode) or {}).get(v) if s else None
            if a and b and a[0] and b[0]:
                total += 1
                same += a[0] == b[0]
    return {'identical': same, 'compared': total}


def compare_stages(stages):
    """dual против соло по каждому инстансу (скорость, совпадение ответов) и вместе (сумма выводов двух инстансов)."""
    dual = stages.get('dual')
    if not dual:
        return None
    out = {}
    for m in MODES:
        solo = stages.get(f'solo-{m}')
        s, d = throughput(solo, m) if solo else None, throughput(dual, m)
        out[m] = {'solo_tok_s': s, 'dual_tok_s': d, 'ratio': round(d / s, 3) if s and d else None,
                  'answers': answer_agreement(solo, dual, m)}
    if all(out[m]['solo_tok_s'] and out[m]['dual_tok_s'] for m in MODES):
        s, d = (sum(out[m][k] for m in MODES) for k in ('solo_tok_s', 'dual_tok_s'))
        out['total'] = {'solo_tok_s': round(s, 2), 'dual_tok_s': round(d, 2), 'ratio': round(d / s, 3)}
    return out


def report(summary, stages):
    """Markdown-отчёт опыта: пакеты и память по этапам, dual против соло."""
    o = summary['options']
    lines = ['# A + C одновременно — опыт (направление 31 этапа 4)', '',
             f'Окно {o["case"]}, parallel {o["parallel"]} на инстанс, пакетов на этап: {o["batches"]}. '
             f'Арена: `{o["arena"]}`. Числа — разведка, не квалификация профиля.', '']
    for stage in STAGES:
        f = stages.get(stage)
        if not f:
            continue
        state = 'завершён' if f.get('complete') else 'ОСТАНОВЛЕН: ' + str(f.get('guard') or f.get('error'))
        lines += [f'## {stage} — {state}', '',
                  '| повтор | инстанс | ток/с пакета | время, с | токены | действит./ошибки | сдвиг стартов, с | чтение диска, МиБ |',
                  '|---|---|---|---|---|---|---|---|']
        for b in f.get('batches', []):
            for m, r in (b.get('instances') or {}).items():
                c = b.get('combined') or {}
                lines.append(f"| r{b['rep']} | {m} | {r['aggregate_output_tok_s']} | {r['wall_s']} | {r['output_tokens']} | "
                             f"{r['valid']}/{r['errors']} | {c.get('start_skew_s')} | {b.get('disk_read_mib')} |")
        lines += ['', '| момент | A: юнит всего / anon / shmem, ГиБ | C: то же | контейнер: anon / file / unevictable | '
                      'арена, ГиБ | доступно, МиБ |', '|---|---|---|---|---|---|']

        def unit_cell(memory, mode):
            unit = (memory.get('units') or {}).get(mode)
            if not unit:
                return '—'
            stat = unit.get('stat_gib') or {}
            return f"{unit.get('current_gib')} / {stat.get('anon')} / {stat.get('shmem')}"

        for label, memory in f.get('memory', {}).items():
            stat = memory.get('container') or {}
            lines.append(f"| {label} | {unit_cell(memory, A)} | {unit_cell(memory, C)} | {stat.get('anon')} / "
                         f"{stat.get('file')} / {stat.get('unevictable')} | {memory.get('arena_gib')} | "
                         f"{(memory.get('meminfo_mib') or {}).get('MemAvailable')} |")
        lines.append('')
    cmp_ = compare_stages(stages)
    if cmp_:
        lines += ['## dual против соло', '', '| инстанс | соло, ток/с | dual, ток/с | dual/соло | ответы с соло совпали/сравнены |',
                  '|---|---|---|---|---|']
        lines += [f"| {m} | {v['solo_tok_s']} | {v['dual_tok_s']} | {v['ratio']} | "
                  f"{v['answers']['identical']}/{v['answers']['compared']} |" if 'answers' in v
                  else f"| {m} | {v['solo_tok_s']} | {v['dual_tok_s']} | {v['ratio']} | — |" for m, v in cmp_.items()]
        lines.append('')
    return '\n'.join(lines)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    diff = '--diff' in argv
    positional, opts = parse_args([a for a in argv if a != '--diff'], diff)
    if opts['config']:
        rm.CONFIG = Path(opts['config'])
    if not rm.CONFIG.exists():
        raise SystemExit(f'base config.json not found: {rm.CONFIG} (--config=…)')
    base = json.loads(rm.CONFIG.read_text())
    variants = {A: rv.load_variant(positional[0]), C: rv.load_variant(positional[1])}
    if variants[A].get('engine') != variants[C].get('engine'):
        raise SystemExit('both instances must run the same engine build: engine sections of the two variant files differ')
    prepared = configs_from(base, variants, opts, opts['parallel'])
    if diff:
        print(diff_report(prepared, opts))
        return 0
    if subprocess.check_output(['hostname'], text=True).strip() != 'llm-test-128':
        raise SystemExit('Unexpected host')
    if set(rm.SLOTS[A]) & set(rm.SLOTS[C]) or any(m not in rm.SLOTS for m in MODES):
        raise SystemExit('the two instances must use different cards')
    out, fixtures = Path(positional[2]).resolve(), Path(positional[3]).resolve()
    if not fixtures.is_dir():
        raise SystemExit(f'Missing variants folder {fixtures}')
    cpus = rm.cpus()
    bad = [c for c in [*opts['pool'][A], *opts['pool'][C]] if c not in cpus]
    if bad:
        raise SystemExit(f'pool cores outside the container cpuset: {bad}')
    arena = Path(opts['arena'])
    if arena.exists():
        raise SystemExit(f'{arena} already exists ({arena.stat().st_size} bytes): remove the stale arena file first')
    rm.CASES, rm.VARIANTS = rg.CASES, fixtures
    rm.load_task, rm.variant_exists = rg.golden_tasks(rm.load_task, rm.variant_exists)
    rm.RAM_STOP_MIB, rm.COLD_CACHE = RAM_STOP_DUAL_MIB, opts['cold_cache']
    if rm.FEATURE == rm.BASE_FEATURE:
        rm.pick_feature()
    temp = rv.install_engine(variants[A])[1]
    engine_diffs = {m: prepared[m][1]['engine'] for m in MODES}           # правки посчитаны до подмены rm.HASH
    stages_list = [s for s in STAGES if s in positional[4].split(',')]     # порядок этапов — как в STAGES
    summary = {'profiles': {A: str(positional[0]), C: str(positional[1])},
               'profile_sha256': {A: rg.sha_file(positional[0]), C: rg.sha_file(positional[1])},
               'variants': {m: prepared[m][1] for m in MODES}, 'run_dir': out.name, 'cpuset': cpus,
               'started': datetime.now().astimezone().isoformat(),
               'harness_sha256': {'run_dual.py': rg.sha_file(__file__), 'run_golden.py': rg.sha_file(rg.__file__),
                                  'run_matrix.py': rg.sha_file(rm.__file__), 'run_variant.py': rg.sha_file(rv.__file__)},
               'options': opts, 'stages': {}, 'complete': False}
    stages, stop, created = {}, None, False
    try:
        with rg.lab_lock():
            out.mkdir(parents=True, exist_ok=False)
            created = True
            for stage in stages_list:
                try:
                    stages[stage] = run_stage(stage, out, opts, variants, engine_diffs, prepared)
                except KeyboardInterrupt:
                    stages[stage] = {'stage': stage, 'complete': False, 'interrupted': 'interrupted by signal'}
                    print('INTERRUPTED by signal', flush=True)
                except Exception as exc:                              # noqa: BLE001 - сбой до каталога этапа
                    stages[stage] = {'stage': stage, 'complete': False, 'error': repr(exc)}
                    print(f'STAGE_ERROR {stage} {exc!r}', flush=True)
                stop = stop_reason(stages[stage])
                if stop:
                    break
        summary['comparison'] = compare_stages(stages)
    except KeyboardInterrupt:
        summary['interrupted'] = True
        stop = stop or 'interrupted by signal'
        print('INTERRUPTED by signal', flush=True)
    except Exception as exc:                                      # noqa: BLE001 - причина в сводке
        summary['error'] = repr(exc)
        stop = stop or repr(exc)
        print(f'RUN_ERROR {exc!r}', flush=True)
    finally:
        if temp is not None:
            Path(temp).unlink(missing_ok=True)
        summary['arena_removal'] = remove_arena(arena)
    summary['stages'] = {s: {k: f.get(k) for k in ('complete', 'error', 'guard', 'interrupted', 'engine_stop',
                                                    'telemetry_errors', 'batches', 'memory', 'engines', 'wait_free',
                                                    'cold_start', 'arena_existed', 'after', 'replays_delta')}
                         for s, f in stages.items()}
    summary['stop'], summary['complete'] = stop, stop is None
    summary['finished'] = datetime.now().astimezone().isoformat()
    if created:                                     # чужой каталог не перезаписывается
        rm.write_json(out / 'dual-summary.json', summary)
        (out / 'dual-report.md').write_text(report(summary, stages) + '\n', encoding='utf-8')
    print(report(summary, stages), flush=True)
    print(('COMPLETE' if summary['complete'] else 'STOP ' + str(stop)) + f" stages={','.join(stages)}", flush=True)
    return 0 if summary['complete'] else 1


if __name__ == '__main__':
    sys.exit(main())
