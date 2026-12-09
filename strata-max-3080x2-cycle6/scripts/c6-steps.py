#!/usr/bin/env python3
# c6-steps.py — из чего складывается скорость генерации: окно проверки (шаг) и доля принятых черновиков.
# Скорость = (1 + принятые черновики на окно) / время окна. Окнов столько, сколько токенов не из черновиков:
# окна = generated − drafts_ok. Если время окна от экземпляра к экземпляру устойчиво, а скорость гуляет из-за черновиков,
# то разброс — свойство текста (что генерируется), а не стенда. Сверка: generated / gen_ms должно совпасть с tok/s движка.
# usage: c6-steps.py <data_dir> --prefix pin5 [--out report.txt]
import argparse, glob, json, math, os, statistics as st, sys

ORDER = ["cold", "warm", "new", "short", "8k_new", "8k_reuse", "after_long", "longgen", "image", "warm_end"]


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


def spr(v):
    return "медиана %6.2f, мин %6.2f, макс %6.2f, разброс %4.1f%%" % (st.median(v), min(v), max(v), 100 * (max(v) - min(v)) / st.median(v)) if v else "нет данных"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("data")
    ap.add_argument("--prefix", default="")
    ap.add_argument("--out")
    a = ap.parse_args()
    rows = []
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
            rows.append(r)
    rows = [r for r in rows if r.get("tok_s") and not r.get("error") and r.get("drafts_n")
            and (r["_inst"].get("startup_bad") == []) and r.get("generated") is not None and r.get("gen_ms")]
    for r in rows:
        r["_win"] = max(r["generated"] - r["drafts_ok"], 1)
        r["_step"] = r["gen_ms"] / r["_win"]
        r["_acc"] = 100.0 * r["drafts_ok"] / max(r["drafts_n"], 1)
        r["_tpw"] = r["tok_s"] * r["_step"] / 1000.0
        r["_n"] = r["generated"] / r["_win"]
    L = ["== Шаг проверки и черновики. шаг, мс = gen_ms / окна; окна = generated − drafts_ok; принято, % = drafts_ok / drafts_n; ток/окно = tok/s × шаг"]
    bad = [r for r in rows if abs(r["generated"] * 1000.0 / r["gen_ms"] - r["tok_s"]) > 0.15]
    L.append("   запросов %d; сверка generated/gen_ms с tok/s движка расходится больше 0,15 ток/с в %d" % (len(rows), len(bad)))
    L.append("cfg   cat        n | скорость, ток/с:                                   | шаг, мс:                                        | принято черновиков, %:                     | ток/окно")
    for cfg in ("BASE", "PIN"):
        for cat in ORDER:
            v = [r for r in rows if r.get("cfg") == cfg and r.get("cat") == cat]
            if not v:
                continue
            L.append("%-5s %-10s %2d | %s | %s | %s | %s" % (
                cfg, cat, len(v), spr([r["tok_s"] for r in v]), spr([r["_step"] for r in v]),
                spr([r["_acc"] for r in v]), spr([r["_tpw"] for r in v])))
    L.append("")

    L.append("== Время окна против числа токенов в нём (n = generated / окна). Подгонка шаг = a + b·n по всем запросам конфигурации;")
    L.append("   R² — доля разброса шага, которую объясняет n; остаток — фактическое время окна против предсказанного. Запросы с остановкой")
    L.append("   хода (шаг больше 1,3 × предсказанного) отсеяны и перечислены отдельно.")
    for cfg in ("BASE", "PIN"):
        v = [r for r in rows if r.get("cfg") == cfg]
        if len(v) < 4:
            continue
        xs, ys = [r["_n"] for r in v], [r["_step"] for r in v]
        keep = list(range(len(v)))
        for _ in range(3):
            xk, yk = [xs[i] for i in keep], [ys[i] for i in keep]
            mx, my = sum(xk) / len(xk), sum(yk) / len(yk)
            sxx, sxy = sum((x - mx) ** 2 for x in xk), sum((x - mx) * (y - my) for x, y in zip(xk, yk))
            kb = sxy / sxx if sxx else 0.0
            ka = my - kb * mx
            out = [i for i in keep if ys[i] > 1.3 * (ka + kb * xs[i])]
            if not out:
                break
            keep = [i for i in keep if i not in out]
        xk, yk = [xs[i] for i in keep], [ys[i] for i in keep]
        r2 = 1 - sum((y - (ka + kb * x)) ** 2 for x, y in zip(xk, yk)) / sum((y - sum(yk) / len(yk)) ** 2 for y in yk)
        res = [100 * (y / (ka + kb * x) - 1) for x, y in zip(xk, yk)]
        pred = [100 * (v[i]["tok_s"] / (xs[i] * 1000.0 / (ka + kb * xs[i])) - 1) for i in keep]
        cats = [c for c in ORDER if any(r.get("cat") == c for r in v)]
        sraw = [100 * (max(r["tok_s"] for r in v if r.get("cat") == c) - min(r["tok_s"] for r in v if r.get("cat") == c))
                / st.median([r["tok_s"] for r in v if r.get("cat") == c]) for c in cats]
        L.append("  %-5s запросов %d (в подгонке %d): шаг = %.2f + %.2f × n мс; R² %.2f; ранговая корреляция шаг ~ n %s; n от %.2f до %.2f" % (
            cfg, len(v), len(keep), ka, kb, r2, spearman(xk, yk), min(xk), max(xk)))
        L.append("        остаток времени окна: медиана %+.1f%%, от %+.1f%% до %+.1f%%; остаток скорости против модели «только n»: медиана %+.1f%%, от %+.1f%% до %+.1f%%;" % (
            st.median(res), min(res), max(res), st.median(pred), min(pred), max(pred)))
        L.append("        собственный разброс скорости по категориям: от %.1f%% до %.1f%%" % (min(sraw), max(sraw)))
        for i in range(len(v)):
            if i not in keep:
                L.append("        отсеяно: %s %s %s — шаг %.2f мс при n = %.2f (модель: %.2f мс, +%.0f%%)" % (
                    v[i]["_run"], cfg, v[i].get("cat"), ys[i], xs[i], ka + kb * xs[i], 100 * (ys[i] / (ka + kb * xs[i]) - 1)))
    L.append("")
    L.append("== Связь скорости с шагом и с принятыми черновиками (ранговая корреляция Спирмена; все запросы конфигурации и категории, n ≥ 5)")
    L.append("cfg   cat        n | скорость ~ шаг | скорость ~ принято | скорость ~ ток/окно | шаг ~ принято")
    for cfg in ("BASE", "PIN"):
        for cat in ORDER:
            v = [r for r in rows if r.get("cfg") == cfg and r.get("cat") == cat]
            if len(v) < 5:
                continue
            g = lambda k: [r[k] for r in v]
            L.append("%-5s %-10s %2d | %13s | %16s | %18s | %10s" % (
                cfg, cat, len(v), spearman(g("_step"), g("tok_s")), spearman(g("_acc"), g("tok_s")),
                spearman(g("_tpw"), g("tok_s")), spearman(g("_acc"), g("_step"))))
    L.append("")
    L.append("== Все запросы")
    L.append("run                 cfg  cat        токенов  окон  gen мс | ток/с  шаг мс  принято %  ток/окно | prompt = reuse + read, prefill мс | acc-кэш %  KV-VRAM %")
    for r in sorted(rows, key=lambda r: r["t_send"]):
        L.append("%-19s %-4s %-10s %6s %6s %7s | %5s %6.2f %8.1f %8.2f | %6s = %5s + %5s, %6s | %8s %9s" % (
            r["_run"], r.get("cfg"), r.get("cat"), r.get("generated"), r["_win"], r.get("gen_ms"), r.get("tok_s"), r["_step"], r["_acc"], r["_tpw"],
            r.get("prompt_tokens"), r.get("reused"), r.get("read"), r.get("prefill_ms"), r.get("dec_hit_pct"), r.get("kv_hit_pct")))
    text = "\n".join(L) + "\n"
    if a.out:
        open(a.out, "w", encoding="utf-8").write(text)
    sys.stdout.buffer.write(text.encode("utf-8"))


if __name__ == "__main__":
    main()
