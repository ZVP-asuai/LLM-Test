#!/usr/bin/env python3
# c5-analyze.py <ROUND>... — цикл 4: соединяет пробы (c5-probes-<ROUND>.jsonl) со строками движка (c5-log-<TAG>.txt)
# и с сэмплером хоста (c5-host-sampler.out): скорость, префилл, статистика драфта, нагрузка соседей в окне пробы.
# Конец батареи = время <TAG>_DONE из консоли цепочки минус ~2.5 с; окна проб восстановлены назад по wall_s (точность ~1-2 с).
import json, re, sys, math
D = '/root/strata-research-20261208'
ORDER = ['warm', 's1', 's2', 's3', 's4', '8k-r1', '8k-r2', '8k-r3', '128k-r1', '255k-r1']
LAB = {0, 4, 18, 19, 20, 22, 36, 42, 43, 44, 46, 47, 48, 49, 50, 52, 53, 56, 58, 59, 60, 61, 62, 63}
SIB = {32, 51, 54, 10, 11, 12, 14, 15, 16, 17, 21, 24, 26, 27, 28, 29}   # вторые гиперпотоки ядер пула/хоста вне набора CT128
pat = re.compile(r'prompt (\d+) tokens = (\d+) reused \+ (\d+) read in (\d+) ms \(([\d.]+) tok/s\), (\d+) generated in (\d+) ms '
                 r'\(([\d.]+) tok/s\), drafts accepted (\d+) of (\d+)')
host = []
try:
    for l in open(D + '/c5-host-sampler.out', errors='replace'):
        m = re.match(r'T (\d\d):(\d\d):(\d\d) ct131_cpu=(\d+)% hostcpu:(.*)', l)
        if not m:
            continue
        t = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
        other = sib = 0.0
        n = 0
        for tok in m.group(5).split():
            c, b = tok.rstrip('%').split(':')
            c = int(c.rstrip('*'))
            if c in LAB:
                continue
            b = float(b)
            other += b
            n += 1
            if c in SIB:
                sib += b
        host.append((t, int(m.group(4)), other, n, sib))
except FileNotFoundError:
    pass


def secs(hms):
    h, m, s = hms.split(':')
    return int(h) * 3600 + int(m) * 60 + int(s)


def hostwin(a, b):
    xs = [h for h in host if a <= h[0] <= b]
    if not xs:
        return None
    k = float(len(xs))
    return (sum(h[1] for h in xs) / k, sum(h[2] for h in xs) / k, sum(h[4] for h in xs) / k, len(xs))


rows = []
for rd in sys.argv[1:]:
    probes = {}
    try:
        for l in open('%s/c5-probes-%s.jsonl' % (D, rd)):
            s = json.loads(l)
            s = s.get('summary', s)
            probes[s['tag']] = s
    except FileNotFoundError:
        continue
    con = open('%s/chain-%s.console' % (D, rd), errors='replace').read()
    for m in re.finditer(r'=== (%s-\S+)_DONE (\d\d:\d\d:\d\d)' % rd, con):
        tag, tend = m.group(1), secs(m.group(2))
        try:
            lines = [pat.search(l) for l in open('%s/c5-log-%s.txt' % (D, tag), errors='replace') if 'generated in' in l]
        except FileNotFoundError:
            lines = []
        pr = [probes['%s-%s' % (tag, o)] for o in ORDER if '%s-%s' % (tag, o) in probes]
        t = tend - 2.5
        for i in range(len(pr) - 1, -1, -1):
            p = pr[i]
            t -= p['wall_s']
            e = lines[i] if i < len(lines) and lines[i] else None
            d = None
            if e:
                gen, ms, acc, dr = int(e.group(6)), int(e.group(7)), int(e.group(9)), int(e.group(10))
                passes = max(1, gen - acc)
                d = dict(ptok=int(e.group(1)), ttft_ms=int(e.group(4)), ptps=float(e.group(5)), gen=gen, ms=ms,
                         acc=acc, dr=dr, ar=100.0 * acc / max(1, dr), dpp=dr / float(passes), tpp=gen / float(passes), pms=ms / float(passes))
            rows.append((tag, ORDER[i], t, t + p['wall_s'], p['agg_decode_correct_tok_s'], p['total_tokens'], p.get('finishes', [''])[0], d))

print('tag           probe   tok/s  tokens fin    prefill(tok/s) drafts(acc/prop %) drafts/pass tok/pass pass_ms | host: ct131% other% sib% n')
for tag, o, a, b, tps, n, fin, d in rows:
    hw = hostwin(a, b)
    h = '%5.0f %6.0f %5.0f %2d' % hw if hw else 'n/a'
    dd = '%8.0f  %4d/%-4d %3.0f  %5.2f  %5.2f  %5.1f' % (d['ptps'], d['acc'], d['dr'], d['ar'], d['dpp'], d['tpp'], d['pms']) if d and d['ptok'] else '%8s  %4s/%-4s %3s  %5s  %5.2f  %5.1f' % ('-', d['acc'], d['dr'], '%.0f' % d['ar'], '%.2f' % d['dpp'], d['tpp'], d['pms']) if d else 'n/a'
    print('%-13s %-7s %6.1f %6d %-5s %s | %s' % (tag, o, tps, n, fin[:5], dd, h))


def corr(kind):
    pts = [(r[4], r[3] - r[2], r[7]['tpp'] if r[7] else None, hostwin(r[2], r[3])) for r in rows if r[1] in kind and r[7]]
    out = []
    for name, ix in (('tokens/pass', 2), ('ct131%', 3), ('other%', 4), ('sib%', 5)):
        xs, ys = [], []
        for tps, w, tpp, hw in pts:
            v = tpp if ix == 2 else (hw[ix - 3] if hw else None)
            if v is not None:
                xs.append(v)
                ys.append(tps)
        if len(xs) > 3:
            mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
            sxx = sum((x - mx) ** 2 for x in xs)
            syy = sum((y - my) ** 2 for y in ys)
            r = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / math.sqrt(sxx * syy) if sxx > 0 and syy > 0 else float('nan')
            out.append('%s r=%+.2f (n=%d)' % (name, r, len(xs)))
    return '; '.join(out)


print('\ncorrelation of decode tok/s with (all instances, fast state):')
print('  short s2-s4:', corr(('s2', 's3', 's4')))
print('  8K r1-r3   :', corr(('8k-r1', '8k-r2', '8k-r3')))
print('\nmedians by variant (s2-s4 / 8K):')
by = {}
for tag, o, a, b, tps, n, fin, d in rows:
    v = tag.split('-', 1)[1]
    if o in ('s2', 's3', 's4'):
        by.setdefault(v, [[], []])[0].append(tps)
    if o in ('8k-r1', '8k-r2', '8k-r3'):
        by.setdefault(v, [[], []])[1].append(tps)
for v, (s, k) in by.items():
    s.sort()
    k.sort()
    print('  %-6s short %s | median %.1f   8K %s | median %.1f' % (v, ' '.join('%.1f' % x for x in s), s[len(s) // 2], ' '.join('%.1f' % x for x in k), k[len(k) // 2]))
