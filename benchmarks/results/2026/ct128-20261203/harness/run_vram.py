#!/usr/bin/env python3
"""run_vram.py — последовательная проверка VRAM карт CT128 (GPU LAB, этап 0).

Только измерение, ничего не меняет в настройках карт. Никогда не нагружает две карты
одновременно. Останов: ядро >= 68 C или чужой процесс на GPU.

    taskset -c 52 python3 run_vram.py <каталог_результатов> [секунды_стресса=600] [слоты=5,6,1]
"""
import csv
import fcntl
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

LAB = Path('/ct128-lab-20261203')
BIN = LAB / 'build/vram_check'
OUT = Path(sys.argv[1])
STRESS_S = int(sys.argv[2]) if len(sys.argv) > 2 else 600
SLOTS = [int(s) for s in (sys.argv[3] if len(sys.argv) > 3 else '5,6,1').split(',')]
UUID = {1: 'GPU-c09aac19-fd84-407a-8c4c-064b2b6eb6f2',
        5: 'GPU-aa42097d-2b47-ab10-22a4-dd204c234933',
        6: 'GPU-367a0837-21e4-64b8-d522-5cc3cf7297b2'}
LIMIT = {1: 300, 5: 290, 6: 290}
STOP_C = 68      # останов по плану испытаний
IDLE_C = 50      # предусловие: холоднее этой температуры
COOL_C = 40      # ожидание между картами
IDLE_MIB = 64
HEADER = ['index', 'uuid', 'bus', 'core_c', 'mem_used_mib', 'power_w', 'limit_w', 'util_pct',
          'sm_mhz', 'throttle', 'gen', 'width']
FEATURE = ('index,uuid,pci.bus_id,temperature.gpu,memory.used,power.draw,power.limit,utilization.gpu,'
           'clocks.current.graphics,clocks_throttle_reasons.active,pcie.link.gen.current,'
           'pcie.link.width.current')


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
    """Счётчик PCIe 'Replays Since Reset' по UUID из nvidia-smi -q."""
    out, uuid = {}, None
    for line in command('nvidia-smi', '-q').splitlines():
        m = re.search(r'GPU UUID\s*:\s*(\S+)', line)
        if m:
            uuid = m.group(1)
        m = re.search(r'Replays Since Reset\s*:\s*(\d+)', line)
        if m and uuid:
            out[uuid] = int(m.group(1))
    return out


def available_ram_mib():
    for line in Path('/proc/meminfo').read_text().splitlines():
        if line.startswith('MemAvailable:'):
            return int(line.split()[1]) // 1024


def precondition():
    s = sample()
    if set(s) != set(UUID.values()):
        raise RuntimeError('GPU set differs from the expected three')
    rows = apps()
    if rows:
        raise RuntimeError('GPU processes present: %r' % (rows,))
    for slot, uuid in UUID.items():
        r = s[uuid]
        if float(r['mem_used_mib']) >= IDLE_MIB:
            raise RuntimeError(f'slot {slot}: VRAM busy {r["mem_used_mib"]} MiB')
        if float(r['core_c']) >= IDLE_C:
            raise RuntimeError(f'slot {slot}: too warm {r["core_c"]} C')
        if float(r['limit_w']) != LIMIT[slot]:
            raise RuntimeError(f'slot {slot}: power limit {r["limit_w"]}')
    if available_ram_mib() < 64 * 1024:
        raise RuntimeError('less than 64 GiB available RAM')
    return s


def cooldown(uuid, target_c, max_s):
    t0 = time.monotonic()
    while True:
        t = float(sample()[uuid]['core_c'])
        if t <= target_c or time.monotonic() - t0 > max_s:
            return {'target_c': target_c, 'reached': t <= target_c, 'final_c': t,
                    'wait_s': round(time.monotonic() - t0, 1)}
        time.sleep(2)


def wait_idle(max_s=300):
    """Ждёт, пока ВСЕ карты не станут холоднее предусловия: после проверки одной карты
    тёплой может остаться другая, и предусловие откажет до начала следующей."""
    t0 = time.monotonic()
    while True:
        s = sample()
        warm = max(float(r['core_c']) for r in s.values())
        if warm < IDLE_C or time.monotonic() - t0 > max_s:
            return {'wait_s': round(time.monotonic() - t0, 1), 'max_core_c': warm}
        time.sleep(2)


