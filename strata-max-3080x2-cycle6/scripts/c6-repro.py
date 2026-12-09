#!/usr/bin/env python3
# c6-repro.py — воспроизводимость одной конфигурации во времени: все экземпляры с одной меткой cfg, по категориям.
# usage: c6-repro.py <data_dir> --cfg BASE [--cfg PIN]
# Для каждой категории: медианы tok/s по экземплярам в хронологическом порядке, медиана/минимум/максимум всех запросов,
# разброс (max-min)/медиана и «пара конфигурации с самой собой»: отношение медианы категории в следующем экземпляре
# к предыдущему — это шум, с которым надо сравнивать прирост другой конфигурации.
import argparse, glob, json, os, statistics as st, sys, time

ORDER = ["cold", "warm", "new", "short", "8k_new", "8k_reuse", "after_long", "longgen", "image", "warm_end"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("data")
    ap.add_argument("--cfg", action="append", required=True)
    a = ap.parse_args()
    inst = {}
    for p in glob.glob(a.data + "/inst-*.json"):
        try:
            d = json.load(open(p))
            inst[d["run"]] = d
        except Exception:
            pass
    rows = []
    for p in glob.glob(a.data + "/req-*.jsonl"):
        run = os.path.basename(p)[4:-6]
        for ln in open(p, encoding="utf-8", errors="replace"):
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if r.get("tok_s") and not r.get("error") and run in inst and inst[run].get("startup_bad") == []:
                rows.append(r)
    L = []
    for cfg in a.cfg:
        runs = sorted({r["run"] for r in rows if r.get("cfg") == cfg}, key=lambda x: inst[x]["t_launch"])
        L.append("== %s: экземпляров %d (старт: %s)" % (cfg, len(runs), ", ".join(
            time.strftime("%H:%M", time.localtime(inst[x]["t_launch"])) for x in runs)))
        for cat in ORDER:
            vals = [[r["tok_s"] for r in rows if r["run"] == x and r.get("cat") == cat] for x in runs]
            vals = [v for v in vals if v]
            if len(vals) < 2:
                continue
            med = [st.median(v) for v in vals]
            ratios = [b / x for x, b in zip(med, med[1:])]
            allv = [y for v in vals for y in v]
            L.append("  %-10s медианы по экземплярам: %s | все запросы: медиана %.1f, мин %.1f, макс %.1f, разброс %.1f%% | "
                     "следующий/предыдущий экземпляр: медиана ×%.3f, диапазон ×%.3f…×%.3f, отклонение >5%% в %d из %d" % (
                         cat, " ".join("%.1f" % m for m in med), st.median(allv), min(allv), max(allv),
                         100 * (max(allv) - min(allv)) / st.median(allv), st.median(ratios), min(ratios), max(ratios),
                         sum(abs(x - 1) > 0.05 for x in ratios), len(ratios)))
    sys.stdout.buffer.write(("\n".join(L) + "\n").encode("utf-8"))


if __name__ == "__main__":
    main()
