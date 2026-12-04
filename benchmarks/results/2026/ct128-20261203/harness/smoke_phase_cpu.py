#!/usr/bin/env python3
"""smoke_phase_cpu.py — переносит из measure.jsonl смоука среднюю загрузку CPU по фазам запроса
(prefill / decode: пул, CPU 0, CPU 63) в smoke-20261203-analysis.json.

    python -I smoke_phase_cpu.py <measure.jsonl> <smoke-20261203-analysis.json>
"""
import json
import sys
from pathlib import Path

rows = [json.loads(line) for line in Path(sys.argv[1]).read_text(encoding='utf-8').splitlines() if line.strip()]
out = Path(sys.argv[2])
analysis = json.loads(out.read_text(encoding='utf-8'))

phases = ('prefill_phase', 'decode_phase')
by_phase = {p: {} for p in phases}
kept = []
for r in rows:
    if r.get('case') == 'warmup':
        continue
    rec = {'case': r['case'], 'rep': r['rep']}
    for p in phases:
        means = r[p]['cpu_mean_pct']
        rec[p[:-6]] = {'cpu_mean_pct': {k: round(v, 1) for k, v in means.items()}, 'samples': r[p]['samples']}
        for k, v in means.items():
            by_phase[p].setdefault(k, []).append(v)
    kept.append(rec)

summary = {}
for p in phases:
    summary[p[:-6]] = {k: [round(min(v), 1), round(max(v), 1)] for k, v in by_phase[p].items()}
analysis['cpu']['phase_mean_pct'] = summary
analysis['cpu']['phase_note'] = ('среднее за фазу запроса по 6 запросам: [минимум, максимум] в %; пул — 18 ядер пула движка, '
                                 'cpu0 — хост-поток, cpu63 — вспомогательный поток')
old = analysis['rows']
for row, rec in zip(old, kept):  # порядок в measure.jsonl — порядок прогона, как и в rows
    assert (row['case'], row['rep']) == (rec['case'], rec['rep'])
    row['prefill'] = rec['prefill']
    row['decode'] = rec['decode']
out.write_text(json.dumps(analysis, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
print(json.dumps(summary))
