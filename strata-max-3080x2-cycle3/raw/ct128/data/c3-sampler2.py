# c3-sampler2.py <out> <duration_s> — каждые 0.5 с: потоки движка (тики, состояние, страничные сбои), занятость CPU, память
import os, sys, time, subprocess, collections
OUT, DUR = sys.argv[1], float(sys.argv[2])
def rd(p):
    try: return open(p).read()
    except Exception: return ''
def kv(path):
    d = {}
    for l in rd(path).splitlines():
        p = l.split()
        if len(p) >= 2: d[p[0].rstrip(':')] = int(p[1])
    return d
def cpus():
    d = {}
    for l in rd('/proc/stat').splitlines():
        if l.startswith('cpu') and l[3].isdigit():
            p = l.split(); d[int(p[0][3:])] = [int(x) for x in p[1:]]
    return d
def pid():
    try: return int(subprocess.check_output(['pgrep', '-x', 'strata-host']).split()[0])
    except Exception: return None
def thr(p):
    r = {}
    if not p: return r
    for t in os.listdir('/proc/%d/task' % p):
        s = rd('/proc/%d/task/%s/stat' % (p, t))
        if ')' not in s: continue
        a = s[s.rindex(')') + 2:].split()
        r[t] = (int(a[11]) + int(a[12]), int(a[9]), int(a[36]), a[0], open('/proc/%d/task/%s/comm' % (p, t)).read().strip())
    return r   # ticks, majflt, psr, state, comm
def mem():
    m = kv('/proc/meminfo'); return 'MemAvailable=%.1fG Cached=%.1fG' % (m.get('MemAvailable', 0) / 1048576.0, m.get('Cached', 0) / 1048576.0)
def io(p):
    d = kv('/proc/%d/io' % p) if p else {}
    return d.get('read_bytes', 0), d.get('rchar', 0)
f = open(OUT, 'w'); pc = cpus(); pt = {}; pv = kv('/proc/vmstat'); pio = (0, 0); t0 = time.time()
while time.time() - t0 < DUR:
    time.sleep(0.5)
    cc, p, ct = cpus(), pid(), thr(p); cv = kv('/proc/vmstat'); cio = io(p); row = []
    for c in sorted(cc):
        a, b = pc.get(c), cc[c]
        if not a or len(a) < 8 or len(b) < 8: continue
        tot = sum(b) - sum(a)
        if tot <= 0: continue
        busy = 100 * (tot - (b[3] - a[3]) - (b[4] - a[4])) / tot
        if busy >= 4: row.append('%d:%d' % (c, busy))
    pool = collections.Counter(); pool_psr = set(); st = collections.Counter(); mf = 0; other = []
    for t, v in ct.items():
        q = pt.get(t)
        if q:
            d = v[0] - q[0]
            if v[4].startswith('strata-pool'):
                pool['n'] += 1 if d > 0 else 0; pool['ticks'] += d; pool_psr.add(v[2])
                if d >= 45: pool['full'] += 1
            elif d >= 2: other.append('%s@%d:%d%s' % (v[4].replace('strata-', ''), v[2], d, v[3]))
        mf += v[1] - q[1] if q else 0
    busyw = sum(int(x.split(':')[1]) for x in row)
    f.write('T=%s cpus(%d)=%s | pool run=%d ticks=%d full=%d psr=%s | other=%s | majflt=%d sys_majflt=%d | io_read=%dk rchar=%dk | %s\n' % (
        time.strftime('%H:%M:%S'), len(row), ' '.join(row), pool['n'], pool['ticks'], pool['full'], ','.join(map(str, sorted(pool_psr))),
        ' '.join(other), mf, cv.get('pgmajfault', 0) - pv.get('pgmajfault', 0), (cio[0] - pio[0]) // 1024, (cio[1] - pio[1]) // 1024, mem())); f.flush()
    pc, pt, pv, pio = cc, ct, cv, cio
