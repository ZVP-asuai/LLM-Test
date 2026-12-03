#!/usr/bin/env python3
"""pack_vram.py — отбирает результаты проверки VRAM из локального evidence в каталог репозитория.

    python -I pack_vram.py <evidence_run1> <evidence_run2> <каталог_репозитория>

Полные телеметрии остаются в evidence; в репозиторий идут компактные CSV (0.5 с) и сводка.
"""
import csv
import json
import shutil
import sys
from pathlib import Path

RUN1, RUN2, OUT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
SLOTS = [(RUN1 / 'runs/vram-20261203', 5, 'run1'), (RUN1 / 'runs/vram-20261203', 6, 'run1'),
         (RUN2 / 'runs/vram-20261203-slot1', 1, 'slot1')]
FIELDS = ['core_c', 'power_w', 'mem_used_mib', 'util_pct', 'sm_mhz', 'throttle', 'gen', 'width']


def telemetry_csv(src, dst):
    n = 0
    with src.open(encoding='utf-8') as f, dst.open('w', newline='', encoding='utf-8') as g:
        w = csv.writer(g)
        w.writerow(['t_s'] + FIELDS)
        for line in f:
            r = json.loads(line)
            v = r['v']
            w.writerow([r['t']] + [v[k] for k in FIELDS])
            n += 1
    return n


def dmon_max(src):
    out = {}
    for line in src.read_text(encoding='utf-8', errors='replace').splitlines():
        f = line.split()
        if len(f) < 24 or f[0][0] == '#':
            continue
        g = out.setdefault(f[2], {'rx_max': 0.0, 'tx_max': 0.0, 'fb_max': 0.0, 'bar1_max': 0.0, 'lines': 0})
        g['rx_max'] = max(g['rx_max'], float(f[-2]))
        g['tx_max'] = max(g['tx_max'], float(f[-1]))
        g['fb_max'] = max(g['fb_max'], float(f[16]))      # fb, MiB занятой памяти
        g['bar1_max'] = max(g['bar1_max'], float(f[17]))  # bar1, MiB
        g['lines'] += 1
    return out


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    summary = {'binary_sha256': None, 'source_sha256': None, 'slots': []}
    for root, slot, part in SLOTS:
        d = root / f'slot{slot}'
        rec = json.loads((d / 'result.json').read_text(encoding='utf-8'))
        cfg = json.loads((d / 'config.json').read_text(encoding='utf-8'))
        target = OUT / part / f'slot{slot}'
        target.mkdir(parents=True, exist_ok=True)
        # *.log игнорируется .gitignore — журналы в репозиторий идут как .txt
        shutil.copyfile(d / 'config.json', target / 'config.json')
        shutil.copyfile(d / 'result.json', target / 'result.json')
        shutil.copyfile(d / 'vram_check.log', target / 'vram_check.txt')
        n = telemetry_csv(d / 'telemetry.jsonl', target / 'telemetry.csv')
        dm = dmon_max(d / 'dmon.txt')
        summary['binary_sha256'] = cfg['binary_sha256']
        summary['slots'].append({
            'part': part, 'slot': slot, 'uuid': rec['uuid'], 'bus': rec['bus'], 'result': rec['result'],
            'exit_code': rec['exit_code'], 'wall_s': rec['wall_s'], 'check': rec['check'], 'peak': rec['peak'],
            'links_under_load': rec['links_under_load'], 'throttle_masks': rec['throttle_masks'],
            'telemetry_samples': n, 'dmon': dm, 'after': rec['after'], 'cooldown': rec['cooldown'],
            'seed': cfg['seed'], 'stress_s': cfg['stress_s']})
    # исходники как использованы: версии run_vram.py восстанавливает restore_vram_runners.py
    (OUT / 'run1').mkdir(exist_ok=True)
    (OUT / 'slot1').mkdir(exist_ok=True)
    shutil.copyfile(RUN1 / 'harness/vram_check.cu', OUT / 'vram_check.cu')
    shutil.copyfile(RUN1 / 'runs/vram-20261203/summary.json', OUT / 'run1/summary.json')
    shutil.copyfile(RUN2 / 'runs/vram-20261203-slot1/summary.json', OUT / 'slot1/summary.json')
    shutil.copyfile(RUN1 / 'logs/vram-20261203.log', OUT / 'run1/runner.txt')
    shutil.copyfile(RUN2 / 'logs/vram-20261203-slot1.log', OUT / 'slot1/runner.txt')
    smoke = OUT / 'smoke' / 'slot6'
    smoke.mkdir(parents=True, exist_ok=True)
    for name in ('config.json', 'result.json'):
        shutil.copyfile(RUN1 / 'runs/vram-smoke/slot6' / name, smoke / name)
    shutil.copyfile(RUN1 / 'runs/vram-smoke/slot6/vram_check.log', smoke / 'vram_check.txt')
    (OUT / 'vram-summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    for s in summary['slots']:
        c = s['check']
        print(f"slot {s['slot']} {s['bus']} {s['result']} tested {c['vram_tested_mib']} MiB ({c['vram_tested_pct']}%) "
              f"gemm {c['gemm_iters']} bad {c['gemm_bad_iters']} sweeps {c['sweeps']} err {c['sweep_errors']} "
              f"{c['gemm_tflops_avg']} TFLOPS stress {c['stress_s']} s maxT {c['max_temp_c']} maxP {c['max_power_w']} "
              f"pauses {c['thermal_pauses']} links {s['links_under_load']} dmon {s['dmon']} after {s['after']}")


if __name__ == '__main__':
    main()
