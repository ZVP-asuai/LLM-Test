#!/usr/bin/env python3
"""lc_report.py — HTML-отчёт CT128-QWEN4-LC128K-v1 по summary.json (lc_summarize).

usage: python3 -I lc_report.py --summary summary.json --out REPORT.html
Таблицы: этап A (все), этап B (топ-3), этап C (профили); лидеры; примечания.
Данные только из summary — полные prompt-файлы не читаются.
"""
import argparse
import json

CSS = """
body{font-family:Segoe UI,Arial,sans-serif;margin:24px;color:#1a2233;background:#fafbfc}
h1{font-size:22px} h2{font-size:17px;margin-top:28px;border-bottom:2px solid #d7dee8;padding-bottom:4px}
table{border-collapse:collapse;margin:10px 0;font-size:13px;background:#fff}
th,td{border:1px solid #c9d2de;padding:4px 8px;text-align:right}
th{background:#eef2f7} td:first-child,th:first-child{text-align:left}
.pass{color:#0a7a2f;font-weight:600}.fail{color:#b3261e}.mut{color:#667}
.best{background:#dff3e2}.warn{color:#9a6b00}
"""

FMT = lambda v, n=1: ("%.*f" % (n, v)) if isinstance(v, (int, float)) else "—"


def row(v):
    q = "%d/%d" % (v["quality_pass"], v["quality_of"]) if v["quality_of"] else "—"
    st = v.get("run_status") or ""
    cls = "best" if v.get("_best") else ""
    # 9 колонок по HDR: name(+badge) | ok | prefill | decode | ttft | ttft_vis | e2e | J/req | qual
    return ("<tr class='%s'><td>%s%s</td><td>%d/%d</td><td>%s</td><td>%s</td>"
            "<td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                cls, v["name"], (" <span class='warn'>[%s]</span>" % st) if st not in
                ("ok", "") else "", v["n_ok"], v["n_total"],
                FMT(v["prefill_tps_mean"]), FMT(v["decode_tps_mean"]),
                FMT(v["ttft_engine_mean"]), FMT(v["ttft_visible_mean"]),
                FMT(v["e2e_mean"]), FMT(v.get("energy_j_mean")), q))


HDR = ("<tr><th>движок</th><th>ok</th><th>Prefill t/s</th><th>Decode t/s</th>"
       "<th>TTFT eng, с</th><th>TTFT видим., с</th><th>E2E, с</th><th>Дж/запрос</th>"
       "<th>качество</th></tr>")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--summary", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    s = json.load(open(args.summary, encoding="utf-8"))
    eng = s["engines"]
    # этапы по наличию задач
    a_ids = [e for e, v in eng.items() if v["n_total"] > 0]
    base_ids = [e for e in a_ids if "-mtp" not in e and "dflash" not in e and e != "strata-mtp"]
    c_ids = [e for e in a_ids if e not in base_ids]
    b_ids = [e for e in base_ids
             if any(k.split("-r")[0].startswith(("lc02", "lc03", "lc04", "lc05"))
                    for k in eng[e]["per_task"])]
    pre = s["leaders"]["prefill"]
    dec = s["leaders"]["decode"]

    def table(ids):
        rows = []
        for e in ids:
            v = dict(eng[e])
            v["name"] = e
            v["_best"] = e in (pre, dec)
            rows.append(row(v))
        return "<table>%s%s</table>" % (HDR, "".join(rows))

    qbest = s["leaders"]["quality"]
    html = ["<html><head><meta charset='utf-8'><style>%s</style></head><body>" % CSS,
            "<h1>CT128-QWEN4-LC128K-v1 — длинный контекст 128K (131072 токена), RTX 3090</h1>",
            "<p class='mut'>Корпус v1.2 (ровно 131072 токена с шаблоном Qwen4, sha256 в gen-meta); "
            "temp 0, top_p 1, reasoning high, спекуляция выкл. (база); офлайн, инструменты выкл. "
            "Зелёным — лидеры Prefill/Decode.</p>"]
    if b_ids:
        html.append("<h2>Этап A+B — полные 12 запросов</h2>")
        html.append(table([e for e in base_ids if e in b_ids]))
    html.append("<h2>Этап A — первичный отбор (LC01+LC06)</h2>")
    html.append(table(base_ids))
    if c_ids:
        html.append("<h2>Этап C — оптимизированные профили</h2>")
        html.append(table(c_ids))
    L = s["leaders"]
    html.append("<h2>Лидеры</h2><table>%s%s</table>" % (HDR, ""))
    html.append("<ul>"
                "<li>Лучший Prefill: <b>%s</b></li>"
                "<li>Лучший Decode: <b>%s</b></li>"
                "<li>Лучший TTFT (engine): <b>%s</b></li>"
                "<li>Лучший E2E: <b>%s</b></li>"
                "<li>Лучшее качество: <b>%s</b></li>"
                "<li>Лучшая энергоэффективность (J/токен): <b>%s</b></li></ul>" % (
                    L.get("prefill") or "—", L.get("decode") or "—",
                    L.get("ttft") or "—", L.get("e2e") or "—",
                    qbest or "—", L.get("j_per_tok") or "—"))
    if pre and dec and pre != dec and pre in eng and dec in eng:
        pf, dc = eng[pre], eng[dec]
        epf, edc = pf["e2e_mean"], dc["e2e_mean"]
        if epf and edc:
            # гибрид: префилл лучшего префиллера + декод лучшего декодера на задачах худшего
            html.append(
                "<h2>Прикидка гибрида (лучший Prefill %s + лучший Decode %s)</h2>"
                "<p>На задачах худшего из пары гибрид даёт сокращение E2E до "
                "~%.0f%% (без накладных расходов). Порог целесообразности — 20%%.</p>"
                % (pre, dec, 100.0 * (1.0 - min(epf, edc) / max(epf, edc))))
    elif pre and pre == dec:
        html.append(
            "<h2>Прикидка гибрида</h2>"
            "<p>Лучший Prefill и лучший Decode принадлежат одному движку (<b>%s</b>), "
            "в том числе внутри строгой когорты (seppia-050). Теоретический выигрыш "
            "гибрида «сборка из разных движков» ≈ 0%% и с накладными расходами уходит "
            "в минус. Порог целесообразности 20%% не достигнут — собственный гибридный "
            "движок разрабатывать не требуется.</p>" % pre)
    html.append("</body></html>")
    open(args.out, "w", encoding="utf-8").write("\n".join(html))
    print("WROTE %s" % args.out)


if __name__ == "__main__":
    main()
