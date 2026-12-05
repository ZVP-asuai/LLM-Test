#!/usr/bin/env python3
"""stall_reader.py <журнал> <стоп-файл> <пауза,с> [файл=smaps_rollup] — GPU LAB, опыт «читатель /proc движка»: в цикле читает
/proc/<pid движка>/<файл> целиком (такое чтение держит mmap-замок процесса на чтение, пока идёт обход) и пишет строку:
t, pid, длительность чтения (с), байт. Останавливается появлением стоп-файла. Запуск: taskset -c 48 nice -n 19 python3 …"""
import os
import sys
import time

log, stop, pause = sys.argv[1], sys.argv[2], float(sys.argv[3])
name = sys.argv[4] if len(sys.argv) > 4 else 'smaps_rollup'


def engine():
    for d in os.listdir('/proc'):
        if d.isdigit():
            try:
                with open(f'/proc/{d}/comm') as f:
                    if f.read().startswith('strata'):
                        return int(d)
            except OSError:
                pass
    return None


pid = None
with open(log, 'a', buffering=1) as out:
    out.write(f'# start {time.time():.3f} file={name} pause={pause}\n')
    while not os.path.exists(stop):
        if pid is None or not os.path.isdir(f'/proc/{pid}'):
            pid = engine()
        if pid is not None:
            t0 = time.time()
            try:
                with open(f'/proc/{pid}/{name}', 'rb') as f:
                    n = len(f.read())
                out.write(f'{t0:.3f} {pid} {time.time() - t0:.4f} {n}\n')
            except OSError as e:
                out.write(f'{t0:.3f} {pid} ERR {e.errno}\n')
        time.sleep(pause)
    out.write(f'# stop {time.time():.3f}\n')
