#!/usr/bin/env python3
"""mmap_probe.py <журнал> <стоп-файл> [пауза,с=0.25] [порог,мс=2] — GPU LAB: щуп mmap-замка процесса движка.
Каждые <пауза> с читает 8 байт стека движка через process_vm_readv (берёт mmap-замок движка на чтение на микросекунды).
Если замок занят другим процессом (например, монитор читает /proc/<pid>/smaps_rollup — для движка это ~2 с), щуп ждёт:
длительность ожидания = оставшееся время удержания замка. Пишет: строку на каждый случай > порога (t, pid, ожидание с),
раз в минуту — сводку (число щупов, максимум, среднее). Останавливается появлением стоп-файла.
Запуск: taskset -c 48 nice -n 19 python3 mmap_probe.py …"""
import ctypes
import os
import sys
import time

log, stop = sys.argv[1], sys.argv[2]
pause = float(sys.argv[3]) if len(sys.argv) > 3 else 0.25
thr = (float(sys.argv[4]) if len(sys.argv) > 4 else 2.0) / 1000.0

libc = ctypes.CDLL(None, use_errno=True)


class IOVec(ctypes.Structure):
    _fields_ = [('base', ctypes.c_void_p), ('len', ctypes.c_size_t)]


def pvread(pid, local, addr, n):
    """process_vm_readv(pid, local, 1, remote, 1, 0) — в модуль os Python этой функции нет, вызов через ctypes."""
    li = IOVec(ctypes.cast(local, ctypes.c_void_p), n)
    ri = IOVec(ctypes.c_void_p(addr), n)
    if libc.process_vm_readv(pid, ctypes.byref(li), 1, ctypes.byref(ri), 1, 0) < 0:
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err))


def engine():
    """(pid, адрес в стеке) — движок по comm; адрес — startstack из /proc/<pid>/stat (поле 28)."""
    for d in os.listdir('/proc'):
        if not d.isdigit():
            continue
        try:
            with open(f'/proc/{d}/comm') as f:
                if not f.read().startswith('strata'):
                    continue
            with open(f'/proc/{d}/stat') as f:
                a = f.read().rpartition(')')[2].split()
            if len(a) >= 26 and int(a[25]) > 0:
                return int(d), int(a[25]) - 64
        except (OSError, ValueError, IndexError):
            continue
    return None, None


pid = addr = None
buf = ctypes.create_string_buffer(8)
n = slow = 0
t_sum = t_max = 0.0
t_beat = time.time()
with open(log, 'a', buffering=1) as out:
    out.write(f'# start {time.time():.3f} pause={pause} thr_ms={thr * 1000:.1f}\n')
    while not os.path.exists(stop):
        if pid is None or not os.path.isdir(f'/proc/{pid}'):
            pid, addr = engine()
        if pid is not None:
            t0 = time.time()
            try:
                pvread(pid, buf, addr, 8)
                dt = time.time() - t0
            except OSError as e:
                dt = None
                if e.errno not in (3, 5):                      # ESRCH / EIO после смены процесса — не ошибка
                    out.write(f'{t0:.3f} {pid} ERR {e.errno}\n')
            if dt is not None:
                n += 1
                t_sum += dt
                t_max = max(t_max, dt)
                if dt > thr:
                    slow += 1
                    out.write(f'{t0:.3f} {pid} {dt:.4f}\n')
        now = time.time()
        if now - t_beat >= 60.0:
            out.write(f'# beat {now:.3f} probes={n} slow={slow} mean_ms={1000 * t_sum / n if n else 0:.3f} max_ms={1000 * t_max:.1f}\n')
            n = slow = 0
            t_sum = t_max = 0.0
            t_beat = now
        time.sleep(pause)
    out.write(f'# stop {time.time():.3f}\n')
