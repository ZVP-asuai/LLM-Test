#!/usr/bin/env python3
# c6-analyze.py — соединить запросы регистратора с секундной телеметрией и посчитать парное сравнение.
# usage: c6-analyze.py <data_dir> --a BASE --b PIN [--out report.txt]
# Читает: req-*.jsonl, inst-*.json, lab-*.jsonl, host-*.jsonl. Для каждого запроса берёт окно генерации (первый токен ..
# последний токен) и своди́т телеметрию хоста и CT128 по этому окну.
# Решение — по правилам §5 задания владельца: медианный прирост в парах больше 5%, воспроизводимость (не меньше 80 % пар
# в плюс), без существенного регресса на длинном контексте (8k_new, 8k_reuse, longgen), меньше 5 пар — решения нет.
# Если разброс самой базы на категории больше 5 %, прирост 5 % на этой категории проверить нельзя.
import argparse, glob, json, os, statistics as st, sys

LONG = ("8k_new", "8k_reuse", "longgen")


def rows(path):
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
    for part in text.split(","):
        a, _, b = part.partition("-")
        out += list(range(int(a), int(b or a) + 1))
    return out


def mean(xs):
    return sum(xs) / len(xs) if xs else None


def win(all_rows, t0, t1):
    return [r for r in all_rows if t0 - 0.5 <= r["t"] <= t1 + 0.5]


def host_agg(w, cpus128):
    out = {}
    if not w:
        return out
    out["ct131"] = mean([r["ct"].get("131", 0) for r in w])
    out["ct131mx"] = max(r["ct"].get("131", 0) for r in w)
    out["nbrs"] = mean([sum(v for k, v in r["ct"].items() if k != "128") for r in w])
    out["busy128"] = mean([mean([r["cpu"][c] for c in cpus128 if c < len(r["cpu"])]) for r in w])
    out["kk_mx"] = max([sum(r["kk"].values()) for r in w])
    out["compact"] = sum(sum(r["vm"].get(k, 0) for k in ("compact_stall", "allocstall_normal", "allocstall_movable")) for r in w)
    out["swap"] = sum(r["vm"].get("pswpin", 0) + r["vm"].get("pswpout", 0) for r in w)
    out["steal"] = sum(r["vm"].get("pgsteal_direct", 0) for r in w)
    out["psi"] = mean([r["psi"]["cpu"][0] or 0 for r in w])
    return out


def lab_agg(w):
    out = {}
    if not w:
        return out
    g = [x for r in w if r.get("gpu") for x in r["gpu"]]
    for i in (0, 1):
        gi = [x for x in g if x[0] == i]
        if gi:
            out["g%d_util" % i] = mean([x[1] for x in gi])
            out["g%d_pow" % i] = mean([x[3] for x in gi])
            out["g%d_clk" % i] = min(x[5] for x in gi)
            out["g%d_t" % i] = max(x[4] for x in gi)
    th = [r["th"] for r in w if r.get("th")]
    if th:
        out["run"] = mean([x["run"] for x in th])
        out["wait"] = mean([x["wait"] for x in th])
        out["wsh"] = mean([100 * x["wait"] / max(x["wait"] + x["run"], 0.1) for x in th])
    cg = [r["cg"] for r in w]
    out["cgcpu"] = mean([x["cpu"] for x in cg])
    out["thr"] = sum(x["thr"][1] for x in cg)
    out["psi"] = mean([x["psi"]["cpu"][0] or 0 for x in cg])
    out["swap"] = max(x["swap_mb"] for x in cg)
    out["disk"] = sum(x["io_mb"][0] + x["io_mb"][1] for x in cg)
    return out


def f(x, nd=1):
    return "-" if x is None else ("%." + str(nd) + "f") % x


