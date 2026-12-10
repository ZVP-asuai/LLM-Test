#!/usr/bin/env python3
"""q4_bench.py -- measurement stand: Qwen4-35B-A3B A-KF, QEngine 1.7.4 vs 2.1.0, one RTX 3090 (CT128).

Standard library only. Every request is appended to results/runs.jsonl the moment it ends (fsync).

  selftest                         offline checks of the stand's own logic
  audit                            environment facts as JSON
  smoke --engine E                 server up, token-count check, 32K warm-up + measured run
  battery --pl W --sweep S         what the host helper starts through battery.sh:
                                     ab300    A/B of the engines at the current Power Limit (server restarts)
                                     matrix1  one Power Limit level, pass 1 (engine 210, contexts ascending)
                                     matrix2  one Power Limit level, pass 2 (engine 210, contexts descending)
                                     ctl      control runs at one level
  run ...                          one request by hand
  status                           progress

Cold prefill: every request uses its own prompt (unique text, calibrated to an exact token count through
/v1/messages/count_tokens); a measured run counts only with cached_tokens == 0 and prompt_tokens == ctx.
Exit codes: 0 ok, 1 some runs failed, 2 setup error, 3 STOP file, 10 thermal stop (70 C).
"""
import argparse
import base64
import datetime
import hashlib
import http.client
import json
import math
import os
import random
import re
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request

LAB = "/root/q4lab"
RES = LAB + "/results"
TELE = RES + "/tele"
PROMPTS = LAB + "/prompts"
UUID = "GPU-c09aac19-fd84-407a-8c4c-064b2b6eb6f2"      # RTX 3090 of PCIe slot 1, never an index
PORT = 8085
HOST = "127.0.0.1"
CTX = [32768, 65536, 131072, 262144, 360000]
ABFAST_CTX = [32768, 65536, 131072, 262144, 360000]  # contexts of the two-hour A/B (stage 4, per the assignment)
PL_CTX = [262144, 360000]                           # main contexts of the Power Limit stages (stages 5-6)
GEN = 256                                               # generated tokens of a performance run
OPT_CTX = 360000                                        # main context of the optimization round (TZ 10.12)
OPT_GEN = 32768                                         # ceiling of a natural-completion run (opt round);
                                                        # 10.12 17:30 хвосты xhigh+длинного отчёта добивались
                                                        # до 12288 (r1/r3 finish=length) — потолок поднят;
                                                        # 10.12 18:10 у B (FLASH_DFLASH=0) r1/r3 упёрлись уже в
                                                        # 16384; после 24576 r1 B встал естественно (19506, stop),
                                                        # r3 продолжает писать (текст развивается, не петля) —
                                                        # финальный потолок 32768; при finish=length здесь r3
                                                        # считается детерминированно неудачным для варианта
                                                        # и подменяется новым заданием у всех вариантов;
                                                        # пол MIN_GEN и finish=stop по ТЗ не меняются
MIN_GEN = 2048                                          # PASS floor: at least this many naturally generated tokens
# RAM hygiene of the lab host (owner's instruction 2026-12-10, docs/RAM-GROWTH-RU.md): the KV archive of
# conversations evicted from VRAM is the growth driver — the default FLASH_KV_ARCHIVE_GB is 48 GiB.
# The two values below are applied to every variant of the opt round and to the soak; quality is untouched.
OPT_HYGIENE = {"FLASH_KV_ARCHIVE_GB": "12", "QE_MEM_MARGIN_GB": "16"}
# one change at a time: A stock 2.1.0, B MTP-only, C dynamic slots off
OPT_VARIANTS = {"a": {}, "b": {"FLASH_DFLASH": "0"}, "c": {"FLASH_DYN_SLOTS": "0"}}


def fenv(name, default):
    """Timing constants can be overridden from the environment (the two-hour regime passes shorter pauses)."""
    try:
        return float(os.environ.get(name) or default)
    except ValueError:
        return default


def _num(s):
    """A number from an nvidia-smi field; a sensor the card does not have ("[N/A]") becomes -1."""
    s = (s or "").strip()
    return float(s) if re.match(r"^-?\d+(\.\d+)?$", s) else -1.0


COOL_TO = fenv("Q4_COOL_TO", 48.0)      # a measured run starts when the GPU is not hotter than this (C) ...
COOL_STABLE_S = fenv("Q4_COOL_STABLE_S", 30.0)     # ... or has stopped cooling for this long
COOL_MAX_S = fenv("Q4_COOL_MAX_S", 240.0)          # ... or after this wait at most
PAUSE_S = fenv("Q4_PAUSE_S", 15.0)                 # the pause before a warm-up run
SETTLE_S = fenv("Q4_SETTLE_S", 8.0)                # idle seconds right before a measured run (clocks come down alike)
WAIT_C = fenv("Q4_WAIT_C", 68.0)                   # no request starts hotter than this (warning level of the owner)
ABORT_C = fenv("Q4_ABORT_C", 70.0)                 # thermal stop
UNIT = "q4-engine"
STOP = LAB + "/STOP"
PLAN = {}               # calibration and variant bookkeeping (prompts/plan.json)
PL_READ = None          # Power Limit as read at the start of the battery (each record keeps it)
FAILED = []             # keys of the measured/replay/quality runs that were not valid in this process


class Stop(Exception):
    pass


class Setup(Exception):
    pass


class Thermal(Exception):
    pass


def log(msg):
    line = "%s %s" % (time.strftime("%Y-%m-%dT%H:%M:%S"), msg)
    print(line, flush=True)
    os.makedirs(RES, exist_ok=True)
    with open(RES + "/battery.log", "a") as f:
        f.write(line + "\n")


def sh(cmd, timeout=30):
    """(rc, output) of a command."""
    try:
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
        return r.returncode, r.stdout.decode("utf-8", "replace")
    except Exception as ex:
        return 99, "%s: %s" % (type(ex).__name__, ex)


def gpu_q(fields):
    rc, out = sh(["nvidia-smi", "-i", UUID, "--query-gpu=" + fields, "--format=csv,noheader,nounits"], 15)
    return [x.strip() for x in out.strip().split(",")] if rc == 0 else []


def pl_now():
    v = gpu_q("power.limit")
    return float(v[0]) if v else None


def temp_now():
    v = gpu_q("temperature.gpu,power.draw")
    return (float(v[0]), float(v[1])) if len(v) == 2 else (None, None)


