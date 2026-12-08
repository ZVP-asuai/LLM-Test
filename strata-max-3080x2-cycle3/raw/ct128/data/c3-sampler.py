# c3-sampler.py <out> <duration_s> — каждые 0.5 с: занятость логических CPU (/proc/stat), потоки движка, частоты CPU
import os, sys, time, subprocess
OUT, DUR = sys.argv[1], float(sys.argv[2])
def cpus():
    d = {}
    for l in open('/proc/stat'):
        if l.startswith('cpu') and l[3].isdigit():
            p = l.split(); d[int(p[0][3:])] = [int(x) for x in p[1:]]
    return d
def mhz():
    r, cur = {}, None
    for l in open('/proc/cpuinfo'):
        if l.startswith('processor'): cur = int(l.split()[1])
        elif l.startswith('cpu MHz'): r[cur] = float(l.split()[3])
    return r
def pid():
    try: return int(subprocess.check_output(['pgrep', '-x', 'strata-host']).split()[0])
    except Exception: return None
def thr(p):
    r = {}
    if not p: return r
    for t in os.listdir(f'/proc/{p}/task'):
        try:
            s = open(f'/proc/{p}/task/{t}/stat').read()
            a = s[s.rindex(')') + 2:].split()
            r[t] = (int(a[11]) + int(a[12]), int(a[36]), open(f'/proc/{p}/task/{t}/comm').read().strip())
        except Exception: pass
    return r
f = open(OUT, 'w'); pc = cpus(); pt = {}; t0 = time.time()
while time.time() - t0 < DUR:
    time.sleep(0.5)
    cc, p, ct = cpus(), pid(), thr(p); row = []
    for c in sorted(cc):
        a, b = pc.get(c), cc[c]
        if not a or len(a) < 8 or len(b) < 8: continue
        tot = sum(b) - sum(a)
        if tot <= 0: continue
        idle = (b[3] - a[3]) + (b[4] - a[4]); busy = 100 * (tot - idle) / tot; sy = 100 * (b[2] - a[2]) / tot
        if busy >= 4: row.append('%d:%d%s' % (c, busy, '(sys%d)' % sy if sy >= 4 else ''))
    m = mhz(); wm = [m.get(c, 0) for c in (4, 18, 19, 20, 22, 42, 43, 44, 46, 47, 48, 49, 53, 56, 58, 59, 60, 61)]
    others, pool_n, pool_sum, pool_psr = [], 0, 0, set()
    for t, v in ct.items():
        pv = pt.get(t)
        if not pv: continue
        d = v[0] - pv[0]
        if d <= 0: continue
        if v[2].startswith('strata-pool'): pool_n += 1; pool_sum += d; pool_psr.add(v[1])
        elif d >= 2: others.append('%s@%d:%d' % (v[2].replace('strata-', ''), v[1], d))
    wm.sort()
    f.write('T=%s cpu=%s | pool n=%d ticks=%d on=%s | other=%s | MHz(worker) min/med/max=%.0f/%.0f/%.0f | allcpu min/max=%.0f/%.0f\n' % (
        time.strftime('%H:%M:%S'), ' '.join(row), pool_n, pool_sum, ','.join(map(str, sorted(pool_psr))), ' '.join(others),
        wm[0], wm[len(wm) // 2], wm[-1], min(m.values()), max(m.values()))); f.flush()
    pc, pt = cc, ct
