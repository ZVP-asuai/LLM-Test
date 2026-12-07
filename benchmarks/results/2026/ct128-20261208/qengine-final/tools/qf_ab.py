# qf_ab.py — Этап VII: сравнение 1.7.3 (kind=ladder) и 1.7.4 (kind=ab174) по
# окнам A/B из qf-summary.json (per_task — среднее по 2 повторам). Правило ТЗ:
# |delta| > 5% -> повторить измерения; в пределах погрешности улучшение не
# заявлять. Подтверждение >5% — отдельное окно conf32K (kind=ab174, оба
# движка, запуск chain7.sh).
import json

S = json.load(open("/root/qefinal/qf-summary.json", encoding="utf-8"))
runs = S["runs"]
print("kinds:", sorted({r.get("kind") for r in runs}), " (kind,window,engine):",
      sorted({(r.get("kind"), r.get("window_k"), r.get("engine")) for r in runs}))

FIELDS = ("ttft_s", "prefill_tps", "decode_tps", "total_s", "energy_j",
          "avg_power_w", "visible_tokens", "reasoning_tokens_est")


def block(kind, ctx, eng=None):
    for r in runs:
        if (r.get("kind") == kind and r.get("window_k") == ctx
                and (eng is None or r.get("engine") == eng)):
            return r.get("per_task") or {}
    return {}


def emit(label, b73, b74):
    global flag_any
    tasks = sorted(set(b73) & set(b74))
    print("\n== %s ==" % label)
    if not tasks:
        print("  (нет парных задач — подтверждение ещё не выполнено?)")
        return
    print("%-24s %-20s %10s %10s %8s" %
          ("task", "field", "173", "174", "delta%"))
    for t in tasks:
        for f in FIELDS:
            a, b = b73[t].get(f), b74[t].get(f)
            if (not isinstance(a, (int, float))
                    or not isinstance(b, (int, float)) or a == 0):
                continue
            d = 100.0 * (b - a) / a
            if abs(d) > 5:
                flag_any = True
            print("%-24s %-20s %10.5g %10.5g %+7.1f%%%s" %
                  (t, f, a, b, d, "  <- >5%" if abs(d) > 5 else ""))
        print("%-24s %-20s %10s %10s" %
              (t, "pass_n/n",
               "%s/%s" % (b73[t].get("pass_n"), b73[t].get("n")),
               "%s/%s" % (b74[t].get("pass_n"), b74[t].get("n"))))


flag_any = False
for w in ("32K", "128K", "512K"):
    emit("window " + w, block("ladder", w), block("ab174", w, "qf174"))
emit("CONFIRM 32K (повтор по правилу >5%)",
     block("ab174", "conf32K", "qf-final"),
     block("ab174", "conf32K", "qf174"))
print("\nANY_DELTA_GT_5PCT =", flag_any)
