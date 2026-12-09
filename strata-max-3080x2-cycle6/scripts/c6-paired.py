#!/usr/bin/env python3
# c6-paired.py — парные сравнительные испытания на лабораторном экземпляре (CT128, root).
# Чередует A и B внутри каждой пары: пара 1 — A,B; пара 2 — B,A; …; минимум 5 пар. На каждый запуск: отдельный экземпляр
# strata-c6 на :8084 с копией конфига c2-<метка>.json (в копии меняются только port, host и log; исходник не трогается),
# сверка стартовых сообщений движка с конфигом, секундная телеметрия, серия запросов регистратора, остановка.
# Прод :8080 не трогает, пока нет --allow-stop-prod; без этого ключа экземпляр не стартует, если на карте меньше --min-free МиБ.
# usage: c6-paired.py --a BASE --b PIN --pairs 5 --seq short [--passes 1] [--tag T] [--allow-stop-prod] [--dry-run]
# Итоги в /var/lib/strata-data/strata-research-20261208/c6runs: req-<run>.jsonl, lab-<run>.jsonl, inst-<run>.json, engine-<run>.log, pairs-<tag>.json
import argparse, hashlib, importlib.util, json, os, signal, subprocess, sys, threading, time

D = "/root/strata-research-20261208"
D6 = D + "/c6"
D2 = "/var/lib/strata-data/strata-research-20261208"
DD = D2 + "/c6runs"  # рабочие файлы запусков: сюда пишет и движок (пользователь strata), под /root ему хода нет
os.makedirs(DD, exist_ok=True)
subprocess.run(["chown", "strata:strata", DD]); os.chmod(DD, 0o775)
C = "/var/lib/strata-data/ct128-lab-20261130/engines/strata-control-0.1.70-linux-x86_64"
TOK = "/var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06/tokenizer"
UNIT, PORT, PROD = "strata-c6", 8084, "strata-restored"
# стартовые строки экземпляра без --pool-workers/--pool-cores/--host-core (исходная сборка; журнал цикла 5)
DEFAULT_START = ["18", "4,18,19,20,22,42,43,44,46,47,48,49,53,56,58,59,60,61", "0"]
LONG = ("8k_new", "8k_reuse", "longgen")


def sh(cmd):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True)


def now():
    return time.time()


