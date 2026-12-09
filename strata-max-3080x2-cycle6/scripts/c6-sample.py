#!/usr/bin/env python3
# c6-sample.py — телеметрия с шагом 1 с: одна строка JSON на секунду, только стандартная библиотека.
# Сам на диск ничего не пишет: вывод в stdout либо в файл --out.
#
# Роль host — Proxmox HOST, только чтение /proc и /sys (ничего не меняет на хосте):
#   ssh proxmox 'python3 - --role host --secs 600' < c6-sample.py > host.jsonl
#   Поля: cpu (занятость каждого лог. процессора, %), freq (частота каждого, МГц), ct (загрузка контейнеров lxc/*, %),
#          kk (kcompactd/khugepaged/kswapd, %), vm (прирост счётчиков памяти и компакции), mem, psi, io.
# Роль lab — CT128: GPU, cgroup контейнера, потоки экземпляра (--pid), RAM/swap/диск:
#   taskset -c 36 python3 c6-sample.py --role lab --secs 600 --pid <PID> --out lab.jsonl
#   Поля: gpu, cg (cpu контейнера, троттлинг, psi), th (потоки: run/wait по tid и по процессорам), cs (container /proc/stat),
#          freq, mem, io.
# Часы хоста и контейнера общие (одно ядро): t = time.time() в начале отбора; дельты относятся к интервалу t_prev..t.
# Первая строка — hdr (неизменные факты стенда), вторая — нулевая (без дельт, только уровни).
import argparse, glob, json, os, subprocess, sys, time

VMKEYS = ("compact_stall", "compact_fail", "allocstall_normal", "allocstall_movable", "pgmajfault",
          "thp_fault_alloc", "thp_collapse_alloc", "pswpin", "pswpout", "pgsteal_direct",
          "pgscan_direct", "kswapd_low_wmark_hit_quickly", "pageoutrun", "oom_kill")
MEMKEYS = ("MemAvailable", "Cached", "Dirty", "Writeback", "SwapFree", "SwapCached")
KK = ("kcompactd", "khugepaged", "kswapd")
DEVS = ("nvme0n1", "nvme1n1", "nvme2n1", "sda", "sdb", "sdc")
GPUQ = ("index,utilization.gpu,utilization.memory,power.draw,temperature.gpu,clocks.current.graphics,"
        "clocks.current.memory,clocks_throttle_reasons.active,memory.used")


def rd(p):
    try:
        with open(p) as f:
            return f.read()
    except Exception:
        return ""


def kv(text):
    d = {}
    for line in text.splitlines():
        p = line.replace(":", " ").split()
        if len(p) >= 2:
            try:
                d[p[0]] = int(p[1])
            except ValueError:
                pass
    return d


def num(x):
    # nvidia-smi: поле throttle reasons отдаётся шестнадцатеричной маской 0x…
    return int(x, 16) if x.strip().startswith("0x") else float(x)


def stat_fields(text):
    # поля /proc/<pid>/stat после последней ')': state — индекс 0, utime 11, stime 12, starttime 19, processor 36
    return text[text.rfind(")") + 1:].split()


def proc_stat_cpus():
    cpus = []
    for line in rd("/proc/stat").splitlines():
        if line.startswith("cpu") and line[3:4].isdigit():
            v = line.split()
            cpus.append((int(v[0][3:]), [int(x) for x in v[1:9]]))   # user nice system idle iowait irq softirq steal
    return cpus


def freqs():
    out = {}
    for p in glob.glob("/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq"):
        t = rd(p).strip()
        if t:
            out[int(p.split("/cpufreq/")[0].rsplit("/", 1)[1][3:])] = int(t) // 1000
    return out


def psi(fmt):
    out = {}
    for k in ("cpu", "memory", "io"):
        some = full = None
        for line in rd(fmt.format(k)).splitlines():
            p = line.split()
            if p and p[0] in ("some", "full"):
                v = int(p[-1].split("=")[1])
                if p[0] == "some":
                    some = v
                else:
                    full = v
        out[k] = [some, full]
    return out


