#!/usr/bin/env python3
# c6-sequence.py — хронология запросов экземпляров: что происходит с временем до первого токена, prefill и скоростью
# в зависимости от позиции в последовательности (новый контекст, повтор 8K-префикса, после длинного, изображение,
# длинная генерация, конец серии) и что показывает движок по каждому запросу (переиспользованные токены, prefill,
# черновики, попадания в кэш экспертов и KV, доля PCIe).
# usage: c6-sequence.py <data_dir> --prefix std [--out report.txt]
import argparse, glob, json, os, statistics as st, sys

ORDER = ["cold", "warm", "new", "short", "8k_new", "8k_reuse", "after_long", "longgen", "image", "warm_end"]


def f(x, nd=1):
    return "-" if x is None else ("%." + str(nd) + "f") % x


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
    rows.sort(key=lambda r: r["t_send"])
    L = []
    for run in sorted({r["_run"] for r in rows}, key=lambda x: rows[[r["_run"] for r in rows].index(x)]["t_send"]):
        rr = [r for r in rows if r["_run"] == run]
        it = rr[0]["_inst"]
        L.append("== %s  cfg=%s  pair=%s  startup_bad=%s  загрузка до готовности API: %s с" % (
            run, rr[0].get("cfg"), it.get("pair", "?"), it.get("startup_bad"), f(it.get("api_wait_s"), 0) if "api_wait_s" in it else "?"))
        L.append("п  i  cat        prev       | prompt = reuse + read  prefill мс | TTFT с | токенов  gen мс | ток/с движок  API | черновики | кэш эксп. %  PCIe доп. % | мкс/эксперт  pcie_frac | KV в VRAM % | заметки")
        for r in rr:
            gen = (r["t_last"] - r["t_first"]) if r.get("t_first") and r.get("t_last") else None
            toks = (r.get("usage") or {}).get("completion_tokens")
            note = (r.get("error") or "")[:70] or (r.get("conv") or "")[:70]
            L.append("%s %2d  %-10s %-10s | %6s = %5s + %5s  %8s | %6s | %6s %7s | %10s %5s | %4s/%-4s | %9s  %9s | %9s  %8s | %10s | %s" % (
                r.get("pass"), r.get("i"), r.get("cat"), r.get("prev"), r.get("prompt_tokens"), r.get("reused"), r.get("read"),
                r.get("prefill_ms"), f(((r.get("t_first") or r.get("t_end")) - r["t_send"]) if r.get("t_send") else None, 2),
                toks, r.get("gen_ms"), f(r.get("tok_s")), f(toks / gen if gen and toks else None),
                r.get("drafts_ok"), r.get("drafts_n"), f(r.get("dec_hit_pct")), f(r.get("pcie_extra_pct")),
                r.get("us_per_expert"), f(r.get("pcie_frac"), 2), f(r.get("kv_hit_pct")), note))
        L.append("")
    L.append("== Сводка по категориям (медианы; в скобках число запросов)")
    L.append("cat        |             BASE ток/с  TTFT с  prefill мс |              PIN ток/с  TTFT с  prefill мс | BASE/PIN")
    for cat in ORDER:
        cells, ratio = [], None
        for cfg in ("BASE", "PIN"):
            v = [r for r in rows if r.get("cat") == cat and r.get("cfg") == cfg and r.get("tok_s")]
            if not v:
                cells.append("%24s  %6s  %9s" % ("-", "-", "-"))
                continue
            tt = [((r.get("t_first") or r.get("t_end")) - r["t_send"]) for r in v if r.get("t_send")]
            cells.append("%s (%d)%s%6.2f  %9.0f" % ("%.1f" % st.median([r["tok_s"] for r in v]), len(v), " " * max(0, 21 - len("%.1f (%d)" % (st.median([r["tok_s"] for r in v]), len(v)))),
                                                      st.median(tt) if tt else 0, st.median([r.get("prefill_ms") or 0 for r in v])))
            if cfg == "BASE":
                ratio = st.median([r["tok_s"] for r in v])
            elif ratio:
                cells[-1] += "   ×%.3f" % (st.median([r["tok_s"] for r in v]) / ratio)
        L.append("%-10s | %s | %s" % (cat, cells[0], cells[1]))
    text = "\n".join(L) + "\n"
    if a.out:
        open(a.out, "w", encoding="utf-8").write(text)
    sys.stdout.buffer.write(text.encode("utf-8"))


if __name__ == "__main__":
    main()
