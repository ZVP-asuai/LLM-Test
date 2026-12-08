# c3-diag1.sh — диагностика «медленного» режима декода на проде :8080 (конфиг не меняется):
# пробы + выборка каждые 0.5 с: загрузка логических CPU, потоки движка, частоты CPU.
D=/root/strata-research-20261208; cd $D
OUT=$D/c3-diag1; rm -f $OUT-*.txt $OUT-*.log $OUT-*.jsonl
LOG=/var/lib/strata-data/strata-restored-20261208/server.log; N0=$(wc -l < $LOG)
P=/root/qe-lab/prompts; [ -f $P/q_code_python.txt ] || P=/root/q-strata
cat > $D/c3-sampler.py <<'PYEOF'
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
PYEOF
nohup python3 $D/c3-sampler.py $OUT-sampler.txt 215 > /dev/null 2>&1 &
echo "DIAG1_START $(date +%T) api=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8080/v1/models)"
cd /root/strata-phase2-20261208
for spec in "warmup fill_8k 64" "s1 q_code_python 384" "s2 q_code_python 384" "8k1 fill_8k 384" "s3 q_code_python 384" "8k2 fill_8k 384" "s4 q_code_python 384"; do
  set -- $spec; python3 parN.py 1 "DIAG-$1" "$P/$2.txt" $3 "$OUT-probes.jsonl" http://127.0.0.1:8080 > /dev/null 2>&1
  echo "$(date +%T) DIAG-$1 done"
done
sleep 1; pkill -f "c3-sampler.py" ; echo "DIAG1_DONE $(date +%T)"
echo "=PROBES="; python3 $D/table-c2.py $OUT-probes.jsonl "DIAG-"
echo "=ENGINE_LINES="; tail -n +$N0 $LOG | grep -E "the CPU pool takes|prompt [0-9]+ tokens =|suffix drafts|aux cpus|pool workers on" | sed -E 's/strata serve: //; s/\(([0-9.]+) tok\/s\), ([0-9]+) generated in [0-9]+ ms \(([0-9.]+) tok\/s\), drafts accepted ([0-9]+) of ([0-9]+).*/[\1 tok\/s prefill] gen \2 @\3 acc \4\/\5/; s/the link [0-9.]+ GB\/s -> //; s/; --pcie-frac.*//' | cut -c1-170
echo "=SAMPLER_ROWS=$(wc -l < $OUT-sampler.txt)"
grep -E "T=" $OUT-sampler.txt | awk '{print substr($1,3,8), $2}' | cut -c1-100 | awk 'NR%4==1' | head -n 60
