#!/usr/bin/env python3
# c6-coldstart.py — холодный старт экземпляра по секундной телеметрии CT128 (lab-<run>.jsonl).
# Окно — от отправки первого запроса (cold) до первого токена. Секунда телеметрии (t-dt, t] относится к окну,
# если в него попадает её середина. Тип секунды берётся из данных телеметрии, а не из журнала:
#   T — ошибок страницы не меньше TOUCH в секунду, и память контейнера выросла не меньше чем на GROW_MB МБ
#       (заполнение памяти арены страницами по 4 КиБ);
#   R — иначе чтение с диска (по счётчикам cgroup) не меньше READ_MB МБ/с.
# Фазы: A — от отправки до первой секунды T самой длинной группы T (запуск); B — эта группа секунд T (подготовка
#   памяти арены; разрыв до GAP_S секунд её не разрывает); C — от конца B до первой секунды R (закрепление памяти);
#   D — до первой секунды, в которой память GPU достигла GPU_FULL_MB МиБ (чтение арены с диска);
#   E — до первого токена (кэш экспертов, первый prompt).
# Счётчики — cgroup контейнера CT128 (memory.current, memory.stat, io.stat); во время серии прод был остановлен.
# Экземпляры без первого токена (остановлены во время загрузки) показываются как неполные и в медианы не входят.
import argparse, glob, json, os, re, sys

TOUCH = 200000.0   # ошибок страницы в секунду
GROW_MB = 500.0    # рост memory.current контейнера за секунду, МБ
READ_MB = 1000.0   # МБ/с чтения с диска по счётчикам cgroup
GPU_FULL_MB = 20000
GAP_S = 4.0        # допустимый разрыв между секундами T внутри фазы B, с


def jrows(p):
    out = []
    try:
        f = open(p, encoding="utf-8", errors="replace")
    except OSError:
        return out
    with f:
        for ln in f:
            ln = ln.strip()
            if ln:
                try:
                    out.append(json.loads(ln))
                except ValueError:
                    pass
    return out


