#!/usr/bin/env python3
# kcompactd-where.py <host.jsonl> — на каких процессорах работает kcompactd0 и какими сериями (только чтение файла телеметрии).
import json, statistics as st, sys, time
rows = [json.loads(l) for l in open(sys.argv[1]) if '"hdr"' not in l]
act = [r for r in rows if r["kk"].get("kcompactd0", 0) > 50]
ina = [r for r in rows if r["kk"].get("kcompactd0", 0) == 0]
for name, rs in (("kcompactd0 активен (>50%)", act), ("kcompactd0 = 0", ina)):
    busy = [st.mean([r["cpu"][c] for r in rs]) for c in range(64)]
    top = sorted(range(64), key=lambda c: -busy[c])[:8]
    print("%-22s секунд %3d: средняя занятость процессоров %s" % (name, len(rs), ", ".join("cpu%d %.1f%%" % (c, busy[c]) for c in top)))
runs, cur = [], None
for r in rows:
    a = r["kk"].get("kcompactd0", 0) > 50
    if a and cur is None:
        cur = [r["t"], r["t"]]
    elif a:
        cur[1] = r["t"]
    elif cur is not None:
        runs.append(cur)
        cur = None
if cur is not None:
    runs.append(cur)
print("серий: %d; длительности, с: %s" % (len(runs), " ".join("%.0f" % (b - a) for a, b in runs)))
print("начало серий: " + " ".join(time.strftime("%H:%M:%S", time.localtime(a)) for a, b in runs[:30]))
# те же процессоры в циклах 4-5: ядра пула PIN и BASE
pin = [22, 42, 43, 47, 49, 53, 56, 58, 59, 60, 61, 62]
base = [4, 18, 19, 20, 22, 42, 43, 44, 46, 47, 48, 49, 53, 56, 58, 59, 60, 61]
for name, cores in (("PIN", pin), ("BASE", base)):
    d = [st.mean([r["cpu"][c] for r in act]) - st.mean([r["cpu"][c] for r in ina]) for c in cores]
    print("%s: прирост занятости ядер пула в активные секунды, по ядрам: %s" % (name, ", ".join("cpu%d %+.0f%%" % (c, x) for c, x in zip(cores, d))))
