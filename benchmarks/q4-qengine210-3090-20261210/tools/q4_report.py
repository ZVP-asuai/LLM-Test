#!/usr/bin/env python3
"""q4_report.py -- сводки по results/runs.jsonl: CSV, JSON и markdown-таблицы, критерий минимального Power Limit.

  python3 q4_report.py [--runs ФАЙЛ] [--out КАТАЛОГ] [--ctx 32768,...]

Что считает:
  A/B 1.7.4 против 2.1.0 при 300 Вт     — по парам одинаковых промптов (одинаковый ctx и variant), то есть
                                          холодный prefill одного и того же текста на обоих движках; отдельной
                                          колонкой -- совпал ли вывод (text_md5), как проверка регрессии качества.
  Матрица Power Limit                    -- среднее по повторам (matrix1, matrix2, ctl) для каждой пары
                                          (мощность, контекст) и отношение к 300 Вт в процентах.
  Вердикт по мощности                    -- минимальный Power Limit, при котором prefills и decode не хуже 98 %
                                          от 300 Вт (и вариант 95 %), плюс экономия энергии.
Сырые прогоны не изменяются: инструмент только читает runs.jsonl и пишет производные файлы.
"""
import argparse
import csv
import json
import os
import statistics
import sys

COLS = ["key", "sweep", "pl", "pl_read", "engine", "engine_extra", "block", "ctx", "variant", "kind", "tag",
        "ts_iso", "ok", "error", "status", "finish", "prompt_tokens", "cached_tokens", "prefill_n",
        "completion_tokens", "reasoning_tokens", "ttft_s", "ttft_text_s", "t_hdr_s", "total_s", "prefill_s",
        "prefill_tps", "decode_s", "decode_tps", "prefill_tps_log", "decode_tps_log", "spec", "energy_j",
        "energy_net_j", "idle_power_w", "power_avg", "power_max", "temp_start", "temp_end", "temp_max",
        "util_avg", "sm_clk_avg", "mem_clk_avg", "vram_max_mib", "fan_avg", "cpu_busy_avg", "ct_cpu_avg",
        "mem_avail_min_kb", "ct_mem_max_kb", "swap_in_kb", "swap_out_kb", "pcie_rx_mb", "pcie_tx_mb",
        "j_per_ktok", "tok_per_j", "text_len", "text_md5", "reasoning_len", "n_found", "wrong", "cjk",
        "cooldown_how", "cooldown_wait_s", "parallel", "wall_s", "agg_tps"]


def load(path):
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
    return out


def cell(r, c):
    if c == "engine_extra":
        e = r.get("engine_extra")
        return json.dumps(e, ensure_ascii=False) if isinstance(e, dict) and e else ""
    if c == "spec":
        s = r.get("spec") or {}
        return "%.2f/%.1f%%" % (s.get("mean_accept", 0.0), s.get("accept_rate", 0.0)) if s else ""
    if c == "n_found":
        return (r.get("quality") or {}).get("n_found", "")
    if c == "wrong":
        q = (r.get("quality") or {}).get("wrong") or []
        return ";".join(q)
    if c == "cjk":
        return "yes" if (r.get("quality") or {}).get("cjk") else ""
    if c.startswith("cooldown_"):
        c2 = r.get("cooldown") or {}
        return c2.get(c.split("_", 1)[1], "")
    v = r.get(c)
    if v is None:
        return ""
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, float):
        return "%.4g" % v
    return v


def num(r, c):
    v = r.get(c)
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def means(recs, key):
    vals = [num(r, key) for r in recs]
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    return statistics.fmean(vals)


def spread(recs, key):
    """Разброс повторов: (min, max, %) от среднего — чтобы вывод не опирался на один запрос."""
    vals = [num(r, key) for r in recs if num(r, key) is not None]
    if len(vals) < 2:
        return None
    m = statistics.fmean(vals)
    return (min(vals), max(vals), 100.0 * (max(vals) - min(vals)) / m if m else 0.0)


def perf(r):
    """Пригоден ли прогон для сравнения: валидный measured или replay (холодный prefill, ровно max_tokens)."""
    return bool(r.get("ok")) and r.get("kind") in ("measured", "replay") and num(r, "prefill_tps") and \
        num(r, "decode_tps")


