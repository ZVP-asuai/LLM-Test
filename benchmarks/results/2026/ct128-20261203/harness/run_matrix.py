#!/usr/bin/env python3
"""run_matrix.py — повторяемый baseline A / B / C на штатном драйвере (GPU LAB, этап 1).

Воспроизводит harness 03.12 (базовый профиль, способ запуска, набор заданий, защита) и добавляет:
- повторы со свежими вариантами промптов (переиспользование префикса = 0); повтор 0 — исходная фикстура;
- отдельную запись холодного старта (загрузка и первый запрос после запуска процесса);
- телеметрию 0.5 с: GPU, загрузка логических ядер, доступная RAM; PCIe rx/tx — nvidia-smi dmon (1 с);
- охлаждение перед каждым запросом и останов: 68 C, RAM < 10 GiB, чужой процесс, сбой движка.
Экземпляры никогда не перекрываются во времени.

    taskset -c 52 python3 run_matrix.py <каталог_результатов> <режимы через запятую> <каталог_вариантов> [повторов=4]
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
UUID = {1: 'GPU-c09aac19-fd84-407a-8c4c-064b2b6eb6f2',
        5: 'GPU-aa42097d-2b47-ab10-22a4-dd204c234933',
        6: 'GPU-367a0837-21e4-64b8-d522-5cc3cf7297b2'}
LIMIT = {1: 300, 5: 290, 6: 290}
SLOTS = {'3090': (1,), '3080s5': (5,), '3080s6': (6,), 'pair': (5, 6)}
PORT = {'3090': 18201, '3080s5': 18205, '3080s6': 18206, 'pair': 18207}
PREFIX = 'ct128-gpulab-'
CASES = ('32k', '128k', '253k')
COOL_C, COOL_MAX_S = 50.0, 120          # охлаждение перед каждым измеряемым запросом (стартовая T пишется)
STOP_C = 68.0                           # останов по плану испытаний
RAM_STOP_MIB, RAM_START_MIB = 10240, 16384
HEADER = ['index', 'uuid', 'bus', 'core_c', 'mem_used_mib', 'power_w', 'limit_w', 'util_pct',
          'sm_mhz', 'throttle', 'gen', 'width']
FEATURE = ('index,uuid,pci.bus_id,temperature.gpu,memory.used,power.draw,power.limit,utilization.gpu,'
           'clocks.current.graphics,clocks_throttle_reasons.active,pcie.link.gen.current,'
           'pcie.link.width.current')
PROMPT_RE = re.compile(r'prompt (\d+) tokens = (\d+) reused \+ (\d+) read in (\d+) ms \(([\d.]+) tok/s\), '
                       r'(\d+) generated in (\d+) ms \(([\d.]+) tok/s\), drafts accepted (\d+) of (\d+)')
HIT_RE = re.compile(r'decode expert cache hit rate: ([\d.]+)% \((\d+) hits / (\d+) lookups\)')
KV_RE = re.compile(r'KV streaming: ([\d.]+)% of (\d+) block reads hit VRAM, ([\d.]+) MiB read from RAM')
SUSPICIOUS = re.compile(r'CUDA error|Xid|unspecified launch failure|out of memory|illegal memory access', re.I)
LOAD_KEYS = ('loaded', 'GiB', 'expert cache', 'PCIe probe', 'pool workers', 'VRAM free', 'window warm-up',
             'session is up', 'split', 'layers', 'GPU ', 'layer')

OUT = Path(sys.argv[1])
MODES = sys.argv[2].split(',')
VARIANTS = Path(sys.argv[3])
REPS = int(sys.argv[4]) if len(sys.argv) > 4 else 4
T0 = time.monotonic()


def unit(mode):
    return PREFIX + mode


def command(*args, timeout=15):
    return subprocess.check_output(args, timeout=timeout, text=True)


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


def replays():
    out, uuid = {}, None
    for line in command('nvidia-smi', '-q').splitlines():
        m = re.search(r'GPU UUID\s*:\s*(\S+)', line)
        if m:
            uuid = m.group(1)
        m = re.search(r'Replays Since Reset\s*:\s*(\d+)', line)
        if m and uuid:
            out[uuid] = int(m.group(1))
    return out


def ram_mib():
    for line in Path('/proc/meminfo').read_text().splitlines():
        if line.startswith('MemAvailable:'):
            return int(line.split()[1]) // 1024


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
    with path.open('a') as file:
        file.write(json.dumps(row, ensure_ascii=False) + '\n')


class Monitor:
    """Телеметрия 0.5 с и защита в отдельном потоке; при срабатывании сам останавливает движок."""

    def __init__(self, directory, mode, stop_event):
        self.directory, self.mode, self.stop_event = directory, mode, stop_event
        self.unit_name = unit(mode) + '.service'
        self.mine = {UUID[s] for s in SLOTS[mode]}
        self.cpus = cpus()
        self.file = (directory / 'telemetry.jsonl').open('w')
        self.samples = []
        self.latest = {}
        self.guard = None
        self.thread = threading.Thread(target=self.loop, daemon=True)

    def loop(self):
        n, prev = 0, cpu_stat()
        while not self.stop_event.is_set():
            try:
                s = sample()
            except Exception as exc:
                print(f'TELEMETRY_WARN {exc!r}', flush=True)
                self.stop_event.wait(0.5)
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
            self.stop_event.wait(0.5)
        self.file.flush()

    def check(self, s, ram, n):
        if set(s) != set(UUID.values()):
            return 'GPU_SET'
        if ram < RAM_STOP_MIB:
            return f'RAM_AVAILABLE {ram} MiB < {RAM_STOP_MIB}'
        for slot, uuid in UUID.items():
            r = s[uuid]
            if float(r['core_c']) >= STOP_C:
                return f'CORE {r["core_c"]} C >= {STOP_C} on slot {slot}'
            if float(r['limit_w']) != LIMIT[slot]:
                return f'POWER_LIMIT slot {slot}: {r["limit_w"]}'
        if n % 10 == 0:
            for row in apps():
                if row[0].strip() not in self.mine:
                    return f'FOREIGN_PROCESS {row}'
                try:
                    location = Path('/proc', row[1].strip(), 'cgroup').read_text()
                except OSError:
                    continue
                if self.unit_name not in location:
                    return f'FOREIGN_PROCESS {row}'
        return None


def gpu_stats(rows, uuid):
    g = [x['gpu'][uuid] for x in rows if uuid in x['gpu']]
    if not g:
        return {'samples': 0}
    return {'samples': len(g), 'core_max_c': max(float(r['core_c']) for r in g),
            'power_max_w': max(float(r['power_w']) for r in g),
            'power_mean_w': round(statistics.mean(float(r['power_w']) for r in g), 2),
            'vram_max_mib': max(float(r['mem_used_mib']) for r in g),
            'util_mean_pct': round(statistics.mean(float(r['util_pct']) for r in g), 1),
            'sm_clock_min_mhz': min(float(r['sm_mhz']) for r in g),
            'links': dict(Counter(f"x{r['width']}g{r['gen']}" for r in g)),
            'throttle': dict(Counter(r['throttle'] for r in g))}


def window_stats(monitor, a, b, uuids, pool):
    rows = [x for x in monitor.samples if a <= x['t'] <= b]
    out = {'samples': len(rows), 'gpu': {u: gpu_stats(rows, u) for u in uuids}}
    if rows:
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
            '-p', 'RuntimeMaxSec=7200', '-p', 'TimeoutStopSec=6',
            '-p', 'WorkingDirectory=' + str(CONTROL),
            '-p', 'StandardOutput=append:' + str(directory / 'server.log'),
            '-p', 'StandardError=append:' + str(directory / 'server.log'),
            '-E', 'HOME=/opt/strata-0221', '-E', 'CUDA_DEVICE_ORDER=PCI_BUS_ID',
            str(CONTROL / 'python/bin/python3.12'), '-m', 'serve.server', '--engine', 'strata',
            '--config', str(config), '--tokenizer', TOKENIZER, '--host', '127.0.0.1',
            '--port', str(PORT[mode]), '--parallel', '1', '--lazy', '--offline', '--no-fit-max-tokens']
    subprocess.run(call, check=True, timeout=12)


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


def cooldown(monitor, uuids):
    t0 = time.monotonic()
    while True:
        temps = {u: float(monitor.latest[u]['core_c']) for u in uuids if u in monitor.latest}
        if temps and (max(temps.values()) <= COOL_C or time.monotonic() - t0 > COOL_MAX_S):
            return {'target_c': COOL_C, 'start_core_c': temps, 'wait_s': round(time.monotonic() - t0, 1)}
        if monitor.guard:
            raise RuntimeError('guard: ' + monitor.guard)
        if not monitor.thread.is_alive():
            raise RuntimeError('monitor thread died')
        time.sleep(2)


def dmon_traffic(path, uuids, index_to_uuid, row):
    """Сумма rxpci/txpci (МБ/с за 1 с → МБ) по dmon-логу за окно запроса (±1 с)."""
    out = {u: {'rx_mib': 0.0, 'tx_mib': 0.0, 'seconds': 0} for u in uuids}
    if not path.exists():
        return out
    a, b = row['wall_start'] - 1, row['wall_end'] + 1
    for line in path.read_text().splitlines():
        f = line.split()
        if len(f) < 23 or f[0][0] == '#':
            continue
        try:
            ts = datetime.strptime(f[0] + ' ' + f[1], '%Y%m%d %H:%M:%S').timestamp()
        except ValueError:
            continue
        uuid = index_to_uuid.get(f[2])
        if a <= ts <= b and uuid in out:
            out[uuid]['rx_mib'] += float(f[-2]) / 1.048576
            out[uuid]['tx_mib'] += float(f[-1]) / 1.048576
            out[uuid]['seconds'] += 1
    for v in out.values():
        for k in ('rx_mib', 'tx_mib'):
            v[k] = round(v[k], 1)
    return out


def wait_free(timeout=300):
    """Между режимами: ждёт, пока предыдущий экземпляр освободит VRAM и карты остынут до предусловия."""
    t0 = time.monotonic()
    while True:
        try:
            s = sample()
            busy = max(float(r['mem_used_mib']) for r in s.values())
            warm = max(float(r['core_c']) for r in s.values())
            apps_now = apps()
        except Exception as exc:
            print(f'WAIT_WARN {exc!r}', flush=True)
            time.sleep(3)
            continue
        if (busy < 64 and warm < 50 and not apps_now) or time.monotonic() - t0 > timeout:
            return {'wait_s': round(time.monotonic() - t0, 1), 'vram_mib': busy, 'core_c': warm, 'apps': len(apps_now)}
        time.sleep(3)


def run_session(mode):
    global T0
    waited = wait_free()
    initial = precondition()
    uuids = [UUID[s] for s in SLOTS[mode]]
    rep_before = replays()
    directory, config_path = make_profile(mode, initial)
    args = json.loads(config_path.read_text())['args']
    pool = [cpus().index(int(c)) for c in args[args.index('--pool-cores') + 1].split(',')]
    stop_event = threading.Event()
    T0 = time.monotonic()
    server_start(mode, directory, config_path)
    dmon_log = (directory / 'dmon.txt').open('w')
    dmon = subprocess.Popen(['taskset', '-c', '50', 'nvidia-smi', 'dmon', '-s', 'pucvmet', '-d', '1', '-o', 'DT'],
                            stdout=dmon_log, stderr=subprocess.STDOUT)
    monitor = Monitor(directory, mode, stop_event)
    monitor.thread.start()
    measure = directory / 'measure.jsonl'
    session = {'mode': mode, 'slots': list(SLOTS[mode]), 'uuids': uuids, 'unit': unit(mode), 'port': PORT[mode],
               'started': datetime.now().astimezone().isoformat(), 'directory': str(directory), 'wait_free': waited,
               'replays_before': {u: rep_before.get(u) for u in uuids}, 'cold_start': {}, 'runs': []}
    log_offset = 0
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
        for case in CASES:
            for rep in range(0, REPS + 1):
                prompt, expected, seed = load_task(case, rep)
                cool = cooldown(monitor, uuids)
                row, reply = ask(mode, prompt, 2048, True)
                engine, log_offset = engine_delta(directory / 'engine.log', log_offset)
                actual = parse_reply(reply)
                inp = row['usage'].get('prompt_tokens', 0)
                cached = (row['usage'].get('prompt_tokens_details') or {}).get('cached_tokens')
                quality = bool(actual is not None and actual == expected and row['finish'] == 'stop')
                reuse = {'cached_tokens': cached, 'cache_n': row['timings'].get('cache_n'),
                         'engine_reused': (engine.get('prompt') or {}).get('reused')}
                inp_ok = bool(inp and inp + 2048 <= 262144)
                reasoning_ok = row['reasoning_chars'] > 0
                zero_reuse = all(v == 0 for v in reuse.values())
                row.update(case=case, rep=rep, variant_seed=seed, prompt_sha256=sha(prompt),
                           expected_sha256=sha(json.dumps(expected, separators=(',', ':'))),
                           quality_pass=quality, input_window_ok=inp_ok, reasoning_present=reasoning_ok,
                           reuse_zero=zero_reuse, reuse=reuse,
                           valid=bool(quality and inp_ok and reasoning_ok and zero_reuse),
                           cooldown=cool, engine=engine, reply=reply)
                if row['t_first'] is not None:
                    row['prefill_phase'] = window_stats(monitor, row['t_start'], row['t_first'], uuids, pool)
                    row['decode_phase'] = window_stats(monitor, row['t_first'], row['t_end'], uuids, pool)
                row['whole'] = window_stats(monitor, row['t_start'], row['t_end'], uuids, pool)
                record(measure, row)
                session['runs'].append(f'{case}/r{rep}')
                print(f'RESULT {mode} {case} r{rep} valid={row["valid"]} quality={quality} prompt={inp} '
                      f'cached={cached} engine_reused={reuse["engine_reused"]} prefill={row["timings"].get("prompt_per_second")} '
                      f'decode={row["timings"].get("predicted_per_second")} ttft={row["ttft"]} total={row["total_s"]} '
                      f'core_max={[row["whole"]["gpu"][u]["core_max_c"] for u in uuids]}', flush=True)
                if engine['suspicious']:
                    raise RuntimeError('suspicious engine log: ' + engine['suspicious'][0])
                if monitor.guard:
                    raise RuntimeError('guard: ' + monitor.guard)
    except Exception as exc:
        session['error'] = repr(exc)
        print(f'SESSION_ERROR {mode} {exc!r}', flush=True)
    finally:
        stop_event.set()
        monitor.thread.join(timeout=20)
        dmon.terminate()
        dmon.wait(timeout=10)
        dmon_log.close()
        subprocess.run(['systemctl', 'stop', '--no-block', unit(mode)], timeout=12, check=False)
        for _ in range(30):
            if unit(mode) not in command('systemctl', 'list-units', '--all', '--no-legend', unit(mode)):
                break
            time.sleep(1)
        time.sleep(3)
        try:
            final = sample()
            rep_after = replays()
            session['after'] = {'gpu': {u: {'core_c': final[u]['core_c'], 'mem_used_mib': final[u]['mem_used_mib']}
                                        for u in uuids},
                                'replays': {u: rep_after.get(u) for u in uuids}, 'ram_avail_mib': ram_mib()}
        except Exception as exc:
            session['after'] = {'error': repr(exc)}
    rows = [json.loads(line) for line in measure.read_text().splitlines()] if measure.exists() else []
    index_to_uuid = {initial[u]['index']: u for u in UUID.values()}
    for row in rows:
        if row.get('case') not in CASES:
            continue
        row['pcie_traffic'] = dmon_traffic(directory / 'dmon.txt', uuids, index_to_uuid, row)
    measure.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows))
    session['valid_runs'] = sum(1 for r in rows if r.get('case') in CASES and r.get('valid'))
    session['guard'] = monitor.guard
    session['finished'] = datetime.now().astimezone().isoformat()
    (directory / 'session.json').write_text(json.dumps(session, ensure_ascii=False, indent=2) + '\n')
    return session


def precondition():
    s = sample()
    if set(s) != set(UUID.values()):
        raise RuntimeError('GPU set differs from the expected three')
    rows = apps()
    if rows:
        raise RuntimeError('GPU processes present: %r' % (rows,))
    for slot, uuid in UUID.items():
        r = s[uuid]
        if float(r['mem_used_mib']) >= 64:
            raise RuntimeError(f'slot {slot}: VRAM busy {r["mem_used_mib"]} MiB')
        if float(r['core_c']) >= 50:
            raise RuntimeError(f'slot {slot}: too warm {r["core_c"]} C')
        if float(r['limit_w']) != LIMIT[slot]:
            raise RuntimeError(f'slot {slot}: power limit {r["limit_w"]}')
    if ram_mib() < RAM_START_MIB:
        raise RuntimeError(f'less than {RAM_START_MIB} MiB available RAM')
    return s


def main():
    global T0
    if subprocess.check_output(['hostname'], text=True).strip() != 'llm-test-128':
        raise SystemExit('Unexpected host')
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
    summary = {'started': datetime.now().astimezone().isoformat(), 'reps': REPS, 'variants': str(VARIANTS),
               'modes': []}
    for mode in MODES:
        print(f'MODE {mode} start {datetime.now().astimezone().isoformat()}', flush=True)
        try:
            session = run_session(mode)
        except KeyboardInterrupt:
            summary['interrupted'] = True
            print('INTERRUPTED by signal', flush=True)
            break
        except Exception as exc:
            session = {'mode': mode, 'error': repr(exc)}
            print(f'MODE_ERROR {mode} {exc!r}', flush=True)
        summary['modes'].append(session)
        if session.get('error'):
            print('STOP: session error, the remaining modes are not run', flush=True)
            break
    summary['finished'] = datetime.now().astimezone().isoformat()
    (OUT / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n')
    print('COMPLETE modes=' + ','.join(m['mode'] for m in summary['modes']), flush=True)


if __name__ == '__main__':
    main()
