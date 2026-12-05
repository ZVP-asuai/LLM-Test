#!/usr/bin/env python3
"""run_matrix.py — повторяемый baseline A / B / C на штатном драйвере (GPU LAB, этап 1).

Воспроизводит harness 03.12 (базовый профиль, способ запуска, набор заданий, защита) и добавляет:
- повторы со свежими вариантами промптов (переиспользование префикса = 0); повтор 0 — исходная фикстура;
- отдельную запись холодного старта (загрузка и первый запрос после запуска процесса);
- телеметрию 0.5 с: GPU, загрузка логических ядер, доступная RAM; PCIe rx/tx — nvidia-smi dmon (1 с);
- охлаждение перед каждым запросом: температура на входе, время ожидания, reached; не достигнута —
  запрос выполняется, но считается недействительным; три подряд — останов последовательности;
- останов: 68 C, RAM < 10 GiB, чужой процесс на картах режима, сбой движка, потеря телеметрии;
- сохранение после каждого запроса (measure.jsonl, session.json) и атомарную запись итогов.
Экземпляры никогда не перекрываются во времени. Карты закреплены по UUID.

    taskset -c 52 python3 run_matrix.py <каталог_результатов> <режимы через запятую> <каталог_вариантов> [повторов=5]
        [--cool-max-s=900] [--pl=1:300,5:320,6:320] [--cases=32k,128k,253k] [--top-up=3]
"""
import csv
import fcntl
import hashlib
import io
import json
import os
import re
import shutil
import signal
import statistics
import subprocess
import sys
import threading
import time
import urllib.request
from collections import Counter
from datetime import datetime
from pathlib import Path

LAB = Path('/var/lib/strata-data/ct128-lab-20261130')
QWEN = LAB / 'qwen-256k'
CONFIG = QWEN / 'final-qualified-20261130/config-tested.json'
FIXTURES = QWEN / 'integration-qualification/heldout'
CONTROL = LAB / 'engines/strata-control-0.1.70-linux-x86_64'
TOKENIZER = '/var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06/tokenizer'
HASH = 'b8f63e4dabc4b7e9266cbfb09d9f744da10722f636c03b4fdde8cbd8f059d2f2'
# Состав слотов с 2026-12-04 17:42 MSK: владелец поменял местами карты слотов 5 и 7 и перезагрузил HOST.
# Подтверждено по корневым портам: c0:03.1 → x16 с картой b7699725, 80:01.1 → x8 с картой aa42097d.
# Прогоны до замены снимались с другой картой в слоте 5 (GPU-aa42097d, линия x8) — её UUID записан в их session.json.
UUID = {1: 'GPU-c09aac19-fd84-407a-8c4c-064b2b6eb6f2',
        5: 'GPU-b7699725-1a85-e056-dfc3-74c6495187b6',
        6: 'GPU-367a0837-21e4-64b8-d522-5cc3cf7297b2'}
SLOT_OF = {v: k for k, v in UUID.items()}
# 2026-12-05, два перезапуска HOST владельцем: 08:36 — карта слота 7 исчезла из HOST, RTX 3090 получила освободившуюся
# шину 81:00.0 (прогоны 08:36–12:18, пакет b, записали в телеметрии этот адрес); 12:18 — в слот 7 установлена RTX 5060 Ti
# (шина 81:00.0), RTX 3090 вернулась на 82:00.0 — как до 05.12. Minor /dev/nvidiaN после каждой загрузки HOST смещаются.
BUS = {1: '0000:82:00.0', 5: '0000:C1:00.0', 6: '0000:01:00.0'}   # слот ↔ PCI-адрес стенда сейчас
LIMIT = {1: 300, 5: 320, 6: 320}      # ожидаемый Power Limit — предусловие, переопределяется --pl
FOREIGN = {'GPU-ffc92dbe-93ef-514a-7efe-f0330334c81f'}   # слот 7 (CT127): RTX 5060 Ti с 05.12 12:18; CT128 не передаётся, видимой быть не должна
# Official matrix: A=3090/slot 1, B=3080/slot 5, C=3080 pair/slots 5+6. Slot 6 has no standalone mode.
SLOTS = {'3090': (1,), '3080s5': (5,), 'pair': (5, 6)}
PORT = {'3090': 18201, '3080s5': 18205, 'pair': 18207}
PREFIX = 'ct128-gpulab-'
CASES = ('32k', '128k', '253k')
CONTEXT, OUT_CAP = 262144, 2048      # окно модели и бюджет вывода (рассуждение + ответ)
COOL_C = 50.0                        # цель охлаждения перед каждым запросом
COOL_MAX_S = 900.0                   # дольше — запрос выполняется, но недействителен
COOL_FAILS = 3                       # недостигнутых охлаждения подряд — останов последовательности
IDLE_C, IDLE_MIB = 50.0, 64.0        # предусловие старта режима
STOP_C = 68.0                        # защитный останов
RAM_STOP_MIB, RAM_START_MIB = 10240, 16384
COVERAGE_MIN = 80.0                  # % телеметрии в окне запроса, ниже — недействительно
SAMPLE_S = 0.5
BASE_HEADER = ['index', 'uuid', 'bus', 'core_c', 'mem_used_mib', 'power_w', 'limit_w', 'util_pct',
               'sm_mhz', 'throttle', 'gen', 'width']
HEADER = tuple(BASE_HEADER)
BASE_FEATURE = ('index,uuid,pci.bus_id,temperature.gpu,memory.used,power.draw,power.limit,utilization.gpu,'
                'clocks.current.graphics,clocks_throttle_reasons.active,pcie.link.gen.current,'
                'pcie.link.width.current')
EXTRA_FEATURE = 'fan.speed,clocks.current.memory,temperature.memory'   # добавляются, если карты их отдают
EXTRA_HEADER = ('fan_pct', 'mem_mhz', 'mem_c')
FEATURE = BASE_FEATURE
SENSORS_UNAVAILABLE = ['hotspot', 'memory_junction']   # этими картами не отдаются
PROMPT_RE = re.compile(r'prompt (\d+) tokens = (\d+) reused \+ (\d+) read in (\d+) ms \(([\d.]+) tok/s\), '
                       r'(\d+) generated in (\d+) ms \(([\d.]+) tok/s\), drafts accepted (\d+) of (\d+)')
