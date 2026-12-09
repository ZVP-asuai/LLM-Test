#!/usr/bin/env python3
# where.py <host.jsonl> — где на процессорах работают kcompactd0 и vCPU-потоки виртуальных машин (только чтение файла).
import collections, json, statistics as st, sys
rows = [json.loads(l) for l in open(sys.argv[1]) if '"hdr"' not in l]
pin = [22, 42, 43, 47, 49, 53, 56, 58, 59, 60, 61, 62]
base = [4, 18, 19, 20, 22, 42, 43, 44, 46, 47, 48, 49, 53, 56, 58, 59, 60, 61]
print("файл %s: %d секунд" % (sys.argv[1].split("/")[-1], len(rows)))
kc = collections.Counter(r["kcpu"]["kcompactd0"] for r in rows if r.get("kcpu") and "kcompactd0" in r["kcpu"])
print("kcompactd0 — число секунд на процессоре (когда поток активен): " +
      ", ".join("cpu%d: %d" % (c, n) for c, n in sorted(kc.items(), key=lambda x: -x[1])))
print("   из них на ядрах пула PIN: %d, BASE: %d секунд" % (sum(n for c, n in kc.items() if c in pin), sum(n for c, n in kc.items() if c in base)))
for vm in sorted({k for r in rows for k in r["ct"] if k.startswith("vm")}):
    v = [r["ct"].get(vm, 0) for r in rows]
    print("%s: средняя загрузка %.1f%%, медиана %.1f%%, максимум %.1f%%, секунд >=100%%: %d" % (vm, st.mean(v), st.median(v), max(v), sum(x >= 100 for x in v)))
load, secs = collections.Counter(), collections.Counter()
for r in rows:
    for vm, comm, psr, pct in r.get("vmt", []):
        load[psr] += pct
        secs[psr] += 1
top = sorted(load, key=lambda c: -load[c])[:12]
print("vCPU-потоки VM: средняя занятость по процессорам (топ-12): " + ", ".join("cpu%d %.1f%%" % (c, load[c] / len(rows)) for c in top))
for name, cores in (("PIN", pin), ("BASE", base)):
    print("   ядра пула %s: суммарно %.1f%% в секунду в среднем по ядрам пула; секунд с vCPU-потоком >=2%% на ядре пула: %d из %d" % (
        name, sum(load[c] for c in cores) / len(rows), sum(secs[c] for c in cores), len(rows) * len(cores)))
