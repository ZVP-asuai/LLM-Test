#!/usr/bin/env python3
# c6-correlate.py — от секунды к секунде: что происходит на хосте, когда скорость генерации меняется.
# usage: c6-correlate.py <data_dir> --host <host-*.jsonl>… [--prefix pin5] [--sib 32] [--out report.txt] [--table]
# Опирается на шкалу прихода кусочков ответа (chunk_dt регистратора) и одноимённые секунды телеметрии хоста и CT128.
#   foreign — чужая нагрузка на ядрах пула экземпляра, % (занятость ядра по хосту минус собственные потоки движка);
#   sib     — нагрузка на соседних по гиперпоточности ядрах (cpu ± sib), %;
#   vm      — vCPU-потоки виртуальных машин на ядрах пула, %;  kc / kc_sib — kcompactd на ядре пула / на соседе, %;
#   wsh     — доля времени потоков движка в очереди планировщика, %;  thr — троттлинг контейнера по квоте CPU, мс.
# Отдельно — инвентарь остановок: паузы между токенами длиннее 0.25 с и состояние хоста в эти секунды.
# Привязка к секундам: строка пробоотборника с меткой t описывает интервал (t-1, t]; секунда = floor(t-0.5) (у лаборатории
# показания потоков читаются на 0.11 с позже метки, после nvidia-smi: floor(t-0.38)). Ядра пула — из фактических стартовых
# строк экземпляра (inst-*.json), а не из конфига.
import argparse, glob, json, math, os, statistics as st, sys, time

STALL = 0.25
VMK = ("compact_stall", "compact_fail", "allocstall_normal", "allocstall_movable", "pgmajfault", "thp_fault_alloc",
       "thp_collapse_alloc", "pswpin", "pgsteal_direct", "pgscan_direct", "pageoutrun", "oom_kill")


def jrows(path):
    out = []
    for ln in open(path, encoding="utf-8", errors="replace"):
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if "t" in d and "hdr" not in d:
            out.append(d)
    return out


def expand(text):
    out = []
    for part in str(text).split(","):
        a, _, b = part.partition("-")
        if a.strip().isdigit():
            out += list(range(int(a), int(b or a) + 1))
    return out