def by_engine_prompt(runs, ctxs):
    """Пары одинаковых промптов на двух движках: ключ (ctx, variant). Возвращает список словарей для таблицы A/B."""
    groups = {}
    for r in runs:
        if perf(r) and r.get("sweep") in ("ab300", "abfast", "qual"):
            groups.setdefault((r.get("ctx"), r.get("variant")), {}).setdefault(r.get("engine"), []).append(r)
    pairs = []
    for (ctx, variant), engs in sorted(groups.items()):
        if "174" not in engs or "210" not in engs or ctx not in ctxs:
            continue
        row = {"ctx": ctx, "variant": variant}
        for tag, eng in (("a", "174"), ("b", "210")):
            rs = engs[eng]
            row[tag + "_n"] = len(rs)
            for k, c in (("pf", "prefill_tps"), ("dc", "decode_tps"), ("tt", "ttft_s"), ("en", "energy_net_j")):
                row[tag + "_" + k] = means(rs, c)
            row[tag + "_md5"] = sorted(set(r.get("text_md5") or "" for r in rs))
        pairs.append(row)
    return pairs


def matrix(runs, ctxs, sweeps=("matrix1", "matrix2", "ctl")):
    """{(pl, ctx): [записи]} по матрице и контрольным прогонам, плюс то же по проходам отдельно."""
    cell_all, cell_pass = {}, {}
    for r in runs:
        if not perf(r) or r.get("sweep") not in sweeps:
            continue
        if r.get("ctx") not in ctxs:
            continue
        cell_all.setdefault((int(r["pl"]), r["ctx"]), []).append(r)
        cell_pass.setdefault((r["sweep"], int(r["pl"]), r["ctx"]), []).append(r)
    return cell_all, cell_pass


def fmt(v, d=1):
    return "-" if v is None else ("%%.%df" % d) % v


def pct(v, ref):
    if v is None or not ref:
        return "-"
    return "%+.1f%%" % (100.0 * (v / ref - 1.0))


def md(head, rows):
    out = ["| " + " | ".join(str(x) for x in head) + " |",
           "|" + "|".join("---" for _ in head) + "|"]
    out += ["| " + " | ".join(str(x) for x in r) + " |" for r in rows]
    return out


def table_ab(pairs):
    lines = ["## A/B движков при 300 Вт (один и тот же промпт на обоих, холодный prefill)", "",
             "A = QEngine 1.7.4, B = QEngine 2.1.0. Δ — доля B относительно A (для TTFT и энергии меньше — лучше).",
             "«Вывод совпал» — совпали text_md5 у движков (проверка регрессии качества, не производительности).", ""]
    head = ["ctx", "замеров A/B", "Prefill A", "Prefill B", "Δ Prefill", "Decode A", "Decode B", "Δ Decode",
            "TTFT A, с", "TTFT B, с", "Δ TTFT", "Энергия A, Дж", "Энергия B, Дж", "Δ энергия", "вывод совпал"]
    rows = []
    for p in pairs:
        rows.append([p["ctx"], "%d/%d" % (p["a_n"], p["b_n"]), fmt(p["a_pf"], 0), fmt(p["b_pf"], 0),
                     pct(p["b_pf"], p["a_pf"]), fmt(p["a_dc"], 1), fmt(p["b_dc"], 1), pct(p["b_dc"], p["a_dc"]),
                     fmt(p["a_tt"], 2), fmt(p["b_tt"], 2), pct(p["b_tt"], p["a_tt"]), fmt(p["a_en"], 0),
                     fmt(p["b_en"], 0), pct(p["b_en"], p["a_en"]),
                     "да" if p["a_md5"] == p["b_md5"] and len(p["a_md5"]) == 1 else "нет"])
    lines += md(head, rows)
    if pairs:
        dpf = [100.0 * (p["b_pf"] / p["a_pf"] - 1.0) for p in pairs if p["a_pf"] and p["b_pf"]]
        ddc = [100.0 * (p["b_dc"] / p["a_dc"] - 1.0) for p in pairs if p["a_dc"] and p["b_dc"]]
        den = [100.0 * (p["b_en"] / p["a_en"] - 1.0) for p in pairs if p["a_en"] and p["b_en"]]
        same = sum(1 for p in pairs if p["a_md5"] == p["b_md5"] and len(p["a_md5"]) == 1)
        lines += ["", "Среднее по %d парам: Prefill %s, Decode %s, энергия %s; вывод совпал в %d из %d."
                  % (len(pairs), pct(1 + statistics.fmean(dpf) / 100.0, 1.0) if dpf else "-",
                     pct(1 + statistics.fmean(ddc) / 100.0, 1.0) if ddc else "-",
                     pct(1 + statistics.fmean(den) / 100.0, 1.0) if den else "-", same, len(pairs))]
    return lines


