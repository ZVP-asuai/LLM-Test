#!/usr/bin/env python3
# c6-captures.py — первая сборка графа окна проверки в каждом экземпляре. Журнал движка пишет пару строк на каждую
# сборку: «verify: capturing the N-token window (… MiB of VRAM free)» и «verify: captured the N-token window (…) in D ms».
# Окно каждого размера собирается один раз на карту после старта движка (8 размеров × 2 карты = 16 сборок), в момент,
# когда такое окно впервые нужно. Скрипт показывает: сколько сборок и какой длительности, в какие запросы они попали,
# какие видны в потоке токенов как остановка хода и что в эту секунду делали хост и CT128.
# usage: c6-captures.py <data_dir> --host a.jsonl b.jsonl [--min-ms 30] [--out f]
import argparse, glob, json, os, re, statistics as st, sys, time

VMK = ("compact_stall", "compact_fail", "allocstall_normal", "allocstall_movable", "thp_fault_alloc", "thp_collapse_alloc",
       "pswpin", "pswpout", "pgsteal_direct", "pgscan_direct", "kswapd_low_wmark_hit_quickly", "pageoutrun", "pgmajfault")
RA = re.compile(r"verify: capturing the (\d+)-token window \((\d+) MiB of VRAM free\)")
RB = re.compile(r"verify: captured the (\d+)-token window \(.*\) in ([\d.]+) ms")
RS = re.compile(r"strata serve: prompt \d+ tokens = ")


def hms(t):
    return time.strftime("%H:%M:%S", time.localtime(t)) + ".%d" % int((t % 1) * 10)