def load_probe():
    spec = importlib.util.spec_from_file_location("probe", D6 + "/c6-probe.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def cpuset_ids(text):
    out = []
    for part in text.split(","):
        a, _, b = part.partition("-")
        out += list(range(int(a), int(b or a) + 1))
    return out


def expect(label):
    """Ожидаемые стартовые сообщения — из самого конфига (не из головы)."""
    c = json.load(open("%s/c2-%s.json" % (D2, label)))
    args = c["args"]

    def arg(k, d=None):
        return args[args.index(k) + 1] if k in args else d
    ids = cpuset_ids(sh("cat /sys/fs/cgroup/cpuset.cpus.effective").stdout)
    host = arg("--host-core")
    host_cpu = str(ids[0] if host == "first" else ids[-1]) if host in ("first", "last") else host
    workers = [arg("--pool-workers"), arg("--pool-cores"), host_cpu] if arg("--pool-cores") else DEFAULT_START
    return {"workers": [str(x) for x in workers], "draft": arg("--draft"),
            "spec": arg("--draft-mtp-spec") or arg("--spec")}


def verify(got, exp):
    """Расхождение фактически применённых параметров с конфигом; пустой список — всё применено."""
    bad = []
    if got.get("workers") != exp["workers"]:
        bad.append("workers: got %s expected %s" % (got.get("workers"), exp["workers"]))
    d = got.get("draft", "")
    mode = "dflash2" if "DFlash2 drafter on" in d else "mtp" if "MTP" in d and "no MTP layer" not in d else "?"
    if mode != exp["draft"]:
        bad.append("draft mode: got %s expected %s (%s)" % (mode, exp["draft"], d[:160]))
    if "windows up to %s tokens" % exp["spec"] not in d:
        bad.append("draft window: expected %s (%s)" % (exp["spec"], d[:160]))
    return bad


def vram_free():
    out = sh("nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits").stdout
    return [int(x) for x in out.split()]


def prod_conf():
    m = sh("systemctl show -p ExecStart --value " + PROD).stdout.split("--config ")
    name = m[1].split()[0].rsplit("/", 1)[-1] if len(m) > 1 else "config-run-pin.json"
    return name if os.path.exists("/var/lib/strata-data/strata-restored-20261208/" + name) else "config-run-pin.json"


def deadman_start(secs, conf):
    """Страховка: если контроллер погиб, через secs секунд остановить лабораторию и вернуть прод тем же конфигом."""
    os.system("( sleep %d; systemctl stop %s; bash %s/c5-arm-restore.sh %s ) > %s/data/deadman.log 2>&1 & echo $! > %s/.deadman.pid"
              % (secs, UNIT, D, conf, D6, D6))


def deadman_kill():
    try:
        pid = int(open(D6 + "/.deadman.pid").read())
        os.kill(pid, signal.SIGKILL)
    except Exception:
        pass


def launch(run, label):
    src = "%s/c2-%s.json" % (D2, label)
    cfg = json.load(open(src))
    elog = "%s/engine-%s.log" % (DD, run)
    slog = "%s/server-%s.log" % (DD, run)
    for p in (elog, slog):
        open(p, "w").close()
        os.chmod(p, 0o666)
    cfg["port"], cfg["log"], cfg["host"] = PORT, elog, "127.0.0.1"
    path = "%s/cfg-%s.json" % (DD, run)
    json.dump(cfg, open(path, "w"), indent=1, ensure_ascii=False)
    sh("systemctl reset-failed %s; systemctl stop %s" % (UNIT, UNIT))
    time.sleep(3)
    t = now()
    r = subprocess.run(["systemd-run", "--unit=" + UNIT, "--collect", "-p", "User=strata", "-p", "Group=strata",
                        "-p", "LimitMEMLOCK=infinity", "-p", "RuntimeMaxSec=1800", "-p", "TimeoutStopSec=6",
                        "-p", "WorkingDirectory=" + C, "-p", "StandardOutput=append:" + slog,
                        "-p", "StandardError=append:" + slog, "-E", "HOME=/opt/strata-0221", "-E", "CUDA_DEVICE_ORDER=PCI_BUS_ID",
                        C + "/python/bin/python3.12", "-m", "serve.server", "--engine", "strata", "--config", path,
                        "--tokenizer", TOK, "--host", "127.0.0.1", "--port", str(PORT), "--parallel", "1", "--lazy",
                        "--offline", "--no-fit-max-tokens"], capture_output=True, text=True)
    return t, elog, r.returncode, r.stderr.strip()[:200]


def wait_api(secs=150):
    end = now() + secs
    while now() < end:
        if sh("curl -s -m 5 -o /dev/null -w %%{http_code} http://127.0.0.1:%d/v1/models" % PORT).stdout.strip() == "200":
            return now()
        if sh("systemctl is-active " + UNIT).stdout.strip() in ("inactive", "failed"):
            return None  # процесс умер — ждать нечего
        time.sleep(2)
    return None


def instance(a, probe, p, k, label):
    run = "%s-p%d%d-%s" % (a.tag, p, k, label)
    t_launch, elog, rc, err = launch(run, label)
    info = {"run": run, "cfg": label, "pair": p, "order": k, "t_launch": t_launch, "sha_src": sha(label), "ok": False, "startup_bad": ["no startup check"]}
    t_ready = wait_api() if rc == 0 else None
    info["t_ready"] = t_ready
    if not t_ready:
        info["fail"] = "API not ready: rc=%s %s; engine tail: %s" % (rc, err, tail(elog))
        return finish(a, probe, info, None, None)
    pid = int(sh("systemctl show -p MainPID --value " + UNIT).stdout or 0)
    time.sleep(2)
    info["vram_free_before_cold"] = vram_free()  # --lazy: модель грузится первым запросом
    return finish(a, probe, info, pid, elog)


def tail(elog, n=300):
    try:
        return open(elog, errors="replace").read()[-n:].replace("\n", " | ")
    except Exception:
        return ""


def sha(label):
    return hashlib.sha256(open("%s/c2-%s.json" % (D2, label), "rb").read()).hexdigest()[:16]


def fix_tail(path):
    """Оборванная последняя строка (сборщик остановлен) — убрать, чтобы файл читался построчно."""
    try:
        b = open(path, "rb").read()
        if b and not b.endswith(b"\n"):
            open(path, "wb").write(b[:b.rfind(b"\n") + 1])
    except Exception:
        pass


def finish(a, probe, info, pid, elog):
    lab, th = None, {"max": 0, "stop": False}
    stop = threading.Event()

    def watch():
        while not stop.wait(2):
            out = sh("nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits").stdout
            t = max([float(x) for x in out.split()] or [0])
            th["max"] = max(th["max"], t)
            if t >= 80:  # максимум работы карты 93 °C, замедление 95 °C
                th["stop"] = True
                sh("systemctl stop " + UNIT)
    try:
        if pid:
            lab = subprocess.Popen(["taskset", "-c", "36", "python3", D6 + "/c6-sample.py", "--role", "lab", "--secs", "0", "--pid-parent",
                                    str(pid), "--out", "%s/lab-%s.jsonl" % (DD, info["run"])])
            threading.Thread(target=watch, daemon=True).start()
            ns = argparse.Namespace(port=PORT, elog=elog, out="%s/req-%s.jsonl" % (DD, info["run"]), run=info["run"],
                                    cfg=info["cfg"], seq=a.seq, passes=a.passes, pid=pid, t_launch=info["t_launch"],
                                    model="qwen3.8", skip_cold=False, eng_wait=1.0)
            for pas in range(1, a.passes + 1):
                probe.run_sequence(probe.Rec(ns), ns, pas, ns.out)
            info["ok"] = True
    finally:
        stop.set()
        if lab:
            lab.terminate()
            try:
                lab.wait(timeout=5)
            except Exception:
                lab.kill()
            fix_tail("%s/lab-%s.jsonl" % (DD, info["run"]))
        sh("systemctl stop " + UNIT)
        time.sleep(6)
    if elog:
        got = probe.startup(open(elog, errors="replace").read())
        info["startup_got"], info["startup_bad"] = got, verify(got, expect(info["cfg"]))
        info["ok"] = info["ok"] and not info["startup_bad"]
    info["reconciled"] = list(probe.reconcile("%s/req-%s.jsonl" % (DD, info["run"]), elog)) if pid else [0, 0]
    info["n_ok"] = sum(1 for line in open("%s/req-%s.jsonl" % (DD, info["run"])) if (lambda q: q.get("tok_s") and not q.get("error"))(json.loads(line))) if os.path.exists("%s/req-%s.jsonl" % (DD, info["run"])) else 0
    info["t_stop"], info["thermal_max"], info["thermal_stop"] = now(), th["max"], th["stop"]
    info["vram_free_after_stop"] = vram_free()
    json.dump(info, open("%s/inst-%s.json" % (DD, info["run"]), "w"), ensure_ascii=False, indent=1)
    print("INSTANCE %s ok=%s startup_bad=%s thermal=%s %s" % (info["run"], info["ok"], info["startup_bad"], th["max"],
          info.get("fail", "")), flush=True)
    return info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--a", required=True)
    ap.add_argument("--b", required=True)
    ap.add_argument("--pairs", type=int, default=5)
    ap.add_argument("--seq", default="short")
    ap.add_argument("--passes", type=int, default=1)
    ap.add_argument("--tag", default=time.strftime("%H%M%S"))
    ap.add_argument("--min-free", type=int, default=19000)
    ap.add_argument("--allow-stop-prod", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    a.a, a.b = a.a.upper(), a.b.upper()
    plan = [(p, k, lab) for p in range(1, a.pairs + 1) for k, lab in enumerate((a.a, a.b) if p % 2 else (a.b, a.a))]
    print("PAIRED tag=%s a=%s b=%s pairs=%d seq=%s passes=%d" % (a.tag, a.a, a.b, a.pairs, a.seq, a.passes))
    for lab in (a.a, a.b):
        print("  config %s sha256=%s expect=%s" % (lab, sha(lab), json.dumps(expect(lab))))
    print("  order: " + " ".join("%d%s:%s" % (p, "ab"[k], lab) for p, k, lab in plan))
    print("  vram_free=%s prod=%s prod_conf=%s" % (vram_free(), sh("systemctl is-active " + PROD).stdout.strip(), prod_conf()))
    if a.pairs < 5:
        print("  WARNING: меньше 5 пар — решение по приросту принимать нельзя")
    if a.dry_run:
        return
    probe = load_probe()
    results, conf = [], None
    if a.allow_stop_prod:
        conf = prod_conf()
        deadman_start(2700 if a.pairs >= 5 else 1200, conf)  # потолок простоя прода, если контроллер завис
        sh("systemctl stop " + PROD)
        for _ in range(30):  # подождать, пока карта действительно освободится
            time.sleep(2)
            if min(vram_free()) >= a.min_free:
                break
        print("  vram_free after prod stop=%s" % vram_free(), flush=True)
    signal.signal(signal.SIGTERM, lambda *x: sys.exit(143))
    try:
        for p, k, lab in plan:
            free = vram_free()
            if min(free) < a.min_free:
                results.append({"pair": p, "cfg": lab, "fail": "not enough free VRAM %s" % free})
                print("SKIP pair %d %s: free VRAM %s < %d" % (p, lab, free, a.min_free), flush=True)
                break
            results.append(instance(a, probe, p, k, lab))
            if "fail" in results[-1] or not results[-1]["ok"] or not results[-1].get("n_ok"):
                print("ABORT: экземпляр %s не отработал (fail=%s startup_bad=%s n_ok=%s) — серия прекращена" % (results[-1]["run"], results[-1].get("fail", ""), results[-1]["startup_bad"], results[-1].get("n_ok")), flush=True)
                break
    finally:
        sh("systemctl stop " + UNIT)
        if a.allow_stop_prod:
            deadman_kill()
            r = sh("bash %s/c5-arm-restore.sh %s" % (D, conf))
            print("PROD_RESTORE rc=%s %s" % (r.returncode, " ".join(r.stdout.split()[-3:])), flush=True)
    json.dump(results, open("%s/pairs-%s.json" % (DD, a.tag), "w"), ensure_ascii=False, indent=1)
    print("PAIRED_END %s" % time.strftime("%H:%M:%S"))


if __name__ == "__main__":
    main()