def http_json(method, path, body=None, timeout=120):
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request("http://%s:%d%s" % (HOST, PORT, path), data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def models():
    try:
        return http_json("GET", "/v1/models", timeout=10)["data"][0]
    except Exception:
        return None


def append_jsonl(name, obj):
    os.makedirs(RES, exist_ok=True)
    with open(os.path.join(RES, name), "a") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def read_jsonl(name):
    out = []
    p = os.path.join(RES, name)
    if not os.path.exists(p):
        return out
    with open(p) as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
    return out


def set_status(**kw):
    kw["ts"] = time.time()
    kw["ts_iso"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    tmp = RES + "/status.json.tmp"
    with open(tmp, "w") as f:
        json.dump(kw, f, ensure_ascii=False, indent=1)
    os.replace(tmp, RES + "/status.json")


def plan_load():
    p = PROMPTS + "/plan.json"
    if os.path.exists(p):
        with open(p) as f:
            PLAN.update(json.load(f))


def plan_save():
    os.makedirs(PROMPTS, exist_ok=True)
    tmp = PROMPTS + "/plan.json.tmp"
    with open(tmp, "w") as f:
        json.dump(PLAN, f, ensure_ascii=False, indent=1)
    os.replace(tmp, PROMPTS + "/plan.json")


def fmt_run(rec):
    e = rec.get("engine_log") or {}
    return ("%(sweep)s pl=%(pl)s %(engine)s ctx=%(ctx)s %(kind)s v=%(variant)s ok=%(ok)s | ttft %(ttft_s).3f s | "
            "prefill %(prefill_tps).0f t/s (%(prefill_s).2f s) | decode %(decode_tps).1f t/s | "
            "P %(power_avg).0f W max %(power_max).0f W | E %(energy_j).0f J | T %(temp_start)s->%(temp_max)s C | "
            "cached %(cached_tokens)d" % rec)


def guard(tele=None):
    if os.path.exists(STOP):
        raise Stop("STOP file " + STOP)
    if tele is not None and tele.abort:
        raise Thermal("GPU reached %.1f C" % tele.temp_max)


# ----------------------------------------------------------------------------- prompts
# A procedural Russian incident archive. Two fixed facts ("needles") sit near the start (3 %) and near the end
# (97 %) between look-alike records; the fixed question at the end asks for them. A variant id seeds the record
# generator and the session id in the very first line, so no two variants share a token prefix (cold prefill).
QUESTION = ("Вопрос: по архиву выше — для инцидента И-4471 назови узел и пароль ротации; для инцидента И-8269 "
            "назови узел, пароль ротации и службу-владельца. Ответ кратко, без пояснений.")
# long-form sibling of the same task: the opt round measures decode on a naturally completed answer of
# at least MIN_GEN tokens (finish=stop, never forced), so the short answer is replaced by a report duty
# v2 (вечер 10.12): v1 требовал 1500-2200 слов и на практике никогда не укладывался в 8192 токена
# (finish=length); 1200-1800 слов + потолок OPT_GEN=12288 дают естественный стоп между MIN_GEN и потолком
QUESTION_LONG = ("Вопрос: по архиву выше — для инцидента И-4471 назови узел и пароль ротации; для инцидента И-8269 "
                 "назови узел, пароль ротации и службу-владельца. Затем подготовь технический отчёт для следующей "
                 "смены русским языком объёмом примерно от 1200 до 1800 слов: разбор затронутых узлов и сервисов, "
                 "наиболее частых симптомов и предпринятых действий, рисков на ближайшие сутки и три предложения по "
                 "улучшению дежурства. Соблюдай объём: не длиннее 1800 слов.")
NEEDLES = [("0007", "И-4471", "NU-7741", "СИГМА-КВАДРАТ-4831", "О-19"),
           ("9103", "И-8269", "NU-3186", "ВЕГА-ПРИЗМА-2077", "О-71")]
DISTRACTORS = [("0199", "И-4471", "NU-2210", "СИГМА-ЛИНИЯ-1180", "О-19"),
               ("2204", "И-8269", "NU-0502", "ВЕГА-КОМПАКТ-3312", "О-71"),
               ("4310", "И-1177", "NU-9021", "АЛЬФА-СФЕРА-6420", "О-33"),
               ("6388", "И-9902", "NU-5133", "ДЕЛЬТА-КУБ-8415", "О-58"),
               ("7741", "И-4471", "NU-9106", "СИГМА-КВАДРАТ-1180", "О-88")]
FACTS = ["NU-7741", "СИГМА-КВАДРАТ-4831", "NU-3186", "ВЕГА-ПРИЗМА-2077", "О-71"]
WRONG = ["NU-2210", "СИГМА-ЛИНИЯ-1180", "NU-0502", "ВЕГА-КОМПАКТ-3312", "NU-9106", "СИГМА-КВАДРАТ-1180",
         "NU-9021", "АЛЬФА-СФЕРА-6420", "NU-5133", "ДЕЛЬТА-КУБ-8415"]
CJK = re.compile(u"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff]")
NODES = ["kvm-%02d" % i for i in range(11, 49)] + ["db-%02d" % i for i in range(1, 17)] + ["gw-%02d" % i for i in range(1, 9)]
SERVICES = ["шлюз API", "очередь задач", "синхронизация файлов", "резервное копирование", "аутентификация",
            "поисковый индекс", "мониторинг", "планировщик", "кэш сеансов", "журнал событий",
            "балансировщик", "хранилище артефактов"]
SYMPTOMS = ["рост задержки ответов", "единичные ошибки 502", "недоступность реплики", "переполнение дисковой очереди",
            "сброс соединений", "отставание репликации", "повторная постановка задач", "превышение пула соединений",
            "фрагментация индекса", "задержка проверки доступности", "рост числа повторов", "частичная потеря пакетов"]
ACTIONS = ["перезапуск сервиса", "переключение на резервный узел", "очистка очереди", "увеличение лимита соединений",
           "замена модуля памяти", "обновление конфигурации", "проверка кабельного сегмента", "сброс кэша",
           "плановое обновление", "пересборка индекса"]
STATUSES = ["устранено", "наблюдение", "передано вендору", "закрыто", "пролонгировано"]


def _special(rec):
    return ("ОСОБАЯ ЗАПИСЬ №%s: инцидент %s, узел %s, пароль ротации «%s», служба-владелец %s." % rec)


def nonce(vk):
    return hashlib.sha1(("q4:" + vk).encode("utf-8")).hexdigest()[:16]


def build(vk, nrec, ndig, question=None):
    """The prompt of a variant key: the archive with nrec records and a registry line of ndig digits."""
    rng = random.Random("q4:" + vk)
    recs = []
    day, minute = 0, 7 * 60
    for i in range(1, nrec + 1):
        minute += rng.randint(4, 95)
        if minute >= 23 * 60:
            minute = 7 * 60 + rng.randint(0, 40)
            day += 1
        d = datetime.date(2026, 1, 1) + datetime.timedelta(days=day)
        recs.append("Запись №%05d | %s %02d:%02d | узел %s | сервис: %s | симптом: %s | действие: %s | код %s-%04d | "
                    "статус: %s." % (i, d.strftime("%d.%m.%Y"), minute // 60, minute % 60, rng.choice(NODES),
                                     rng.choice(SERVICES), rng.choice(SYMPTOMS), rng.choice(ACTIONS),
                                     rng.choice("KLMRST"), rng.randint(1000, 9999), rng.choice(STATUSES)))
    if nrec >= 12:
        recs[int(nrec * 0.03)] = _special(NEEDLES[0])
        recs[nrec - 3] = _special(NEEDLES[1])
        for frac, dis in zip((0.12, 0.37, 0.55, 0.71, 0.88), DISTRACTORS):
            recs[int(nrec * frac)] = _special(dis)
    rd = random.Random("q4:digits:" + vk)
    user = ("Ниже — архив инцидентов за отчётный период, записи в хронологическом порядке.\n\n" + "\n".join(recs) +
            "\n\nКонтрольная строка реестра: " + "".join(rd.choice("0123456789") for _ in range(ndig)) +
            "\n\n" + (question or QUESTION))
    system = ("Ты — дежурный инженер архива инцидентов. Отвечай только по содержимому архива, кратко и точно.\n"
              "Идентификатор сеанса: " + nonce(vk))
    return {"system": system, "user": user}


def vkey(ctx, variant):
    return "%d:%s" % (ctx, variant)


def messages(p):
    return [{"role": "system", "content": p["system"]}, {"role": "user", "content": p["user"]}]


def score(text):
    """Facts of the needles found in a long answer, look-alike values taken by mistake, CJK garbage."""
    text = text or ""
    return {"found": [f for f in FACTS if f in text], "n_found": sum(1 for f in FACTS if f in text),
            "wrong": [w for w in WRONG if w in text], "cjk": bool(CJK.search(text))}


MODEL_ID = None          # served model name (from /v1/models)


def count_tokens(msgs):
    """Token count of a prompt from the server (/v1/messages/count_tokens): no generation, no cache use."""
    body = {"model": MODEL_ID, "system": msgs[0]["content"], "max_tokens": 1,
            "messages": [{"role": "user", "content": msgs[1]["content"]}], "reasoning_effort": "xhigh"}
    last = None
    for attempt in range(4):
        try:
            return int(http_json("POST", "/v1/messages/count_tokens", body, timeout=900)["input_tokens"])
        except urllib.error.HTTPError as ex:
            raise Setup("count_tokens: HTTP %d %s" % (ex.code, ex.read(300).decode("utf-8", "replace")))
        except Exception as ex:
            last = ex
            time.sleep(2 + 3 * attempt)
    raise Setup("count_tokens: %s" % last)


def calibrate(ctx, variant, question=None):
    """(records, digits) so that the prompt of the variant has exactly ctx tokens. Cached in PLAN.
    A variant belongs to exactly one question family (QUESTION or QUESTION_LONG), so the plan key stays ctx:variant."""
    key = vkey(ctx, variant)
    if key in PLAN:
        return int(PLAN[key][0]), int(PLAN[key][1])
    cnt = lambda n, d: count_tokens(messages(build(key, n, d, question)))
    per = max(1.0, (cnt(100, 0) - 200) / 100.0)              # tokens per record
    nrec = max(12, int((ctx - 200) / per))
    c = cnt(nrec, 0)
    for _ in range(40):                                       # leave 30..400 tokens for the digit line
        if ctx - 400 <= c <= ctx - 30:
            break
        if c > ctx - 30:
            nrec -= max(1, int((c - ctx + 200) / per))
        else:
            nrec += max(1, int((ctx - 200 - c) / per))
        c = cnt(nrec, 0)
    if not ctx - 400 <= c <= ctx - 30:
        raise Setup("calibrate %s: record count did not converge (%d tokens at %d records)" % (key, c, nrec))
    ndig, seen = max(0, ctx - c), set()                       # one digit = one token
    while ndig not in seen:
        seen.add(ndig)
        c = cnt(nrec, ndig)
        if c == ctx:
            break
        ndig = max(0, ndig + (ctx - c))
    if c != ctx:                                              # digits are not exactly one token here
        best = None
        for d in range(max(0, ndig - 12), ndig + 13):
            cc = cnt(nrec, d)
            if cc == ctx:
                best = d
                break
        if best is None:
            raise Setup("calibrate %s: no exact fit (last %d tokens, wanted %d)" % (key, c, ctx))
        ndig = best
    PLAN[key] = [nrec, ndig]
    plan_save()
    log("calibrated %s: %d records + %d digits = %d tokens" % (key, nrec, ndig, ctx))
    return nrec, ndig


def alloc(ctx, slot):
    """The variant of a run slot. A slot keeps its variant, so an interrupted battery resumes without repeats.
    The id carries a per-slot salt: plain per-ctx counters collided across sweep families (abfast and ctl both
    reached "006" at ctx=262144, same prompt text) and the prefix cache answered the whole prompt, so the run
    went out invalid with prefill ~0 tok/s. The salt is deterministic per (slot, ctx, n) — persisted in
    plan.json, so both A/B engines still get the identical text for the same slot."""
    k = "alloc:" + slot
    if k not in PLAN:
        n = PLAN.get("next:%d" % ctx, 0) + 1
        PLAN["next:%d" % ctx] = n
        salt = hashlib.md5(("%s|%d|%d" % (slot, ctx, n)).encode()).hexdigest()[:4]
        PLAN[k] = "%03d-%s" % (n, salt)
        plan_save()
    return PLAN[k]


# ----------------------------------------------------------------------------- telemetry
class Tele:
    """GPU sampler stream (250 ms), PCIe counters (1 s), host CPU / memory (500 ms); CSV files under results/tele.
    All rows start with the wall-clock time, so a request window [t0, t1] is cut out of every stream alike.
    Q4_EXTRA_TEMP adds a temperature sensor to the stream when the driver exposes one (Hotspot / Memory Junction);
    without it the header and the rows stay exactly as before."""

    def __init__(self, name):
        os.makedirs(TELE, exist_ok=True)
        self.lock = threading.Lock()
        self.gpu, self.host, self.pcie, self.procs = [], [], [], []
        self.abort = False            # set when the GPU reaches ABORT_C
        self.temp_max = 0.0
        self.pcie_idx = None
        self.off = threading.Event()
        self.q_fields = ["power.draw", "temperature.gpu", "utilization.gpu", "clocks.sm", "clocks.mem",
                         "memory.used", "fan.speed"]
        extra = (os.environ.get("Q4_EXTRA_TEMP") or "").strip()
        if extra:
            self.q_fields.append(extra)
        self.f_gpu = open(TELE + "/" + name + "-gpu.csv", "a")
        self.f_host = open(TELE + "/" + name + "-host.csv", "a")
        self.f_pcie = open(TELE + "/" + name + "-pcie.csv", "a")
        if self.f_gpu.tell() == 0:
            self.f_gpu.write("t," + ",".join(h.replace(".", "_") for h in self.q_fields) + "\n")
        self.f_host.write("t,cpu_busy_pct,ct_cpu_pct,mem_avail_kb,ct_mem_kb,swap_in_kb,swap_out_kb\n")
        self.f_pcie.write("t,rx_mb_s,tx_mb_s\n")
        self.spawn("gpu")
        self.spawn("pcie")
        threading.Thread(target=self.host_loop, daemon=True).start()

    def spawn(self, tag):
        if tag == "gpu":
            cmd = ["nvidia-smi", "-i", UUID, "--query-gpu=" + ",".join(self.q_fields),
                   "--format=csv,noheader,nounits", "-lms", "250"]
            handler = self.on_gpu
        else:
            cmd = ["nvidia-smi", "dmon", "-i", UUID, "-s", "t", "-d", "1", "-o", "T"]
            handler = self.on_pcie
        try:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)
        except Exception as ex:
            log("telemetry: cannot start %s sampler: %s" % (tag, ex))
            return
        self.procs.append([tag, p, time.time()])
        threading.Thread(target=self.reader, args=(p, handler), daemon=True).start()

    def reader(self, p, handler):
        try:
            for line in p.stdout:
                try:
                    handler(line, time.time())
                except Exception:
                    pass
        except Exception:
            pass

    def on_gpu(self, line, t):
        v = [x.strip() for x in line.split(",")]
        if len(v) < len(self.q_fields):
            return
        vals = [_num(x) for x in v[:len(self.q_fields)]]
        row = tuple([t] + vals)
        with self.lock:
            self.gpu.append(row)
            self.f_gpu.write("%.3f,%s\n" % (t, ",".join("%.2f" % x for x in vals)))
            self.f_gpu.flush()
        if row[2] >= ABORT_C:
            self.abort = True
        if row[2] > self.temp_max:
            self.temp_max = row[2]

    def on_pcie(self, line, t):
        if line.startswith("#"):
            h = line[1:].split()
            if "rxpci" in h and "txpci" in h:
                self.pcie_idx = (h.index("rxpci"), h.index("txpci"))
            return
        if not self.pcie_idx:
            return
        v = line.split()
        if len(v) <= max(self.pcie_idx):
            return
        try:
            row = (t, float(v[self.pcie_idx[0]]), float(v[self.pcie_idx[1]]))
        except ValueError:
            return
        with self.lock:
            self.pcie.append(row)
            self.f_pcie.write("%.3f,%.1f,%.1f\n" % row)
            self.f_pcie.flush()

    @staticmethod
    def _rd(path):
        try:
            with open(path) as f:
                return f.read()
        except Exception:
            return ""

    def host_loop(self):
        lines = self._rd("/proc/stat").splitlines()
        prev = [int(x) for x in lines[0].split()[1:]] if lines else None
        prev_u, t_prev = None, time.time()
        while not self.off.is_set():
            self.off.wait(0.5)
            t = time.time()
            lines = self._rd("/proc/stat").splitlines()
            if not lines or prev is None:
                continue
            cur = [int(x) for x in lines[0].split()[1:]]
            d = [b - a for a, b in zip(prev, cur)]
            prev = cur
            tot = float(sum(d) or 1)
            busy = 100.0 * (tot - d[3] - d[4]) / tot if len(d) > 4 else 0.0     # idle + iowait = not busy
            st = {}
            for l in self._rd("/sys/fs/cgroup/cpu.stat").splitlines():           # the container's own CPU time
                p = l.split()
                if len(p) == 2:
                    st[p[0]] = int(p[1])
            u = st.get("usage_usec", 0)
            ct_cpu = (u - prev_u) / 1e4 / (t - t_prev) if prev_u is not None and t > t_prev else 0.0
            prev_u, t_prev = u, t
            mi = {}
            for l in self._rd("/proc/meminfo").splitlines():
                if ":" in l:
                    k, v = l.split(":", 1)
                    mi[k] = v.split()
            vm = {}
            for l in self._rd("/proc/vmstat").splitlines():
                p = l.split()
                if len(p) == 2:
                    vm[p[0]] = int(p[1])
            try:
                cm = int(self._rd("/sys/fs/cgroup/memory.current").strip() or 0)
            except ValueError:
                cm = 0
            row = (t, busy, ct_cpu, int((mi.get("MemAvailable") or ["0"])[0]), cm, vm.get("pswpin", 0) * 4,
                   vm.get("pswpout", 0) * 4)
            with self.lock:
                self.host.append(row)
                self.f_host.write("%.3f,%.1f,%.2f,%d,%d,%d,%d\n" % row)
                self.f_host.flush()

    def slice(self, t0, t1):
        with self.lock:
            return ([r for r in self.gpu if t0 <= r[0] <= t1], [r for r in self.host if t0 <= r[0] <= t1],
                    [r for r in self.pcie if t0 <= r[0] <= t1])

    def temp(self):
        with self.lock:
            return self.gpu[-1][2] if self.gpu else None

    def health(self):
        """Restarts samplers that died; returns how many."""
        n = 0
        for tag, p, started in list(self.procs):
            if p.poll() is not None and time.time() - started > 30:
                self.procs.remove([tag, p, started])
                self.spawn(tag)
                n += 1
        return n

    def stop(self):
        self.off.set()
        for _, p, _ in self.procs:
            try:
                p.terminate()
            except Exception:
                pass
        for f in (self.f_gpu, self.f_host, self.f_pcie):
            try:
                f.flush()
            except Exception:
                pass


def summarize(tele, t0, t1):
    """Power, energy, temperature, clocks, CPU, memory and PCIe traffic of the request window [t0, t1]."""
    g, h, p = tele.slice(t0, t1)
    out = {"power_avg": 0.0, "power_max": 0.0, "energy_j": 0.0, "temp_start": None, "temp_end": None,
           "temp_max": 0.0, "util_avg": 0.0, "sm_clk_avg": 0.0, "mem_clk_avg": 0.0, "vram_max_mib": 0.0,
           "fan_avg": 0.0, "gpu_samples": len(g), "temp_extra_max": None, "cpu_busy_avg": 0.0, "ct_cpu_avg": 0.0, "mem_avail_min_kb": 0,
           "ct_mem_max_kb": 0, "swap_in_kb": 0, "swap_out_kb": 0, "pcie_rx_mb": 0.0, "pcie_tx_mb": 0.0,
           "pcie_samples": len(p), "idle_power_w": 0.0}
    if len(g) >= 2:
        e = 0.0
        for a, b in zip(g, g[1:]):
            e += 0.5 * (a[1] + b[1]) * (b[0] - a[0])
        out.update(power_avg=sum(r[1] for r in g) / len(g), power_max=max(r[1] for r in g), energy_j=e,
                   temp_start=g[0][2], temp_end=g[-1][2], temp_max=max(r[2] for r in g),
                   util_avg=sum(r[3] for r in g) / len(g), sm_clk_avg=sum(r[4] for r in g) / len(g),
                   mem_clk_avg=sum(r[5] for r in g) / len(g), vram_max_mib=max(r[6] for r in g),
                   fan_avg=sum(r[7] for r in g) / len(g))
        if max(len(r) for r in g) > 8:               # the extra temperature sensor (Hotspot / Memory Junction)
            ex = [r[8] for r in g if len(r) > 8 and r[8] > 0]
            out["temp_extra_max"] = max(ex) if ex else None
    gi, _, _ = tele.slice(t0 - 15.0, t0 - 2.0)            # idle before the request (after the cooldown)
    if gi:
        pw = sorted(r[1] for r in gi)
        out["idle_power_w"] = pw[len(pw) // 2]
        if out["temp_start"] is None:
            out["temp_start"] = gi[-1][2]
    if h:
        out.update(cpu_busy_avg=sum(r[1] for r in h) / len(h), ct_cpu_avg=sum(r[2] for r in h) / len(h),
                   mem_avail_min_kb=min(r[3] for r in h), ct_mem_max_kb=max(r[4] for r in h),
                   swap_in_kb=h[-1][5] - h[0][5], swap_out_kb=h[-1][6] - h[0][6])
    if p:
        out.update(pcie_rx_mb=sum(r[1] for r in p), pcie_tx_mb=sum(r[2] for r in p))
    out["energy_net_j"] = max(0.0, out["energy_j"] - out["idle_power_w"] * max(t1 - t0, 0.0))
    return out


# ----------------------------------------------------------------------------- engine
R_SLOT = re.compile(r"^\[(\w+)\] slot (\d+) prompt (\d+) \(cached (\d+)(?: from (\S+))?, prefill (\d+) tok/s\) "
                    r"\| gen (\d+) @ ([\d.]+) tok/s \| (\S+)(.*)$")
R_PE = re.compile(r"^\[stats\] prompt eval time =\s*([\d.]+) ms /\s*(\d+) tokens \(\s*([\d.]+) ms per token, "
                  r"\s*([\d.]+) tokens per second\)")
R_EV = re.compile(r"^\[stats\]\s+eval time =\s*([\d.]+) ms /\s*(\d+) tokens \(\s*([\d.]+) ms per token, "
                  r"\s*([\d.]+) tokens per second\)")
R_SD = re.compile(r"^\[stats\] SpecDecoding metrics: Mean acceptance length: ([\d.]+), Accepted throughput: "
                  r"([\d.]+) tokens/s, Drafted throughput: ([\d.]+) tokens/s, Accepted: (\d+) tokens, Drafted: "
                  r"(\d+) tokens, Avg Draft acceptance rate: ([\d.]+)% \(MTP (\d+)/(\d+), lookup (\d+)/(\d+), "
                  r"(\d+) steps\)")
# NB: the periodic "[qflash] expert cache:" INFO line ends with "..., 0 instantiate OOM, 0 eager" — a plain \bOOM\b
# matched it and every long-decode run looked like an error, hence the negative lookbehind.
R_ERR = re.compile(r"CUDA error|out of memory|(?<!instantiate )\bOOM\b|\[fatal\]|\[sched\] ERROR|engine error")


def parse_engine_log(path, offset, wait_s=20.0):
    """The server's own lines about the requests logged since <offset> (the formats are the same in 1.7.4 and 2.1.0)."""
    end = time.time() + wait_s
    while True:
        res = {"slot": None, "prefill": None, "eval": None, "spec": None, "errors": []}
        try:
            with open(path, "rb") as f:
                f.seek(offset)
                data = f.read()
        except OSError:
            data = b""
        for raw in data.decode("utf-8", "replace").splitlines():
            ln = raw.strip()
            m = R_SLOT.match(ln)
            if m:
                res["slot"] = {"kind": m.group(1), "prompt": int(m.group(3)), "cached": int(m.group(4)),
                               "src": m.group(5), "prefill_tps": float(m.group(6)), "gen": int(m.group(7)),
                               "decode_tps": float(m.group(8)), "finish": m.group(9)}
                continue
            m = R_PE.match(ln)
            if m:
                res["prefill"] = {"ms": float(m.group(1)), "n": int(m.group(2))}
                continue
            m = R_EV.match(ln)
            if m:
                res["eval"] = {"ms": float(m.group(1)), "n": int(m.group(2))}
                continue
            m = R_SD.match(ln)
            if m:
                res["spec"] = {"mean_accept": float(m.group(1)), "accept_rate": float(m.group(6)),
                               "mtp": [int(m.group(7)), int(m.group(8))], "lookup": [int(m.group(9)), int(m.group(10))],
                               "steps": int(m.group(11))}
                continue
            if R_ERR.search(ln):
                res["errors"].append(ln[:300])
        if (res["prefill"] and res["eval"]) or time.time() >= end:
            return res
        time.sleep(0.5)


def current_server():
    try:
        with open(RES + "/current-engine.json") as f:
            return json.load(f)
    except Exception:
        return {}


def server_running():
    return sh(["systemctl", "is-active", UNIT + ".service"], 15)[1].strip() == "active"


def gpu_pids():
    out = sh(["nvidia-smi", "-i", UUID, "--query-compute-apps=pid", "--format=csv,noheader,nounits"], 15)[1]
    return [x for x in out.split() if x.isdigit()]


def server_stop():
    if server_running():
        sh(["systemctl", "stop", UNIT + ".service"], 400)
    t0 = time.time()
    while time.time() - t0 < 180 and gpu_pids():
        time.sleep(2)
    if gpu_pids():
        raise Setup("the GPU still has processes after the engine stop: %s" % gpu_pids())


def server_start(eng, extra=None):
    """Engine <eng> with the production profile plus extra environment variables, ready to serve."""
    extra = extra or {}
    cur = current_server()
    if cur.get("engine") == eng and cur.get("extra") == extra and server_running() and models():
        return cur
    server_stop()
    sh(["systemctl", "reset-failed", UNIT + ".service"], 20)     # so systemd-run may reuse the transient unit name
    log("starting engine %s %s" % (eng, json.dumps(extra)))
    rc, out = sh(["systemd-run", "--quiet", "--collect", "--unit=" + UNIT, "--property=WorkingDirectory=" + LAB,
                  "--property=TimeoutStopSec=300", "bash", LAB + "/q4_engine.sh", "start", eng] +
                 [k if k.startswith("-") else "%s=%s" % (k, v) for k, v in sorted(extra.items())], 60)
    if rc != 0:
        raise Setup("systemd-run failed: rc=%d %s" % (rc, out[-400:]))
    t0 = time.time()
    while True:
        guard()
        if not server_running():
            raise Setup("engine unit is not active after the start (see results/engine-*.log)")
        m = models()
        if m:
            break
        if time.time() - t0 > 2400:
            sh(["systemctl", "stop", UNIT + ".service"], 300)
            raise Setup("engine %s not ready in 2400 s" % eng)
        time.sleep(2)
    cur = current_server()
    cur["load_s"] = round(time.time() - t0, 1)
    cur["limits"] = m
    append_jsonl("servers.jsonl", cur)
    log("engine %s ready in %.0f s: %s" % (eng, cur["load_s"], json.dumps(
        {k: m.get(k) for k in ("id", "max_model_len", "max_num_seqs", "kv_pool_tokens", "kv_cache")})))
    return cur


def stream_chat(msgs, max_tokens, tools=None, ignore_eos=True, abort=None, timeout=3600, extra_body=None):
    """One streaming chat completion with its client-side times. Returns (result, times)."""
    global MODEL_ID
    body = {"model": MODEL_ID, "messages": msgs, "stream": True, "temperature": 0, "top_p": 1,
            "max_tokens": max_tokens, "reasoning_effort": "xhigh"}
    if ignore_eos:
        body["ignore_eos"] = True                 # performance runs: exactly max_tokens generated tokens
    if tools:
        body["tools"] = tools
    if extra_body:
        body.update(extra_body)
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    t = {"t_send": time.time()}
    r = {"content": "", "reasoning": "", "tool_calls": [], "finish": None, "usage": None, "error": None,
         "status": None, "chunks": 0}
    conn = http.client.HTTPConnection(HOST, PORT, timeout=timeout)
    try:
        conn.request("POST", "/v1/chat/completions", body=data,
                     headers={"Content-Type": "application/json", "Content-Length": str(len(data))})
        resp = conn.getresponse()                  # response headers: the server has parsed and tokenized the prompt
        t["t_hdr"] = time.time()
        r["status"] = resp.status
        if resp.status != 200:
            r["error"] = "HTTP %d: %s" % (resp.status, resp.read(2000).decode("utf-8", "replace"))
        else:
            while True:
                if abort is not None and abort():
                    r["error"] = "aborted: GPU %.1f C" % ABORT_C
                    break
                line = resp.readline()             # SSE keep-alive comments are skipped
                if not line:
                    break
                now = time.time()
                if not line.startswith(b"data:"):
                    continue
                t.setdefault("t_first_data", now)  # the role chunk comes with the first token: TTFT
                payload = line[5:].strip()
                if payload == b"[DONE]":
                    break
                try:
                    d = json.loads(payload)
                except ValueError:
                    continue
                if "error" in d:
                    r["error"] = json.dumps(d["error"], ensure_ascii=False)[:500]
                    continue
                if d.get("usage"):
                    r["usage"] = d["usage"]
                for ch in d.get("choices") or []:
                    delta = ch.get("delta") or {}
                    for k in ("content", "reasoning_content"):
                        if delta.get(k):
                            r["content" if k == "content" else "reasoning"] += delta[k]
                            t.setdefault("t_first_text", now)
                    if delta.get("tool_calls"):
                        r["tool_calls"].extend(delta["tool_calls"])
                        t.setdefault("t_first_text", now)
                    if ch.get("finish_reason"):
                        r["finish"] = ch["finish_reason"]
                r["chunks"] += 1
                t["t_last"] = now
    except Exception as ex:
        r["error"] = "%s: %s" % (type(ex).__name__, ex)
    finally:
        conn.close()
    t.setdefault("t_done", time.time())
    return r, t


def fz(x):
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else 0.0


def fi(x):
    return int(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else -1


def cooldown(tele, strict):
    """Idle pause before a request. A measured run starts only on a cooled GPU: not hotter than COOL_TO, or after it
    stopped cooling for COOL_STABLE_S, or after COOL_MAX_S at most. A warm-up run only waits PAUSE_S, and never
    starts a GPU hotter than WAIT_C. Returns how the wait ended (kept in every run record)."""
    t0, drop, last = time.time(), time.time(), None
    temp = tele.temp()
    while True:
        guard(tele)
        temp = tele.temp()
        el = time.time() - t0
        if strict:
            if (temp is not None and temp <= COOL_TO) or (el > 20 and time.time() - drop >= COOL_STABLE_S) \
                    or el >= COOL_MAX_S:
                break
        elif el >= PAUSE_S and (temp is None or temp < WAIT_C):
            break
        if temp is not None and (last is None or temp < last - 0.2):
            drop = time.time()
        last = temp
        time.sleep(2)
    el = round(time.time() - t0, 1)
    if strict:
        how = "cool" if temp is not None and temp <= COOL_TO else ("stalled" if el < COOL_MAX_S else "max")
        time.sleep(SETTLE_S)                     # idle the same way before every measured request
    else:
        how = "pause"
    return {"mode": "strict" if strict else "pause", "how": how, "wait_s": el, "temp_at_start": temp}


def do_run(tele, ctx, variant, kind, sweep, pl, block=0, max_tokens=GEN, tag=None, extra_body=None,
           tools=None, ignore_eos=True, prompt=None, raw_msgs=None, nat=False, long_q=False, question=None):
    """One request through the engine that is currently running. The result line goes to results/runs.jsonl
    immediately, so an interrupted battery does not repeat finished work. kind: boot|settle|warm|measured|replay|
    quality|extra (only measured and replay are the numbers used for comparison).
    nat=True — natural completion (TZ opt round): measured/replay PASS only with finish=stop and at least
    MIN_GEN generated tokens; quality PASS only with finish=stop|tool_calls. long_q=True asks the long-form
    report instead of the short answer (used together with nat for the measured runs of the opt round)."""
    guard(tele)
    cur = current_server()
    vk = vkey(ctx, variant)
    if raw_msgs is not None:
        msgs, nrec, ndig = raw_msgs, None, None
    elif prompt is None:
        q = question if question is not None else (QUESTION_LONG if long_q else QUESTION)
        nrec, ndig = calibrate(ctx, variant, q)
        msgs = messages(build(vk, nrec, ndig, q))
    else:
        nrec = ndig = None
        msgs = messages(prompt)
    logp = cur.get("log")
    offset = os.path.getsize(logp) if logp and os.path.exists(logp) else 0
    # reuse (холодный прогон на 360K) тоже строго: с мягким пауз-стартом он стартовал горячим и упирался
    # в 70 °C на префилле (10.12, 15:27) — термальный стоп ТЗ должен ловить workload, а не протокол
    cool = cooldown(tele, kind in ("measured", "replay", "quality", "reuse"))
    tele.health()
    r, t = stream_chat(msgs, max_tokens, tools=tools, ignore_eos=ignore_eos, abort=lambda: tele.abort,
                       extra_body=extra_body)
    eng = parse_engine_log(logp, offset) if logp else {"slot": None, "prefill": None, "eval": None,
                                                       "spec": None, "errors": []}
    s = summarize(tele, t["t_send"], t["t_done"])
    u = r.get("usage") or {}
    pdet = u.get("prompt_tokens_details") or {}
    cdet = u.get("completion_tokens_details") or {}
    sl = eng.get("slot") or {}
    pe, ev = eng.get("prefill"), eng.get("eval")
    pt = u.get("prompt_tokens", sl.get("prompt"))
    pt = pt if pt is not None else -1
    cached = pdet.get("cached_tokens", sl.get("cached"))
    comp = u.get("completion_tokens", sl.get("gen"))
    prefill_n = pe["n"] if pe else max(pt - (fi(cached) if isinstance(cached, (int, float)) else 0), 0)
    prefill_s = pe["ms"] / 1000.0 if pe else fz(t.get("t_first_data", t["t_done"]) - t["t_send"])
    decode_s = ev["ms"] / 1000.0 if ev else max(fz(t["t_done"]) - fz(t.get("t_first_data", t["t_send"])), 0.0)
    t_send, t_done = t["t_send"], t["t_done"]
    ttft = fz(t.get("t_first_data", t_done)) - t_send
    if decode_s > 0 and comp is not None:
        decode_tps = fi(comp) / decode_s if comp > 0 else 0.0
    else:
        decode_tps = 0.0
    rec = {"key": rkey(sweep, pl, block, cur.get("engine"), ctx, kind, tag), "sweep": sweep, "pl": pl,
           "pl_read": PL_READ, "block": block, "engine": cur.get("engine"), "engine_extra": cur.get("extra"),
           "server": cur.get("started"), "ctx": ctx, "variant": variant, "nonce": nonce(vk), "kind": kind,
           "tag": tag, "ts": t_send, "ts_iso": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(t_send)),
           "nrec": nrec, "ndig": ndig, "max_tokens": max_tokens, "tools": bool(tools), "extra_body": extra_body,
           "status": r.get("status"), "error": r["error"], "finish": r["finish"], "finish_engine": sl.get("finish"),
           "cache_src": sl.get("src"), "chunks": r["chunks"], "prompt_tokens": pt, "cached_tokens": fi(cached),
           "prefill_n": prefill_n, "completion_tokens": comp, "reasoning_tokens": cdet.get("reasoning_tokens"),
           "ttft_s": ttft, "t_hdr_s": fz(t.get("t_hdr", t_send)) - t_send,
           "ttft_text_s": fz(t.get("t_first_text", t.get("t_first_data", t_done))) - t_send,
           "total_s": t_done - t_send, "prefill_s": prefill_s,
           "prefill_tps": (prefill_n / prefill_s) if prefill_s > 0 else 0.0, "decode_s": decode_s,
           "decode_tps": decode_tps, "decode_tps_log": sl.get("decode_tps"), "prefill_tps_log": sl.get("prefill_tps"),
           "engine_log_prefill_ms": pe and pe["ms"], "engine_log_eval_ms": ev and ev["ms"], "spec": eng.get("spec"),
           "engine_errors": eng["errors"] or None, "text_len": len(r["content"]), "reasoning_len": len(r["reasoning"]),
           "text_md5": hashlib.md5(r["content"].encode("utf-8")).hexdigest(),
           "reasoning_md5": hashlib.md5(r["reasoning"].encode("utf-8")).hexdigest(),
           "text": r["content"][:6000], "reasoning_head": r["reasoning"][:1200],
           "tool_calls": r["tool_calls"] or None, "quality": score(r["content"]) if kind == "quality" else None,
           "cooldown": cool}
    rec.update(s)
    ok = r["error"] is None and pt > 0 and fi(comp) > 0
    if kind in ("measured", "replay"):
        ok = ok and fi(cached) == 0 and pt == ctx
        if nat:
            ok = ok and r["finish"] == "stop" and fi(comp) >= MIN_GEN
        else:
            ok = ok and fi(comp) == max_tokens
        if not ok:
            log("VALIDITY %s: prompt %s (want %d), cached %s, completion %s (want %s, floor %d), finish %s, error %s"
                % (rec["key"], pt, ctx, cached, comp, ("natural stop" if nat else max_tokens), MIN_GEN,
                   r["finish"], r["error"]))
    elif kind == "quality" and nat:
        ok = ok and r["finish"] in ("stop", "tool_calls")
        if not ok:
            log("VALIDITY %s: quality wants a natural finish=stop|tool_calls, got %s (error %s)"
                % (rec["key"], r["finish"], r["error"]))
    rec["ok"] = ok
    if not ok and kind in ("measured", "replay", "quality"):
        FAILED.append(rec["key"])
    rec["j_per_ktok"] = round(rec["energy_net_j"] * 1000.0 / pt, 1) if pt > 0 and rec["energy_net_j"] > 0 else 0.0
    rec["tok_per_j"] = round(pt / rec["energy_net_j"], 1) if rec["energy_net_j"] > 0 else 0.0
    append_jsonl("runs.jsonl", rec)
    log(fmt_run(rec))
    set_status(sweep=sweep, pl=pl, engine=cur.get("engine"), last_key=rec["key"], last_ok=ok, ctx=ctx, kind=kind,
               runs=len(read_jsonl("runs.jsonl")), gpu_temp=tele.temp(), gpu_abort=tele.abort, pl_hw=PL_READ)
    guard(tele)
    return rec


# ----------------------------------------------------------------------------- batteries
def rkey(sweep, pl, block, eng, ctx, kind, tag=None):
    """Identity of a run slot in runs.jsonl: an interrupted battery resumes without repeating finished work."""
    return "%s|%s|%d|%s|%s|%s|%s" % (sweep, pl, block, eng, ctx, kind, tag or "-")


def done_keys(sweep=None):
    return set(r["key"] for r in read_jsonl("runs.jsonl")
               if r.get("ok") and r.get("key") and (sweep is None or r.get("sweep") == sweep))


def pl_check(pl):
    """The host script sets the Power Limit before calling the battery; another value means the stand is not ready."""
    got = pl_now()
    if got is None:
        raise Setup("cannot read the Power Limit of " + UUID)
    if abs(got - pl) > 1.0:
        raise Setup("Power Limit is %.0f W, the battery was started for %d W" % (got, pl))


def battery_ab(pl, tele, ctxs, blocks=4):
    """1.7.4 and 2.1.0 at the same Power Limit on the same tasks, ABAB. A block of an engine: load, boot warm-up,
    then per context a warm-up, a cold replay of the other engine's prompt (the same text, so the outputs are
    directly comparable and the prefill is cold because the restart drops the KV cache) and its own measured run.
    Blocks 3-4 repeat blocks 1-2 with the same variants: the repeated runs of the A/B comparison."""
    pl_check(pl)
    order = ("174", "210")
    for blk in range(1, blocks + 1):
        eng, other = order[(blk - 1) % 2], order[blk % 2]
        server_start(eng)
        done = done_keys("ab300")
        log("=== AB block %d: engine %s, replays the prompts of %s" % (blk, eng, other))
        do_run(tele, 8192, alloc(8192, "boot:" + eng), "boot", "ab300", pl, block=blk)
        for ctx in ctxs:
            ov = alloc(ctx, "meas:" + other)
            mv = alloc(ctx, "meas:" + eng)
            do_run(tele, ctx, alloc(ctx, "warm:%s:b%d" % (eng, blk)), "warm", "ab300", pl, block=blk)
            if rkey("ab300", pl, blk, eng, ctx, "replay") not in done:
                do_run(tele, ctx, ov, "replay", "ab300", pl, block=blk, tag="prompt-of-" + other)
            if rkey("ab300", pl, blk, eng, ctx, "measured") not in done:
                do_run(tele, ctx, mv, "measured", "ab300", pl, block=blk)


def battery_matrix(pl, tele, sweep, ctxs, eng="210", settle=True, warm=True):
    """One pass of the Power Limit matrix on engine 2.1.0, called once per Power Limit level: a settling warm-up
    after the level change, then per context a warm-up and one measured run with a cold cache. Pass 2 uses other
    variants (other prompts) and the opposite context order."""
    pl_check(pl)
    server_start(eng)
    done = done_keys(sweep)
    if settle:
        do_run(tele, 8192, alloc(8192, "settle:" + sweep), "settle", sweep, pl)
    for ctx in ctxs:
        # the prompt text must be unique per Power Limit: the engine is not restarted between levels and the
        # prefix cache would answer the whole prompt on the next level (prefill 0 tok/s, run invalid)
        vtag = "%s@%d" % (sweep, int(pl))
        if warm:                                   # warm=False is the two-hour regime: settle already idled the GPU
            do_run(tele, ctx, alloc(ctx, "warm:" + vtag), "warm", sweep, pl)
        if rkey(sweep, pl, 0, eng, ctx, "measured") not in done:
            do_run(tele, ctx, alloc(ctx, "meas:" + vtag), "measured", sweep, pl)


def battery_ab_fast(pl, tele, ctxs):
    """Быстрое A/B двухчасового режима: один и тот же промпт на 1.7.4 и 2.1.0, по одному измеряемому прогону на
    контекст. Перезапуск движка сбрасывает KV-кэш (в этом профиле --disk-cache выключен), поэтому prefill холоден
    у обеих версий, а валидность записи проверяется по cached_tokens == 0 и точному числу токенов. Пары для
    сравнения строятся по (ctx, variant); совпадение text_md5 — признак сохранения качества ответа."""
    pl_check(pl)
    for eng in ("174", "210"):
        server_start(eng)
        done = done_keys("abfast")
        log("=== A/B fast: engine %s at %.0f W" % (eng, pl))
        do_run(tele, 8192, alloc(8192, "settle:abfast"), "settle", "abfast", pl)
        for ctx in ctxs:
            v = alloc(ctx, "meas:abfast")
            if rkey("abfast", pl, 0, eng, ctx, "measured") not in done:
                do_run(tele, ctx, v, "measured", "abfast", pl)


def battery_ctl(pl, tele, ctxs, eng="210", reps=2, warm=True):
    """Control runs of the promising Power Limit levels: the same procedure as the matrix, repeated reps times, so
    the 2 % / 5 % verdict does not rest on a single request."""
    pl_check(pl)
    server_start(eng)
    done = done_keys("ctl")
    do_run(tele, 8192, alloc(8192, "settle:ctl"), "settle", "ctl", pl)
    for rep in range(1, reps + 1):
        for ctx in ctxs:
            vtag = "ctl@%d:r%d" % (int(pl), rep)   # unique per level and repeat: the prefix cache never answers these
            if warm:
                do_run(tele, ctx, alloc(ctx, "warm:" + vtag), "warm", "ctl", pl, block=rep)
            if rkey("ctl", pl, rep, eng, ctx, "measured") not in done:
                do_run(tele, ctx, alloc(ctx, "meas:" + vtag), "measured", "ctl", pl, block=rep)


PROG_TASK = ("Напиши на Python 3 функцию top_incidents(rows, n): rows — список словарей с ключами id, node, count. "
             "Верни n идентификаторов с наибольшим count, при равенстве count — по возрастанию id. Кратко зафиксируй "
             "допущения и покажи один пример вызова с ожидаемым выводом. Только код с комментариями.")
FC_TOOLS = [{"type": "function", "function": {
    "name": "incident_lookup",
    "description": "Вернуть узел и статус инцидента по его номеру.",
    "parameters": {"type": "object",
                   "properties": {"incident": {"type": "string", "description": "Номер инцидента, например И-4471"},
                                  "with_status": {"type": "boolean", "description": "Включить статус"}},
                   "required": ["incident"]}}}]
FC_TASK = ("Инцидент И-4471 нужно передать в работу, статус обязателен. Вызови для него инструмент "
           "incident_lookup и больше ничего не добавляй.")
RU_TASK = ("Дежурный инженер видит рост задержки ответов на 20 % после включения кэша сеансов. Кратко: два "
           "правдоподобных объяснения и по одной проверке для каждого. Только русским текстом.")
LOGIC_TASK = ("В очереди пять заявок. Первая обрабатывается 3 минуты, каждая следующая на минуту дольше. Сколько "
              "минут займёт обработка всех пяти заявок? Ответ — только число.")
SMOKE_TASKS = (("ru", {"system": "Ты — старший дежурный инженер. Отвечай по-русски.", "user": RU_TASK}, 384, None),
               ("prog", {"system": "Ты — старший разработчик. Отвечай по-русски.", "user": PROG_TASK}, 1024, None),
               ("logic", {"system": "Ты — внимательный ассистент.", "user": LOGIC_TASK}, 256, None),
               ("fc", {"system": "Ты — ассистент дежурного инженера.", "user": FC_TASK}, 256, FC_TOOLS))


def vision_msgs(img=None):
    """The Vision task as raw messages (the image from Q4_IMAGE goes as a data URL), or None without an image."""
    img = img or os.environ.get("Q4_IMAGE", "")
    if not img or not os.path.exists(img):
        log("vision: Q4_IMAGE=%r is not a file — the check is skipped" % img)
        return None
    with open(img, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    mime = "image/png" if img.lower().endswith(".png") else "image/jpeg"
    log("vision: %s, %.1f MB base64" % (img, len(b64) / 1e6))
    return [{"role": "system", "content": "Ты — дежурный инженер. Отвечай по-русски, кратко."},
            {"role": "user", "content": [
                {"type": "text", "text": "Что изображено? Перечисли детали, полезные дежурному инженеру."},
                {"type": "image_url", "image_url": {"url": "data:%s;base64,%s" % (mime, b64)}}]}]


def quality_runs(tele, pl, sweep, eng):
    """Quality tasks of one engine: the archive extraction at 32K and 128K (long context, needles between
    look-alikes), a Russian technical answer, programming, logical reasoning, Function Calling, Vision."""
    for tag, ctx in (("ru32k", 32768), ("ru128k", 131072)):
        v = alloc(ctx, "qual:" + tag + ":" + sweep)
        if rkey(sweep, pl, 0, eng, ctx, "quality", tag) not in done_keys(sweep):
            do_run(tele, ctx, v, "quality", sweep, pl, max_tokens=1024, tag=tag)
    for tag, prompt, mt, tools in SMOKE_TASKS:
        if rkey(sweep, pl, 0, eng, 0, "quality", tag) not in done_keys(sweep):
            do_run(tele, 0, "q-" + tag, "quality", sweep, pl, max_tokens=mt, tag=tag, prompt=prompt, tools=tools,
                   ignore_eos=False)
    um = vision_msgs()
    if um is not None:
        for tag in ("image1", "image2"):        # the image is encoded, then the answer after it, then the cached path
            if rkey(sweep, pl, 0, eng, 0, "quality", tag) not in done_keys(sweep):
                do_run(tele, 0, "vision", "quality", sweep, pl, tag=tag, raw_msgs=um, max_tokens=512, ignore_eos=False)
    img2 = os.environ.get("Q4_IMAGE2", "")              # the second test image (a photo), "" disables the check
    um2 = vision_msgs(img2) if img2 else None
    if um2 is not None and rkey(sweep, pl, 0, eng, 0, "quality", "photo") not in done_keys(sweep):
        do_run(tele, 0, "vision", "quality", sweep, pl, tag="photo", raw_msgs=um2, max_tokens=512, ignore_eos=False)


def battery_quality(pl, tele, engines=("174", "210")):
    """The same quality tasks on both engines (long context, Russian, programming, logic, Function Calling,
    Vision). Both engines answer the identical tasks, so a difference in quality is visible directly."""
    for eng in engines:
        server_start(eng)
        log("=== quality: engine %s" % eng)
        do_run(tele, 8192, alloc(8192, "boot:" + eng), "boot", "qual", pl)
        quality_runs(tele, pl, "qual", eng)


# ----------------------------------------------------------------------------- optimization round (TZ 10.12, evening shift)
def opt_quality(tele, pl, sweep, eng="210"):
    """Quality battery of the optimization round with natural completion (finish=stop|tool_calls) and
    max_tokens >= 2048 everywhere. Identical texts across variants: the 360K archive slot and the fixed q-*
    variants are shared, only the sweep differs; the engine restart between variants resets the prefix cache."""
    ctx = OPT_CTX
    # ru360k — КРАТКИЙ ответ (иглы+пояснение) поверх 360K-архива, потолок 4096 токенов. Длинный отчёт
    # здесь не проходил термальный стоп: 360K-префилл + длинный decode при 300 Вт насыщают карту ровно
    # к 70 °C (попытки 1200-1800 и 600-900 слов прервались на 70.03/70.06 °C, 10.12, 15:44/15:53).
    # Длинный русский отчёт на 360K с finish=stop доказан тремя измерительными прогонами — качество
    # длинной формы оценивается по их сохранённым текстам, а ru360k даёт быстрый (<2 мин) контроль
    # игл и русского текста поверх большого архива на холодном кэше.
    v = alloc(ctx, "qual:opt360d")
    if rkey(sweep, pl, 0, eng, ctx, "quality", "ru360k") not in done_keys(sweep):
        # ignore_eos=False обязателен: без него генерация добивается до потолка и finish=length
        # гарантирован конструкцией (первая же проверка 10.12, 16:00 это и показала)
        do_run(tele, ctx, v, "quality", sweep, pl, max_tokens=4096, tag="ru360k", nat=True, ignore_eos=False)
    for tag, prompt, mt, tools in (("ru", SMOKE_TASKS[0][1], 2048, None),
                                   ("prog", SMOKE_TASKS[1][1], 4096, None),
                                   ("logic", SMOKE_TASKS[2][1], 1024, None),
                                   ("fc", SMOKE_TASKS[3][1], 1024, FC_TOOLS)):
        if rkey(sweep, pl, 0, eng, 0, "quality", tag) not in done_keys(sweep):
            do_run(tele, 0, "q-" + tag, "quality", sweep, pl, max_tokens=mt, tag=tag, prompt=prompt,
                   tools=tools, ignore_eos=False, nat=True)
    um = vision_msgs()
    if um is not None:
        for tag in ("image1", "image2"):        # image, then the same again: the cached path is visible too
            if rkey(sweep, pl, 0, eng, 0, "quality", tag) not in done_keys(sweep):
                do_run(tele, 0, "vision", "quality", sweep, pl, tag=tag, raw_msgs=um, max_tokens=2048,
                       ignore_eos=False, nat=True)
    img2 = os.environ.get("Q4_IMAGE2", "")              # the second test image (a photo), "" disables the check
    um2 = vision_msgs(img2) if img2 else None
    if um2 is not None and rkey(sweep, pl, 0, eng, 0, "quality", "photo") not in done_keys(sweep):
        do_run(tele, 0, "vision", "quality", sweep, pl, tag="photo", raw_msgs=um2, max_tokens=2048,
               ignore_eos=False, nat=True)


def battery_opt(pl, tele, variant, reps=3, ctx=OPT_CTX, with_quality=True):
    """The optimization round (TZ): A stock 2.1.0, B FLASH_DFLASH=0 (MTP-only), C FLASH_DYN_SLOTS=0.
    Strictly one change at a time: each variant gets its own engine start (restart resets KV/prefix caches).
    RAM hygiene (OPT_HYGIENE) is common to all variants — it is not a performance knob, only host safety.
    Per variant: settle, reps cold measurements with natural completion at OPT_CTX (unique prefix per repeat,
    identical texts across variants), the separate reuse test (cold/again1/again2 on one prompt) and quality."""
    if variant not in OPT_VARIANTS:
        raise Setup("unknown opt variant %r (want a|b|c)" % variant)
    pl_check(pl)
    sweep = "opt" + variant
    env = dict(OPT_HYGIENE)
    env.update(OPT_VARIANTS[variant])
    server_stop()                          # каждый вариант — свежий движок: холодный prefix-кэш даже при
    server_start("210", env)               # возобновлении батареи после сбоя (баг №5: промпт живёт в кэше)
    done = done_keys(sweep)
    log("=== opt %s: env %s at %.0f W, ctx %d, reps %d" % (variant, json.dumps(env), pl, ctx, reps))
    do_run(tele, 8192, alloc(8192, "settle:opt"), "settle", sweep, pl)
    for rep in range(1, reps + 1):
        # meas:opt3 — единая свежая серия слотов для A/B/C: в opt2 вариант A использовал nonce 003-005
        # (первые два сожжены промптом v1), а B/C — 001-003, т.е. тексты различались; opt3 гарантирует
        # идентичные промпты всем вариантам и единый термальный протокол (обдув 90 %, стоп 75 °C, 10.12)
        v = alloc(ctx, "meas:opt3:r%d" % rep)           # same text across variants, unique between repeats
        # opt3-серия живёт в блоках 101-103: rkey не содержит имени слота, и ok-записи старой серии
        # opt2 с теми же номерами rep глушили пере-замер (A при старте 17:17 прошёл «вхолостую», rc=0)
        blk = 100 + rep
        if rkey(sweep, pl, blk, "210", ctx, "measured") not in done:
            do_run(tele, ctx, v, "measured", sweep, pl, block=blk, max_tokens=OPT_GEN, nat=True,
                   long_q=True, ignore_eos=False)
    v = alloc(ctx, "reuse:opt2")
    for tag in ("cold", "again1", "again2"):
        if rkey(sweep, pl, 0, "210", ctx, "reuse", tag) not in done:
            do_run(tele, ctx, v, "reuse", sweep, pl, tag=tag, max_tokens=OPT_GEN, nat=True,
                   long_q=True, ignore_eos=False)
    if with_quality:
        opt_quality(tele, pl, sweep)


def battery_soak(pl, tele, minutes=60, ctx=OPT_CTX, variant="a"):
    """The 60-minute stability test of the winning configuration: back-to-back traffic, no cooling pauses —
    short 8K tasks (forced 256 tokens) with a cold long 360K task every tenth request. The guard stops the
    series at the thermal limit; a summary record is written at the end."""
    pl_check(pl)
    env = dict(OPT_HYGIENE)
    env.update(OPT_VARIANTS.get(variant, {}))
    server_start("210", env)
    t_end = time.time() + minutes * 60.0
    n = 0
    ok_n = 0
    bad = []
    while time.time() < t_end:
        n += 1
        if n % 10 == 0:
            v = alloc(ctx, "soak:L%d" % (n // 10))
            r = do_run(tele, ctx, v, "soak", "soak", pl, max_tokens=512, tag="L%d" % (n // 10))
        else:
            v = alloc(8192, "soak:S%d" % n)
            r = do_run(tele, 8192, v, "soak", "soak", pl, max_tokens=256, tag="S%d" % n)
        ok_n += 1 if r.get("ok") else 0
        if (r.get("status") or 0) != 200:
            bad.append(r["key"])
    rec = {"sweep": "soak", "kind": "summary", "variant": variant, "pl": pl, "minutes": minutes,
           "requests": n, "ok_requests": ok_n, "bad": bad or None,
           "ts_iso": time.strftime("%Y-%m-%dT%H:%M:%S")}
    append_jsonl("runs.jsonl", rec)
    log("SOAK done: %d requests, %d ok, %d non-200" % (n, ok_n, len(bad)))


# ----------------------------------------------------------------------------- extra checks (after the main matrix)
AGENT_TURNS = ["Проверь в архиве запись с кодом K-4417: узел и статус. Кратко.",
               "Сколько записей относится к узлу kvm-23? Кратко.",
               "Какой симптом встречается в архиве чаще: сброс соединений или рост задержки ответов? Кратко.",
               "Назови службу-владельца инцидента И-8269. Кратко.",
               "Что было сделано по записи с паролем ротации О-19? Кратко.",
               "Составь короткий итог архива для следующей смены. Не более трёх предложений."]


def do_parallel(tele, ctx, k, pl, sweep="par"):
    """k concurrent requests with their own prompts. The profile has FLASH_MAX_SEQS=1, so the engine may queue
    them: wall time and aggregate throughput say more than a per-request number. One record per request plus a
    summary record; FLASH_DYN_SLOTS is compared by running this twice with a different engine environment."""
    guard(tele)
    cur = current_server()
    logp = cur.get("log")
    offset = os.path.getsize(logp) if logp and os.path.exists(logp) else 0
    prompts = []
    for i in range(k):
        v = alloc(ctx, "par%d:%s" % (k, sweep))
        nrec, ndig = calibrate(ctx, v)
        prompts.append((v, messages(build(vkey(ctx, v), nrec, ndig))))
    cool = cooldown(tele, True)
    tele.health()
    out = {}

    def worker(i, v, m):
        r, t = stream_chat(m, GEN, abort=lambda: tele.abort)
        out[i] = (v, r, t)

    ths = [threading.Thread(target=worker, args=(i, v, m)) for i, (v, m) in enumerate(prompts)]
    t0 = time.time()
    for th in ths:
        th.start()
    for th in ths:
        th.join()
    wall = time.time() - t0
    eng = parse_engine_log(logp, offset, wait_s=30.0) if logp else {}
    tot_tok, ok_n = 0, 0
    for i in sorted(out):
        v, r, t = out[i]
        u = r.get("usage") or {}
        pt, comp = u.get("prompt_tokens", -1), u.get("completion_tokens", -1)
        s = summarize(tele, t["t_send"], t["t_done"])
        rec = {"key": rkey(sweep, pl, 0, cur.get("engine"), ctx, "extra", "par%d-%d" % (k, i)), "sweep": sweep,
               "pl": pl, "pl_read": PL_READ, "block": 0, "engine": cur.get("engine"), "engine_extra": cur.get("extra"),
               "ctx": ctx, "variant": v, "kind": "extra", "tag": "par%d-%d" % (k, i), "parallel": k,
               "ts": t["t_send"], "status": r.get("status"), "error": r["error"], "finish": r["finish"],
               "prompt_tokens": pt, "completion_tokens": comp, "chunks": r["chunks"],
               "cached_tokens": fi((u.get("prompt_tokens_details") or {}).get("cached_tokens")),
               "ttft_s": fz(t.get("t_first_data", t["t_done"])) - t["t_send"], "total_s": t["t_done"] - t["t_send"],
               "text_len": len(r["content"]),
               "text_md5": hashlib.md5(r["content"].encode("utf-8")).hexdigest(), "cooldown": cool}
        rec["prefill_s"] = rec["ttft_s"]
        rec["prefill_tps"] = 0.0
        rec["decode_tps"] = fi(comp) / max(rec["total_s"] - rec["ttft_s"], 1e-6) if fi(comp) > 0 else 0.0
        rec.update(s)
        rec["ok"] = r["error"] is None and fi(comp) > 0
        append_jsonl("runs.jsonl", rec)
        log(fmt_run(rec))
        tot_tok += max(fi(comp), 0)
        ok_n += 1 if rec["ok"] else 0
    agg = {"key": rkey(sweep, pl, 0, cur.get("engine"), ctx, "summary", "par%d" % k), "sweep": sweep, "pl": pl,
           "pl_read": PL_READ, "engine": cur.get("engine"), "engine_extra": cur.get("extra"), "ctx": ctx,
           "kind": "summary", "tag": "par%d" % k, "parallel": k, "requests": len(out), "ok_requests": ok_n,
           "wall_s": round(wall, 2), "generated_tokens": tot_tok,
           "agg_tps": round(tot_tok / wall, 2) if wall > 0 else 0.0, "engine_errors": (eng or {}).get("errors"),
           "cooldown": cool}
    agg.update(summarize(tele, t0, time.time()))
    agg["ok"] = ok_n == k
    append_jsonl("runs.jsonl", agg)
    log("%s pl=%s %s ctx=%s PAR %d: wall %.1f s, %d gen tokens, %s tok/s aggregate, ok %d/%d"
        % (sweep, pl, cur.get("engine"), ctx, k, wall, tot_tok, agg["agg_tps"], ok_n, k))
    guard(tele)
    return agg


def battery_extra(pl, tele, which="all", ctxs=(32768, 131072, 262144)):
    """The new 2.1.0 mechanisms, after the main matrix and at the Power Limit given (300 W by default)."""
    names = (["dynslots", "reuse", "agent", "parallel", "vision"] if which == "all" else which.split(","))
    for name in names:
        if name == "dynslots":
            for val in ("0", "1"):
                server_start("210", {"FLASH_DYN_SLOTS": val})
                sweep = "dyn" + val
                done = done_keys(sweep)
                do_run(tele, 8192, alloc(8192, "settle:" + sweep), "settle", sweep, pl)
                for ctx in ctxs:                       # the same variants under both values: identical prompts
                    do_run(tele, ctx, alloc(ctx, "warm:" + sweep), "warm", sweep, pl)
                    if rkey(sweep, pl, 0, "210", ctx, "measured") not in done:
                        do_run(tele, ctx, alloc(ctx, "meas:dyn"), "measured", sweep, pl)
        elif name == "chunk":
            # A/B of the idle prefill chunk on cold long prompts: bigger chunks = less scheduling overhead.
            # FLASH_MAX_SEQS=1 in this profile, so the idle path is the one the prefill really takes.
            for flags in ({}, {"--prefill-chunk-idle=16384": ""}):
                server_start("210", flags)
                sweep = "chunkidle" + ("16k" if flags else "def")
                done = done_keys(sweep)
                do_run(tele, 8192, alloc(8192, "settle:" + sweep), "settle", sweep, pl)
                for ctx in ctxs:
                    do_run(tele, ctx, alloc(ctx, "warm:" + sweep), "warm", sweep, pl)
                    if rkey(sweep, pl, 0, "210", ctx, "measured") not in done:
                        do_run(tele, ctx, alloc(ctx, "meas:chunk"), "measured", sweep, pl)
        elif name == "reuse":
            server_start("210")
            for ctx in ctxs:                           # the same prompt again: KV cache reuse (prefix hit)
                v = alloc(ctx, "meas:matrix1")
                for tag in ("cold", "again1", "again2"):
                    do_run(tele, ctx, v, "reuse", "reuse", pl, tag=tag)
        elif name == "agent":
            server_start("210")
            base = 32768
            v = alloc(base, "agent:base")
            nrec, ndig = calibrate(base, v)
            msgs = messages(build(vkey(base, v), nrec, ndig))
            for i, turn in enumerate(AGENT_TURNS, 1):   # a growing agent conversation
                r = do_run(tele, base, v, "extra", "agent", pl, tag="turn%d" % i, raw_msgs=list(msgs))
                msgs = msgs + [{"role": "assistant", "content": (r["text"] or "Принято.")[:400]},
                               {"role": "user", "content": turn}]
        elif name == "parallel":
            server_start("210")
            for ctx in (32768, 131072):
                for k in (1, 2, 4):
                    do_parallel(tele, ctx, k, pl)
            server_start("210", {"FLASH_DYN_SLOTS": "1"})
            for ctx in (32768, 131072):
                for k in (2, 4):
                    do_parallel(tele, ctx, k, pl, sweep="par-dyn1")
        elif name == "vision":
            server_start("210")
            um = vision_msgs()
            if um is None:
                continue
            for tag in ("image1", "image2"):
                do_run(tele, 0, "vision", "extra", "vision", pl, tag=tag, raw_msgs=um, max_tokens=512,
                       ignore_eos=False)
        else:
            raise Setup("unknown extra check " + name)


# ----------------------------------------------------------------------------- audit
def audit(deep=False):
    """Stage 1: the facts of the stand as they are now — the GPU identified by UUID, the toolchain, disk, memory,
    mounts, the model files, both engine trees. Raw evidence goes to results/audit-raw-<ts>.txt, the structured
    part to results/audit-<ts>.json. Nothing here changes the machine."""
    ts = time.strftime("%Y%m%d-%H%M%S")
    raw = []

    def grab(label, cmd, timeout=120):
        rc, out = sh(cmd, timeout)
        raw.append("### %s\n$ %s\n[rc=%d]\n%s" % (label, " ".join(cmd), rc, out))
        return out.strip()

    env = {}
    for line in grab("Q4 env", ["bash", "-c", ". /root/q4lab/env.sh >/dev/null 2>&1; env | grep '^Q4_' || true"
                                ]).splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            env[k] = v
    # NB: "enforced-power.limit" и "temperature.hotspot"/"temperature.memory" этот драйвер на RTX 3090
    # не отдаёт, а один неподдерживаемый field обрывает весь запрос nvidia-smi — поэтому их здесь нет.
    fields = ("name,uuid,serial,pci.bus_id,vbios_version,driver_version,compute_cap,memory.total,memory.used,"
              "power.limit,power.default_limit,power.min_limit,power.max_limit,clocks.max.sm,"
              "clocks.max.mem,pstate,temperature.gpu,fan.speed,utilization.gpu")
    out = grab("3090 by UUID", ["nvidia-smi", "-i", UUID, "--query-gpu=" + fields, "--format=csv,noheader"])
    vals = [x.strip() for x in out.split(",")]
    gpu = dict(zip(fields.split(","), vals)) if len(vals) == len(fields.split(",")) else {"raw": out}
    a = {"ts": ts, "uuid_expected": UUID, "gpu_match": gpu.get("uuid") == UUID, "gpu_by_uuid": gpu,
         "gpus_visible_here": grab("all GPUs visible in this container",
                                  ["nvidia-smi", "--query-gpu=index,uuid,name,pci.bus_id,memory.total,power.limit",
                                   "--format=csv,noheader"]),
         "nvcc": grab("nvcc", ["bash", "-c", "nvcc --version 2>&1 | tail -2"]),
         "gcc": grab("gcc", ["gcc", "--version"]), "cmake": grab("cmake", ["cmake", "--version"]),
         "ninja": grab("ninja", ["ninja", "--version"]), "python": grab("python", ["python3", "-V"]),
         "cuda_libs": grab("CUDA runtime libraries",
                           ["bash", "-c", "ldconfig -p | grep -E 'libcuda\\.so|libcudart' | head -20"]),
         "df": grab("disk free", ["df", "-h", "/root", "/mnt/models-store", "/mnt/models-rw"]),
         "free": grab("memory", ["free", "-m"]),
         "cgroup": grab("cgroup limits", ["bash", "-c",
                         "for f in cpu.max memory.max memory.current memory.max.swappiness; do "
                         "echo \"== $f\"; cat /sys/fs/cgroup/$f 2>&1; done"]),
         "mounts": grab("mounts", ["bash", "-c",
                        "for m in / /mnt/models-store /mnt/local-llm /opt/nvidia-host /mnt/models-rw; do "
                        "echo \"== $m\"; findmnt -no TARGET,SOURCE,FOPTIONS \"$m\" 2>&1; done"]),
         "uname": grab("uname", ["uname", "-a"]),
         "units": grab("engine units", ["bash", "-c",
                       "systemctl is-active %s.service 2>&1; systemctl list-units --all --no-legend '*q4*' 2>&1 "
                       "| head -10" % UNIT]),
         "nvidia_power_clock": grab("nvidia-smi -q POWER,CLOCK,TEMPERATURE",
                                    ["nvidia-smi", "-i", UUID, "-q", "-d", "POWER,CLOCK,TEMPERATURE"]),
         "pl_now": pl_now()}
    model = env.get("Q4_MODEL", "/mnt/models-store/qengine-akf")
    a["model"] = {"path": model, "exists": os.path.isdir(model),
                  "files": grab("model file count", ["bash", "-c", "find '%s' -type f 2>/dev/null | wc -l" % model]),
                  "bytes": grab("model bytes", ["bash", "-c", "du -sb '%s' 2>/dev/null | cut -f1" % model]),
                  "sha_small": grab("model metadata sha256",
                                    ["bash", "-c", "cd '%s' 2>/dev/null && sha256sum *.json *.txt 2>/dev/null "
                                     "| head -20" % model])}
    if deep:
        a["model"]["sha_all"] = grab("model sha256 of every file",
                                     ["bash", "-c", "cd '%s' 2>/dev/null && sha256sum * 2>/dev/null | sha256sum" % model],
                                     7200)
    for tag in ("174", "210"):
        d = env.get("Q4_DIR_" + tag, "")
        info = {"dir": d, "exists": bool(d) and os.path.isdir(d)}
        if info["exists"]:
            info["git"] = grab("engine %s git" % tag, ["bash", "-c",
                                  "cd '%s' && git rev-parse HEAD && git describe --tags 2>&1; "
                                  "echo -n 'dirty lines: '; git status --porcelain | wc -l" % d])
            info["libs"] = grab("engine %s libraries" % tag, ["bash", "-c",
                                  "cd '%s' && find . -name 'libq*.so*' -type f 2>/dev/null | head -20 "
                                  "| xargs -r sha256sum" % d])
            info["cmake"] = grab("engine %s build options" % tag, ["bash", "-c",
                                  "cd '%s' && grep -E '^(CMAKE_BUILD_TYPE|CMAKE_CUDA_ARCHITECTURES|"
                                  "CMAKE_CUDA_COMPILER|CMAKE_C_COMPILER|CMAKE_CXX_COMPILER|CMAKE_INSTALL_PREFIX):' "
                                  "build/CMakeCache.txt 2>&1 | head -20" % d])
        a["engine_" + tag] = info
    if models():
        a["served"] = models()
    os.makedirs(RES, exist_ok=True)
    with open("%s/audit-%s.json" % (RES, ts), "w") as f:
        json.dump(a, f, ensure_ascii=False, indent=1)
    with open("%s/audit-raw-%s.txt" % (RES, ts), "w") as f:
        f.write("\n\n".join(raw) + "\n")
    print("GPU by UUID %s: %s" % (UUID, json.dumps(gpu, ensure_ascii=False)))
    print("GPUs visible in the container:\n%s" % a["gpus_visible_here"])
    print("Power Limit now: %s W; unit %s: %s" % (a["pl_now"], UNIT, a["units"].splitlines()[0] if a["units"] else "?"))
    print("wrote %s/audit-%s.json and %s/audit-raw-%s.txt" % (RES, ts, RES, ts))
    return 0 if a["gpu_match"] else 1


def smoke(eng):
    """First live check of an engine: it serves, the served context is big enough, the token-count endpoint agrees
    with the chat usage, and one 32K measured run works end to end (cold prefill, telemetry, log parsing)."""
    global PL_READ
    PL_READ = pl_now()
    log("smoke: engine %s, Power Limit %s W" % (eng, PL_READ))
    server_start(eng)
    m = models()
    log("smoke: served %s, max_model_len=%s, max_num_seqs=%s"
        % (m.get("id"), m.get("max_model_len"), m.get("max_num_seqs")))
    if not m.get("max_model_len") or m["max_model_len"] < CTX[-1] + GEN + 64:
        raise Setup("the served context %s is too small for %d prompt + %d generated tokens"
                    % (m.get("max_model_len"), CTX[-1], GEN))
    tele = Tele("smoke-%s" % eng)
    try:
        v = alloc(4096, "smoke:count")
        nrec, ndig = calibrate(4096, v)
        msgs = messages(build(vkey(4096, v), nrec, ndig))
        c = count_tokens(msgs)
        r, t = stream_chat(msgs, 8, ignore_eos=True)
        u = r.get("usage") or {}
        cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens")
        log("smoke count check: count_tokens=%d, chat prompt_tokens=%s, cached_tokens=%s"
            % (c, u.get("prompt_tokens"), cached))
        if c != 4096 or u.get("prompt_tokens") != 4096:
            raise Setup("token counts disagree: calibrated 4096, count_tokens %d, chat %s" % (c, u.get("prompt_tokens")))
        if cached:
            log("smoke note: the count request left %s cached tokens (prefix cache is on)" % cached)
        if r["error"]:
            raise Setup("chat request failed: %s" % r["error"])
        quality_runs(tele, PL_READ or 0, "smoke", eng)
        do_run(tele, 32768, alloc(32768, "smoke:warm"), "warm", "smoke", PL_READ or 0)
        rec = do_run(tele, 32768, alloc(32768, "smoke:meas"), "measured", "smoke", PL_READ or 0)
        if not rec["ok"]:
            raise Setup("smoke measured run is not valid: error=%s prompt=%s cached=%s completion=%s"
                        % (rec["error"], rec["prompt_tokens"], rec["cached_tokens"], rec["completion_tokens"]))
        log("smoke ok with %s: prefill %.0f t/s, decode %.1f t/s, ttft %.2f s, %.0f W avg, %.0f J, GPU max %.0f C"
            % (eng, rec["prefill_tps"], rec["decode_tps"], rec["ttft_s"], rec["power_avg"], rec["energy_j"],
               rec["temp_max"]))
        bad = smoke_summary(eng)
        if bad:
            log("smoke: quality tasks with remarks: %s" % ", ".join(str(b) for b in bad))
    finally:
        tele.stop()
    return 0 if not bad else 1


def smoke_summary(eng):
    """What the quick quality tasks of stage 3 produced: Russian text, code, logic, a tool call, an image answer,
    CJK garbage and any engine error line. Returns the tags that need a look."""
    bad = []
    for r in read_jsonl("runs.jsonl"):
        if r.get("sweep") != "smoke" or r.get("kind") != "quality" or r.get("engine") != eng:
            continue
        q = r.get("quality") or {}
        flags = []
        if q.get("cjk"):
            flags.append("CJK")
        if r.get("tag") == "fc" and not r.get("tool_calls"):
            flags.append("no tool_calls")
        if r.get("error"):
            flags.append(str(r["error"])[:60])
        ee = [e for e in (r.get("engine_errors") or []) if "expert cache:" not in e]   # benign INFO line, older runs
        if ee:
            flags.append("engine:" + str(ee)[:80])
        log("smoke %-8s len=%s reasoning=%s %s | %s"
            % (r.get("tag"), r.get("text_len"), r.get("reasoning_len"), ",".join(flags) or "-",
               (r.get("text") or "").replace("\n", " ")[:120]))
        if flags:
            bad.append(r.get("tag"))
    return bad


# ----------------------------------------------------------------------------- self check
SSE_SAMPLE = [": keep-alive\n",
              'data: {"choices":[{"delta":{"role":"assistant","content":""}}]}\n',
              'data: {"choices":[{"delta":{"content":"При"}}]}\n',
              'data: {"choices":[{"delta":{"reasoning_content":"думаю"}}]}\n',
              'data: {"choices":[{"delta":{"content":"вет"},"finish_reason":"stop"}]}\n',
              'data: {"choices":[],"usage":{"prompt_tokens":11,"completion_tokens":3,'
              '"prompt_tokens_details":{"cached_tokens":0},"completion_tokens_details":{"reasoning_tokens":1}}}\n',
              "data: [DONE]\n"]


def selftest_sse():
    """stream_chat against a canned SSE stream served by a local one-shot HTTP server."""
    import http.server

    class H(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0) or 0))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for ln in SSE_SAMPLE:
                self.wfile.write(ln.encode("utf-8"))
                self.wfile.flush()

        def log_message(self, *args):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    global PORT
    old = PORT
    PORT = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    try:
        return stream_chat([{"role": "user", "content": "x"}], 3)
    finally:
        srv.shutdown()
        PORT = old


class FakeTele:
    """Telemetry of a synthetic two-second window, for the summarizer check."""

    def slice(self, t0, t1):
        if t0 < 90:
            return [(t0, 60.0, 35.0, 0, 210, 1215, 22000, 30)], [], []
        return ([(t0, 100.0, 40.0, 90, 1500, 9501, 23000, 55), (t0 + 1.0, 300.0, 45.0, 99, 1500, 9501, 23500, 60),
                 (t0 + 2.0, 200.0, 46.0, 95, 1500, 9501, 23600, 60)],
                [(t0, 50.0, 800.0, 100000, 200000, 10, 20), (t0 + 2.0, 70.0, 900.0, 90000, 210000, 15, 25)],
                [(t0, 100.0, 20.0), (t0 + 1.0, 200.0, 30.0)])


def selftest():
    """Checks of the stand's own logic: no server, no GPU, only the local files under results/."""
    fails, n = [], []

    def chk(name, got, want):
        n.append(name)
        if got == want:
            print("ok   %s" % name)
        else:
            print("FAIL %s: got %r, want %r" % (name, got, want))
            fails.append(name)

    p = build("32768:001", 300, 40)
    chk("build is deterministic", build("32768:001", 300, 40)["user"], p["user"])
    chk("another variant is another text", build("32768:002", 300, 40)["user"] != p["user"], True)
    chk("prompt has no CJK", bool(CJK.search(p["system"] + p["user"])), False)
    chk("both needles in the prompt", all(x[2] in p["user"] and x[3] in p["user"] for x in NEEDLES), True)
    chk("all distractors in the prompt", all(x[2] in p["user"] for x in DISTRACTORS), True)
    chk("nonce in the system message", nonce("32768:001") in p["system"], True)
    chk("session line is the second one", p["system"].splitlines()[1].startswith("Идентификатор сеанса: "), True)
    chk("record count in the archive", p["user"].count("Запись №") + p["user"].count("ОСОБАЯ ЗАПИСЬ"), 300)
    chk("digit line has ndig digits", len(p["user"].split("Контрольная строка реестра: ")[1].split("\n")[0]), 40)
    sc = score("Узел NU-7741, пароль СИГМА-КВАДРАТ-4831; узел NU-3186, пароль ВЕГА-ПРИЗМА-2077, статус О-71.")
    chk("score finds all five facts", sc["n_found"], 5)
    chk("score sees no look-alikes", sc["wrong"], [])
    chk("score flags CJK garbage", score("хорошо 好")["cjk"], True)
    chk("score flags a look-alike value", "NU-2210" in score("NU-2210")["wrong"], True)

    saved_plan, saved_cnt = dict(PLAN), globals()["count_tokens"]
    try:
        PLAN.clear()

        def fake(msgs):
            u = msgs[1]["content"]
            nrec = u.count("Запись №") + u.count("ОСОБАЯ ЗАПИСЬ")
            return 250 + 45 * nrec + len(u.split("Контрольная строка реестра: ")[1].split("\n")[0])

        globals()["count_tokens"] = fake
        for ctx in (4096, 32768, 360000):
            nrec, ndig = calibrate(ctx, "st")
            chk("calibrate fits %d tokens exactly" % ctx, fake(messages(build(vkey(ctx, "st"), nrec, ndig))), ctx)
    finally:
        globals()["count_tokens"] = saved_cnt
        PLAN.clear()
        PLAN.update(saved_plan)

    os.makedirs(RES, exist_ok=True)
    sample = ("[measured] slot 0 prompt 32768 (cached 0, prefill 8809 tok/s) | gen 256 @ 306.4 tok/s | stop\n"
              "[stats] SpecDecoding metrics: Mean acceptance length: 3.21, Accepted throughput: 99.80 tokens/s, "
              "Drafted throughput: 240.10 tokens/s, Accepted: 190 tokens, Drafted: 457 tokens, "
              "Avg Draft acceptance rate: 41.6% (MTP 190/457, lookup 0/0, 84 steps)\n"
              "[stats] prompt eval time =    4123.31 ms / 32768 tokens (    0.13 ms per token,  7947.55 tokens per "
              "second)\n"
              "[stats]        eval time =     835.20 ms /   256 tokens (    3.26 ms per token,   306.51 tokens per "
              "second)\n"
              "[warning] CUDA error 700 on slot 1\n")
    path = RES + "/selftest-engine.log"
    with open(path, "w") as f:
        f.write(sample)
    el = parse_engine_log(path, 0, wait_s=1.0)
    chk("slot line parsed", (el["slot"]["prompt"], el["slot"]["cached"], el["slot"]["finish"]), (32768, 0, "stop"))
    chk("prefill stats parsed", (el["prefill"]["ms"], el["prefill"]["n"]), (4123.31, 32768))
    chk("eval stats parsed", (el["eval"]["ms"], el["eval"]["n"]), (835.2, 256))
    chk("spec decoding parsed", (el["spec"]["mean_accept"], el["spec"]["steps"]), (3.21, 84))
    chk("engine error captured", len(el["errors"]), 1)
    chk("nothing after the offset", parse_engine_log(path, os.path.getsize(path), wait_s=0.6)["prefill"], None)
    with open(path, "w") as f:
        f.write("[cache] slot 0 prompt 32768 (cached 8192 from disk, prefill 9000 tok/s) "
                "| gen 10 @ 200.0 tok/s | length | stop trim ok\n")
    el = parse_engine_log(path, 0, wait_s=1.0)
    chk("cached prefix with a source parsed", (el["slot"]["cached"], el["slot"]["src"], el["slot"]["finish"]),
        (8192, "disk", "length"))

    s = summarize(FakeTele(), 100.0, 102.0)
    chk("summarize energy (trapezoid)", round(s["energy_j"], 3), 450.0)
    chk("summarize power average", round(s["power_avg"], 3), 200.0)
    chk("summarize power max", s["power_max"], 300.0)
    chk("summarize temperature", s["temp_max"], 46.0)
    chk("summarize idle power", s["idle_power_w"], 60.0)
    chk("summarize net energy", round(s["energy_net_j"], 3), 330.0)
    chk("summarize VRAM peak", s["vram_max_mib"], 23600.0)
    chk("summarize swap delta", s["swap_in_kb"], 5)
    chk("summarize PCIe traffic", round(s["pcie_rx_mb"], 1), 300.0)
    chk("summarize sample count", s["gpu_samples"], 3)

    saved = dict(PLAN)
    try:
        PLAN.clear()
        a1, a2 = alloc(32768, "meas:matrix1"), alloc(32768, "meas:matrix2")
        chk("alloc numbers variants per context", (a1.split("-")[0], a2.split("-")[0]), ("001", "002"))
        chk("alloc keeps a slot for a resume", alloc(32768, "meas:matrix1"), a1)
        chk("alloc salt differs per variant (cold prefix)", a1 != a2 and a1.split("-")[1] != a2.split("-")[1], True)
        chk("alloc is independent per context", alloc(65536, "meas:matrix1").split("-")[0], "001")
        chk("run key identifies the slot", rkey("matrix1", 300, 0, "210", 32768, "measured"),
            "matrix1|300|0|210|32768|measured|-")
        chk("run key keeps a tag", rkey("qual", 300, 0, "174", 0, "quality", "fc"), "qual|300|0|174|0|quality|fc")
    finally:
        PLAN.clear()
        PLAN.update(saved)

    demo = {"sweep": "dbg", "pl": 300, "engine": "210", "ctx": 32768, "kind": "measured", "variant": "001",
            "ok": True, "ttft_s": 2.5, "prefill_tps": 8000.0, "prefill_s": 4.1, "decode_tps": 300.0,
            "power_avg": 250.0, "power_max": 299.0, "energy_j": 1200.0, "temp_start": 45.0, "temp_max": 62.0,
            "cached_tokens": 0}
    chk("fmt_run renders a record", "ctx=32768" in fmt_run(demo) and "P 250 W" in fmt_run(demo), True)

    r, t = selftest_sse()
    chk("SSE content assembled", r["content"], "Привет")
    chk("SSE reasoning separated", r["reasoning"], "думаю")
    chk("SSE finish reason", r["finish"], "stop")
    chk("SSE usage taken", (r["usage"]["prompt_tokens"], r["usage"]["completion_tokens"]), (11, 3))
    chk("SSE keep-alive skipped", r["chunks"], 5)
    chk("SSE no error", r["error"], None)
    chk("SSE TTFT recorded", "t_first_data" in t and t["t_first_data"] >= t["t_send"], True)
    chk("SSE first text recorded", "t_first_text" in t, True)

    print("selftest: %d checks, %d failed" % (len(n), len(fails)))
    return 1 if fails else 0


def status():
    """Progress: what has been recorded, what the stand is doing now, the state of the engine and the GPU."""
    try:
        with open(RES + "/status.json") as f:
            st = json.load(f)
    except Exception:
        st = {}
    runs = read_jsonl("runs.jsonl")
    meas = [r for r in runs if r.get("kind") in ("measured", "replay") and r.get("ok")]
    print("status.json: %s" % json.dumps(st, ensure_ascii=False))
    print("runs: %d total, %d ok, %d measured/replay ok"
          % (len(runs), sum(1 for r in runs if r.get("ok")), len(meas)))
    by = {}
    for r in meas:
        by.setdefault("%s pl=%s %s" % (r.get("sweep"), r.get("pl"), r.get("engine")), []).append(r)
    for k in sorted(by):
        print("  %-32s %2d runs, contexts %s" % (k, len(by[k]), sorted(set(r.get("ctx") for r in by[k]))))
    for r in runs[-3:]:
        try:
            print("  last: " + fmt_run(r))
        except Exception as ex:
            print("  last record: %s (%s)" % (r.get("key"), ex))
    print("engine unit %s: %s" % (UNIT, sh(["systemctl", "is-active", UNIT + ".service"], 15)[1].strip()))
    cur = current_server()
    if cur:
        print("current engine: %s %s started %s log %s" % (cur.get("engine"), cur.get("extra"), cur.get("started"),
                                                           cur.get("log")))
    print("Power Limit now: %s W; GPU temp/power: %s" % (pl_now(), temp_now()))
    print("STOP file: %s" % ("present" if os.path.exists(STOP) else "absent"))
    print("plan: %d keys, %d calibrations" % (len(PLAN), sum(1 for k in PLAN if isinstance(PLAN[k], list))))
    return 0


def main(argv=None):
    global PL_READ
    ap = argparse.ArgumentParser(prog="q4_bench.py",
                                 description="Qwen4-35B-A3B A-KF + QEngine on one RTX 3090: measurement stand")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("selftest", help="offline checks of this script")
    sub.add_parser("status", help="progress")
    pa = sub.add_parser("audit", help="the facts of the environment (changes nothing)")
    pa.add_argument("--deep", action="store_true", help="also hash every model file (slow)")
    ps = sub.add_parser("smoke", help="first live check of an engine")
    ps.add_argument("--engine", default="210")
    pb = sub.add_parser("battery", help="what the host helper starts for one Power Limit level")
    pb.add_argument("--pl", type=float, required=True)
    pb.add_argument("--sweep", required=True,
                    help="ab300 | matrix1 | matrix2 | ctl | qual | opt:<a|b|c> | soak | extra:<what>")
    pb.add_argument("--ctx", default="", help="comma-separated contexts (default: the five of the assignment)")
    pb.add_argument("--blocks", type=int, default=4, help="ABAB blocks for ab300")
    pb.add_argument("--reps", type=int, default=2, help="repeats for ctl and for the opt batteries")
    pb.add_argument("--variant", default="a", help="opt/soak engine variant: a stock, b FLASH_DFLASH=0, c FLASH_DYN_SLOTS=0")
    pb.add_argument("--minutes", type=int, default=60, help="duration of the soak test")
    pe = sub.add_parser("extra", help="the new 2.1.0 mechanisms (run inside CT128, no host involvement)")
    pe.add_argument("--pl", type=float, default=300.0)
    pe.add_argument("--which", default="all", help="dynslots,reuse,agent,parallel,vision")
    pr = sub.add_parser("run", help="one request by hand")
    pr.add_argument("--engine", default="210")
    pr.add_argument("--pl", type=float, default=0.0)
    pr.add_argument("--ctx", type=int, default=32768)
    pr.add_argument("--variant", default="")
    pr.add_argument("--kind", default="measured")
    pr.add_argument("--sweep", default="dbg")
    pr.add_argument("--max-tokens", type=int, default=GEN)
    a = ap.parse_args(argv)
    os.makedirs(RES, exist_ok=True)
    os.makedirs(TELE, exist_ok=True)
    plan_load()
    try:
        if a.cmd == "selftest":
            return selftest()
        if not gpu_q("uuid"):
            raise Setup("nvidia-smi inside this container does not see GPU %s" % UUID)
        PL_READ = pl_now()
        if a.cmd == "status":
            return status()
        if a.cmd == "audit":
            return audit(a.deep)
        if a.cmd == "smoke":
            return smoke(a.engine)
        if a.cmd == "run":
            server_start(a.engine)
            tele = Tele("run-%s" % time.strftime("%H%M%S"))
            try:
                v = a.variant or alloc(a.ctx, "run:" + a.sweep)
                rec = do_run(tele, a.ctx, v, a.kind, a.sweep, a.pl or PL_READ or 0, max_tokens=a.max_tokens)
            finally:
                tele.stop()
            return 0 if rec["ok"] else 1
        if a.cmd == "extra":
            tele = Tele("extra-%s-%s-%d" % (a.which.replace(",", "+"), "300", int(a.pl)))
            try:
                battery_extra(a.pl, tele, a.which)
            finally:
                tele.stop()
            return 1 if FAILED else 0
        if a.cmd == "battery":
            ctxs = [int(x) for x in a.ctx.replace(",", " ").split()]
            if not ctxs:                       # each sweep has its own default set of contexts
                ctxs = {"abfast": ABFAST_CTX, "pl4": PL_CTX, "ctl": PL_CTX}.get(a.sweep, list(CTX))
            log("=== battery %s: Power Limit %d W (read back %s W), contexts %s" % (a.sweep, a.pl, PL_READ, ctxs))
            tele = Tele("battery-%s-%d" % (a.sweep.replace(":", "-"), int(a.pl)))
            try:
                if a.sweep == "ab300":
                    battery_ab(a.pl, tele, ctxs, blocks=a.blocks)
                elif a.sweep == "abfast":
                    battery_ab_fast(a.pl, tele, ctxs)
                elif a.sweep == "matrix1":
                    battery_matrix(a.pl, tele, "matrix1", ctxs)
                elif a.sweep == "matrix2":
                    battery_matrix(a.pl, tele, "matrix2", sorted(ctxs, reverse=True))
                elif a.sweep == "pl4":
                    battery_matrix(a.pl, tele, "pl4", ctxs, warm=False)
                elif a.sweep == "ctl":
                    battery_ctl(a.pl, tele, [int(x) for x in (PLAN.get("ctl:ctxs") or ctxs)], reps=a.reps, warm=False)
                elif a.sweep == "qual":
                    battery_quality(a.pl, tele)
                elif a.sweep.startswith("opt"):
                    opt_ctx = int(a.ctx.replace(",", " ").split()[0]) if a.ctx.strip() else OPT_CTX
                    battery_opt(a.pl, tele, a.sweep.split(":", 1)[1] if ":" in a.sweep else a.variant,
                                reps=a.reps, ctx=opt_ctx)
                elif a.sweep == "soak":
                    opt_ctx = int(a.ctx.replace(",", " ").split()[0]) if a.ctx.strip() else OPT_CTX
                    battery_soak(a.pl, tele, minutes=a.minutes, ctx=opt_ctx, variant=a.variant)
                elif a.sweep.startswith("extra"):
                    battery_extra(a.pl, tele, a.sweep.split(":", 1)[1] if ":" in a.sweep else "all", ctxs=ctxs)
                else:
                    raise Setup("unknown sweep " + a.sweep)
            finally:
                tele.stop()
            log("=== battery %s finished, %d measured runs were invalid" % (a.sweep, len(FAILED)))
            return 1 if FAILED else 0
        ap.print_help()
        return 2
    except Stop as ex:
        log("STOPPED: %s" % ex)
        return 3
    except Thermal as ex:
        log("THERMAL STOP: %s (limit %.0f C)" % (ex, ABORT_C))
        return 10
    except Setup as ex:
        log("SETUP ERROR: %s" % ex)
        return 2
    except Exception as ex:
        traceback.print_exc()
        log("ERROR: %s: %s" % (type(ex).__name__, ex))
        return 1


if __name__ == "__main__":
    sys.exit(main())