def jrows(p):
    out = []
    for ln in open(p, encoding="utf-8", errors="replace"):
        try:
            out.append(json.loads(ln))
        except ValueError:
            pass
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("data")
    ap.add_argument("--host", nargs="+", required=True)
    ap.add_argument("--min-ms", type=float, default=30.0)
    ap.add_argument("--out")
    a = ap.parse_args()
    L = []
    host, lab, hdr = [], {}, {}
    for p in a.host:
        host += [d for d in jrows(p) if "t" in d and "hdr" not in d]
    for p in glob.glob(a.data + "/lab-*.jsonl"):
        lab[os.path.basename(p)[4:-6]] = [d for d in jrows(p) if "t" in d and (d.get("th") or d.get("gpu"))]
    caps, spans, logs = [], {}, {}
    # один экземпляр — один журнал: копия того же файла в подкаталоге (pilot-*/) не считается второй раз
    for p in sorted(glob.glob(a.data + "/pilot-*/engine-*.log")) + sorted(glob.glob(a.data + "/engine-*.log")):
        logs[os.path.basename(p)[7:-4]] = p
    for run, p in sorted(logs.items()):
        rp = "%s/req-%s.jsonl" % (a.data, run)
        reqs = [r for r in jrows(rp) if r.get("t_end")] if os.path.exists(rp) else []   # экземпляр, остановленный до первого запроса
        seen, k, pend = {}, 1, None
        for ln in open(p, encoding="utf-8", errors="replace"):
            m = RA.search(ln)
            if m:
                pend = (int(m.group(1)), int(m.group(2)))
                continue
            m = RB.search(ln)
            if m and pend and int(m.group(1)) == pend[0]:
                seen[pend[0]] = seen.get(pend[0], 0) + 1
                caps.append({"run": run, "n": pend[0], "free": pend[1], "ms": float(m.group(2)), "gpu": (seen[pend[0]] - 1) % 2,
                             "req": k, "reqs": reqs})
                pend = None
                continue
            if RS.search(ln):
                k += 1
        spans[run] = (min(r["t_send"] for r in reqs), max(r["t_end"] for r in reqs)) if reqs else None
    L.append("== Первые сборки графа окна проверки (по журналам движка). Экземпляров с журналом: %d; сборок: %d" % (len(logs), len(caps)))
    ms = sorted(c["ms"] for c in caps)
    L.append("   длительность, мс: медиана %.1f, минимум %.1f, максимум %.1f; сборок дольше %.0f мс: %d; сумма за экземпляр (без медленных): %s мс" % (
        st.median(ms), ms[0], ms[-1], a.min_ms, sum(1 for x in ms if x > a.min_ms),
        "/".join("%.0f" % sum(c["ms"] for c in caps if c["run"] == run and c["ms"] <= a.min_ms) for run in sorted(spans) if any(c["run"] == run for c in caps))))
    L.append("   по картам: %s" % "; ".join("CUDA%d — медиана %.1f мс, максимум %.1f" % (
        g, st.median([c["ms"] for c in caps if c["gpu"] == g and c["ms"] <= a.min_ms] or [0]), max([c["ms"] for c in caps if c["gpu"] == g] or [0])) for g in (0, 1)))
    L.append("   в каком запросе экземпляра прошла сборка (номер запроса: число сборок / их сумма, мс):")
    for run in sorted(spans):
        cc = [c for c in caps if c["run"] == run]
        if not cc:
            L.append("  %-19s сборок не было" % run)
            continue
        d = {}
        for c in cc:
            d.setdefault(c["req"], []).append(c["ms"])
        L.append("  %-19s %s" % (run, "  ".join("запрос %d: %d сборок / %.0f мс" % (q, len(v), sum(v)) for q, v in sorted(d.items()))))
    L.append("")
    # фон: доля секунд измеренных экземпляров с той или иной активностью на хосте
    mem = lambda h: (h["psi"].get("memory") or [0, 0])[0] or 0   # в отдельных строках PSI памяти нет (не прочитался)

    def background(rows):
        n = len(rows) or 1
        f = lambda fn: 100.0 * sum(1 for h in rows if fn(h)) / n
        kc = lambda h: sum(v for k, v in h.get("kk", {}).items() if k.startswith("kcompactd"))
        return rows and [
            ("kcompactd работает", f(lambda h: kc(h) > 0)), ("kcompactd ≥ 50%", f(lambda h: kc(h) >= 50)),
            ("прямая компакция (compact_stall)", f(lambda h: h.get("vm", {}).get("compact_stall", 0) > 0)),
            ("выделение с ожиданием (allocstall)", f(lambda h: h.get("vm", {}).get("allocstall_normal", 0) + h.get("vm", {}).get("allocstall_movable", 0) > 0)),
            ("склейка огромных страниц (thp_collapse_alloc)", f(lambda h: h.get("vm", {}).get("thp_collapse_alloc", 0) > 0)),
            ("запись подкачки/вытеснения (pageoutrun)", f(lambda h: h.get("vm", {}).get("pageoutrun", 0) > 0)),
            ("PSI памяти ≥ 0,1%", f(lambda h: mem(h) >= 0.1)), ("PSI памяти ≥ 1%", f(lambda h: mem(h) >= 1.0)),
            ("PSI ввода-вывода ≥ 1%", f(lambda h: (h["psi"].get("io") or [0])[0] >= 1.0))]
    meas = [h for h in host if any(s and s[0] <= h["t"] <= s[1] for s in spans.values())]
    bg = background(meas)
    L.append("== Фон: доля секунд внутри измеренных экземпляров (%d секунд телеметрии хоста) с тем же состоянием хоста" % len(meas))
    L.append("   " + "; ".join("%s — %.1f%%" % kv for kv in bg))
    L.append("")
    L.append("== Сборки дольше %.0f мс и их след в потоке токенов" % a.min_ms)
    L.append("   пауза — окно между двумя приходами токенов, равное по длительности сборке; состояние хоста и CT128 — строки телеметрии, накрывающие эту паузу")
    slow = [c for c in caps if c["ms"] > a.min_ms]
    if not slow:
        L.append("   таких сборок нет")
    for c in slow:
        r = c["reqs"][c["req"] - 1] if c["req"] <= len(c["reqs"]) else None
        L.append("  %s %s: окно %d токенов, CUDA%d (%d МиБ свободно), запрос %d (%s): %.1f мс" % (
            c["run"], r.get("cfg") if r else "?", c["n"], c["gpu"], c["free"], c["req"], r.get("cat") if r else "?", c["ms"]))
        hit = None
        if r and r.get("chunk_dt"):
            u = sorted(set(r["chunk_dt"]))
            g = [(u[i] - u[i - 1], i) for i in range(1, len(u))]
            if g:
                d, i = min(g, key=lambda x: abs(x[0] - c["ms"] / 1000.0))
                if abs(d - c["ms"] / 1000.0) <= 0.02 + 0.15 * c["ms"] / 1000.0:
                    hit = (r["t_first"] + u[i - 1], r["t_first"] + u[i], d, i)
        if not hit:
            L.append("      в потоке токенов паузы такой длительности нет (сборка прошла до первого токена или вне генерации)")
            continue
        t0, t1, d, i = hit
        L.append("      пауза в потоке токенов: %s – %s, %.3f с, перед окном № %d (всего окон %d)" % (hms(t0), hms(t1), d, i, len(set(r["chunk_dt"]))))
        hs = [h for h in host if h["t"] - 1 < t1 and h["t"] > t0]
        ls = [x for x in lab.get(c["run"], []) if x["t"] - 1 < t1 and x["t"] > t0]
        tot = len(hs) or 1
        L.append("      хост, накрывающие секунды (%d):" % len(hs))
        for name, val in background(hs):
            L.append("         %-42s в %d из %d секунд  (фон %.1f%%)" % (name, round(val * tot / 100.0) if val is not None else 0, tot, dict(bg)[name]))
        L.append("      хост, прирост счётчиков за паузу: %s" % (", ".join("%s +%d" % (k, sum(h.get("vm", {}).get(k, 0) for h in hs)) for k in VMK if sum(h.get("vm", {}).get(k, 0) for h in hs)) or "нет"))
        L.append("      хост, kcompactd: %s; PSI памяти some/full: %s; заблокировано задач: %s" % (
            ", ".join("%s %s%% на ядре %s" % (hms(h["t"]), "+".join(str(int(v)) for v in h["kk"].values()), "/".join(str(v) for v in h.get("kcpu", {}).values())) for h in hs),
            ", ".join(("%.3f/%.3f" % tuple(h["psi"]["memory"])) if h["psi"].get("memory") else "нет" for h in hs),
            ", ".join(str(h["mem"]["procs"][1]) for h in hs)))
        L.append("      CT128, потоки движка run%%: %s; загрузка GPU0/GPU1, %%: %s; мощность, Вт: %s; частота, МГц: %s" % (
            ", ".join("%.1f" % x["th"]["run"] for x in ls if x.get("th")),
            ", ".join("/".join("%.0f" % g[1] for g in x["gpu"]) for x in ls if x.get("gpu")),
            ", ".join("/".join("%.0f" % g[3] for g in x["gpu"]) for x in ls if x.get("gpu")),
            ", ".join("/".join("%.0f" % g[5] for g in x["gpu"]) for x in ls if x.get("gpu"))))
    L.append("")
    L.append("== Все сборки")
    L.append("экземпляр            запрос  окно  карта  МиБ свободно   мс")
    for c in sorted(caps, key=lambda c: (c["run"], c["req"], caps.index(c))):
        L.append("%-19s %5d %6d %6s %10d %6.1f" % (c["run"], c["req"], c["n"], "CUDA%d" % c["gpu"], c["free"], c["ms"]))
    text = "\n".join(L) + "\n"
    if a.out:
        open(a.out, "w", encoding="utf-8").write(text)
    sys.stdout.buffer.write(text.encode("utf-8"))


if __name__ == "__main__":
    main()