def sha256(path):
    with open(path, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def run_slot(slot):
    uuid = UUID[slot]
    directory = OUT / f'slot{slot}'
    directory.mkdir()
    info = cooldown(uuid, COOL_C, 300)
    idle = wait_idle()
    initial = precondition()
    rep_before = replays()
    seed = 20261203 + slot
    (directory / 'config.json').write_text(json.dumps(
        {'slot': slot, 'uuid': uuid, 'bus': initial[uuid]['bus'], 'stress_s': STRESS_S, 'seed': seed,
         'binary': str(BIN), 'binary_sha256': sha256(BIN),
         'env': {'CUDA_VISIBLE_DEVICES': uuid, 'CUDA_DEVICE_ORDER': 'PCI_BUS_ID'},
         'cpus': {'runner': 52, 'binary': 48, 'dmon': 50}}, indent=2) + '\n')
    log = (directory / 'vram_check.log').open('w')
    dmon_log = (directory / 'dmon.txt').open('w')
    telemetry = (directory / 'telemetry.jsonl').open('w')
    dmon = subprocess.Popen(['taskset', '-c', '50', 'nvidia-smi', 'dmon', '-s', 'pucvmet', '-d', '1', '-o', 'DT'],
                            stdout=dmon_log, stderr=subprocess.STDOUT)
    env = dict(os.environ, CUDA_VISIBLE_DEVICES=uuid, CUDA_DEVICE_ORDER='PCI_BUS_ID')
    started = time.monotonic()
    proc = subprocess.Popen(['taskset', '-c', '48', str(BIN), uuid, str(STRESS_S), str(seed)],
                            env=env, stdout=log, stderr=subprocess.STDOUT)
    stop_reason = None
    peak = {'core_c': 0.0, 'power_w': 0.0, 'mem_used_mib': 0.0}
    links = Counter()
    throttles = Counter()
    n = 0
    try:
        while proc.poll() is None:
            r = sample()[uuid]
            telemetry.write(json.dumps({'t': round(time.monotonic() - started, 2), 'v': r}) + '\n')
            peak['core_c'] = max(peak['core_c'], float(r['core_c']))
            peak['power_w'] = max(peak['power_w'], float(r['power_w']))
            peak['mem_used_mib'] = max(peak['mem_used_mib'], float(r['mem_used_mib']))
            links[f"x{r['width']} gen{r['gen']}"] += 1
            throttles[r['throttle']] += 1
            if stop_reason is None and float(r['core_c']) >= STOP_C:
                stop_reason = f'GUARD_STOP core {r["core_c"]} C >= {STOP_C}'
                proc.terminate()
            if n % 10 == 0:
                for row in apps():
                    if row[0].strip() != uuid or int(row[1]) != proc.pid:
                        stop_reason = stop_reason or f'FOREIGN_PROCESS {row}'
                        proc.terminate()
            n += 1
            time.sleep(0.5)
    finally:
        if proc.poll() is None:
            proc.kill()
        dmon.terminate()
        for f in (telemetry, log, dmon_log):
            f.close()
    wall = round(time.monotonic() - started, 1)
    time.sleep(2)
    final = sample()[uuid]
    rep_after = replays()
    result = None
    for line in (directory / 'vram_check.log').read_text().splitlines():
        if line.startswith('RESULT '):
            result = json.loads(line[7:])
    rec = {'slot': slot, 'uuid': uuid, 'bus': initial[uuid]['bus'], 'cooldown': info, 'wait_idle': idle,
           'exit_code': proc.returncode, 'wall_s': wall, 'stop_reason': stop_reason,
           'result': (result or {}).get('result', 'ERROR'), 'check': result,
           'peak': peak, 'links_under_load': dict(links), 'throttle_masks': dict(throttles),
           'telemetry_samples': n,
           'replays_before': rep_before.get(uuid), 'replays_after': rep_after.get(uuid),
           'after': {'core_c': float(final['core_c']), 'mem_used_mib': float(final['mem_used_mib'])},
           'ram_available_mib_after': available_ram_mib()}
    (directory / 'result.json').write_text(json.dumps(rec, ensure_ascii=False, indent=2) + '\n')
    return rec


def main():
    if subprocess.check_output(['hostname'], text=True).strip() != 'llm-test-128':
        raise SystemExit('Unexpected host')
    if not BIN.is_file():
        raise SystemExit(f'Missing binary {BIN}')
    OUT.mkdir(parents=True, exist_ok=False)
    lock = open(LAB / 'gpu.lock', 'a')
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
    summary = {'started': datetime.now().astimezone().isoformat(), 'stress_s': STRESS_S,
               'binary_sha256': sha256(BIN), 'slots': []}
    for slot in SLOTS:
        print(f'SLOT {slot} start {datetime.now().astimezone().isoformat()}', flush=True)
        try:
            rec = run_slot(slot)
        except Exception as exc:  # предусловие не выполнено или сбой стенда
            rec = {'slot': slot, 'result': 'ERROR', 'error': repr(exc)}
        summary['slots'].append(rec)
        print('SLOT_RESULT ' + json.dumps(rec, ensure_ascii=False), flush=True)
        if rec.get('exit_code') == 2:
            print('STOP: exit code 2 (CUDA error or refusal), the remaining slots are not run', flush=True)
            break
    summary['finished'] = datetime.now().astimezone().isoformat()
    summary['pass'] = all(r.get('result') == 'PASS' for r in summary['slots']) and len(summary['slots']) == len(SLOTS)
    (OUT / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n')
    print('COMPLETE pass=' + str(summary['pass']), flush=True)


if __name__ == '__main__':
    main()
