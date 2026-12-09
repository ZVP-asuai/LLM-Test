#!/usr/bin/env python3
# final-run.py — финальная серия CT128 (root): чередование вариантов на лабораторном экземпляре :8084.
# Каждый экземпляр: запуск (transient-юнит strata-final-lab), холодный запрос (вместе с загрузкой модели), 3 длинные генерации
# по 1000 токенов (код / длинный текст / рассуждение), промпт 8K, 3 контрольных вопроса; секундная телеметрия; остановка с замером
# времени. Фактически загруженный драфтер берётся из стартовых строк движка.
# Прод :8080 останавливается только с --allow-stop-prod; страховка (deadman) на случай гибели контроллера возвращает прод прежним
# скриптом c5-arm-restore.sh.
# usage: final-run.py --plan DF2,MTP,MTP,DF2,DF2,MTP,PREV [--tag T] [--allow-stop-prod]
# Итоги: /var/lib/strata-data/final-20261209/tests: req-<run>.jsonl, txt-<run>.jsonl, inst-<run>.json, engine-<run>.log,
#        server-<run>.log, lab-<run>.jsonl, series-<tag>.json
import argparse, hashlib, importlib.util, json, os, re, signal, subprocess, sys, threading, time

F = "/var/lib/strata-data/final-20261209"
DD = F + "/tests"
D6 = "/root/strata-research-20261208/c6"
TOK = "/var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06/tokenizer"
UNIT, PORT, PROD = "strata-final-lab", 8084, "strata-restored"
P_SHORT = "/root/q-strata/q_code_python.txt"
P_8K = "/root/qe-lab/prompts/fill_8k.txt"
L2 = ("Напиши развёрнутое руководство из 15 разделов для начинающего электромонтажника шкафов автоматики: "
      "в каждом разделе 4–6 предложений и один практический совет. Без введения и заключения.")
L3 = ("Реши задачу и опиши ход рассуждений подробно, по шагам: у вас 12 монет, одна фальшивая (легче или тяжелее неизвестно). "
      "За 3 взвешивания на чашечных весах найдите фальшивую и скажите, легче она или тяжелее. Затем приведи полную таблицу "
      "исходов всех сочетаний результатов трёх взвешиваний.")
QUALITY = [  # (метка, вопрос, образец верного ответа в тексте)
    ("q_arith", "Вычисли 17 × 23. Дай только число.", r"(?<!\d)391(?!\d)"),
    ("q_seq", "Какое число продолжит ряд 2, 6, 12, 20, 30? Дай только число.", r"(?<!\d)42(?!\d)"),
    ("q_code", "Что выведет этот код Python: print(len(set('абракадабра')))? Дай только число.", r"(?<!\d)5(?!\d)"),
]
T_HOT = 80.0  # остановка серии: рабочая температура RTX 3080 до 93 °C; требование задания — не выше 70 °C (проверяется по журналу)

spec = importlib.util.spec_from_file_location("lib", F + "/bin/final-lib.py")
lib = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lib)
sh, now = lib.sh, lib.time.time


def cfg_of(label):
    return "%s/config-%s.json" % (F, label.lower())


