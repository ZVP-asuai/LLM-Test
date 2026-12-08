# c3-diag3.sh — серия коротких проб на проде :8080 (загружен) + выборка 0.5 с:
# по классам потоков движка: время на CPU, ожидание очереди (schedstat), состояния, страничные сбои
D=/root/strata-research-20261208; cd $D; OUT=$D/c3-diag3; rm -f $OUT-*
LOG=/var/lib/strata-data/strata-restored-20261208/server.log; N0=$(wc -l < $LOG); SHORT=/root/q-strata/q_code_python.txt
PID=$(pgrep -x strata-host | head -n 1); echo "schedstat: $(cat /proc/$PID/task/$PID/schedstat 2>&1 | head -c 60)"
cat > $D/c3-sampler3.py <<'PYEOF'
# c3-sampler3.py <out> <duration_s> — каждые 0.5 с по классам потоков движка: runtime, run-delay, состояния, majflt; занятость CPU
import os, sys, time, subprocess, collections
OUT, DUR = sys.argv[1], float(sys.argv[2])
def rd(p):
    try: return open(p).read()
    except Exception: return ''
def kv(path):
    d = {}
    for l in rd(path).splitlines():
        p = l.split()
        if len(p) >= 2:
            try: d[p[0].rstrip(':')] = int(p[1])
            except ValueError: pass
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
def cls(comm, tid, p):
    if comm.startswith('strata-pool'): return 'pool'
    if comm.startswith('strata-stage'): return 'stage'
    if tid == str(p): return 'host'
    if comm.startswith('cuda'): return 'cuda'
    if comm.startswith('strata-'): return comm[7:12]
    return 'othr'
def thr(p):
    r = {}
    if not p: return r
    for t in os.listdir('/proc/%d/task' % p):
        s = rd('/proc/%d/task/%s/stat' % (p, t))
        if ')' not in s: continue
        a = s[s.rindex(')') + 2:].split()
        ss = rd('/proc/%d/task/%s/schedstat' % (p, t)).split()
        comm = open('/proc/%d/task/%s/comm' % (p, t)).read().strip()
        r[t] = (int(a[11]) + int(a[12]), int(a[9]), int(a[36]), a[0], comm,
                int(ss[0]) if len(ss) >= 3 else 0, int(ss[1]) if len(ss) >= 3 else 0)
    return r  # ticks, majflt, psr, state, comm, runtime_ns, rundelay_ns
def mem():
    m = kv('/proc/meminfo'); return 'MemAvail=%.1fG' % (m.get('MemAvailable', 0) / 1048576.0)
f = open(OUT, 'w'); pc = cpus(); p = pid(); pt = thr(p); pv = kv('/proc/vmstat'); t0 = time.time()
while time.time() - t0 < DUR:
    time.sleep(0.5)
    cc = cpus(); p = pid(); ct = thr(p); cv = kv('/proc/vmstat'); row = []
    for c in sorted(cc):
        a, b = pc.get(c), cc[c]
        if not a or len(a) < 8 or len(b) < 8: continue
        tot = sum(b) - sum(a)
        if tot <= 0: continue
        busy = 100 * (tot - (b[3] - a[3]) - (b[4] - a[4])) / tot
        if busy >= 4: row.append('%d:%d' % (c, busy))
    agg = collections.defaultdict(lambda: [0.0, 0.0, 0, 0, collections.Counter(), 0])
    othr = []
    for t, v in ct.items():
        q = pt.get(t); k = cls(v[4], t, p); A = agg[k]
        if q:
            A[0] += (v[5] - q[5]) / 1e6; A[1] += (v[6] - q[6]) / 1e6; A[3] += v[1] - q[1]; A[5] += max(0, v[0] - q[0])
        A[2] += 1; A[4][v[3]] += 1
        if k == 'othr' and q and v[0] - q[0] >= 2: othr.append('%s@%d:%d' % (v[4][:10], v[2], v[0] - q[0]))
    parts = ['%s n=%d rt=%.0f dl=%.0f tk=%d %s%s' % (k, A[2], A[0], A[1], A[5], ''.join('%s%d' % (s, c) for s, c in A[4].most_common(3)),
             (' mf=%d' % A[3]) if A[3] else '') for k, A in sorted(agg.items())]
    f.write('T=%s cpu=%s | %s | othr=%s | sysmf=%d %s\n' % (time.strftime('%H:%M:%S'), ' '.join(row), ' | '.join(parts),
            ' '.join(othr), cv.get('pgmajfault', 0) - pv.get('pgmajfault', 0), mem())); f.flush()
    pc, pt, pv = cc, ct, cv
PYEOF
python3 $D/c3-sampler3.py $OUT-test.txt 2; echo "selftest rows=$(wc -l < $OUT-test.txt)"; head -n 1 $OUT-test.txt | cut -c1-400
nohup python3 $D/c3-sampler3.py $OUT-sampler.txt 200 > $OUT-sampler.err 2>&1 &
sleep 1; echo "DIAG3_START $(date +%T)"
cd /root/strata-phase2-20261208
for i in $(seq 1 36); do python3 parN.py 1 "D3-$(printf %02d $i)" $SHORT 256 $OUT-probes.jsonl http://127.0.0.1:8080 > /dev/null 2>&1; echo "$(date +%T) D3-$(printf %02d $i)"; done
pkill -f "c3-sampler3.py"; echo "DIAG3_DONE $(date +%T)"; head -n 3 $OUT-sampler.err
echo "=PROBES (tag tok/s)"; python3 $D/table-c2.py $OUT-probes.jsonl "D3-" | awk '{printf "%s %s | ", $1, $2} END{print ""}'
echo "=ENGINE(pool lines)"; tail -n +$N0 $LOG | grep -E "the CPU pool takes" | sed -E 's/.*takes //; s/; --pcie-frac.*//' | tr '\n' ';'; echo
echo "=SAMPLER"; cut -c1-330 $OUT-sampler.txt