def blocks():
    out = {}
    for d in DEVS:
        f = rd("/sys/block/" + d + "/stat").split()
        if len(f) > 10:
            out[d] = [int(f[3]), int(f[7]), int(f[9]), int(f[10])]   # rd_sectors, wr_sectors, io_ticks, time_in_queue
    return out


# ---------------------------------------------------------------- роль host
class Host:
    def __init__(self):
        self.kk_cache = {}
        self.vm_prev = {}
        self.n = 0

    def raw(self):
        self.n += 1
        if self.n % 30 == 1:      # пересбор списка потоков ядра раз в 30 с (они постоянны)
            self.kk_cache = {}
            for p in glob.glob("/proc/[0-9]*"):
                c = rd(p + "/comm").strip()
                if c.startswith(KK):
                    self.kk_cache[p] = c
        kk, kpsr = {}, {}
        for p, c in self.kk_cache.items():
            f = stat_fields(rd(p + "/stat"))
            if len(f) > 12:
                kk[c] = kk.get(c, 0) + int(f[11]) + int(f[12])
                kpsr[c] = int(f[36]) if len(f) > 36 else -1
        ct = {}
        for d in glob.glob("/sys/fs/cgroup/lxc/*/cpu.stat") + glob.glob("/sys/fs/cgroup/qemu.slice/*/cpu.stat"):
            v = kv(rd(d)).get("usage_usec")
            if v is not None:
                k = d.split("/")[-2]
                ct["vm" + k.split(".")[0] if ".scope" in k else k] = v
        st = rd("/proc/stat")
        pr = [int(x) for k, x in (l.split() for l in st.splitlines() if l.startswith(("procs_running", "procs_blocked")))]
        return {"cpu": proc_stat_cpus(), "fr": freqs(), "ct": ct, "kk": kk, "kpsr": kpsr, "vmt": self.vm_threads(),
                "vm": kv(rd("/proc/vmstat")), "mem": kv(rd("/proc/meminfo")), "psi": psi("/sys/fs/cgroup/{}.pressure"),
                "io": blocks(), "pr": pr}

    def vm_threads(self):
        """Виртуальные машины (qemu.slice/<id>.scope): vCPU-потоки «CPU N/KVM» — прирост времени и текущий процессор."""
        rows = []
        for d in glob.glob("/sys/fs/cgroup/qemu.slice/*.scope/cgroup.procs"):
            vm = "vm" + d.split("/")[-2].split(".")[0]
            for pid in rd(d).split():
                for t in glob.glob("/proc/" + pid + "/task/*"):
                    comm = rd(t + "/comm").strip()
                    if not comm.startswith("CPU "):
                        continue
                    f = stat_fields(rd(t + "/stat"))
                    if len(f) < 37:
                        continue
                    v = (int(f[11]) + int(f[12]), int(f[36]))
                    old = self.vm_prev.get(t)
                    self.vm_prev[t] = v
                    if old and v[0] > old[0]:
                        rows.append([vm, comm, v[1], v[0] - old[0]])
        return rows

    def hdr(self, r):
        ct = {}
        for d in glob.glob("/sys/fs/cgroup/lxc/*/cpu.stat") + glob.glob("/sys/fs/cgroup/qemu.slice/*/cpu.stat"):
            k = d.split("/")[-2]
            ct["vm" + k.split(".")[0] if ".scope" in k else k] = {"cpus": rd(d.rsplit("/", 1)[0] + "/cpuset.cpus.effective").strip(),
                                                                   "cpu_max": rd(d.rsplit("/", 1)[0] + "/cpu.max").split()[:1]}
        return {"role": "host", "ncpu": len(r["cpu"]), "kernel": rd("/proc/sys/kernel/osrelease").strip(),
                "btime": kv(rd("/proc/stat")).get("btime"),
                "clk_tck": os.sysconf("SC_CLK_TCK"), "ct": ct,
                "thp": {k: rd(v).strip() for k, v in (
                    ("enabled", "/sys/kernel/mm/transparent_hugepage/enabled"),
                    ("defrag", "/sys/kernel/mm/transparent_hugepage/defrag"),
                    ("khugepaged_scan_ms", "/sys/kernel/mm/transparent_hugepage/khugepaged/scan_sleep_millisecs"),
                    ("compaction_proactiveness", "/proc/sys/vm/compaction_proactiveness"),
                    ("swappiness", "/proc/sys/vm/swappiness"), ("nr_hugepages", "/proc/sys/vm/nr_hugepages"))},
                "gov": rd("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor").strip(),
                "kk_names": sorted(r["kk"].keys()), "devs": sorted(r["io"].keys()), "vmkeys": VMKEYS}

    def row(self, a, b, dt):
        row = {"cpu": [], "freq": []}
        for (cid, v0), (_, v1) in zip(a["cpu"], b["cpu"]):
            d = [y - x for x, y in zip(v0, v1)]
            tot = sum(d) or 1
            row["cpu"].append(round(100 * (tot - d[3] - d[4]) / tot))
            row["freq"].append(b["fr"].get(cid))
        row["ct"] = {k: round((v - a["ct"].get(k, v)) / (dt * 1e4), 1) for k, v in b["ct"].items()}
        tick = 100.0 / os.sysconf("SC_CLK_TCK")
        row["kk"] = {k: round((v - a["kk"].get(k, v)) * tick / dt, 1) for k, v in b["kk"].items() if v != a["kk"].get(k)}
        if row["kk"]:
            row["kcpu"] = dict(b["kpsr"])
        row["vmt"] = [[v, c, p, round(t * tick / dt)] for v, c, p, t in b["vmt"] if t * tick / dt >= 2]
        row["vm"] = {k: v - a["vm"].get(k, 0) for k, v in b["vm"].items() if k in VMKEYS and v != a["vm"].get(k)}
        row["mem"] = {k: b["mem"].get(k, 0) // 1024 for k in MEMKEYS}
        row["mem"].update({"swap_total_mb": b["mem"].get("SwapTotal", 0) // 1024, "procs": b["pr"]})
        row["psi"] = {k: [None if (x is None or y is None) else round((x - y) / (dt * 1e4), 3)
                          for x, y in zip(b["psi"][k], a["psi"][k])] for k in b["psi"]}
        row["io"] = {k: [round((v[0] - a["io"].get(k, v)[0]) * 512 / 1048576, 1),
                         round((v[1] - a["io"].get(k, v)[1]) * 512 / 1048576, 1),
                         v[2] - a["io"].get(k, v)[2]] for k, v in b["io"].items()}
        return row


# ---------------------------------------------------------------- роль lab
class Lab:
    def __init__(self, pid, cg, parent=0):
        self.pid, self.cg, self.prev, self.parent = pid, cg.rstrip("/"), {}, parent

    def pids(self):
        if not self.parent:
            return [self.pid] if self.pid else []
        out = [self.parent]
        for p in glob.glob("/proc/[0-9]*"):
            f = stat_fields(rd(p + "/stat"))
            if len(f) > 1 and f[1] == str(self.parent) and rd(p + "/comm").strip().startswith("strata"):
                out.append(int(p.rsplit("/", 1)[1]))
        return out

    def threads(self):
        run = wait = 0
        per_cpu, rows = {}, []
        for pid in self.pids():
          for d in glob.glob("/proc/%s/task/*" % pid):
            s = rd(d + "/schedstat").split()
            f = stat_fields(rd(d + "/stat"))
            if len(s) < 2 or len(f) < 37:
                continue
            r, w, psr = int(s[0]), int(s[1]), int(f[36])
            p = self.prev.get(d)
            self.prev[d] = (r, w)
            if p is None:
                continue
            dr, dw = r - p[0], w - p[1]
            run += dr
            wait += dw
            per_cpu[psr] = per_cpu.get(psr, 0) + dr
            if dr > 2e6 or dw > 2e6:            # больше 0.2 % секунды
                rows.append([int(d.rsplit("/", 1)[1]), rd(d + "/comm").strip()[:12], psr, dr, dw])
        return {"run_ns": run, "wait_ns": wait, "per_cpu_ns": per_cpu, "rows": rows}

    def raw(self):
        try:
            g = subprocess.run(["nvidia-smi", "--query-gpu=" + GPUQ, "--format=csv,noheader,nounits"],
                               capture_output=True, text=True, timeout=5).stdout
            gpu = [[num(x) for x in p[:9]]
                   for p in (ln.split(",") for ln in g.strip().splitlines()) if len(p) >= 9]
        except Exception:
            gpu = None
        cg = self.cg
        st = rd(cg + "/cpu.stat")
        f = stat_fields(rd("/proc/%s/stat" % (self.parent or self.pid))) if (self.pid or self.parent) else []
        return {"gpu": gpu, "th": self.threads() if (self.pid or self.parent) else None,
                "cg": {"cpu": kv(st), "thr": [kv(st).get("nr_throttled", 0), kv(st).get("throttled_usec", 0)],
                       "psi": {k: psi(cg + "/{}.pressure")[k] for k in ("cpu", "memory", "io")},
                       "mem": {"cur": int(rd(cg + "/memory.current") or 0), "swp": int(rd(cg + "/memory.swap.current") or 0),
                               "ev": kv(rd(cg + "/memory.events")), "st": kv(rd(cg + "/memory.stat"))},
                       "io": self.iostat()},
                "cs": proc_stat_cpus(), "fr": freqs(), "pid_ticks": int(f[19]) if len(f) > 19 else None,
                "pid_cpu": [int(f[11]), int(f[12])] if len(f) > 12 else None,
                "mem": kv(rd("/proc/meminfo")), "io": blocks(), "load": rd("/proc/loadavg").split()[:3]}

    def iostat(self):
        r = w = rio = wio = 0
        for ln in rd(self.cg + "/io.stat").splitlines():
            for t in ln.split()[1:]:
                k, _, v = t.partition("=")
                try:
                    v = int(v)
                except ValueError:
                    continue
                if k == "rbytes":
                    r += v
                elif k == "wbytes":
                    w += v
                elif k == "rios":
                    rio += v
                elif k == "wios":
                    wio += v
        return [r, w, rio, wio]

    def hdr(self, r):
        f = stat_fields(rd("/proc/%s/stat" % self.pid)) if self.pid else []
        return {"role": "lab", "ncpu": len(r["cs"]), "cs_ids": [c for c, _ in r["cs"]],
                "clk_tck": os.sysconf("SC_CLK_TCK"),
                "cpuset": rd("/sys/fs/cgroup/cpuset.cpus.effective").strip(),
                "cpu_max": rd("/sys/fs/cgroup/cpu.max").split(),
                "gpu_names": subprocess.run(["nvidia-smi", "--query-gpu=index,name,memory.total,power.limit,driver_version",
                                             "--format=csv,noheader"], capture_output=True, text=True, timeout=5).stdout.strip().splitlines(),
                "pid": self.pid, "pid_start_ticks": int(f[19]) if len(f) > 19 else None,
                "pid_cmd": rd("/proc/%s/cmdline" % self.pid).replace("\0", " ")[:300] if self.pid else None,
                "first_raw_s": getattr(self, "_tsmi", None), "vmkeys": VMKEYS}

    def row(self, a, b, dt):
        row = {"gpu": b["gpu"]}
        dt_ns = dt * 1e9
        c0, c1 = a["cg"], b["cg"]
        u0, u1 = c0["cpu"].get("usage_usec", 0), c1["cpu"].get("usage_usec", 0)
        row["cg"] = {"cpu": round((u1 - u0) / (dt * 1e4), 1),
                     "thr": [c1["thr"][0] - c0["thr"][0], c1["thr"][1] - c0["thr"][1]],
                     "psi": {k: [None if (x is None or y is None) else round((x - y) / (dt * 1e4), 3)
                                 for x, y in zip(c1["psi"][k], c0["psi"][k])] for k in c1["psi"]},
                     "mem_mb": c1["mem"]["cur"] // 1048576, "swap_mb": c1["mem"]["swp"] // 1048576,
                     "ev": {k: v - c0["mem"]["ev"].get(k, 0) for k, v in c1["mem"]["ev"].items() if v != c0["mem"]["ev"].get(k)},
                     "pg": {k: v - c0["mem"]["st"].get(k, 0) for k, v in c1["mem"]["st"].items()
                            if k in ("pgmajfault", "pgfault", "pgscan", "pgsteal", "workingset_refault_file") and v != c0["mem"]["st"].get(k)},
                     "io_mb": [round((c1["io"][0] - c0["io"][0]) / 1048576, 1), round((c1["io"][1] - c0["io"][1]) / 1048576, 1),
                               c1["io"][2] - c0["io"][2], c1["io"][3] - c0["io"][3]]}
        if b["th"] is not None:
            t = b["th"]
            row["th"] = {"run": round(100 * t["run_ns"] / dt_ns, 1), "wait": round(100 * t["wait_ns"] / dt_ns, 1),
                         "cpu": {str(k): round(100 * v / dt_ns, 1) for k, v in sorted(t["per_cpu_ns"].items())},
                         "rows": [[r[0], r[1], r[2], round(100 * r[3] / dt_ns, 1), round(100 * r[4] / dt_ns, 1)] for r in t["rows"]]}
            row["pid_cpu"] = round(((b["pid_cpu"][0] + b["pid_cpu"][1]) - (a["pid_cpu"][0] + a["pid_cpu"][1])) * 100.0
                                   / os.sysconf("SC_CLK_TCK") / dt, 1) if a["pid_cpu"] and b["pid_cpu"] else None
        row["cs"] = []
        for (cid, v0), (_, v1) in zip(a["cs"], b["cs"]):
            d = [y - x for x, y in zip(v0, v1)]
            tot = sum(d) or 1
            row["cs"].append(round(100 * (tot - d[3] - d[4]) / tot))
        row["freq"] = [b["fr"].get(c) for c, _ in b["cs"]]
        row["mem"] = {k: b["mem"].get(k, 0) // 1024 for k in MEMKEYS}
        row["load"] = b["load"]
        row["io"] = {k: [round((v[0] - a["io"].get(k, v)[0]) * 512 / 1048576, 2),
                         round((v[1] - a["io"].get(k, v)[1]) * 512 / 1048576, 2),
                         v[2] - a["io"].get(k, v)[2]] for k, v in b["io"].items() if k == "nvme0n1"}
        return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--role", required=True, choices=("host", "lab"))
    ap.add_argument("--secs", type=int, default=60)
    ap.add_argument("--intv", type=float, default=1.0)
    ap.add_argument("--pid", type=int, default=0)
    ap.add_argument("--pid-parent", type=int, default=0)
    ap.add_argument("--cg", default="/sys/fs/cgroup")
    ap.add_argument("--out")
    a = ap.parse_args()
    out = open(a.out, "w") if a.out else sys.stdout
    obj = Host() if a.role == "host" else Lab(a.pid, a.cg, a.pid_parent)
    t0 = time.time()
    prev = obj.raw()
    prev_t = t0
    if a.role == "lab":
        obj._tsmi = round(time.time() - t0, 3)
    out.write(json.dumps({"hdr": obj.hdr(prev), "t": round(t0, 3)}) + "\n")
    n, t_next = 0, t0
    while True:
        t_next += a.intv
        d = t_next - time.time()
        if d > 0:
            time.sleep(d)
        else:
            t_next = time.time()
        t = time.time()
        cur = obj.raw()
        dt = t - prev_t
        row = obj.row(prev, cur, dt)
        row["t"] = round(t, 3)
        row["dt"] = round(dt, 3)
        out.write(json.dumps(row, separators=(",", ":")) + "\n")
        out.flush()
        prev, prev_t = cur, t
        n += 1
        if a.secs and n >= a.secs:
            break


if __name__ == "__main__":
    main()
