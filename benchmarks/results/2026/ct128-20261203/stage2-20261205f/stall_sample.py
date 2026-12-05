#!/usr/bin/env python3
"""stall_sample.py — GPU LAB: пробник остановок движка. Каждые 0,15 с снимает состояние потоков процесса движка (strata),
счётчики памяти и ввода-вывода (система и cgroup), давление PSI; пишет JSON-строки в журнал.
Запуск: taskset -c 48 nice -n 19 python3 stall_sample.py <часы> <журнал>. Потоки движка — по comm, начинающемуся с "strata" (процесс называет себя strata-host).
Открытие 05.12: в части запросов 64K карта простаивает 1,4-2,3 с перед первым токеном (S3 и S2, v0.2.26); причина не установлена —
пробник показывает, что в это время делают потоки движка и система (R — считают, D — ждут ввод-вывод, S — спят)."""
import json
import os
import sys
import time
from pathlib import Path

PERIOD = 0.15
HOURS = float(sys.argv[1]) if len(sys.argv) > 1 else 6.0
OUT = open(sys.argv[2], 'a', buffering=1 << 16) if len(sys.argv) > 2 else sys.stdout
VM = ('pgpgin', 'pgpgout', 'pgmajfault', 'pswpin', 'pswpout', 'pgscan_direct', 'pgsteal_direct', 'allocstall_normal',
      'compact_stall', 'oom_kill', 'pgfault')
MEM = ('anon', 'file', 'pgmajfault', 'pgscan', 'pgsteal', 'workingset_refault_file', 'file_mapped')
CG = Path('/sys/fs/cgroup')


def read(p):
    try:
        with open(p, 'rb') as f:
            return f.read().decode('utf-8', 'replace')
    except OSError:
        return ''


def kv_int(text):
    """«key value» и «key: value kB» (meminfo) → словарь целых."""
    out = {}
    for line in text.splitlines():
        parts = line.replace(':', '').split()
        if len(parts) >= 2 and parts[1].isdigit():
            out[parts[0]] = int(parts[1])
    return out


def psi(name):
    out = []
    for line in read(f'/proc/pressure/{name}').splitlines():
        for item in line.split()[1:]:
            if item.startswith('total='):
                out.append(int(item[6:]))
    return out


def psi_cg(name):
    out = []
    for line in read(CG / f'{name}.pressure').splitlines():
        for item in line.split()[1:]:
            if item.startswith('total='):
                out.append(int(item[6:]))
    return out


def io_stat():
    r = w = 0
    for line in read(CG / 'io.stat').splitlines():
        for item in line.split()[1:]:
            k, _, v = item.partition('=')
            if k == 'rbytes':
                r += int(v)
            elif k == 'wbytes':
                w += int(v)
    return [r, w]


def engines():
    out = []
    for d in os.listdir('/proc'):
        if d.isdigit() and read(f'/proc/{d}/comm').strip().startswith('strata'):   # движок называет себя strata-host
            out.append(int(d))
    return out


def threads(pid, prev, names):
    """Состояния потоков: счётчики по состояниям; считавшие (прирост CPU за такт) и ждущие (D) — списком."""
    counts, run, wait = {}, [], []
    try:
        tids = os.listdir(f'/proc/{pid}/task')
    except OSError:
        return None, prev, names
    for tid in tids:
        s = read(f'/proc/{pid}/task/{tid}/stat')
        if not s:
            continue
        a = s.rpartition(')')[2].split()          # после comm: state utime stime …
        if len(a) < 14:
            continue
        state, cpu = a[0], int(a[1]) + int(a[2])    # state, utime + stime (такты)
        counts[state] = counts.get(state, 0) + 1
        if state in ('R', 'D') or prev.get(tid) != cpu:
            if tid not in names:
                names[tid] = read(f'/proc/{pid}/task/{tid}/comm').strip()[:15]
            if state == 'D':
                wait.append([int(tid), names[tid], read(f'/proc/{pid}/task/{tid}/wchan').strip()[:24]])
            elif prev.get(tid) is not None:
                run.append([int(tid), names[tid], cpu - prev[tid], state])
        prev[tid] = cpu
    return [counts, run, wait], prev, names


pids, prev, names, last_scan = [], {}, {}, 0.0
t_end = time.time() + HOURS * 3600
while time.time() < t_end:
    t0 = time.time()
    if t0 - last_scan > 2.0 or not pids or not all(os.path.isdir(f'/proc/{p}') for p in pids):
        pids = [p for p in engines() if os.path.isdir(f'/proc/{p}/task')]
        last_scan = t0
    th = None
    if pids:
        th, prev, names = threads(pids[0], prev, names)
    mi = kv_int(read('/proc/meminfo'))
    rec = {'t': round(t0, 3), 'pid': pids[0] if pids else None, 'thr': th,
           'vm': {k: v for k, v in kv_int(read('/proc/vmstat')).items() if k in VM},
           'cg': {k: v for k, v in kv_int(read(CG / 'memory.stat')).items() if k in MEM},
           'io': io_stat(), 'psi': [psi_cg('memory'), psi_cg('io'), psi_cg('cpu'), psi('memory'), psi('io'), psi('cpu')],
           'mi': [mi.get('MemAvailable'), mi.get('Dirty'), mi.get('Writeback')], 'load': read('/proc/loadavg').split()[3]}
    OUT.write(json.dumps(rec, separators=(',', ':')) + '\n')
    dt = PERIOD - (time.time() - t0)
    if dt > 0:
        time.sleep(dt)
OUT.close()