def table_metric(cell_all, ctxs, pls, key, title, dec=1):
    """Строки — Power Limit, столбцы — контексты; в ячейке значение и отклонение от 300 Вт."""
    ref = {c: means(cell_all.get((300, c), []), key) for c in ctxs}
    lines = ["### " + title, ""]
    head = ["Power Limit, Вт"] + ["%d" % c for c in ctxs] + ["всего"]
    rows = []
    for pl in pls:
        row = [pl]
        for c in ctxs:
            rs = cell_all.get((pl, c), [])
            v = means(rs, key)
            row.append("%s (%s) n=%d" % (fmt(v, dec), pct(v, ref[c]), len(rs)) if rs else "-")
        allv = [means(cell_all.get((pl, c), []), key) for c in ctxs]
        allv = [v for v in allv if v is not None]
        row.append(fmt(statistics.fmean(allv), dec) if allv else "-")
        rows.append(row)
    row = ["300 Вт как есть"] + [fmt(ref[c], dec) for c in ctxs]
    rows.append(row)
    return lines + md(head, rows) + [""]


def table_delta(cell_all, ctxs, pls, title):
    """Отношение к 300 Вт по Prefill и Decode — по нему выбирается минимальная мощность."""
    lines = ["### " + title, ""]
    head = ["Power Limit, Вт"]
    for c in ctxs:
        head += ["Prefill %d" % c, "Decode %d" % c]
    rows = []
    for pl in pls:
        row = [pl]
        for c in ctxs:
            rs = cell_all.get((pl, c), [])
            ref = cell_all.get((300, c), [])
            row += [pct(means(rs, "prefill_tps"), means(ref, "prefill_tps")),
                    pct(means(rs, "decode_tps"), means(ref, "decode_tps"))]
        rows.append(row)
    return lines + md(head, rows) + [""]


def table_temp(cell_all, ctxs, pls):
    lines = ["### Температура и пиковое потребление", ""]
    head = ["Power Limit, Вт", "T max, °C", "T max по всем контекстам", "P max, Вт", "VRAM max, МиБ",
            "Дж на 1 тыс. токенов промпта (360K)"]
    rows = []
    for pl in pls:
        rs = [r for c in ctxs for r in cell_all.get((pl, c), [])]
        big = cell_all.get((pl, max(ctxs)), [])
        rows.append([pl, fmt(max([num(r, "temp_max") or 0 for r in rs], default=None), 1),
                     fmt(max([num(r, "temp_max") or 0 for r in rs], default=None), 1),
                     fmt(max([num(r, "power_max") or 0 for r in rs], default=None), 0),
                     fmt(max([num(r, "vram_max_mib") or 0 for r in rs], default=None), 0),
                     fmt(means(big, "j_per_ktok"), 1)])
    return lines + md(head, rows) + [""]


def verdict(cell_all, ctxs, pls, thr):
    """Минимальный Power Limit с потерями не более thr% по Prefill и Decode относительно 300 Вт."""
    out = {}
    for c in ctxs:
        ref = cell_all.get((300, c), [])
        ref_pf, ref_dc, ref_en = means(ref, "prefill_tps"), means(ref, "decode_tps"), means(ref, "energy_net_j")
        good = []
        for pl in pls:
            rs = cell_all.get((pl, c), [])
            if not rs:
                continue
            pf, dc = means(rs, "prefill_tps"), means(rs, "decode_tps")
            if pf and dc and ref_pf and ref_dc and pf >= ref_pf * (1 - thr / 100.0) \
                    and dc >= ref_dc * (1 - thr / 100.0):
                good.append(pl)
        m = min(good) if good else None
        en = means(cell_all.get((m, c), []), "energy_net_j") if m is not None else None
        out[c] = {"min_pl": m, "levels": good, "ref_pf": ref_pf, "ref_dc": ref_dc,
                  "saving_pct": (100.0 * (1 - en / ref_en)) if en is not None and ref_en else None}
    return out


