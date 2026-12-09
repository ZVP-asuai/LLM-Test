#!/usr/bin/env python3
# c5-armed-analyze.py — armed-пробы (c5-probes-ARM.jsonl): скорость декода против нагрузки CT131 в момент пробы.
# Тег ARM(S|K)-<TAG>-<ЧЧММСС>: S — короткий промпт (384 ток.), K — 8K (512 ток.). Нагрузка CT131 берётся из
# c5-host-sampler.out (пассивный хостовой сэмплер, ~2.5 с): для каждой пробы — среднее и максимум по окну пробы.
import json, re, statistics as st, sys
D = '/root/strata-research-20261208'
host = []
for l in open(D + '/c5-host-sampler.out'):
    m = re.match(r'T (\d\d):(\d\d):(\d\d) ct131_cpu=(\d+)%', l)
    if m:
        host.append((int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3)), int(m.group(4))))
host.sort()
def tsec(s):
    return int(s[0:2]) * 3600 + int(s[2:4]) * 60 + int(s[4:6])
def window(t0, dur):
    xs = [v for (t, v) in host if t0 - 1 <= t <= t0 + dur + 1]
    return (st.mean(xs) if xs else None, max(xs) if xs else None, len(xs))
rows = []
for l in open(D + '/c5-probes-ARM.jsonl'):
    try:
        r = json.loads(l)
    except Exception:
        continue
    s = r.get('summary', {})
    m = re.match(r'ARM(S|K)-([A-Z0-9]+)-(\d{6})$', s.get('tag', ''))
    if not m:
        continue
    kind, tag, stamp = m.groups()
    mean, mx, n = window(tsec(stamp), s.get('wall_s') or 0)
    rows.append((tag, kind, stamp, mean, mx, n, s.get('agg_decode_correct_tok_s'), s.get('wall_s'), s.get('total_tokens')))
rows.sort(key=lambda x: (x[0], x[1], x[2]))
print('tag       kind stamp   ct131_mean ct131_max n_smp  tok_s  wall_s  tokens')
for tag, kind, stamp, mean, mx, n, tps, wall, tok in rows:
    print('%-9s %-4s %s %9s %9s %6s %6s %7s %7s' % (tag, kind, stamp,
          ('%.0f%%' % mean) if mean is not None else 'n/a', ('%d%%' % mx) if mx is not None else 'n/a', n, tps, wall, tok))
print()
for tag in sorted(set(r[0] for r in rows)):
    for kind in ('S', 'K'):
        sel = [r for r in rows if r[0] == tag and r[1] == kind and r[6] is not None]
        if not sel:
            continue
        busy = [r[6] for r in sel if r[3] is not None and r[3] >= 90]
        idle = [r[6] for r in sel if r[3] is not None and r[3] < 50]
        f = lambda xs: ('n=%d median=%.1f min=%.1f max=%.1f' % (len(xs), st.median(xs), min(xs), max(xs))) if xs else 'n=0'
        print('%-9s %-3s  load>=90%%: %s | load<50%%: %s | all: %s' % (
            tag, 'short' if kind == 'S' else '8K', f(busy), f(idle), f([r[6] for r in sel])))