def med(a):
    a = sorted(x for x in a if x is not None)
    return a[len(a) // 2] if a else 0.0


def gmem(row):
    g = row.get("gpu")
    return sum(x[8] for x in g if len(x) > 8) if g else None


def num(x, d=0.0):
    return float(x) if isinstance(x, (int, float)) else d


def faults(r):
    return num(r["cg"].get("pg", {}).get("pgfault")) / r["dt"]


def reads(r):
    return num(r["cg"]["io_mb"][0]) / r["dt"]


def kind(r):
    if faults(r) >= TOUCH and num(r.get("g")) >= GROW_MB:
        return "T"
    if reads(r) >= READ_MB:
        return "R"
    return "."


def engine_facts(p):
    """строки движка о загрузке арены"""
    out = {"arena": "", "thp": "", "rate": ""}
    pat = {"arena": "expert arena read through", "thp": "transparent huge pages", "rate": ": loaded "}
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            for ln in f:
                for k, s in pat.items():
                    if s in ln and not out[k]:
                        out[k] = ln.strip()
    except OSError:
        pass
    m = re.search(r"loaded ([\d.]+) GiB at ([\d.]+) GiB/s", out["rate"])
    out["gib"] = float(m.group(1)) if m else 0.0
    out["rate"] = float(m.group(2)) if m else 0.0
    return out


def phase(rows):
    """сводка по списку секунд"""
    rds = [reads(r) for r in rows]
    n = len(rows)
    return {
        "dur": sum(r["dt"] for r in rows), "rd_med": med(rds), "rd_max": max(rds) if rds else 0.0,
        "rd_gib": sum(num(r["cg"]["io_mb"][0]) for r in rows) / 1024.0,
        "pf_med": med([faults(r) for r in rows]),
        "rf_gib": sum(num(r["cg"].get("pg", {}).get("workingset_refault_file")) for r in rows) * 4096 / 2.0 ** 30,
        "sc_gib": sum(num(r["cg"].get("pg", {}).get("pgscan")) for r in rows) * 4096 / 2.0 ** 30,
        "pio": max([num(r["cg"]["psi"]["io"][0]) for r in rows] or [0.0]),
        "pmem": max([num(r["cg"]["psi"]["memory"][0]) for r in rows] or [0.0]),
        "run": med([num(r.get("th", {}).get("run")) for r in rows]),
        "mem0": rows[0]["cg"]["mem_mb"] if n else 0, "mem1": rows[-1]["cg"]["mem_mb"] if n else 0,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, help="каталог серии (inst-, req-, lab-, engine-<run>.*)")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    L = []

    def P(s=""):
        L.append(s)

    P("== Холодный старт: от отправки первого запроса до первого токена (серия 09.12.2026)")
    P("   секунда T — ошибок страницы >= %d тыс./с и рост памяти контейнера >= %d МБ; R — иначе чтение >= %d МБ/с." % (TOUCH / 1000, GROW_MB, READ_MB))
    P("   Фазы: A — запуск (до первой T); B — подготовка памяти арены (секунды T); C — до первой R (закрепление памяти);")
    P("   D — чтение арены (до секунды, в которой память GPU достигает %d МиБ); E — кэш экспертов и первый токен." % GPU_FULL_MB)
    P("   память — cgroup CT128, ГиБ, в начале и в конце B; рост — ГиБ/с в B; ошибки — страниц/с в B (медиана);")
    P("   чтение — МБ/с в D (медиана / максимум) и всего ГиБ за загрузку по счётчикам cgroup; PSI io — максимум в D, %;")
    P("   движок — его строка «loaded … GiB at … GiB/s» (ГиБ/с и секунд загрузки арены по ней).")
    P("run               cfg   TTFT с | A с   B с   C с   D с   E с | память B: старт  кон. | рост ГиБ/с | ошибки/с | чтение D: медиана  макс | PSI io | движок ГиБ/с   с | всего чтения, ГиБ")
    full, prof = [], []
    for ip in sorted(glob.glob(a.data + "/inst-*.json")):
        run = os.path.basename(ip)[5:-5]
        inst = json.load(open(ip, encoding="utf-8"))
        reqs = [r for r in jrows("%s/req-%s.jsonl" % (a.data, run)) if r.get("t_send")]
        lab = [r for r in jrows("%s/lab-%s.jsonl" % (a.data, run)) if r.get("cg") and r.get("dt") and r["dt"] > 0]
        if not reqs or not lab:
            P("%-17s %-5s записи запросов или телеметрии нет" % (run, inst.get("cfg", "?")))
            continue
        r1 = reqs[0]
        t0 = r1["t_send"]
        t1 = r1.get("t_first") or inst.get("t_stop")
        if not t1:
            P("%-17s %-5s нет ни первого токена, ни времени остановки" % (run, inst.get("cfg", "?")))
            continue
        grow = [0] + [lab[i]["cg"]["mem_mb"] - lab[i - 1]["cg"]["mem_mb"] for i in range(1, len(lab))]
        rows = []
        for i, r0 in enumerate(lab):
            if not (t0 <= r0["t"] - r0["dt"] / 2.0 <= t1):
                continue
            r = dict(r0)
            r["g"] = grow[i]
            if r["t"] > t1:
                r["dt"] = t1 - (r["t"] - r["dt"])
            rows.append(r)
        if not rows:
            P("%-17s %-5s телеметрия не накрывает окно" % (run, inst.get("cfg", "?")))
            continue
        kinds = [kind(r) for r in rows]
        ts_ = [i for i, k in enumerate(kinds) if k == "T"]
        # B — самая длинная группа секунд T; разрыв до GAP_S секунд внутри группы не разрывает её
        groups = []
        for i in ts_:
            if groups and rows[i]["t"] - rows[groups[-1][-1]]["t"] <= GAP_S:
                groups[-1].append(i)
            else:
                groups.append([i])
        gb = max(groups, key=len) if groups else []
        i_t0, i_t1 = (gb[0], gb[-1] + 1) if gb else (0, 0)
        i_r = next((i for i in range(i_t1, len(rows)) if kinds[i] == "R"), len(rows))
        i_g = next((i for i in range(i_r, len(rows)) if (gmem(rows[i]) or 0) >= GPU_FULL_MB), len(rows))
        pa, pb, pc, pd, pe = phase(rows[:i_t0]), phase(rows[i_t0:i_t1]), phase(rows[i_t1:i_r]), phase(rows[i_r:i_g]), phase(rows[i_g:])
        ef = engine_facts("%s/engine-%s.log" % (a.data, run))
        ok = bool(r1.get("t_first"))
        grow_s = (pb["mem1"] - pb["mem0"]) / 1024.0 / pb["dur"] if pb["dur"] > 0 else 0.0
        P("%-17s %-5s %6.1f | %5.1f %5.1f %5.1f %5.1f %5.1f | %7.1f %6.1f | %9.2f | %8.0f | %8.0f %6.0f | %6.1f | %9.2f %4.1f | %8.1f%s" % (
            run, inst.get("cfg", "?"), t1 - t0, pa["dur"], pb["dur"], pc["dur"], pd["dur"], pe["dur"], pb["mem0"] / 1024.0, pb["mem1"] / 1024.0,
            grow_s, pb["pf_med"], pd["rd_med"], pd["rd_max"], pd["pio"], ef["rate"], ef["gib"] / ef["rate"] if ef["rate"] else 0.0,
            pa["rd_gib"] + pb["rd_gib"] + pc["rd_gib"] + pd["rd_gib"] + pe["rd_gib"], "" if ok else "  (неполный: остановлен во время загрузки)"))
        if not ok:
            continue
        full.append((run, inst.get("cfg"), t1 - t0, pa, pb, pc, pd, pe, ef, r1, grow_s))
        for r in rows:
            prof.append((r["t"] - r["dt"] / 2.0 - t0, r))
        P("%-17s        B: секунд T %d, потоков движка run%% %.0f, чтение %.1f ГиБ; D: возвраты страниц %.1f ГиБ, просмотрено %.1f ГиБ, PSI памяти макс %.1f%%, потоков run%% %.0f; E: чтение %.1f ГиБ, потоков run%% %.0f" % (
            "", len(gb), pb["run"], pb["rd_gib"], pd["rf_gib"], pd["sc_gib"], pd["pmem"], pd["run"], pe["rd_gib"], pe["run"]))
    if full:
        ef = full[0][8]
        P("%-17s        движок: %s" % ("", ef["arena"]))
        P("%-17s        движок: %s" % ("", ef["thp"]))

    if not full:
        P("полных экземпляров нет")
    else:
        c = lambda f: sorted(f(x) for x in full)
        P("")
        P("== Итог по %d полным экземплярам (медиана; минимум…максимум)" % len(full))
        tot = lambda x: x[3]["rd_gib"] + x[4]["rd_gib"] + x[5]["rd_gib"] + x[6]["rd_gib"] + x[7]["rd_gib"]
        for name, f in (("время до первого токена, с", lambda x: x[2]), ("A — запуск, с", lambda x: x[3]["dur"]), ("B — подготовка памяти арены, с", lambda x: x[4]["dur"]),
                        ("C — закрепление памяти, с", lambda x: x[5]["dur"]), ("D — чтение арены, с", lambda x: x[6]["dur"]),
                        ("E — кэш экспертов и первый токен, с", lambda x: x[7]["dur"]),
                        ("память CT128 в начале B, ГиБ", lambda x: x[4]["mem0"] / 1024.0), ("память CT128 в конце B, ГиБ", lambda x: x[4]["mem1"] / 1024.0),
                        ("рост памяти в B, ГиБ/с", lambda x: x[10]), ("ошибки страницы в B, тыс./с", lambda x: x[4]["pf_med"] / 1000.0),
                        ("чтение в B, всего ГиБ", lambda x: x[4]["rd_gib"]), ("чтение в D, медиана МБ/с", lambda x: x[6]["rd_med"]),
                        ("чтение в D, максимум МБ/с", lambda x: x[6]["rd_max"]), ("PSI ввода-вывода в D, максимум %", lambda x: x[6]["pio"]),
                        ("PSI памяти в D, максимум %", lambda x: x[6]["pmem"]), ("возвраты страниц в D, ГиБ", lambda x: x[6]["rf_gib"]),
                        ("всего чтения до первого токена, ГиБ", tot),
                        ("по строке движка, ГиБ/с", lambda x: x[8]["rate"]), ("по строке движка, с", lambda x: x[8]["gib"] / x[8]["rate"] if x[8]["rate"] else 0.0),
                        ("чтения за E, ГиБ", lambda x: x[7]["rd_gib"]), ("prefill первого запроса, мс", lambda x: num(x[9].get("prefill_ms")))):
            v = c(f)
            P("  %-42s %8.1f   %8.1f … %8.1f" % (name, v[len(v) // 2], v[0], v[-1]))
        b = {}
        for ts_, r in prof:
            b.setdefault(int(ts_ // 5) * 5, []).append(r)
        P("")
        P("== Профиль: медиана по полным экземплярам для пяти секунд от отправки первого запроса")
        P("  с   память ГиБ  ошибки/с  чтение МБ/с  PSI io %  PSI памяти %  потоков run %  память GPU МиБ")
        for k in sorted(b):
            rs = b[k]
            P("%4d  %9.1f  %8.0f  %11.0f  %8.1f  %12.1f  %13.0f  %13.0f" % (
                k, med([r["cg"]["mem_mb"] for r in rs]) / 1024.0, med([faults(r) for r in rs]), med([reads(r) for r in rs]),
                med([num(r["cg"]["psi"]["io"][0]) for r in rs]), med([num(r["cg"]["psi"]["memory"][0]) for r in rs]),
                med([num(r.get("th", {}).get("run")) for r in rs]), med([gmem(r) or 0 for r in rs])))
    txt = "\n".join(L) + "\n"
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(txt)
    sys.stdout.buffer.write(txt.encode("utf-8"))


if __name__ == "__main__":
    main()