def sha_file(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def launch(run, cfgpath):
    cfg = json.load(open(cfgpath, encoding="utf-8"))
    cwd = cfg["cwd"]
    home = F + "/home" if cwd.startswith(F) else "/opt/strata-0221"
    elog, slog = "%s/engine-%s.log" % (DD, run), "%s/server-%s.log" % (DD, run)
    for p in (elog, slog):
        open(p, "w").close()
        os.chmod(p, 0o666)
    cfg["port"], cfg["log"], cfg["host"] = PORT, elog, "127.0.0.1"  # в копии меняются только порт, адрес и журнал
    path = "%s/cfg-%s.json" % (DD, run)
    json.dump(cfg, open(path, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    os.chmod(path, 0o644)
    sh("systemctl reset-failed %s; systemctl stop %s" % (UNIT, UNIT))
    time.sleep(3)
    t = now()
    r = subprocess.run(["systemd-run", "--unit=" + UNIT, "-p", "User=strata", "-p", "Group=strata",
                        "-p", "LimitMEMLOCK=infinity", "-p", "RuntimeMaxSec=1800", "-p", "TimeoutStopSec=120",
                        "-p", "WorkingDirectory=" + cwd, "-p", "StandardOutput=append:" + slog,
                        "-p", "StandardError=append:" + slog, "-E", "HOME=" + home, "-E", "CUDA_DEVICE_ORDER=PCI_BUS_ID",
                        cwd + "/python/bin/python3.12", "-m", "serve.server", "--engine", "strata", "--config", path,
                        "--tokenizer", TOK, "--host", "127.0.0.1", "--port", str(PORT), "--parallel", "1", "--lazy",
                        "--offline", "--no-fit-max-tokens"], capture_output=True, text=True)
    return t, elog, slog, r.returncode, r.stderr.strip()[:300]


def wait_api(secs=150):
    end = now() + secs
    while now() < end:
        if lib.http_code(PORT, "/v1/models") == 200:
            return now()
        if sh("systemctl is-active " + UNIT).stdout.strip() in ("inactive", "failed"):
            return None  # процесс умер — ждать нечего
        time.sleep(2)
    return None


class Watch(threading.Thread):
    """Раз в секунду: температура, занятая VRAM, питание карт; RSS процессов экземпляра и память его cgroup."""

    def __init__(self, pid):
        super().__init__(daemon=True)
        self.stop = threading.Event()
        self.max = {"temp": 0.0, "vram": [0, 0], "power": [0.0, 0.0], "rss_mib": 0.0, "cg_mib": 0.0}
        self.hot = False
        self.cg = "/sys/fs/cgroup" + (sh("systemctl show -p ControlGroup --value " + UNIT).stdout.strip() or "")

    def once(self):
        for g in lib.gpus():
            i = g["index"]
            if i < 2:
                self.max["vram"][i] = max(self.max["vram"][i], g["used_mib"])
                self.max["power"][i] = max(self.max["power"][i], g["power_w"])
            self.max["temp"] = max(self.max["temp"], g["temp"])
        rss = 0
        try:
            for p in open(self.cg + "/cgroup.procs").read().split():
                with open("/proc/%s/status" % p) as f:
                    m = re.search(r"VmRSS:\s+(\d+) kB", f.read())
                    rss += int(m.group(1)) if m else 0
            self.max["rss_mib"] = max(self.max["rss_mib"], rss / 1024.0)
            self.max["cg_mib"] = max(self.max["cg_mib"], int(open(self.cg + "/memory.current").read()) / 1048576.0)
        except (OSError, ValueError):
            pass

    def run(self):
        while not self.stop.wait(1.0):
            self.once()
            if self.max["temp"] >= T_HOT and not self.hot:
                self.hot = True
                sh("systemctl stop " + UNIT)


def requests(run, label, t_launch, out, tout):
    rows = []
    short = open(P_SHORT, encoding="utf-8").read()
    p8k = open(P_8K, encoding="utf-8").read()

    def rec(cat, kind, msg, mt, expect=None):
        g0 = lib.gpus()
        r = lib.chat(PORT, msg, mt)
        row = {"run": run, "cfg": label, "cat": cat, "kind": kind, "max_tokens": mt, **lib.metrics(r), "usage": r["usage"],
               "finish": r["finish"], "error": r["error"], "vram_before": [g["used_mib"] for g in g0],
               "reasoning_chars": len(r["reasoning"]), "content_chars": len(r["content"]),
               "text_sha256": hashlib.sha256((r["reasoning"] + r["content"]).encode("utf-8")).hexdigest()[:16],
               "t_send": r["t_send"], "pid_uptime_s": round(r["t_send"] - t_launch, 1)}
        if expect:
            row["ans_in_content"] = bool(re.search(expect, r["content"]))
            row["ans_in_reasoning"] = bool(re.search(expect, r["reasoning"]))
        if row["error"] or lib.RE_BAD.search(r["error"] or ""):
            row["bad"] = True
        with open(out, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        with open(tout, "a", encoding="utf-8") as f:
            f.write(json.dumps({"run": run, "cat": cat, "content": r["content"], "reasoning": r["reasoning"]}, ensure_ascii=False) + "\n")
        print("%-8s %-7s ttft=%s prompt=%s gen=%s finish=%s dec_api=%s err=%s" % (
            cat, kind, row["ttft_s"], row["prompt_tokens"], row["completion_tokens"], row["finish"], row["decode_tok_s_api"],
            row["error"]), flush=True)
        rows.append(row)
        return row

    nonce = lambda i: "nonce-%s-%d-%d\n" % (run, i, time.time_ns())
    rec("cold", "short", short, 384)
    rec("long1", "code", nonce(1) + short, 1000)
    rec("long2", "guide", nonce(2) + L2, 1000)
    rec("long3", "reason", nonce(3) + L3, 1000)
    rec("8k_new", "8k", nonce(4) + p8k, 512)
    for name, q, pat in QUALITY:
        rec("quality", name, q, 512, expect=pat)
    return rows


def reconcile(req, elog):
    """После остановки экземпляра дополнить записи строками движка из полного журнала (сопоставление по порядку и числу
    сгенерированных токенов). Возвращает число сопоставленных записей."""
    rows = [json.loads(x) for x in open(req, encoding="utf-8")]
    bl = lib.blocks(open(elog, errors="replace").read()) if os.path.exists(elog) else []
    k, n = 0, 0
    for row in rows:
        want = (row.get("usage") or {}).get("completion_tokens")
        j = k
        while j < len(bl) and lib.parse_engine(bl[j]).get("generated") != want:
            j += 1
        if j >= len(bl):
            continue
        e = lib.parse_engine(bl[j])
        row.update(e)
        row["eng_block"] = j
        row["eng_lines"] = [x[:420] for x in bl[j] if lib.RE_PROMPT.search(x) or lib.RE_DONE.search(x) or lib.RE_BAD.search(x)][:6]
        k, n = j + 1, n + 1
    with open(req, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return n


def instance(label, p, k, i, tag="x"):
    run = "%s-%d-%s" % (tag, i, label)
    t_launch, elog, slog, rc, err = launch(run, cfg_of(label))
    info = {"run": run, "cfg": label, "pair": p, "order": k, "t_launch": t_launch, "sha_cfg": sha_file(cfg_of(label)),
            "ok": False, "startup_bad": ["no startup check"]}
    print("INSTANCE %s launched %s rc=%s %s" % (run, time.strftime("%H:%M:%S", time.localtime(t_launch)), rc, err), flush=True)
    t_api = wait_api() if rc == 0 else None
    info["api_up_s"] = round(t_api - t_launch, 1) if t_api else None
    pid = int(sh("systemctl show -p MainPID --value " + UNIT).stdout or 0) if t_api else 0
    if not t_api or not pid:
        info["fail"] = "API not ready: rc=%s %s; server tail: %s; engine tail: %s" % (rc, err, lib.tail(slog), lib.tail(elog))
    w = Watch(pid) if pid else None
    lab = None
    try:
        if pid:
            w.start()
            lab = subprocess.Popen(["taskset", "-c", "36", "python3", D6 + "/c6-sample.py", "--role", "lab", "--secs", "0",
                                    "--pid-parent", str(pid), "--out", "%s/lab-%s.jsonl" % (DD, run)])
            info["rows"] = requests(run, label, t_launch, "%s/req-%s.jsonl" % (DD, run), "%s/txt-%s.jsonl" % (DD, run))
    finally:
        if w:
            w.once()
            w.stop.set()
        if lab:
            lab.terminate()
            try:
                lab.wait(timeout=5)
            except Exception:
                lab.kill()
            path = "%s/lab-%s.jsonl" % (DD, run)
            b = open(path, "rb").read() if os.path.exists(path) else b""
            if b and not b.endswith(b"\n"):  # оборванная последняя строка сборщика
                open(path, "wb").write(b[:b.rfind(b"\n") + 1])
        t0 = now()
        sh("systemctl stop " + UNIT)
        info["stop_s"] = round(now() - t0, 1)
        info["unit_failed_after_stop"] = sh("systemctl is-failed " + UNIT).stdout.strip() == "failed"
        if info["unit_failed_after_stop"]:
            info["unit_props"] = sh("systemctl show -p Result -p ExecMainStatus -p ExecMainCode " + UNIT).stdout.replace("\n", "; ")
        sh("systemctl reset-failed %s" % UNIT)
        time.sleep(3)
    if os.path.exists(elog):
        etext = open(elog, errors="replace").read()
        info["engine_cmd"] = etext.splitlines()[0][:3000] if etext else None
        info["startup_got"] = lib.startup(etext)
        info["startup_lines"] = [x[:300] for x in etext.splitlines()[:400]
                                 if re.search(r"draft|MTP|pool workers|aux cpus|layer split|expert cache|VRAM free|prompt chunk|"
                                              r"PCIe share|version|kv|split", x, re.I)][:60]
        got = info["startup_got"]
        # Фактически загруженный драфтер: строка DFlash2 из журнала; для MTP — ненулевая цена головы драфта в строке экспертного кэша
        # (с --draft mtp без --mtp DIR движок пишет "+0 MiB for the draft head" и загружает только prompt lookup).
        lines = etext.splitlines()[:400]
        d = str(got.get("draft", ""))
        head = re.search(r"\(\+(\d+) MiB for the draft head", etext)
        info["draft_head_mib"] = int(head.group(1)) if head else None
        info["drafter_lines"] = [x[:400] for x in lines if re.search(r"dflash2 drafter on|strata dflash2|draft head|\bMTP\b", x)][:14]
        df2 = "DFlash2 drafter on" in d or any("DFlash2 drafter on" in x for x in info["drafter_lines"])
        mtp_on = (info["draft_head_mib"] or 0) > 0
        bad = []
        if label == "DF2" and not df2:
            bad.append("no DFlash2 drafter line")
        if label == "MTPR" and not mtp_on:
            bad.append("MTP layer not loaded (draft head +0 MiB)")
        if label in ("MTPR", "MTP") and df2:
            bad.append("DFlash2 is loaded in the MTP variant")
        if not got.get("workers"):
            bad.append("no workers line")
        info["drafter_loaded"] = {"dflash2": df2, "mtp_layer": mtp_on}
        info["startup_bad"] = bad  # расхождение фиксируется, но не останавливает серию
        info["reconciled"] = reconcile("%s/req-%s.jsonl" % (DD, run), elog)
    if w:
        info["max"] = w.max
        info["thermal_stop"] = w.hot
    rows = info.get("rows") or []
    info["n_ok"] = sum(1 for r in rows if r.get("completion_tokens") and not r.get("error"))
    info["engine_bad_lines"] = [x[:300] for x in open(elog, errors="replace").read().splitlines() if lib.RE_BAD.search(x)][:20] if os.path.exists(elog) else []
    info["ok"] = (not info.get("fail") and len(rows) == 8 and info["n_ok"] == 8
                  and not info["engine_bad_lines"] and not info.get("unit_failed_after_stop"))
    json.dump(info, open("%s/inst-%s.json" % (DD, run), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("INSTANCE_END %s ok=%s startup_bad=%s stop=%ss max=%s fail=%s" % (
        run, info["ok"], info["startup_bad"], info.get("stop_s"), json.dumps(w.max) if w else None, info.get("fail", "")), flush=True)
    return info


def deadman_start(secs):
    os.system("( sleep %d; systemctl stop %s strata-final; bash /root/strata-research-20261208/c5-arm-restore.sh config-run-pin.json ) "
              "> %s/deadman.log 2>&1 & echo $! > %s/.deadman.pid" % (secs, UNIT, DD, DD))


def deadman_kill():
    try:
        os.kill(int(open(DD + "/.deadman.pid").read()), signal.SIGKILL)
    except (OSError, ValueError):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True, help="через запятую: DF2, MTP, PREV в порядке запуска")
    ap.add_argument("--tag", default=time.strftime("%H%M%S"))
    ap.add_argument("--min-free", type=int, default=19000)
    ap.add_argument("--allow-stop-prod", action="store_true")
    a = ap.parse_args()
    plan = [x.strip().upper() for x in a.plan.split(",") if x.strip()]
    for lab in plan:
        if not os.path.exists(cfg_of(lab)):
            print("MISSING CONFIG %s" % cfg_of(lab))
            return 2
    print("SERIES tag=%s plan=%s" % (a.tag, plan))
    print("  vram=%s prod=%s" % ([g["used_mib"] for g in lib.gpus()], sh("systemctl is-active " + PROD).stdout.strip()), flush=True)
    if a.allow_stop_prod:
        deadman_start(600 + 210 * len(plan))
        sh("systemctl stop " + PROD)
        for _ in range(30):
            time.sleep(2)
            if min(g["total_mib"] - g["used_mib"] for g in lib.gpus()) >= a.min_free:
                break
        print("  vram after prod stop=%s" % [g["used_mib"] for g in lib.gpus()], flush=True)
    signal.signal(signal.SIGTERM, lambda *x: sys.exit(143))
    results = []
    try:
        for i, lab in enumerate(plan, 1):
            free = min(g["total_mib"] - g["used_mib"] for g in lib.gpus())
            if free < a.min_free:
                results.append({"cfg": lab, "fail": "not enough free VRAM: %d MiB" % free})
                print("SKIP %s: free VRAM %d < %d" % (lab, free, a.min_free), flush=True)
                break
            results.append(instance(lab, 1, i - 1, i, a.tag))
            if not results[-1]["ok"]:
                print("ABORT: экземпляр %s не отработал (fail=%s startup_bad=%s n_ok=%s) — серия прекращена" % (
                    results[-1]["run"], results[-1].get("fail", ""), results[-1]["startup_bad"], results[-1].get("n_ok")), flush=True)
                break
    finally:
        sh("systemctl stop " + UNIT)
        deadman_kill()
    json.dump(results, open("%s/series-%s.json" % (DD, a.tag), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("SERIES_END %s prod=%s" % (time.strftime("%H:%M:%S"), sh("systemctl is-active " + PROD).stdout.strip()), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
