#!/usr/bin/env python3
# c6-stallview.py — сырые строки телеметрии хоста и CT128 вокруг самой длинной паузы между токенами запроса
# (или заданного интервала --t0/--t1). Строка с меткой t описывает секунду (t−1, t]. Ядра пула — из стартовых
# сообщений экземпляра; соседи по гиперпоточности = ядро ± 32. Ничего не сглаживает: по одной строке на секунду.
# usage: c6-stallview.py <data_dir> --host a.jsonl b.jsonl --run pin5-p20-PIN [--i N] [--t0 E --t1 E] [--pad 3] [--out f]
import argparse, json, os, sys, time


def hms(t):
    return time.strftime("%H:%M:%S", time.localtime(t)) + ".%d" % int((t % 1) * 10)


def expand(s):
    out = []
    for part in str(s).split(","):
        if "-" in part:
            a, b = part.split("-")
            out += list(range(int(a), int(b) + 1))
        elif part.strip():
            out.append(int(part))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("data")
    ap.add_argument("--host", nargs="+", required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("--i", type=int, help="номер запроса в экземпляре (по умолчанию — запрос с самой длинной паузой)")
    ap.add_argument("--t0", type=float)
    ap.add_argument("--t1", type=float)
    ap.add_argument("--pad", type=float, default=3.0)
    ap.add_argument("--out")
    a = ap.parse_args()
    L = []
    rows = []
    rp = "%s/req-%s.jsonl" % (a.data, a.run)
    if not os.path.exists(rp):
        sys.exit("c6-stallview.py: нет файла запросов %s (экземпляр остановлен до первого запроса)" % rp)
    for ln in open(rp, encoding="utf-8", errors="replace"):
        try:
            rows.append(json.loads(ln))
        except ValueError:
            continue
    rows = [r for r in rows if r.get("chunk_dt")]
    r = next((x for x in rows if x.get("i") == a.i), None) if a.i is not None else max(
        rows, key=lambda x: max([x["chunk_dt"][k] - x["chunk_dt"][k - 1] for k in range(1, len(x["chunk_dt"]))] or [0]))
    dt = r["chunk_dt"]
    gaps = [(dt[k] - dt[k - 1], k) for k in range(1, len(dt))]
    gap, k = max(gaps) if gaps else (0, 0)
    g0, g1 = r["t_first"] + dt[k - 1], r["t_first"] + dt[k]
    L.append("== %s %s запрос i=%s cat=%s: токенов %s, gen %.3f с, %s ток/с; окно между токенами с номерами %d и %d" % (
        a.run, r.get("cfg"), r.get("i"), r.get("cat"), r.get("generated"), (r["t_last"] - r["t_first"]), r.get("tok_s"), k - 1, k))
    L.append("   самая длинная пауза %.3f с: последний токен до неё в %s (через %.3f с после первого), следующий в %s" % (gap, hms(g0), dt[k - 1], hms(g1)))
    t0 = a.t0 if a.t0 is not None else g0 - a.pad
    t1 = a.t1 if a.t1 is not None else g1 + a.pad
    # окна проверки: токены одного окна приходят одной пачкой (метки времени в пачке различаются не более чем на несколько
    # миллисекунд, окно длится не меньше 20 мс); печатаются как «смещение×токенов», а между окнами — пауза длиннее 0,08 с
    win = []
    for x in dt:
        if win and x - win[-1][0] < 0.015:
            win[-1][1] += 1
        else:
            win.append([x, 1])
    w0, w1 = t0 - r["t_first"], t1 - r["t_first"]
    parts = []
    for j, (x, n) in enumerate(win):
        if not (w0 - 1.0 <= x <= w1 + 1.0):
            continue
        if j and x - win[j - 1][0] > 0.08:
            parts.append("=[пауза %.3f с]=" % (x - win[j - 1][0]))
        parts.append("%.3f×%d" % (x, n))
    L.append("   интервал просмотра %s – %s; окна проверки в нём и рядом (±1 с), с после первого токена: %s" % (hms(t0), hms(t1), " ".join(parts)))
    inst = {}
    try:
        inst = json.load(open("%s/inst-%s.json" % (a.data, a.run), encoding="utf-8"))
    except ValueError:
        pass
    w = (inst.get("startup_got") or {}).get("workers") or [0, "", 0]
    pool = sorted(set(expand(w[1])) | {int(w[2])})
    sib = sorted(c ^ 32 for c in pool)
    L.append("   пул %s (ядра %s), поток хоста на ядре %s; соседи %s" % (w[0], w[1], w[2], ",".join(map(str, sib))))
    L.append("")
    hs = []
    for p in a.host:
        for ln in open(p, encoding="utf-8", errors="replace"):
            try:
                d = json.loads(ln)
            except ValueError:
                continue
            if "t" in d and d["t"] - 1 < t1 and d["t"] > t0:
                hs.append(d)
    ls = []
    for ln in open("%s/lab-%s.jsonl" % (a.data, a.run), encoding="utf-8", errors="replace"):
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if "t" in d and d.get("th") and d["t"] - 1 < t1 and d["t"] > t0:
            ls.append(d)
    ev = [("H", d["t"], d) for d in hs] + [("C", d["t"], d) for d in ls]
    L.append("ХОСТ: строка описывает секунду (t−1, t]; ядра пула и их соседи, %; kk — поток ядра, %, и ядро, где он был в момент опроса;")
    L.append("      vmt — vCPU машин на ядрах пула, %; vm — прирост счётчиков памяти хоста за секунду; psi — some/full, %; задач: исполняется/заблокировано.")
    L.append("CT128: потоки движка — сумма run% и доля ожидания в очереди, %; свои — загрузка ядер потока движка, %; GPU — util %, Вт, МГц, C.")
    for tag, t, d in sorted(ev, key=lambda e: e[1]):
        if tag == "H":
            cpu = d["cpu"]
            vm = [("vm%s/%s@%d=%d" % (v[0][2:], v[1].split("/")[0].strip(), v[2], v[3])) for v in d.get("vmt", []) if v[2] in pool and v[3]]
            L.append("ХОСТ  %s (%s–%s] | пул %s | соседи %s | kk %s | машины на пуле %s | vm %s | psi cpu %.2f mem %.3f/%.3f io %.2f | задач %d/%d | CT128 %.0f%% CT131 %.1f%% | MemAvailable %s МБ" % (
                hms(t), hms(t - 1), hms(t), " ".join("%d=%d" % (c, cpu[c]) for c in pool if c < len(cpu)),
                " ".join("%d=%d" % (c, cpu[c]) for c in sib if c < len(cpu)),
                " ".join("%s=%d@%s" % (k, v, d.get("kcpu", {}).get(k, "?")) for k, v in d.get("kk", {}).items()) or "-",
                " ".join(vm) or "-", json.dumps(d.get("vm", {}), sort_keys=True)[1:-1] or "-",
                d["psi"]["cpu"][0], d["psi"]["memory"][0], d["psi"]["memory"][1], d["psi"]["io"][0],
                d["mem"]["procs"][0], d["mem"]["procs"][1], d["ct"].get("128", 0), d["ct"].get("131", 0), d["mem"].get("MemAvailable")))
        else:
            th = d["th"]
            L.append("CT128 %s (%s–%s] | потоки движка run %.1f wait %.1f | свои %s | контейнер %.1f%% | GPU %s | psi cpu/mem/io %.2f/%.2f/%.1f | io %.1f МБ" % (
                hms(t), hms(t - 1), hms(t), th["run"], th["wait"],
                " ".join("%s=%.1f" % (c, v) for c, v in sorted(th["cpu"].items(), key=lambda kv: int(kv[0])) if int(c) in pool and v >= 0.05) or "-",
                d["cg"]["cpu"], " ".join("GPU%d %d%% %.0f Вт %.0f МГц %.1f C" % (g[0], g[1], g[3], g[5], g[4]) for g in d.get("gpu", [])),
                d["cg"]["psi"]["cpu"][0], d["cg"]["psi"]["memory"][0], d["cg"]["psi"]["io"][0], d["cg"]["io_mb"][0]))
            if th["run"] < 1200:
                L.append("        потоки: %s" % " ".join("%s@%s=%s" % (x[1], x[2], x[3]) for x in th.get("rows", [])))
    text = "\n".join(L) + "\n"
    if a.out:
        open(a.out, "w", encoding="utf-8").write(text)
    sys.stdout.buffer.write(text.encode("utf-8"))


if __name__ == "__main__":
    main()