def verdict(vals_a, vals_b, n_pairs):
    if not vals_a or not vals_b:
        return "нет данных", None, None
    ratios = [b / a for a, b in zip(vals_a, vals_b)]
    med = st.median(ratios)
    ma, mb = st.median(vals_a), st.median(vals_b)
    spread = (max(vals_a) - min(vals_a)) / ma
    if n_pairs < 5:
        v = "мало пар (%d < 5) — решения нет" % n_pairs
    elif spread > 0.05:
        v = "разброс базы %.1f%% > 5%% — прирост 5%% на этой категории проверить нельзя" % (spread * 100)
    elif med > 1.05 and sum(r > 1.0 for r in ratios) / len(ratios) >= 0.8:
        v = "ПРИРОСТ"
    elif med < 0.95:
        v = "РЕГРЕСС"
    else:
        v = "нет значимого эффекта"
    return v, med, spread


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("data")
    ap.add_argument("--a", required=True)
    ap.add_argument("--b", required=True)
    ap.add_argument("--out")
    ap.add_argument("--prefix", default="")
    a = ap.parse_args()
    L = []
    lab, host, hdr = [], [], None
    for p in glob.glob(a.data + "/lab-*.jsonl"):
        lab += rows(p)
    for p in glob.glob(a.data + "/host-*.jsonl"):
        for ln in open(p, encoding="utf-8", errors="replace"):
            try:
                d = json.loads(ln)
            except ValueError:
                continue
            if "hdr" in d:
                hdr = hdr or d["hdr"]
            else:
                host.append(d)
    cpus128 = expand(hdr["ct"]["128"]["cpus"]) if hdr and "128" in hdr.get("ct", {}) else []
    lab.sort(key=lambda r: r["t"])
    host.sort(key=lambda r: r["t"])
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
    L.append("== Запросы (окно генерации: первый..последний токен). tok/s — строка движка; ct131/соседи — средняя загрузка")
    L.append("   контейнеров за окно, %; busy128 — занятость процессоров CT128 по хосту, %; run/wait — потоки экземпляра, %;")
    L.append("   wsh — доля ожидания в очереди планировщика, %; g0/g1 — загрузка GPU, % / мощность, Вт / частота, МГц / T, C.")
    L.append("run               cfg   p cat        i tok_s  ttft_ms pref_ms  ptok reused  gen acc% cache% pcie us/exp | "
             "ct131  mx nbrs busy128 kk cmt | run wait  wsh cg% | g0 util/W/MHz/C  g1 util/W/MHz/C")
    for r in sorted(recs, key=lambda x: x["t_send"]):
        if not r.get("t_first") or not r.get("t_last"):
            L.append("%-17s %-5s %s %-10s ERROR %s" % (r["_run"], r.get("cfg"), r["_inst"].get("pair", "?"), r.get("cat"), r.get("error")))
            continue
        w = win(host, r["t_first"], r["t_last"])
        h = host_agg(w, cpus128)
        g = lab_agg(win(lab, r["t_first"], r["t_last"]))
        acc = 100.0 * r["drafts_ok"] / r["drafts_n"] if r.get("drafts_n") else None
        L.append("%-17s %-5s %s %-10s %2d %6s %7.0f %7s %6s %6s %4s %4s %5s %5s %5s | %5s %4s %4s %6s %2s %3s | %4s %4s %4s %4s | "
                 "%s %s %s %s  %s %s %s %s" % (
                     r["_run"], r.get("cfg"), r["_inst"].get("pair", "?"), r.get("cat"), r.get("i", 0), f(r.get("tok_s")),
                     (r["t_first"] - r["t_send"]) * 1000, r.get("prefill_ms", "-"), r.get("prompt_tokens", "-"), r.get("reused", "-"),
                     r.get("generated", "-"), f(acc, 0), f(r.get("cache_hit_pct")), f(r.get("pcie_frac"), 2), r.get("us_per_expert", "-"),
                     f(h.get("ct131")), f(h.get("ct131mx"), 0), f(h.get("nbrs"), 0), f(h.get("busy128")), f(h.get("kk_mx")),
                     h.get("compact", "-"), f(g.get("run")), f(g.get("wait")), f(g.get("wsh")), f(g.get("cgcpu")),
                     f(g.get("g0_util"), 0), f(g.get("g0_pow"), 0), f(g.get("g0_clk"), 0), f(g.get("g0_t"), 0),
                     f(g.get("g1_util"), 0), f(g.get("g1_pow"), 0), f(g.get("g1_clk"), 0), f(g.get("g1_t"), 0)))
    cats = sorted({r.get("cat") for r in recs}, key=lambda c: ["cold", "warm", "new", "short", "8k_new", "8k_reuse", "after_long",
                                                                  "longgen", "image", "warm_end"].index(c) if c in (
        "cold", "warm", "new", "short", "8k_new", "8k_reuse", "after_long", "longgen", "image", "warm_end") else 99)
    good = [r for r in recs if r.get("tok_s") and not r.get("error") and r["_inst"].get("startup_bad") == []]
    L.append("")
    L.append("== По конфигу и категории: медиана / минимум / максимум tok/s, разброс (max-min)/медиана, n — число запросов")
    for cfg in (a.a, a.b, "все"):
        vals = [r for r in good if (r.get("cfg") == cfg) == (cfg != "other")]
        if not vals:
            continue
        for c in cats:
            v = [r["tok_s"] for r in vals if r.get("cat") == c]
            if v:
                L.append("  %-5s %-10s медиана %7.1f  мин %7.1f  макс %7.1f  разброс %5.1f%%  n=%d" % (
                    cfg, c, st.median(v), min(v), max(v), 100 * (max(v) - min(v)) / st.median(v), len(v)))
    L.append("")
    L.append("== Пары (внутри экземпляра — медиана по проходам): отношение tok/s %s / %s" % (a.b, a.a))
    pairs = sorted({r["_inst"].get("pair") for r in good if r["_inst"].get("pair")})
    by = {}
    for r in good:
        by[(r["_inst"].get("pair"), r.get("cfg"), r.get("cat"))] = by.get((r["_inst"].get("pair"), r.get("cfg"), r.get("cat")), []) + [r["tok_s"]]
    unverified = sorted({r["_run"] for r in recs if r["_inst"].get("startup_bad")})
    for c in cats:
        ra, rb, line = [], [], []
        for p in pairs:
            va, vb = by.get((p, a.a, c)), by.get((p, a.b, c))
            if va and vb:
                ra.append(st.median(va))
                rb.append(st.median(vb))
                line.append("пара %s: %.1f→%.1f (×%.3f)" % (p, ra[-1], rb[-1], rb[-1] / ra[-1]))
        if line:
            v, med, spread = verdict(ra, rb, len(pairs))
            L.append("  %-10s %s" % (c, v + (" (медиана ×%.3f, разброс базы %s%%)" % (med, f(100 * spread if spread is not None else None)) if med else "")))
            L.append("      " + "; ".join(line))
    errs = [r for r in recs if r.get("error") or any(("out of memory" in x or "CUDA error" in x or "Traceback" in x) for x in r.get("eng_lines", []))]
    therm = [json.load(open(p)) for p in glob.glob(a.data + "/inst-*.json")]
    L.append("")
    L.append("== Ограничения: ошибок/OOM/CUDA в запросах: %d; экземпляров со свёркой стартовых сообщений без расхождений: %d из %d; "
             "тепловых остановок: %d; максимальная температура GPU: %s C" % (
                 len(errs), sum(1 for t in therm if t.get("startup_bad") == []), len(therm),
                 sum(1 for t in therm if t.get("thermal_stop")), max([t.get("thermal_max") or 0 for t in therm] or [0])))
    if unverified:
        L.append("   экземпляры с неверенными стартовыми сообщениями (в пары не считать): " + ", ".join(unverified))
    text = "\n".join(L) + "\n"
    if a.out:
        open(a.out, "w", encoding="utf-8").write(text)
    sys.stdout.buffer.write(text.encode("utf-8"))


if __name__ == "__main__":
    main()