def ranks(xs):
    idx = sorted(range(len(xs)), key=lambda i: xs[i])
    r, i = [0.0] * len(xs), 0
    while i < len(idx):
        j = i
        while j + 1 < len(idx) and xs[idx[j + 1]] == xs[idx[i]]:
            j += 1
        for k in range(i, j + 1):
            r[idx[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def spearman(xs, ys):
    n = len(xs)
    if n < 4:
        return None
    xs, ys = ranks(xs), ranks(ys)
    mx, my = sum(xs) / n, sum(ys) / n
    sx, sy = math.sqrt(sum((x - mx) ** 2 for x in xs)), math.sqrt(sum((y - my) ** 2 for y in ys))
    return round(sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sx * sy), 2) if sx and sy else None


def mean(xs):
    return sum(xs) / len(xs) if xs else None


def f(x, nd=1):
    return "-" if x is None else ("%." + str(nd) + "f") % x


def contrast(by, aff, clean, label):
    """Внутри каждого запроса: медианная скорость чистых секунд минус затронутых."""
    ds = []
    for xs in by.values():
        v1 = [x["rate"] for x in xs if aff(x)]
        v0 = [x["rate"] for x in xs if clean(x)]
        if v1 and v0:
            ds.append(st.median(v0) - st.median(v1))
    if not ds:
        return "  %-44s запросов, где есть и те и другие секунды: 0" % label
    return "  %-44s n=%2d; чистые − затронутые: медиана %+6.1f ток/с; медленнее в затронутые секунды в %d из %d" % (
        label, len(ds), st.median(ds), sum(d > 0 for d in ds), len(ds))


def hms(t):
    return time.strftime("%H:%M:%S", time.localtime(t)) + (".%d" % (int(t * 10) % 10))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("data")
    ap.add_argument("--host", nargs="+", required=True)
    ap.add_argument("--prefix", default="")
    ap.add_argument("--sib", type=int, default=32)
    ap.add_argument("--out")
    ap.add_argument("--table", action="store_true")
    a = ap.parse_args()
    hm, lh, hdr = {}, {}, None
    for p in a.host:
        for ln in open(p, encoding="utf-8", errors="replace"):
            try:
                d = json.loads(ln)
            except ValueError:
                continue
            if "hdr" in d:
                hdr = hdr or d["hdr"]
            elif "t" in d:
                hm.setdefault(int(d["t"] - 0.5), []).append(d)
    for p in glob.glob(a.data + "/lab-*.jsonl"):
        m = lh.setdefault(os.path.basename(p)[4:-6], {})
        for r in jrows(p):
            m.setdefault(int(r["t"] - 0.38), []).append(r)
    ncpu = hdr["ncpu"] if hdr else 64
    sharers = {c: sorted(k for k, v in hdr["ct"].items() if k != "128" and c in expand(v.get("cpus", "")))
               for c in range(ncpu)} if hdr else {}
    recs = []
    for p in glob.glob(a.data + "/req-%s*.jsonl" % (a.prefix + "-" if a.prefix else "")):
        run = os.path.basename(p)[4:-6]
        try:
            inst = json.load(open(a.data + "/inst-%s.json" % run))
        except Exception:
            inst = {}
        for ln in open(p, encoding="utf-8", errors="replace"):
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            r["_run"], r["_inst"] = run, inst
            recs.append(r)
    recs.sort(key=lambda x: x["t_send"])

    def ctx(run, s, pool, sib):
        """Состояние хоста и CT128 в секунде [s, s+1): среднее по попавшим туда строкам телеметрии."""
        hs, ls = hm.get(s, []), [x for x in lh.get(run, {}).get(s, []) if x.get("th")]
        if not hs or not ls:
            return None
        own = {}
        for l in ls:
            for c, v in l["th"].get("cpu", {}).items():
                own[int(c)] = max(own.get(int(c), 0), v)
        fr = {c: max(0, mean([h["cpu"][c] for h in hs]) - own.get(c, 0)) for c in pool if c < len(hs[0]["cpu"])}
        g = [x for l in ls if l.get("gpu") for x in l["gpu"]]
        kc = mean([v for h in hs for k, v in h.get("kk", {}).items() if k.startswith("kcompactd")] or [0])
        kcp = [c for h in hs for k, c in h.get("kcpu", {}).items() if k.startswith("kcompactd") and h.get("kk", {}).get(k)]
        psi = lambda src, k, i: mean([(x["psi"][k][i] or 0) for x in src])
        # секунда на стыке (движок то работает, то нет): окна хоста и CT128 сдвинуты на 0,43 с, разность «хост − свои»
        # на такой секунде ничего не значит, поэтому чужая нагрузка в ней не определяется
        trans = any(5 < own.get(c, 0) < 95 for c in pool)
        x = {"s": s, "foreign": None if trans else sum(fr.values()), "trans": trans, "fr": fr,
             "sib": sum(h["cpu"][c] for h in hs for c in sib if c < len(h["cpu"])) / len(hs),
             "vm": sum(v[3] for h in hs for v in h.get("vmt", []) if v[2] in pool) / len(hs),
             "kc": kc if any(c in pool for c in kcp) else 0, "kc_sib": kc if any(c in sib for c in kcp) else 0,
             "kc_any": mean([sum(h.get("kk", {}).values()) for h in hs]),
             "ct131": mean([h["ct"].get("131", 0) for h in hs]),
             "hbusy": mean([mean(h["cpu"]) for h in hs]),
             "pb": mean([h["pr"][1] for h in hs if h.get("pr")]) or 0,
             "vmc": {k: sum(h.get("vm", {}).get(k, 0) for h in hs) for k in VMK},
             "psi": [psi(hs, k, 0) for k in ("cpu", "memory", "io")], "psif": psi(hs, "memory", 1),
             "wait": mean([l["th"]["wait"] for l in ls]), "trun": mean([l["th"]["run"] for l in ls]),
             "u0": mean([x[1] for x in g if x[0] == 0] or [0.0]), "u1": mean([x[1] for x in g if x[0] == 1] or [0.0]),
             "m0": mean([x[2] for x in g if x[0] == 0] or [0.0]), "m1": mean([x[2] for x in g if x[0] == 1] or [0.0]),
             "clk": min([x[5] for x in g] or [0]) / 1000.0, "t": max([x[4] for x in g] or [0]),
             "majf": sum(l["cg"].get("pg", {}).get("pgmajfault", 0) for l in ls),
             "ref": sum(l["cg"].get("pg", {}).get("workingset_refault_file", 0) for l in ls),
             "thr": sum(l["cg"]["thr"][1] for l in ls) / 1000.0,
             "cpsi": [mean([(l["cg"]["psi"][k][0] or 0) for l in ls]) for k in ("cpu", "memory", "io")],
             "iomb": sum(l["cg"]["io_mb"][0] for l in ls)}
        x["wsh"] = min(100.0, mean([100 * l["th"]["wait"] / max(l["th"]["wait"] + l["th"]["run"], 0.1) for l in ls]))
        return x

    sec, stalls, L = [], [], []
    L.append("== Посекундный разбор. Скорость — токены, пришедшие за полную секунду окна генерации.")
    L.append("   foreign — чужая нагрузка на ядрах пула, %; sib — на соседних по гиперпоточности ядрах, %; vm — vCPU машин на ядрах пула, %;")
    L.append("   kc / kc_sib — kcompactd на ядре пула / на соседе, %; wsh — доля ожидания потоков движка в очереди, %; clk — минимальная частота GPU, МГц.")
    for r in recs:
        inst = r["_inst"]
        w = (inst.get("startup_got") or {}).get("workers")
        dt = r.get("chunk_dt")
        if not r.get("tok_s") or r.get("error") or inst.get("startup_bad") != [] or not w or not dt:
            continue
        run = r["_run"]
        pool = sorted(set(expand(w[1])) | {int(w[2])})
        sib = [c ^ a.sib for c in pool]
        toks = (r.get("usage") or {}).get("completion_tokens") or r.get("generated")
        tpc = toks / len(dt)
        buckets = {}
        for x in dt:
            b = int(r["t_first"] + x)
            buckets[b] = buckets.get(b, 0) + 1
        rq = []
        for s in sorted(buckets):
            x = ctx(run, s, pool, sib)
            if x is None:
                continue
            x.update({"run": run, "cfg": r.get("cfg"), "cat": r.get("cat"), "pass": r.get("pass"), "i": r.get("i"),
                      "pos": s - int(r["t_first"]), "full": s >= math.ceil(r["t_first"]) and s + 1 <= math.floor(r["t_last"]),
                      "rate": buckets[s] * tpc})
            sec.append(x)
            rq.append(x)
        # остановки хода: паузы между токенами
        gen = r["t_last"] - r["t_first"]
        lost = 0.0
        for i in range(1, len(dt)):
            gap = dt[i] - dt[i - 1]
            if gap >= STALL:
                g0, g1 = r["t_first"] + dt[i - 1], r["t_first"] + dt[i]
                cs = [c for c in (ctx(run, s, pool, sib) for s in range(int(g0), int(g1) + 1)) if c]
                stalls.append({"run": run, "cfg": r.get("cfg"), "cat": r.get("cat"), "i": r.get("i"), "t0": g0, "dur": gap, "pos": dt[i - 1], "ctx": cs})
                lost += gap - 0.01
        mine = [s_ for s_ in stalls if s_["run"] == run and s_["cat"] == r.get("cat") and s_["i"] == r.get("i")]
        g10 = [dt[i] - dt[i - 1] for i in range(1, len(dt)) if 0.10 <= dt[i] - dt[i - 1] < STALL]
        r["_stalls"] = {"n": len(mine), "lost": sum(s_["dur"] - 0.01 for s_ in mine), "tok_s": r.get("tok_s"),
                        "g10": len(g10), "gmax": max([dt[i] - dt[i - 1] for i in range(1, len(dt))] or [0]),
                        "api": toks / gen if gen > 0 else None, "steady": toks / (gen - lost) if gen > lost else None,
                        "xs": rq, "pair": inst.get("pair", "?")}
    full = [x for x in sec if x["full"]]
    by = {}
    for x in full:
        by.setdefault((x["run"], x["pass"], x["i"]), []).append(x)
    L.append("   секунд в окнах генерации: %d, из них полных: %d; запросов: %d; остановок ≥ %.2f с: %d" % (
        len(sec), len(full), len(by), STALL, len(stalls)))
    for cfg in sorted({r.get("cfg") for r in recs if r.get("_stalls")}):
        qq = [r["_stalls"] for r in recs if r.get("_stalls") and r.get("cfg") == cfg]
        gm = sorted(q["gmax"] for q in qq if not q["n"])
        L.append("   %s: пауз 0,10–%.2f с — %d в %d запросах из %d; наибольшая пауза в запросе без остановок: медиана %.3f с, максимум %.3f с (%s)" % (
            cfg, STALL, sum(q["g10"] for q in qq), sum(1 for q in qq if q["g10"]), len(qq),
            st.median(gm) if gm else 0, gm[-1] if gm else 0,
            [r["_run"] + "/" + str(r.get("cat")) for r in recs if r.get("_stalls") and r.get("cfg") == cfg and not r["_stalls"]["n"] and r["_stalls"]["gmax"] == (gm[-1] if gm else 0)]))
    L.append("")
    L.append("== Запросы: скорость по строке движка / по API; остановки (≥ %.2f с): число, доля времени генерации; скорость без остановок; средние по полным секундам, %%" % STALL)
    L.append("run                 cfg  p cat        tok_s  api | пауз  доля | без остановок | секунд медиана  мин  макс | foreign  sib  vm kc kc_sib | wsh  trun thr | u0  u1 clk  T | majf  ref")
    for r in recs:
        q = r.get("_stalls")
        if not q or not q["xs"]:
            continue
        xs = [x for x in q["xs"] if x["full"]]
        if not xs:
            continue
        m = lambda key: mean([x[key] for x in xs if x.get(key) is not None])
        v = [x["rate"] for x in xs]
        L.append("%-19s %-4s %s %-10s %5s %5s | %2d %4.0f%% | %11s  | %3d %7.1f %4.0f %5.0f | %6s %5s %3s %2s %5s | %4s %5s %4s | %2s %3s %4s %2d | %4d %4d" % (
            r["_run"], r.get("cfg"), q["pair"], r.get("cat"), f(q["tok_s"]), f(q["api"]),
            q["n"], 100 * q["lost"] / max(r["t_last"] - r["t_first"], 1e-6), f(q["steady"]), len(xs), st.median(v), min(v), max(v),
            f(m("foreign")), f(m("sib")), f(m("vm"), 0), f(m("kc"), 0), f(m("kc_sib"), 0), f(m("wsh")), f(m("trun"), 0), f(m("thr")),
            f(m("u0"), 0), f(m("u1"), 0), f(m("clk")), round(max(x["t"] for x in xs)), round(m("majf")), round(m("ref"))))
    L.append("")
    L.append("== Остановки хода (пауза ≥ %.2f с между токенами) и состояние хоста в эти секунды" % STALL)
    L.append("   потоки движка run% <50 = движок в эту секунду почти без работы. Счетчики памяти — прирост на хосте за секунды остановки.")
    L.append("run                 cfg  cat        начало     длина  после 1-го ток. | kcompactd % (пул / сосед / где угодно) | машины на пуле | чужие на пуле | потоки движка run% | GPU0/1 util% (mem%) | compact_stall allocstall thp_fault pswpin pgmajfault | заблокировано задач, PSI mem some/full | io МБ")
    kinds = {"n": 0, "kc_pool": 0, "kc_sib": 0, "vm": 0, "foreign": 0, "idle": 0, "none": 0, "compaction": 0, "reclaim": 0}
    for s_ in stalls:
        cs = s_["ctx"]
        agg = {k: max([c[k] for c in cs if c[k] is not None] or [0]) for k in ("kc", "kc_sib", "kc_any", "vm", "foreign", "trun", "u0", "u1", "m0", "m1", "iomb", "thr", "pb")}
        vmc = {k: sum(c["vmc"].get(k, 0) for c in cs) for k in VMK} if cs else {}
        psi = [max(c["psi"][i] for c in cs) for i in range(3)] if cs else [None] * 3
        psif = max(c["psif"] for c in cs) if cs else None
        # работа движка и GPU — минимум по секундам остановки: максимум пришёлся бы на крайнюю секунду, где движок ещё/уже работал
        low = min([c["trun"] for c in cs] or [0])
        lu = [min([c["u%d" % g] for c in cs] or [0]) for g in (0, 1)]
        idle = low < 50
        comp = (vmc.get("compact_stall", 0) + vmc.get("allocstall_normal", 0) + vmc.get("allocstall_movable", 0)) > 0
        recl = (vmc.get("pgsteal_direct", 0) + vmc.get("pgscan_direct", 0) + vmc.get("pswpin", 0) + vmc.get("pageoutrun", 0)) > 0
        kinds["n"] += 1
        kinds["kc_pool"] += agg["kc"] > 0
        kinds["kc_sib"] += agg["kc_sib"] > 0
        kinds["vm"] += agg["vm"] >= 5
        kinds["foreign"] += agg["foreign"] >= 20
        kinds["idle"] += idle
        kinds["compaction"] += comp
        kinds["reclaim"] += recl
        kinds["none"] += not (agg["kc"] > 0 or agg["kc_sib"] > 0 or agg["vm"] >= 5 or agg["foreign"] >= 20)
        L.append("%-19s %-4s %-10s %s %5.2f с %7.1f с | %5s (%s / %s) | %5s | %5s | %6s | %3s/%3s (%2s/%2s) | %5s %5s %5s %4s %4s | %4s  %s/%s | %s" % (
            s_["run"], s_["cfg"], s_["cat"], hms(s_["t0"]), s_["dur"], s_["pos"], f(agg["kc"], 0), f(agg["kc_sib"], 0), f(agg["kc_any"], 0),
            f(agg["vm"]), f(agg["foreign"]), f(low, 0), f(lu[0], 0), f(lu[1], 0), f(agg["m0"], 0), f(agg["m1"], 0),
            vmc.get("compact_stall", "-"), vmc.get("allocstall_normal", 0) + vmc.get("allocstall_movable", 0) if cs else "-",
            vmc.get("thp_fault_alloc", "-"), vmc.get("pswpin", "-"), vmc.get("pgmajfault", "-"), f(agg["pb"], 1), f(psi[1]), f(psif), f(agg["iomb"], 0)))
    if stalls:
        L.append("  итого остановок %d: движок почти без работы — %d; kcompactd на ядре пула — %d, на соседе — %d; машины на ядрах пула ≥5%% — %d; "
                 "чужая нагрузка на ядрах пула ≥20%% — %d; прямая компакция на хосте — %d; прямая reclaim/подкачка на хосте — %d; "
                 "ни kcompactd, ни машин, ни чужой нагрузки — %d" % (
                     kinds["n"], kinds["idle"], kinds["kc_pool"], kinds["kc_sib"], kinds["vm"], kinds["foreign"],
                     kinds["compaction"], kinds["reclaim"], kinds["none"]))
        for cfg in sorted({s_["cfg"] for s_ in stalls if s_["cfg"]} | {r.get("cfg") for r in recs if r.get("_stalls")}):
            rr = [r for r in recs if r.get("_stalls") and r.get("cfg") == cfg]
            qq = [r["_stalls"] for r in rr]
            tot = sum(r["t_last"] - r["t_first"] for r in rr)
            sv = [q["steady"] for q in qq if q["steady"]]
            av = [q["api"] for q in qq if q["api"]]
            L.append("  %s: запросов %d, с остановками %d; в остановках %.1f с из %.1f с генерации (%.1f%%); скорость по API: медиана %.1f, мин %.1f, макс %.1f; "
                     "без остановок: медиана %.1f, мин %.1f, макс %.1f" % (
                         cfg, len(rr), sum(1 for q in qq if q["n"]), sum(q["lost"] for q in qq), tot, 100 * sum(q["lost"] for q in qq) / max(tot, 1e-6),
                         st.median(av), min(av), max(av), st.median(sv), min(sv), max(sv)))
    L.append("")
    L.append("== Ход генерации внутри запроса: медианная скорость по номеру секунды от первого токена (полные секунды, все конфиги)")
    prof = {}
    for x in full:
        prof.setdefault(x["cat"], {}).setdefault(x["pos"], []).append(x["rate"])
    for cat, d in prof.items():
        L.append("  %-10s %s" % (cat, " ".join("с%d:%s(n=%d)" % (p, f(st.median(v)), len(v)) for p, v in sorted(d.items()) if len(v) >= 2)))
    L.append("")
    L.append("== Скорость по уровням фактора (полные секунды, все запросы)")
    for name, key, edges in (("foreign", "foreign", (0.5, 10, 30, 60)), ("sib", "sib", (5, 15, 30, 60)), ("vm", "vm", (0.5, 5, 15)), ("wsh", "wsh", (0.5, 2, 5))):
        parts, lo = [], 0
        for hi in list(edges) + [1e9]:
            v = [x["rate"] for x in full if x[key] is not None and lo <= x[key] < hi]
            parts.append("[%s,%s): n=%d медиана %s" % ("=" if lo == hi else f(lo, 0), f(hi, 0) if hi < 1e9 else "∞", len(v), f(st.median(v)) if v else None))
            lo = hi
        L.append("  %-8s %s" % (name, "; ".join(parts)))
    L.append("")
    L.append("== Внутри запроса: скорость в чистые секунды против затронутых (полные секунды)")
    for label, af, cl in (
        ("чужие на ядрах пула ≥20 / ≤2", lambda x: x["foreign"] is not None and x["foreign"] >= 20, lambda x: x["foreign"] is not None and x["foreign"] <= 2),
        ("чужие на ядрах пула ≥10 / ≤2", lambda x: x["foreign"] is not None and x["foreign"] >= 10, lambda x: x["foreign"] is not None and x["foreign"] <= 2),
        ("соседи (SMT) ≥15 / <5", lambda x: x["sib"] >= 15, lambda x: x["sib"] < 5),
        ("машины на ядрах пула ≥5 / 0", lambda x: x["vm"] >= 5, lambda x: x["vm"] == 0),
        ("kcompactd на ядре пула или соседе >0 / нет", lambda x: x["kc"] > 0 or x["kc_sib"] > 0, lambda x: x["kc_any"] == 0),
        ("kcompactd где угодно >0 / нет", lambda x: x["kc_any"] > 0, lambda x: x["kc_any"] == 0),
        ("ожидание потоков ≥2% / <0.5%", lambda x: x["wsh"] >= 2, lambda x: x["wsh"] < 0.5),
        ("частота GPU <1650 / ≥1700 МГц", lambda x: 0 < x["clk"] < 1.65, lambda x: x["clk"] >= 1.7),
        ("CT131 ≥10 / 0", lambda x: x["ct131"] >= 10, lambda x: x["ct131"] == 0),
        ("PSI памяти хоста ≥1 / 0", lambda x: (x["psi"][1] or 0) >= 1, lambda x: (x["psi"][1] or 0) == 0),
    ):
        L.append(contrast(by, af, cl, label))
    L.append("")
    L.append("== Ранговая корреляция (Спирмен) скорости секунды с фактором; в скобках — по запросам (медианы), запросы ≥4 полных секунд")
    for name, key in (("чужие на ядрах пула", "foreign"), ("соседи (SMT)", "sib"), ("машины на ядрах пула", "vm"), ("kcompactd где угодно", "kc_any"),
                      ("CT131", "ct131"), ("загрузка всего хоста", "hbusy"), ("ожидание потоков", "wsh"), ("частота GPU", "clk"),
                      ("загрузка GPU0", "u0"), ("загрузка GPU1", "u1"), ("PSI памяти хоста", "psi_m")):
        xs = [x for x in full if x.get(key if key != "psi_m" else "psi") is not None]
        val = (lambda x: x[key]) if key != "psi_m" else (lambda x: x["psi"][1])
        rq = [(st.median([x["rate"] for x in v]), st.median([val(x) for x in v if val(x) is not None] or [0])) for v in by.values() if len(v) >= 4]
        L.append("  %-24s по секундам %s (n=%d); по запросам %s (n=%d)" % (
            name, f(spearman([val(x) for x in xs], [x["rate"] for x in xs]), 2), len(xs),
            f(spearman([q[0] for q in rq], [q[1] for q in rq]), 2), len(rq)))
    L.append("")
    L.append("== Какие ядра пула получают чужую нагрузку (полные секунды; делят ядро — контейнеры, у которых ядро есть в списке разрешённых)")
    cores = {}
    for x in full:
        for c, v in x["fr"].items():
            d = cores.setdefault((x["cfg"], c), [0, 0, 0])
            d[0] += 1
            d[1] += v
            d[2] += v >= 10
    for (cfg, c), (n, sv, n10) in sorted(cores.items(), key=lambda kv: (-kv[1][2] / max(kv[1][0], 1), kv[0])):
        if n10:
            L.append("  %-5s cpu%-2d секунд с чужой нагрузкой ≥10%%: %3d из %3d (%3.0f%%); средняя чужая нагрузка %5.1f%%; делят ядро: %s" % (
                cfg, c, n10, n, 100.0 * n10 / n, sv / n, ",".join(sharers.get(c, [])) or "-"))
    L.append("  (соседи по гиперпоточности: cpu ± %d)" % a.sib)
    if a.table:
        L.append("")
        L.append("== Полные секунды")
        L.append("run                 cfg  cat        с  ток/с | foreign sib  vm kc kc_sib | wait trun  wsh thr | u0  u1 clk  T | majf  ref")
        for x in sorted(full, key=lambda q: q["s"]):
            L.append("%-19s %-4s %-10s %2d %6.1f | %6s %4s %3s %2s %5s | %4s %5s %4s %4s | %2s %3s %4s %2d | %4d %4d" % (
                x["run"], x["cfg"], x["cat"], x["s"] % 100, x["rate"], f(x["foreign"]), f(x["sib"], 0), f(x["vm"], 0), f(x["kc"], 0),
                f(x["kc_sib"], 0), f(x["wait"]), f(x["trun"]), f(x["wsh"]), f(x["thr"]), f(x["u0"], 0), f(x["u1"], 0), f(x["clk"]),
                round(x["t"]), round(x["majf"]), round(x["ref"])))
    text = "\n".join(L) + "\n"
    if a.out:
        open(a.out, "w", encoding="utf-8").write(text)
    sys.stdout.buffer.write(text.encode("utf-8"))


if __name__ == "__main__":
    main()
