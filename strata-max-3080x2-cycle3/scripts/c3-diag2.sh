# c3-diag2.sh — диагностика на загруженном проде :8080: чередующиеся пробы + выборка 0.5 с
# (потоки движка: тики, состояния R/D, страничные сбои; память контейнера; занятость CPU)
D=/root/strata-research-20261208; cd $D; OUT=$D/c3-diag2; rm -f $OUT-*
LOG=/var/lib/strata-data/strata-restored-20261208/server.log; N0=$(wc -l < $LOG)
SHORT=$(ls /root/qe-lab/prompts/q_code_python.txt /root/q-strata/q_code_python.txt 2>/dev/null | head -n 1)
FILL=$(ls /root/qe-lab/prompts/fill_8k.txt /root/q-strata/fill_8k.txt 2>/dev/null | head -n 1)
echo "SHORT=$SHORT FILL=$FILL"
cat > $D/c3-sampler2.py <<'PYEOF'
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
PYEOF
nohup python3 $D/c3-sampler2.py $OUT-sampler.txt 95 > $OUT-sampler.err 2>&1 &
sleep 1; echo "DIAG2_START $(date +%T)"
cd /root/strata-phase2-20261208; n=0
for spec in "a SHORT" "b FILL" "c SHORT" "d FILL" "e SHORT" "f FILL"; do
  set -- $spec; PF=$([ "$2" = SHORT ] && echo $SHORT || echo $FILL); n=$((n+1))
  python3 parN.py 1 "D2-$1" "$PF" 384 "$OUT-probes.jsonl" http://127.0.0.1:8080 > /dev/null 2>&1
  echo "$(date +%T) D2-$1 done"
done
sleep 1; pkill -f "c3-sampler2.py"; echo "DIAG2_DONE $(date +%T)"; cat $OUT-sampler.err | head -n 5
echo "=PROBES="; python3 $D/table-c2.py $OUT-probes.jsonl "D2-"
echo "=ENGINE="; tail -n +$N0 $LOG | grep -E "the CPU pool takes|prompt [0-9]+ tokens =|suffix drafts" | sed -E 's/strata serve: //; s/\(([0-9.]+) tok\/s\), ([0-9]+) generated in [0-9]+ ms \(([0-9.]+) tok\/s\), drafts accepted ([0-9]+) of ([0-9]+).*/[\1 tok\/s prefill] gen \2 @\3 acc \4\/\5/; s/the link [0-9.]+ GB\/s -> //; s/; --pcie-frac.*//' | cut -c1-150
echo "=SAMPLER (every row, 0.5 s)"; cut -c1-235 $OUT-sampler.txt