HIT_RE = re.compile(r'decode expert cache hit rate: ([\d.]+)% \((\d+) hits / (\d+) lookups\)')
KV_RE = re.compile(r'KV streaming: ([\d.]+)% of (\d+) block reads hit VRAM, ([\d.]+) MiB read from RAM')
SUSPICIOUS = re.compile(r'CUDA error|Xid|unspecified launch failure|out of memory|illegal memory access', re.I)
LOAD_KEYS = ('loaded', 'GiB', 'expert cache', 'PCIe probe', 'pool workers', 'VRAM free', 'window warm-up',
             'session is up', 'split', 'layers', 'GPU ', 'layer')

T0 = time.monotonic()


def unit(mode):
    return PREFIX + mode


def command(*args, timeout=15):
    return subprocess.check_output(args, timeout=timeout, text=True)


def fnum(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def pick_feature():
    """Пробует расширенный набор полей; датчики, которых карты не отдают, отбрасываются и
    попадают в отчёт как NOT AVAILABLE (SENSORS_UNAVAILABLE)."""
    global FEATURE, HEADER
    try:
        raw = command('nvidia-smi', '--query-gpu=' + BASE_FEATURE + ',' + EXTRA_FEATURE, '--format=csv,noheader,nounits', timeout=20)
        rows = [r for r in csv.reader(io.StringIO(raw)) if r]
        if rows and all(len(r) == len(BASE_HEADER) + len(EXTRA_HEADER) for r in rows):
            keep = [i for i in range(len(EXTRA_HEADER)) if any(fnum(r[len(BASE_HEADER) + i]) is not None for r in rows)]
            FEATURE = BASE_FEATURE + (',' + ','.join(EXTRA_FEATURE.split(',')[i] for i in keep) if keep else '')
            HEADER = tuple(BASE_HEADER) + tuple(EXTRA_HEADER[i] for i in keep)
            SENSORS_UNAVAILABLE.extend(EXTRA_HEADER[i] for i in range(len(EXTRA_HEADER)) if i not in keep)
            return
    except Exception as exc:
        print(f'FEATURE_WARN {exc!r}', flush=True)
    FEATURE, HEADER = BASE_FEATURE, tuple(BASE_HEADER)
    SENSORS_UNAVAILABLE.extend(EXTRA_HEADER)


def sample():
    raw = command('nvidia-smi', '--query-gpu=' + FEATURE, '--format=csv,noheader,nounits')
    rows = {}
    for r in csv.reader(io.StringIO(raw)):
        if len(r) != len(HEADER):
            raise RuntimeError('unexpected nvidia-smi row: %r' % (r,))
        rows[r[1].strip()] = dict(zip(HEADER, [v.strip() for v in r]))
    return rows


def apps():
    raw = command('nvidia-smi', '--query-compute-apps=gpu_uuid,pid,process_name,used_memory',
                  '--format=csv,noheader,nounits')
    return [r for r in csv.reader(io.StringIO(raw)) if len(r) >= 4]


def parse_replays(text):
    """UUID → 'Replays Since Reset' из вывода nvidia-smi -q."""
    out, uuid = {}, None
    for line in text.splitlines():
        m = re.search(r'GPU UUID\s*:\s*(\S+)', line)
        if m:
            uuid = m.group(1)
        m = re.search(r'Replays Since Reset\s*:\s*(\d+)', line)
        if m and uuid:
            out[uuid] = int(m.group(1))
    return out


def replays():
    return parse_replays(command('nvidia-smi', '-q', timeout=60))


def replay_delta(before, after):
    """Изменение счётчика относительно исходного значения; None — счётчик недоступен."""
    return {u: (after[u] - before[u]) if u in before and before[u] is not None and after[u] is not None else None
            for u in after}


def ram_mib():
    for line in Path('/proc/meminfo').read_text().splitlines():
        if line.startswith('MemAvailable:'):
            return int(line.split()[1]) // 1024


def kmd_version():
    """Версия модуля ядра NVIDIA, с которой фактически работают запросы (или None)."""
    try:
        return re.search(r'(\d+\.\d+\.\d+)', Path('/proc/driver/nvidia/version').read_text()).group(1)
    except (OSError, AttributeError):
        return None


def cpus():
    out = []
    for part in Path('/sys/fs/cgroup/cpuset.cpus.effective').read_text().strip().split(','):
        a, _, b = part.partition('-')
        out.extend(range(int(a), int(b or a) + 1))
    return sorted(out)


def cpu_stat():
    out = {}
    for line in Path('/proc/stat').read_text().splitlines():
        if line.startswith('cpu') and line[3].isdigit():
            f = line.split()
            out[int(f[0][3:])] = (sum(map(int, f[1:])), int(f[4]) + int(f[5]))   # всё, idle+iowait
    return out


def cpu_busy(cpus_, prev, cur):
    out = []
    for c in cpus_:
        if c not in prev or c not in cur:
            out.append(None)
            continue
        dt, di = cur[c][0] - prev[c][0], cur[c][1] - prev[c][1]
        out.append(round(100.0 * max(0, dt - di) / dt, 1) if dt > 0 else None)
    return out


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def fetch(port, path, timeout=7):
    with urllib.request.urlopen(f'http://127.0.0.1:{port}' + path, timeout=timeout) as response:
        return json.load(response)


def record(path, row):
    """Дописывает строку и сбрасывает на диск: результат переживает остановку контейнера."""
    with path.open('a') as file:
        file.write(json.dumps(row, ensure_ascii=False) + '\n')
        file.flush()
        os.fsync(file.fileno())


def write_json(path, obj):
    """Атомарная запись: tmp + rename, читатель никогда не видит половину файла."""
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')
    os.replace(tmp, path)


class Monitor:
    """Телеметрия 0.5 с и защита в отдельном потоке; при срабатывании сам останавливает движок."""

    def __init__(self, directory, mode, present, stop_event):
        self.directory, self.mode, self.stop_event = directory, mode, stop_event
        self.unit_name = unit(mode) + '.service'
        self.mine = [UUID[s] for s in SLOTS[mode]]
        self.expected = set(present)                      # набор карт на старте: исчезла или появилась — GPU_SET
        self.limit = {UUID[s]: LIMIT[s] for s in SLOTS[mode]}
        self.cpus = cpus()
        self.file = (directory / 'telemetry.jsonl').open('w')
        self.samples = []
        self.latest = {}
        self.guard = None
        self.errors = 0
        self.foreign_other = []                           # процессы на картах, не занятых режимом (только фиксация)
        self.thread = threading.Thread(target=self.loop, daemon=True)

    def period(self):
        if len(self.samples) < 2:
            return SAMPLE_S
        return statistics.median(b['t'] - a['t'] for a, b in zip(self.samples, self.samples[1:]))

    def loop(self):
        n, prev = 0, cpu_stat()
        while not self.stop_event.is_set():
            try:
                s = sample()
            except Exception as exc:
                self.errors += 1
                print(f'TELEMETRY_WARN {exc!r}', flush=True)
                self.stop_event.wait(SAMPLE_S)
                continue
            now, wall, cur = time.monotonic(), time.time(), cpu_stat()
            row = {'t': round(now - T0, 2), 'wall': round(wall, 3), 'gpu': s,
                   'cpu_busy_pct': cpu_busy(self.cpus, prev, cur), 'ram_avail_mib': ram_mib()}
            prev = cur
            self.samples.append(row)
            self.file.write(json.dumps(row) + '\n')
            self.latest = s
            if self.guard is None:
                self.guard = self.check(s, row['ram_avail_mib'], n)
                if self.guard is not None:
                    print('GUARD_STOP ' + self.guard, flush=True)
                    subprocess.run(['systemctl', 'stop', self.unit_name], timeout=30, check=False)
                    self.stop_event.set()
                    break
            n += 1
            self.stop_event.wait(SAMPLE_S)
        self.file.flush()
        os.fsync(self.file.fileno())

    def check(self, s, ram, n):
        """Возвращает причину остановки или None. Карты режима — строго, чужие — только запись."""
        if set(s) != self.expected:
            return f'GPU_SET difference {sorted(set(s) ^ self.expected)}'
        if ram < RAM_STOP_MIB:
            return f'RAM_AVAILABLE {ram} MiB < {RAM_STOP_MIB}'
        for u in self.mine:
            r = s[u]
            if float(r['core_c']) >= STOP_C:
                return f'CORE {float(r["core_c"])} C >= {STOP_C} on slot {SLOT_OF[u]}'
            if float(r['limit_w']) != self.limit[u]:
                return f'POWER_LIMIT slot {SLOT_OF[u]}: {r["limit_w"]} (expected {self.limit[u]})'
        if n % 10 == 0:
            for row in apps():
                if row[0].strip() not in self.mine:
                    self.foreign_other.append({'uuid': row[0].strip(), 'pid': row[1].strip()})
                    continue
                try:
                    location = Path('/proc', row[1].strip(), 'cgroup').read_text()
                except OSError:
                    # движок режима живёт в этом контейнере; процесс с невидимым PID на нашей карте — чужой
                    return f'FOREIGN_PROCESS {row} (pid outside this container)'
                if self.unit_name not in location:
                    return f'FOREIGN_PROCESS {row}'
        return None


def gpu_stats(rows, uuid):
    g = [x['gpu'][uuid] for x in rows if uuid in x['gpu']]
    if not g:
        return {'samples': 0}
    out = {'samples': len(g), 'core_max_c': max(float(r['core_c']) for r in g),
           'power_max_w': max(float(r['power_w']) for r in g),
           'power_mean_w': round(statistics.mean(float(r['power_w']) for r in g), 2),
           'vram_max_mib': max(float(r['mem_used_mib']) for r in g),
           'util_mean_pct': round(statistics.mean(float(r['util_pct']) for r in g), 1),
           'sm_clock_min_mhz': min(float(r['sm_mhz']) for r in g),
           'sm_clock_max_mhz': max(float(r['sm_mhz']) for r in g),
           'links': dict(Counter(f"x{r['width']}g{r['gen']}" for r in g)),
           'throttle': dict(Counter(r['throttle'] for r in g))}
    for key, name in (('mem_c', 'mem_max_c'), ('fan_pct', 'fan_max_pct'), ('mem_mhz', 'mem_clock_min_mhz')):
        if key in g[0]:
            values = [fnum(r[key]) for r in g]
            values = [v for v in values if v is not None]
            if values:
                out[name] = max(values) if 'max' in name else min(values)
    return out


def window_stats(monitor, a, b, uuids, pool):
    rows = [x for x in monitor.samples if a <= x['t'] <= b]
    out = {'samples': len(rows), 'gpu': {u: gpu_stats(rows, u) for u in uuids}}
    if rows:
        period = monitor.period()
        out['coverage_pct'] = round(min(100.0, 100.0 * len(rows) * period / max(b - a, period)), 1)
        out['energy_j'] = {u: round(sum(float(r['gpu'][u]['power_w']) for r in rows if u in r['gpu']) * period, 0)
                           for u in uuids}
        per_core = []
        for i in range(len(monitor.cpus)):
            values = [x['cpu_busy_pct'][i] for x in rows if x['cpu_busy_pct'][i] is not None]
            per_core.append(round(statistics.mean(values), 1) if values else None)
        out['cpu_mean_per_core_pct'] = per_core
        mean_cpu = lambda idx: round(statistics.mean(x['cpu_busy_pct'][i] for x in rows for i in idx
                                                     if x['cpu_busy_pct'][i] is not None), 1)
        out['cpu_mean_pct'] = {'pool': mean_cpu(pool), 'cpu0': mean_cpu([monitor.cpus.index(0)]),
                               'cpu63': mean_cpu([monitor.cpus.index(63)])}
        out['ram_min_mib'] = min(x['ram_avail_mib'] for x in rows)
    return out


def make_profile(mode, s):
    cfg = json.loads(CONFIG.read_text())
    path = Path(cfg['exe'])
    with path.open('rb') as f:
        if hashlib.file_digest(f, 'sha256').hexdigest() != HASH:
            raise RuntimeError('Frozen Strata binary SHA mismatch')
    directory = OUT / mode
    directory.mkdir()
    shutil.chown(directory, user='strata', group='strata')
    directory.chmod(0o750)
    indices = [int(s[UUID[x]]['index']) for x in SLOTS[mode]]
    # UUID в CUDA_VISIBLE_DEVICES закрепляет устройства; индексы нужны Control для телеметрии и split.
    cfg.update(gpu=indices if len(indices) > 1 else indices[0], log=str(directory / 'engine.log'),
               host='127.0.0.1', port=PORT[mode], parallel=1, no_key=True, gpu_order='as_given')
    cfg['env']['CUDA_VISIBLE_DEVICES'] = ','.join(UUID[x] for x in SLOTS[mode])
    cfg['env']['CUDA_DEVICE_ORDER'] = 'PCI_BUS_ID'
    if mode == 'pair':
        cfg['layer_split'] = 'auto'
    file = directory / 'config.json'
    file.write_text(json.dumps(cfg, ensure_ascii=False, indent=2))
    shutil.chown(file, user='strata', group='strata')
    file.chmod(0o640)
    return directory, file


def server_start(mode, directory, config):
    call = ['systemd-run', '--unit=' + unit(mode), '--collect',
            '-p', 'User=strata', '-p', 'Group=strata', '-p', 'LimitMEMLOCK=infinity',
            '-p', 'RuntimeMaxSec=43200', '-p', 'TimeoutStopSec=6',
            '-p', 'WorkingDirectory=' + str(CONTROL),
            '-p', 'StandardOutput=append:' + str(directory / 'server.log'),
            '-p', 'StandardError=append:' + str(directory / 'server.log'),
            '-E', 'HOME=/opt/strata-0221', '-E', 'CUDA_DEVICE_ORDER=PCI_BUS_ID',
            str(CONTROL / 'python/bin/python3.12'), '-m', 'serve.server', '--engine', 'strata',
            '--config', str(config), '--tokenizer', TOKENIZER, '--host', '127.0.0.1',
            '--port', str(PORT[mode]), '--parallel', '1', '--lazy', '--offline', '--no-fit-max-tokens']
    subprocess.run(call, check=True, timeout=12)


WEIGHT_FLAGS = ('--pack', '--native', '--expert-profile', '--draft-model', '--mtp-draft-vocab')   # читаются при загрузке
COLD_CACHE = 'natural'          # natural — только снимок кэша; warm — до старта движка прочитать файлы весов


def page_cache_state(meminfo=Path('/proc/meminfo'), stat=Path('/sys/fs/cgroup/memory.stat')):
    """Состояние страничного кэша перед холодным стартом. 05.12 (этап 2): скорость загрузки одних и тех же весов
    (1,5–5,3 ГиБ/с) зависит от того, остались ли страницы файла весов в кэше — за прогон движок наращивает анонимную
    память (кэш диалогов), и ядро вытесняет файл из кэша; недостаточное читается с диска."""
    out = {'meminfo': {}, 'cgroup': {}}
    try:
        for line in meminfo.read_text().splitlines():
            key, _, value = line.partition(':')
            if key in ('MemTotal', 'MemFree', 'MemAvailable', 'Cached', 'Dirty'):
                out['meminfo'][key.lower() + '_mib'] = round(int(value.split()[0]) / 1024)
    except (OSError, ValueError, IndexError):
        out['meminfo'] = {'error': 'meminfo unavailable'}
    try:
        for line in stat.read_text().splitlines():
            key, _, value = line.partition(' ')
            if key in ('anon', 'file', 'inactive_file', 'active_file'):
                out['cgroup'][key + '_mib'] = round(int(value) / 2 ** 20)
    except (OSError, ValueError):
        out['cgroup'] = {'error': 'memory.stat unavailable'}
    return out


SHARDED = re.compile(r'^(?P<stem>.+)-\d{5}-of-(?P<count>\d{5})\.gguf$')     # разбитый GGUF: <имя>-00002-of-00004.gguf


def weight_files(args):
    """Файлы, которые движок читает при загрузке (веса, профиль экспертов, черновик, словарь); каталог — целиком.
    Разбитый GGUF: в аргументе названа первая часть (--native …-00001-of-00004.gguf, 05.12: 11 МБ), остальные движок
    открывает сам — они попадают в список по шаблону имени (в лаборатории 111 ГБ в трёх частях)."""
    files = []
    for flag in WEIGHT_FLAGS:
        if flag in args and args.index(flag) + 1 < len(args):
            p = Path(args[args.index(flag) + 1])
            if p.is_dir():
                files += sorted((q for q in p.rglob('*') if q.is_file()), key=str)
            elif p.is_file():
                files.append(p)
                split = SHARDED.match(p.name)
                if split:
                    files += sorted(q for q in p.parent.glob(f"{split['stem']}-*-{split['count']}.gguf")
                                    if q.is_file() and q != p)
    return files


def prepare_cold_cache(args, policy=None):
    """cold_start сеанса: снимок страничного кэша перед стартом движка; при COLD_CACHE == 'warm' файлы весов сначала
    прочитываются (в кэш), чтобы холодный старт измерялся при известном состоянии кэша. Время прогрева в cold start
    не входит — идёт до T0."""
    policy = COLD_CACHE if policy is None else policy
    out = {'cache_policy': policy, 'page_cache_before': page_cache_state()}
    if policy == 'warm':
        files = weight_files(args)
        t0, total = time.monotonic(), 0
        buf = bytearray(1 << 24)
        for p in files:
            with open(p, 'rb', buffering=0) as f:
                while True:
                    n = f.readinto(buf)
                    if not n:
                        break
                    total += n
        out['prewarm'] = {'files': len(files), 'bytes': total, 'seconds': round(time.monotonic() - t0, 2),
                          'page_cache_after': page_cache_state()}
    return out


def ask(mode, prompt, cap, thinking):
    port = PORT[mode]
    payload = dict(messages=[dict(role='user', content=prompt)], max_tokens=cap, temperature=0, stream=True,
                   stream_options={'include_usage': True},
                   chat_template_kwargs={'enable_thinking': thinking,
                                         'reasoning_effort': 'xhigh' if thinking else 'none'})
    req = urllib.request.Request(f'http://127.0.0.1:{port}/v1/chat/completions', json.dumps(payload).encode(),
                                 {'Content-Type': 'application/json'})
    started, wall_start = time.monotonic(), time.time()
    first = visible = None
    usage, finish, text, done, hidden = {}, None, '', False, 0
    with urllib.request.urlopen(req, timeout=900) as response:
        for line in response:
            if line.strip() == b'data: [DONE]':
                done = True
                break
            if not line.startswith(b'data: '):
                continue
            item = json.loads(line[6:])
            if item.get('error'):
                raise RuntimeError(str(item['error']))
            usage = item.get('usage') or usage
            for choice in item.get('choices', []):
                delta = choice.get('delta', {})
                thought = delta.get('reasoning') or delta.get('reasoning_content') or ''
                content = delta.get('content') or ''
                if first is None and (thought or content):
                    first = time.monotonic()
                if visible is None and content:
                    visible = time.monotonic()
                hidden += len(thought)
                text += content
                finish = choice.get('finish_reason') or finish
    ended, wall_end = time.monotonic(), time.time()
    if not done or not finish or not usage:
        raise RuntimeError('incomplete API stream')
    return dict(usage=usage, finish=finish,
                ttft=round(first - started, 3) if first else None,
                visible_s=round(visible - started, 3) if visible else None,
                total_s=round(ended - started, 3), reasoning_chars=hidden,
                timings=fetch(port, '/v1/status').get('last_timings', {}), answer_sha256=sha(text),
                t_start=round(started - T0, 3), t_first=round(first - T0, 3) if first else None,
                t_end=round(ended - T0, 3), wall_start=round(wall_start, 3), wall_end=round(wall_end, 3)), text


def engine_delta(path, offset):
    out = {'lines': [], 'suspicious': []}
    if not path.exists():
        return out, offset
    with path.open('rb') as f:
        f.seek(offset)
        data = f.read()
    for line in data.decode('utf-8', 'replace').splitlines():
        m = PROMPT_RE.search(line)
        if m:
            out['prompt'] = dict(zip(('tokens', 'reused', 'read', 'prompt_ms', 'prompt_tps', 'generated',
                                      'gen_ms', 'gen_tps', 'drafts_accepted', 'drafts'),
                                     [int(v) if '.' not in v else float(v) for v in m.groups()]))
        m = HIT_RE.search(line)
        if m:
            out['hit_rate'] = {'pct': float(m.group(1)), 'hits': int(m.group(2)), 'lookups': int(m.group(3))}
        m = KV_RE.search(line)
        if m:
            out['kv_stream'] = {'hit_vram_pct': float(m.group(1)), 'block_reads': int(m.group(2)),
                                'ram_mib': float(m.group(3))}
        if SUSPICIOUS.search(line):
            out['suspicious'].append(line[:300])
        if line.startswith('strata'):
            out['lines'].append(line[:400])
    return out, offset + len(data)


def parse_reply(reply):
    try:
        return json.loads(reply.strip())
    except ValueError:
        match = re.search(r'\{.*\}', reply, re.S)
        if match:
            try:
                return json.loads(match.group())
            except ValueError:
                return None
    return None


def load_task(case, rep):
    if rep == 0:
        prompt = (FIXTURES / f'prompt-{case}.txt').read_text()
        expected = json.loads((FIXTURES / f'expected-{case}.json').read_text())
        return prompt, expected, None
    prompt = (VARIANTS / f'prompt-{case}-v{rep}.txt').read_text()
    expected = json.loads((VARIANTS / f'expected-{case}-v{rep}.json').read_text())
    seed = next(v['seed'] for c in json.loads((VARIANTS / 'manifest.json').read_text())['cases']
                if c['name'] == case for v in c['variants'] if v['rep'] == rep)
    return prompt, expected, seed


def variant_exists(case, rep):
    return (VARIANTS / f'prompt-{case}-v{rep}.txt').exists()


def cooldown(monitor, uuids, target_c=COOL_C, max_s=COOL_MAX_S):
    """Ждёт, пока ядра карт режима охладятся до target_c, не дольше max_s.
    Возвращает факт: температура на входе, на выходе, время ожидания и reached."""
    t0 = time.monotonic()
    start = {u: float(monitor.latest[u]['core_c']) for u in uuids if u in monitor.latest}
    last, reached = start, False
    while True:
        last = {u: float(monitor.latest[u]['core_c']) for u in uuids if u in monitor.latest}
        if len(last) == len(uuids) and max(last.values()) <= target_c:
            reached = True
            break
        if monitor.guard:
            raise RuntimeError('guard: ' + monitor.guard)
        if not monitor.thread.is_alive():
            raise RuntimeError('monitor thread died')
        if time.monotonic() - t0 > max_s:
            break
        time.sleep(2)
    return {'target_c': target_c, 'max_s': max_s, 'start_core_c': start, 'final_core_c': last,
            'wait_s': round(time.monotonic() - t0, 1), 'reached': reached}


def wait_free(uuids, timeout=300, idle_mib=IDLE_MIB, idle_c=IDLE_C):
    """Между режимами: ждёт, пока карты режима освободятся (VRAM, процессы) и остынут до предусловия.
    reached=False — не дождались за timeout; вызывающий обязан отказаться от старта."""
    t0 = time.monotonic()
    start = final = None
    while True:
        try:
            s = sample()
            final = {'vram_mib': {u: float(s[u]['mem_used_mib']) for u in uuids if u in s},
                     'core_c': {u: float(s[u]['core_c']) for u in uuids if u in s},
                     'apps': [r[:2] for r in apps() if r[0].strip() in uuids]}
        except Exception as exc:
            print(f'WAIT_WARN {exc!r}', flush=True)
            time.sleep(3)
            continue
        if start is None:
            start = final
        free = (len(final['vram_mib']) == len(uuids) and max(final['vram_mib'].values()) < idle_mib
                and max(final['core_c'].values()) < idle_c and not final['apps'])
        if free or time.monotonic() - t0 > timeout:
            return {'wait_s': round(time.monotonic() - t0, 1), 'timeout_s': timeout, 'reached': free,
                    'start': start, 'final': final}
        time.sleep(3)


def validity(quality, inp_ok, reasoning_ok, zero_reuse, cool, coverage_pct):
    """Действительность запроса и перечень причин, по которым он недействителен."""
    reasons = []
    if not quality:
        reasons.append('quality')
    if not inp_ok:
        reasons.append('input_window')
    if not reasoning_ok:
        reasons.append('no_reasoning')
    if not zero_reuse:
        reasons.append('cache_reuse')
    if not cool.get('reached'):
        reasons.append('cooldown_not_reached')
    if coverage_pct is None or coverage_pct < COVERAGE_MIN:
        reasons.append('telemetry_loss')
    return not reasons, reasons


def dmon_traffic(path, uuids, index_to_uuid, row):
    """Сумма rxpci/txpci (МБ/с за 1 с → МБ) по dmon-логу за окно запроса (±1 с)."""
    out = {u: {'rx_mib': 0.0, 'tx_mib': 0.0, 'seconds': 0} for u in uuids}
    if not path.exists():
        return out
    a, b = row['wall_start'] - 1, row['wall_end'] + 1
    with path.open() as file:
        for line in file:
            f = line.split()
            if len(f) < 23 or f[0][0] == '#':
                continue
            try:
                ts = datetime.strptime(f[0] + ' ' + f[1], '%Y%m%d %H:%M:%S').timestamp()
            except ValueError:
                continue
            uuid = index_to_uuid.get(f[2])
            if a <= ts <= b and uuid in out:
                try:                                   # последняя строка может быть дописана не полностью
                    rx, tx = float(f[-2]) / 1.048576, float(f[-1]) / 1.048576
                except ValueError:
                    continue
                out[uuid]['rx_mib'] += rx
                out[uuid]['tx_mib'] += tx
                out[uuid]['seconds'] += 1
    for v in out.values():
        for k in ('rx_mib', 'tx_mib'):
            v[k] = round(v[k], 1)
    return out


def unit_loaded(name):
    return name in command('systemctl', 'list-units', '--all', '--no-legend', name)


def stop_unit(name, wait_s=30):
    """Останавливает юнит движка и ждёт исчезновения; зависший — SIGKILL.
    Возвращает 'stopped' | 'killed' | 'still_running'."""
    subprocess.run(['systemctl', 'stop', '--no-block', name], timeout=12, check=False)
    for _ in range(wait_s):
        if not unit_loaded(name):
            return 'stopped'
        time.sleep(1)
    subprocess.run(['systemctl', 'kill', '--signal=SIGKILL', name], timeout=12, check=False)
    for _ in range(10):
        if not unit_loaded(name):
            return 'killed'
        time.sleep(1)
    return 'still_running'


def precondition(mode, present=None):
    mine = [UUID[s] for s in SLOTS[mode]]
    s = sample()
    present = set(present or s)
    if set(s) - set(UUID.values()) - FOREIGN:
        raise RuntimeError('unexpected GPUs visible: %r' % (sorted(set(s) - set(UUID.values()) - FOREIGN),))
    if not set(mine) <= set(s):
        raise RuntimeError(f'{mode}: cards not visible in CT128')
    rows = [r for r in apps() if r[0].strip() in mine]
    if rows:
        raise RuntimeError('GPU processes present on cards of the mode: %r' % (rows,))
    for u in mine:
        r = s[u]
        slot = SLOT_OF[u]
        if str(r.get('bus', ''))[-12:].lower() != BUS[slot].lower():
            raise RuntimeError(f'slot {slot}: card {u} seen at {r.get("bus")} (expected {BUS[slot]})')
        if float(r['mem_used_mib']) >= IDLE_MIB:
            raise RuntimeError(f'slot {slot}: VRAM busy {r["mem_used_mib"]} MiB')
        if float(r['core_c']) >= IDLE_C:
            raise RuntimeError(f'slot {slot}: too warm {r["core_c"]} C')
        if float(r['limit_w']) != LIMIT[slot]:
            raise RuntimeError(f'slot {slot}: power limit {r["limit_w"]} (expected {LIMIT[slot]})')
    if ram_mib() < RAM_START_MIB:
        raise RuntimeError(f'less than {RAM_START_MIB} MiB available RAM')
    return s


def run_session(mode, opts):
    global T0
    present = set(sample())
    unknown = present - set(UUID.values()) - FOREIGN
    if unknown:
        raise RuntimeError(f'unexpected GPUs visible in CT128: {sorted(unknown)}')
    missing = [s for s in SLOTS[mode] if UUID[s] not in present]
    if missing:
        # карта не передана контейнеру — режим пропускается без ошибки, остальные режимы идут
        return {'mode': mode, 'skipped': f'GPU not passed to CT128: slot(s) {missing}', 'complete': True,
                'visible_slots': sorted(SLOT_OF[u] for u in present if u in SLOT_OF)}
    uuids = [UUID[s] for s in SLOTS[mode]]
    waited = wait_free(uuids)
    if not waited['reached']:
        raise RuntimeError(f'{mode}: cards did not become free in {waited["timeout_s"]} s: {waited["final"]}')
    initial = precondition(mode, present)
    rep_before = replays()
    directory, config_path = make_profile(mode, initial)
    cfg = json.loads(config_path.read_text())
    args = cfg['args']
    pool = [cpus().index(int(c)) for c in args[args.index('--pool-cores') + 1].split(',')]
    stop_event = threading.Event()
    cold = prepare_cold_cache(args)        # снимок страничного кэша (и прогрев весов при COLD_CACHE == 'warm')
    T0 = time.monotonic()
    server_start(mode, directory, config_path)
    dmon_log = (directory / 'dmon.txt').open('w')
    dmon = subprocess.Popen(['taskset', '-c', '50', 'nvidia-smi', 'dmon', '-s', 'pucvmet', '-d', '1', '-o', 'DT'],
                            stdout=dmon_log, stderr=subprocess.STDOUT)
    monitor = Monitor(directory, mode, present, stop_event)
    monitor.thread.start()
    measure = directory / 'measure.jsonl'
    session = {'mode': mode, 'slots': list(SLOTS[mode]), 'uuids': uuids, 'unit': unit(mode), 'port': PORT[mode],
               'started': datetime.now().astimezone().isoformat(), 'directory': str(directory), 'wait_free': waited,
               'power_limit_w': {str(SLOT_OF[u]): float(initial[u]['limit_w']) for u in uuids},
               'visible_slots': sorted(SLOT_OF[u] for u in present if u in SLOT_OF),
               'sensors_unavailable': sorted(set(SENSORS_UNAVAILABLE)),
               'kernel_log': 'NOT AVAILABLE (LXC: dmesg читается на HOST)',
               'kmd_version': kmd_version(),
               'engine_args': args, 'engine_env': cfg.get('env'),
               'limits': {'context_tokens': CONTEXT, 'max_output_tokens': OUT_CAP, 'thermal_stop_c': STOP_C,
                          'cooldown_target_c': COOL_C, 'cooldown_max_s': opts['cool_max_s'],
                          'coverage_min_pct': COVERAGE_MIN, 'temperature_cool_fail_streak': COOL_FAILS},
               'replays_before': {u: rep_before.get(u) for u in uuids}, 'cold_start': cold, 'runs': [],
               'options': {k: v for k, v in opts.items() if k != 'pl'}, 'complete': False}
    index_to_uuid = {initial[u]['index']: u for u in initial}
    log_offset = 0
    cool_fail_streak = 0
    try:
        for _ in range(240):
            try:
                fetch(PORT[mode], '/v1/models', 2)
                break
            except (OSError, ValueError):
                time.sleep(0.5)
        else:
            raise RuntimeError(f'{mode}: no model API')
        session['cold_start']['api_up_s'] = round(time.monotonic() - T0, 2)
        print(f'{mode} api up after {session["cold_start"]["api_up_s"]} s', flush=True)
        row, reply = ask(mode, 'Reply exactly PONG.', 32, False)
        row.update(case='warmup', rep=-1)
        record(measure, row)
        if 'PONG' not in reply.upper():
            raise RuntimeError(f'{mode}: warmup incorrect: {reply!r}')
        health = fetch(PORT[mode], '/health')
        (directory / 'health-after-load.json').write_text(json.dumps(health, ensure_ascii=False, indent=2))
        session['cold_start'].update(warmup_ttft_s=row['ttft'], warmup_total_s=row['total_s'],
                                     cold_start_s=round(row['t_end'], 2), health=health)
        load_lines, log_offset = engine_delta(directory / 'engine.log', 0)
        session['engine_load_lines'] = [line for line in load_lines['lines'] if any(k in line for k in LOAD_KEYS)]
        session['suspicious'] = load_lines['suspicious']
        print(f'{mode} ready context={health.get("max_context")} cold_start={session["cold_start"]["cold_start_s"]} s', flush=True)
        for case in opts['cases']:
            valid, rep, limit = 0, 0, opts['reps'] + opts['top_up']
            while True:
                prompt, expected, seed = load_task(case, rep)
                cool = cooldown(monitor, uuids, COOL_C, opts['cool_max_s'])
                row, reply = ask(mode, prompt, OUT_CAP, True)
                engine, log_offset = engine_delta(directory / 'engine.log', log_offset)
                actual = parse_reply(reply)
                inp = row['usage'].get('prompt_tokens', 0)
                cached = (row['usage'].get('prompt_tokens_details') or {}).get('cached_tokens')
                quality = bool(actual is not None and actual == expected and row['finish'] == 'stop')
                reuse = {'cached_tokens': cached, 'cache_n': row['timings'].get('cache_n'),
                         'engine_reused': (engine.get('prompt') or {}).get('reused')}
                inp_ok = bool(inp and inp + OUT_CAP <= CONTEXT)
                reasoning_ok = row['reasoning_chars'] > 0
                zero_reuse = all(v == 0 for v in reuse.values())
                if row['t_first'] is not None:
                    row['prefill_phase'] = window_stats(monitor, row['t_start'], row['t_first'], uuids, pool)
                    row['decode_phase'] = window_stats(monitor, row['t_first'], row['t_end'], uuids, pool)
                row['whole'] = window_stats(monitor, row['t_start'], row['t_end'], uuids, pool)
                good, reasons = validity(quality, inp_ok, reasoning_ok, zero_reuse, cool, row['whole'].get('coverage_pct'))
                row.update(case=case, rep=rep, variant_seed=seed, prompt_sha256=sha(prompt),
                           expected_sha256=sha(json.dumps(expected, separators=(',', ':'))),
                           quality_pass=quality, input_window_ok=inp_ok, reasoning_present=reasoning_ok,
                           reasoning_effort_requested='xhigh', reuse_zero=zero_reuse, reuse=reuse,
                           valid=good, invalid_reasons=reasons, cooldown=cool, engine=engine, reply=reply)
                row['pcie_traffic'] = dmon_traffic(directory / 'dmon.txt', uuids, index_to_uuid, row)
                record(measure, row)
                session['runs'].append(f'{case}/r{rep}')
                write_json(directory / 'session.json', session)
                print(f'RESULT {mode} {case} r{rep} valid={good} reasons={reasons} quality={quality} prompt={inp} '
                      f'cached={cached} engine_reused={reuse["engine_reused"]} cool={cool["reached"]}/'
                      f'{cool["wait_s"]}s prefill={row["timings"].get("prompt_per_second")} '
                      f'decode={row["timings"].get("predicted_per_second")} ttft={row["ttft"]} total={row["total_s"]} '
                      f'core_max={[row["whole"]["gpu"][u]["core_max_c"] for u in uuids]}', flush=True)
                if engine['suspicious']:
                    raise RuntimeError('suspicious engine log: ' + engine['suspicious'][0])
                if monitor.guard:
                    raise RuntimeError('guard: ' + monitor.guard)
                cool_fail_streak = cool_fail_streak + 1 if not cool['reached'] else 0
                if cool_fail_streak >= COOL_FAILS:
                    raise RuntimeError(f'cooldown to {COOL_C} C not reached {COOL_FAILS} times in a row')
                if rep == 0:
                    rep = 1          # исходная фикстура после холодного старта — отдельно от warm-повторов
                    continue
                valid += good
                rep += 1
                if valid >= opts['reps'] or rep > limit or not variant_exists(case, rep):
                    break
    except KeyboardInterrupt:
        session['error'] = session['interrupted'] = 'interrupted by signal'
        print(f'SESSION_INTERRUPTED {mode}', flush=True)
    except Exception as exc:
        session['error'] = repr(exc)
        print(f'SESSION_ERROR {mode} {exc!r}', flush=True)
    finally:
        stop_event.set()
        monitor.thread.join(timeout=20)
        dmon.terminate()
        dmon.wait(timeout=10)
        dmon_log.close()
        session['engine_stop'] = stop_unit(unit(mode))
        if session['engine_stop'] == 'still_running':
            session['error'] = session.get('error') or f'engine unit {unit(mode)} still running after SIGKILL'
        time.sleep(3)
        try:
            final = sample()
            rep_after = replays()
            session['after'] = {'gpu': {u: {'core_c': final[u]['core_c'], 'mem_used_mib': final[u]['mem_used_mib']}
                                        for u in uuids},
                                'replays': {u: rep_after.get(u) for u in uuids}, 'ram_avail_mib': ram_mib()}
            session['replays_delta'] = replay_delta(session['replays_before'], session['after']['replays'])
        except Exception as exc:
            session['after'] = {'error': repr(exc)}
        session['telemetry_errors'] = monitor.errors
        session['foreign_processes_other_gpus'] = monitor.foreign_other[:50]
        session['guard'] = monitor.guard
        session['finished'] = datetime.now().astimezone().isoformat()
        session['complete'] = 'error' not in session
    write_json(directory / 'session.json', session)
    return session


def parse_args(argv):
    """Позиционные: out, modes, variants, [reps]; именованные: --cool-max-s, --pl, --cases, --top-up."""
    positional, opts = [], {'reps': 5, 'cool_max_s': COOL_MAX_S, 'cases': CASES, 'top_up': 3, 'pl': {}}
    for a in argv:
        if a.startswith('--'):
            key, _, value = a[2:].partition('=')
            key = key.replace('-', '_')
            if not value:
                raise SystemExit(f'option {a} needs a value')
            if key == 'pl':
                opts['pl'] = {int(x.split(':')[0]): float(x.split(':')[1]) for x in value.split(',')}
            elif key == 'cases':
                opts['cases'] = tuple(value.split(','))
            elif key in ('reps', 'cool_max_s', 'top_up'):
                opts[key] = float(value) if key == 'cool_max_s' else int(value)
            else:
                raise SystemExit(f'unknown option {a}')
        else:
            positional.append(a)
    if len(positional) < 3:
        raise SystemExit(__doc__)
    if len(positional) > 3:
        opts['reps'] = int(positional[3])
    if opts['reps'] < 1 or opts['top_up'] < 0 or opts['cool_max_s'] <= 0:
        raise SystemExit('bad reps / top-up / cool-max-s')
    bad = [c for c in opts['cases'] if c not in CASES]
    if bad:
        raise SystemExit(f'unknown cases {bad}')
    return positional, opts


def next_after_error(session):
    """(продолжать ли следующие режимы, строка для журнала) после сбойной сессии.
    Останов по температуре или Power Limit относится к карте своего режима — остальные карты
    испытываются дальше. Остальные причины (RAM, набор карт, чужой процесс, сбой движка) — стоп."""
    guard = str(session.get('guard') or '')
    if guard.startswith(('CORE ', 'POWER_LIMIT ')):
        return True, f"GUARD: mode {session.get('mode')} stopped ({guard}); other GPUs are tested next"
    return False, 'STOP: session error, the remaining modes are not run'


def main():
    global T0, OUT, VARIANTS, MODES, LIMIT
    if subprocess.check_output(['hostname'], text=True).strip() != 'llm-test-128':
        raise SystemExit('Unexpected host')
    positional, opts = parse_args(sys.argv[1:])
    # абсолютные пути: systemd-run отклоняет относительные в StandardOutput=append:
    OUT, MODES, VARIANTS = Path(positional[0]).resolve(), positional[1].split(','), Path(positional[2]).resolve()
    bad = [m for m in MODES if m not in SLOTS]
    if bad:
        raise SystemExit(f'unknown modes {bad}')
    LIMIT.update(opts['pl'])
    if not VARIANTS.is_dir():
        raise SystemExit(f'Missing variants folder {VARIANTS}')
    OUT.mkdir(parents=True, exist_ok=False)
    lock = open('/ct128-lab-20261203/gpu.lock', 'a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    legacy = Path('/root/ab-20261124/autotune-ct128.lock')
    if legacy.exists():
        legacy_lock = legacy.open('a')
        for _ in range(60):
            try:
                fcntl.flock(legacy_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                time.sleep(1)
        else:
            raise SystemExit('legacy lab lock is held by another process')
    for unit_name in ('SIGTERM', 'SIGHUP'):
        signal.signal(getattr(signal, unit_name), lambda signum, frame: (_ for _ in ()).throw(KeyboardInterrupt(f'signal {signum}')))
    pick_feature()
    summary = {'run_dir': OUT.name, 'started': datetime.now().astimezone().isoformat(),
               'harness_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
               'feature_fields': FEATURE, 'sensors_unavailable': sorted(set(SENSORS_UNAVAILABLE)),
               'options': {k: v for k, v in opts.items()}, 'power_limit_expected': dict(LIMIT),
               'modes': [], 'complete': False}
    for mode in MODES:
        print(f'MODE {mode} start {datetime.now().astimezone().isoformat()}', flush=True)
        try:
            session = run_session(mode, opts)
        except KeyboardInterrupt:
            summary['interrupted'] = True
            print('INTERRUPTED by signal', flush=True)
            break
        except Exception as exc:
            session = {'mode': mode, 'error': repr(exc)}
            print(f'MODE_ERROR {mode} {exc!r}', flush=True)
        summary['modes'].append(session)
        if session.get('interrupted'):
            summary['interrupted'] = True
        write_json(OUT / 'summary.json', summary)
        if session.get('error'):
            go_on, text = next_after_error(session)
            print(text, flush=True)
            if not go_on:
                break
    summary['finished'] = datetime.now().astimezone().isoformat()
    summary['complete'] = not summary.get('interrupted') and all(not m.get('error') for m in summary['modes'])
    write_json(OUT / 'summary.json', summary)
    print('COMPLETE modes=' + ','.join(m['mode'] for m in summary['modes']), flush=True)


if __name__ == '__main__':
    main()