def table_verdict(cell_all, ctxs, pls):
    lines = ["### Вердикт: минимальный Power Limit по критерию потерь", "",
             "Критерий: Prefill и Decode не ниже указанного процента от 300 Вт на том же контексте.", ""]
    head = ["Порог"] + ["ctx %d" % c for c in ctxs] + ["минимум по 256K и 360K"]
    rows = []
    for thr in (2.0, 5.0):
        v = verdict(cell_all, ctxs, pls, thr)
        row = ["потери ≤ %.0f %%" % thr]
        for c in ctxs:
            cell_v = v[c]["min_pl"]
            row.append("%s Вт (−%s %% энергии)" % (cell_v, fmt(v[c]["saving_pct"], 1)) if cell_v else "нет")
        key = [v[c]["min_pl"] for c in ctxs if c in (262144, 360000) and v[c]["min_pl"]]
        row.append("%s Вт" % max(key) if key else "нет")      # годно для обоих длинных контекстов
        rows.append(row)
    return lines + md(head, rows) + [""]


def main():
    ap = argparse.ArgumentParser(prog="q4_report.py", description="сводки по runs.jsonl")
    ap.add_argument("--runs", default="/root/q4lab/results/runs.jsonl")
    ap.add_argument("--out", default="/root/q4lab/results")
    ap.add_argument("--ctx", default="32768,65536,131072,262144,360000")
    a = ap.parse_args()
    ctxs = [int(x) for x in a.ctx.replace(",", " ").split()]
    runs = load(a.runs)
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "benchmark_results.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(COLS)
        for r in runs:
            w.writerow([cell(r, c) for c in COLS])
    with open(os.path.join(a.out, "benchmark_results.json"), "w", encoding="utf-8") as f:
        json.dump(runs, f, ensure_ascii=False, indent=1)
    pairs = by_engine_prompt(runs, ctxs)
    cell_all, cell_pass = matrix(runs, ctxs)
    pls = sorted(set(pl for (pl, _c) in cell_all))
    meas = [r for r in runs if r.get("kind") in ("measured", "replay")]
    bad = [r for r in meas if not r.get("ok")]
    L = ["# Сводки измерений (Qwen4-35B-A3B A-KF, QEngine 1.7.4 / 2.1.0, RTX 3090)", "",
      
         "Записей всего: %d; замерных прогонов (measured/replay): %d, из них валидных: %d; невалидных: %d."
         % (len(runs), len(meas), len(meas) - len(bad), len(bad)), "",
         "Движки в замерах: %s. Контексты: %s. Power Limit: %s."
         % (sorted(set(str(r.get("engine")) for r in runs if r.get("engine"))), ctxs, pls), ""]
    L += table_ab(pairs) + [""]
    if pls:
        L += table_metric(cell_all, ctxs, pls, "prefill_tps", "Prefill, токенов/с (холодный кэш)", 0)
        L += table_metric(cell_all, ctxs, pls, "decode_tps", "Decode, токенов/с", 1)
        L += table_metric(cell_all, ctxs, pls, "ttft_s", "TTFT, с", 2)
        L += table_metric(cell_all, ctxs, pls, "energy_net_j", "Энергия на запрос без фона, Дж", 0)
        L += table_delta(cell_all, ctxs, pls, "Отклонение от 300 Вт")
        L += table_temp(cell_all, ctxs, pls)
        L += table_verdict(cell_all, ctxs, pls)
    sp = spread([r for r in meas if r.get("ok")], "prefill_tps")
    if sp:
        L += ["Повторяемость Prefill по всем валидным замерам: min %.0f, max %.0f т/с, разброс %.1f %% от среднего."
              % (sp[0], sp[1], sp[2]), ""]
    if bad:
        L += ["### Невалидные замерные прогоны", ""]
        for r in bad[:40]:
            L.append("- `%s`: prompt=%s cached=%s completion=%s error=%s"
                     % (r.get("key"), r.get("prompt_tokens"), r.get("cached_tokens"),
                        r.get("completion_tokens"), r.get("error")))
        L.append("")
    path = os.path.join(a.out, "tables.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    print("\n".join(L[:14]))
    print("...")
    print("wrote %s, benchmark_results.csv, benchmark_results.json (%d runs)" % (path, len(runs)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
