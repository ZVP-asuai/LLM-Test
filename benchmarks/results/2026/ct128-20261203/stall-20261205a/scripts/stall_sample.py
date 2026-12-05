#!/usr/bin/env python3
"""stall_sample.py — GPU LAB: пробник остановок движка (версия 3). Каждые 0,15 с снимает состояние потоков процесса движка
(strata), счётчики памяти и ввода-вывода (система и cgroup), давление PSI; пишет JSON-строки в журнал.
Запуск: taskset -c 48 nice -n 19 python3 stall_sample.py <часы> <журнал>. Потоки движка — по comm, начинающемуся с "strata".
Открытие 05.12: в части запросов карта простаивает 1-2,3 с перед первым токеном (S3 и S2, v0.2.26). Первый пойманный случай
(05.12 03:20, A, 128K r2): главный поток движка всё это время стоит в D внутри системного вызова brk (wchan __do_sys_brk).
Версия 2: для ждущего потока (D) — номер и аргументы системного вызова (/proc/<tid>/syscall); при остановке — снимок всех
задач контейнера, которые считают (R) или ждут (D), чтобы видеть, кто в это время работает (читатели /proc движка держат
его mmap-замок). Версия 3: исправлен расход CPU на поток (utime + stime; в версиях 1-2 по ошибке суммировались ppid и pgrp)."""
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
CALM = ('futex', 'do_poll', 'poll_schedule', 'do_select', 'hrtimer_nanosleep', 'do_epoll_wait', 'epoll', 'inet_csk_accept',
        'sk_wait_data', 'do_syscall_64', 'pipe_read', 'do_wait', 'sigsuspend', 'schedule_timeout', 'do_signal_stop')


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
        if d.isdigit() and read(f'/proc/{d}/comm').strip().startswith('strata'):
            out.append(int(d))
    return out


def task_stat(path):
    s = read(path)
    a = s.rpartition(')')[2].split()          # после comm: state ppid pgrp session tty tpgid flags minflt cminflt majflt cmajflt utime stime …
    return (a[0], int(a[11]) + int(a[12])) if len(a) >= 13 else None   # utime + stime (тики) — в версиях 1-2 ошибочно брались ppid + pgrp


def threads(pid, prev, names):
    """Состояния потоков: счётчики по состояниям; считавшие (прирост CPU за такт) и ждущие (D, с wchan и syscall) — списком."""
    counts, run, wait, stuck = {}, [], [], []
    try:
        tids = os.listdir(f'/proc/{pid}/task')
    except OSError:
        return None, prev, names, False
    for tid in tids:
        ts = task_stat(f'/proc/{pid}/task/{tid}/stat')
        if ts is None:
            continue
        state, cpu = ts
        counts[state] = counts.get(state, 0) + 1
        if state in ('R', 'D') or prev.get(tid) != cpu:
            if tid not in names:
                names[tid] = read(f'/proc/{pid}/task/{tid}/comm').strip()[:15]
            if state == 'D':
                sc = read(f'/proc/{pid}/task/{tid}/syscall').split()
                wait.append([int(tid), names[tid], read(f'/proc/{pid}/task/{tid}/wchan').strip()[:24],
                             sc[:7] if sc and sc[0].lstrip('-').isdigit() else sc[:1]])
                stuck = True
            elif prev.get(tid) is not None:
                run.append([int(tid), names[tid], cpu - prev[tid], state])
        prev[tid] = cpu
    return [counts, run, wait], prev, names, stuck


def snapshot(skip):
    """Задачи контейнера вне движка, которые считают (R) или ждут (D), либо спят в необычном месте: [pid, comm, tid, state, wchan, syscall]."""
    out = []
    for p in os.listdir('/proc'):
        if not p.isdigit() or int(p) == skip or int(p) == os.getpid():
            continue
        try:
            tids = os.listdir(f'/proc/{p}/task')
        except OSError:
            continue
        comm = read(f'/proc/{p}/comm').strip()[:14]
        for tid in tids:
            ts = task_stat(f'/proc/{p}/task/{tid}/stat')
            if ts is None:
                continue
            state = ts[0]
            wc = read(f'/proc/{p}/task/{tid}/wchan').strip()[:28] if state != 'R' else ''
            if state in ('R', 'D') or (wc and not wc.startswith(CALM)):
                sc = read(f'/proc/{p}/task/{tid}/syscall').split() if state != 'R' else []
                out.append([int(p), comm, int(tid), state, wc, sc[:2]])
    return out[:60]


pids, prev, names, last_scan = [], {}, {}, 0.0
t_end = time.time() + HOURS * 3600
while time.time() < t_end:
    t0 = time.time()
    if t0 - last_scan > 2.0 or not pids or not all(os.path.isdir(f'/proc/{p}') for p in pids):
        pids = [p for p in engines() if os.path.isdir(f'/proc/{p}/task')]
        last_scan = t0
    th, stuck = None, False
    if pids:
        th, prev, names, stuck = threads(pids[0], prev, names)
    mi = kv_int(read('/proc/meminfo'))
    rec = {'t': round(t0, 3), 'v': 3, 'pid': pids[0] if pids else None, 'thr': th,
           'vm': {k: v for k, v in kv_int(read('/proc/vmstat')).items() if k in VM},
           'cg': {k: v for k, v in kv_int(read(CG / 'memory.stat')).items() if k in MEM},
           'io': io_stat(), 'psi': [psi_cg('memory'), psi_cg('io'), psi_cg('cpu'), psi('memory'), psi('io'), psi('cpu')],
           'mi': [mi.get('MemAvailable'), mi.get('Dirty'), mi.get('Writeback')], 'load': read('/proc/loadavg').split()[3]}
    if stuck:                                   # остановка: кто в контейнере в это время работает
        rec['snap'] = snapshot(pids[0] if pids else 0)
        rec['snap_ms'] = round((time.time() - t0) * 1000, 1)
    OUT.write(json.dumps(rec, separators=(',', ':')) + '\n')
    dt = PERIOD - (time.time() - t0)
    if dt > 0:
        time.sleep(dt)
OUT.close()
