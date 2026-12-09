#!/usr/bin/env python3
# c5-windows-analyze.py — цикл 5: разбор вооружённых окон. Каждая проба (c5-probes-ARM.jsonl) получает:
#   (1) долю интервала, покрытую синтетической нагрузкой на процессорах соседа (c5-synth.txt; интервал NOTE ... INVALID
#       не учитывается), (2) метку нагрузки CT131 от хостового драйвера за время пробы (c5-armed-host*.out),
#   (3) среднюю нагрузку CT131 по пассивному сэмплеру (c5-host-sampler*.out; окно сэмплера может не покрывать пробу).
# Класс: SYN — синтетическая нагрузка покрывает >=50 % пробы; LOAD — реальная нагрузка CT131 >=90 %; IDLE — <50 %;
# MID — прочее. Первая проба после загрузки экземпляра помечается 'first' (холодный expert cache) и в медианы не входит.
import json, re, glob, statistics as st
D = '/root/strata-research-20261208'
def secs(t):
    h, m, s = t.split(':'); return int(h) * 3600 + int(m) * 60 + int(s)
def hms(x):
    return '%02d:%02d:%02d' % (x // 3600, x % 3600 // 60, x % 60)
# --- синтетические интервалы
inval, syn, pend = [], [], {}
for l in open(D + '/c5-synth.txt'):
    m = re.match(r'NOTE (BASE|PIN) (\d\d:\d\d:\d\d)-(\d\d:\d\d:\d\d) INVALID', l)
    if m: inval.append((m.group(1), secs(m.group(2)))); continue
    m = re.match(r'(BASE|PIN) start (\d\d:\d\d:\d\d)', l)
    if m: pend[m.group(1)] = secs(m.group(2)); continue
    m = re.match(r'(BASE|PIN) end (\d\d:\d\d:\d\d)', l)
    if m and m.group(1) in pend: syn.append((m.group(1), pend.pop(m.group(1)), secs(m.group(2))))
syn = [s for s in syn if (s[0], s[1]) not in inval]
print('synthetic intervals (valid):', [(a, hms(b), hms(c)) for a, b, c in syn])
print('synthetic intervals (INVALID, excluded):', [(a, hms(b)) for a, b in inval])
# --- метки драйвера и моменты готовности экземпляров
lab, ready = {}, {}
for f in sorted(glob.glob(D + '/c5-armed-host*.out')):
    for l in open(f, errors='replace'):
        m = re.match(r'(\d\d:\d\d:\d\d) (ARM[SK]-(?:BASE|PIN)-\d{6}) load_during=(\d+)%', l)
        if m: lab.setdefault(m.group(2), (m.group(1), int(m.group(3))))
        m = re.match(r'ARM_READY (BASE|PIN) (\d\d:\d\d:\d\d)', l)
        if m: ready.setdefault(m.group(1), []).append(secs(m.group(2)))
# --- сэмплер
samp = {}
for fn in ('c5-host-sampler.out', 'c5-host-sampler2.out'):
    try:
        for l in open(D + '/' + fn, errors='replace'):
            m = re.match(r'T (\d\d:\d\d:\d\d) ct131_cpu=(\d+)%', l)
            if m: samp.setdefault(fn, []).append((secs(m.group(1)), int(m.group(2))))
    except FileNotFoundError:
        print('sampler file missing:', fn)
for fn, v in samp.items():
    print('sampler %s: %d samples %s..%s' % (fn, len(v), hms(v[0][0]) if v else '-', hms(v[-1][0]) if v else '-'))
def smean(a, b):
    v = [x for f in samp for (t, x) in samp[f] if a - 2 <= t <= b + 2]
    return (sum(v) / len(v), len(v)) if v else (None, 0)
# --- пробы
rows = []
for l in open(D + '/c5-probes-ARM.jsonl'):
    try:
        r = json.loads(l)
    except Exception:
        continue
    s = r.get('summary') or {}
    m = re.match(r'ARM[SK]-(BASE|PIN)-(\d{6})$', s.get('tag', ''))
    if not m or s.get('agg_decode_correct_tok_s') is None:
        continue
    g = m.group(2); start = int(g[:2]) * 3600 + int(g[2:4]) * 60 + int(g[4:6])
    wall = s.get('wall_s') or 0.0
    inst, a, b = m.group(1), start, start + wall
    cov = 0.0
    for (si, s0, s1) in syn:
        if si == inst: cov += max(0.0, min(b, s1) - max(a, s0))
    cov = cov / wall if wall > 0 else 0.0
    dl = lab.get(s['tag'], (None, None))[1]
    sm, sn = smean(a, b)
    real = dl if dl is not None else (None if sm is None else round(sm))
    if cov >= 0.5: cls = 'SYN'
    elif real is None: cls = 'NOLABEL'
    elif real >= 90: cls = 'LOAD'
    elif real < 50: cls = 'IDLE'
    else: cls = 'MID'
    first = any(0 <= a - t0 <= 20 for t0 in ready.get(inst, []))
    rows.append(dict(tag=s['tag'], inst=inst, kind='8K' if 'ARMK' in s['tag'] else 'short', start=a,
                     ntok=s.get('total_tokens'), dec=s['agg_decode_correct_tok_s'], fin=str(s.get('finishes')),
                     cov=cov, dl=dl, sm=sm, sn=sn, cls=cls, first=first))
rows.sort(key=lambda r: r['start'])
print()
print('probes before 08:04 (driver v1/v2, mixed instances — see report section on incidents):')
for r in rows:
    if r['start'] < secs('08:04:00'):
        print('  %s %-4s %-5s tok=%s dec=%s fin=%s' % (hms(r['start']), r['inst'], r['kind'], r['ntok'], r['dec'], r['fin']))
print()
print('clean windows (driver v4 PIN, v5 BASE, v6 PIN):')
print('%-8s %-16s %-4s %-5s %5s %7s %-10s %5s %6s %s %s' % ('start', 'tag', 'inst', 'kind', 'tok', 'dec', 'finish', 'syn%', 'ct131', 'sampler', 'class'))
for r in rows:
    if r['start'] >= secs('08:04:00'):
        print('%-8s %-16s %-4s %-5s %5s %7s %-10s %5d %6s %s %s%s' % (
            hms(r['start']), r['tag'], r['inst'], r['kind'], r['ntok'], r['dec'], r['fin'], round(r['cov'] * 100),
            r['dl'] if r['dl'] is not None else '-', ('%.0f%%(n=%d)' % (r['sm'], r['sn'])) if r['sm'] is not None else '-',
            r['cls'], ' first(cold)' if r['first'] else ''))
print()
print('medians (clean windows, without first probes):')
for inst in ('BASE', 'PIN'):
    for cls in ('IDLE', 'SYN', 'LOAD', 'MID', 'NOLABEL'):
        for kind in ('short', '8K'):
            v = [r['dec'] for r in rows if r['inst'] == inst and r['cls'] == cls and r['kind'] == kind and r['start'] >= secs('08:04:00') and not r['first']]
            if v:
                print('  %-4s %-8s %-5s n=%d median=%.1f values=%s' % (inst, cls, kind, len(v), st.median(v), v))
print()
print('temperature logs: max per file')
import os
for fn in sorted(glob.glob(D + '/c5-temp-*.log')):
    mx = 0; stops = 0
    for l in open(fn, errors='replace'):
        p = l.split()
        for x in p:
            if x.isdigit() and int(x) > mx and int(x) < 200: mx = int(x)
        if 'THERMAL_STOP' in l: stops += 1
    print('  %s max=%d thermal_stops=%d' % (os.path.basename(fn), mx, stops))
