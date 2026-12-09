#!/usr/bin/env python3
# passive-summary.py <host.jsonl> [...] — сводка пассивной телеметрии хоста (шаг 1 с): нагрузка контейнеров,
# kcompactd/khugepaged/kswapd, компакция и подкачка, PSI, самые занятые процессоры. Только чтение файла.
import json, statistics as st, sys, time

for p in sys.argv[1:]:
    rows, hdr = [], None
    for ln in open(p, encoding="utf-8", errors="replace"):
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if "hdr" in d:
            hdr = d["hdr"]
        else:
            rows.append(d)
    if not rows:
        print("== %s: пусто" % p)
        continue
    t0, t1 = rows[0]["t"], rows[-1]["t"]
    print("== %s" % p.split("/")[-1])
    print("   %d секунд, %s – %s (МСК), ядер %d" % (len(rows), time.strftime("%H:%M:%S", time.localtime(t0)),
                                                   time.strftime("%H:%M:%S", time.localtime(t1)), hdr["ncpu"]))
    print("   контейнер  процессоры                      среднее  медиана   макс   сек>=50%  >=100%  >=200%")
    means = sorted(hdr["ct"].keys(), key=lambda c: -st.mean([r["ct"].get(c, 0) for r in rows]))
    for c in means:
        v = [r["ct"].get(c, 0) for r in rows]
        print("   CT%-8s %-29s %7.1f %7.1f %7.1f %8d %7d %7d" % (
            c, hdr["ct"][c]["cpus"][:29], st.mean(v), st.median(v), max(v), sum(x >= 50 for x in v),
            sum(x >= 100 for x in v), sum(x >= 200 for x in v)))
    for name in hdr["kk_names"]:
        v = [r["kk"].get(name, 0) for r in rows]
        act = [x for x in v if x > 0]
        print("   %-10s секунд активен %d из %d, максимум %.1f%%, среднее в активные секунды %.1f%%" % (
            name, len(act), len(v), max(v), st.mean(act) if act else 0))
    vm = {}
    for r in rows:
        for k, x in r["vm"].items():
            vm[k] = vm.get(k, 0) + x
    print("   счётчики за интервал: " + ", ".join("%s=%d" % (k, v) for k, v in sorted(vm.items())))
    for k in ("cpu", "memory", "io"):
        v = [r["psi"][k][0] or 0 for r in rows]
        print("   PSI %-6s some: среднее %.2f%%, медиана %.2f%%, максимум %.2f%%, секунд >=10%%: %d" % (
            k, st.mean(v), st.median(v), max(v), sum(x >= 10 for x in v)))
    busy = [st.mean([r["cpu"][c] for r in rows]) for c in range(hdr["ncpu"])]
    top = sorted(range(hdr["ncpu"]), key=lambda c: -busy[c])[:8]
    print("   средняя занятость всех ядер %.1f%%; самые занятые: %s" % (
        st.mean(busy), ", ".join("cpu%d %.0f%%" % (c, busy[c]) for c in top)))
    print("   MemAvailable минимум %d МБ (стартовая %d), SwapFree минимум %d МБ, procs_running максимум %d" % (
        min(r["mem"]["MemAvailable"] for r in rows), rows[0]["mem"]["MemAvailable"],
        min(r["mem"]["SwapFree"] for r in rows), max(r["mem"]["procs"][0] for r in rows)))
