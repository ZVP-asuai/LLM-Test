#!/usr/bin/env python3
# final-lib.py — общие функции финальной серии (CT128; только стандартная библиотека).
# Разбор строк движка, запрос к API с полным текстом ответа, стартовые сообщения, опрос видеокарт.
import json, re, subprocess, time, urllib.request

RE_PROMPT = re.compile(r"prompt (\d+) tokens = (\d+) reused \+ (\d+) read in (\d+) ms \(([\d.]+) tok/s\), "
                       r"(\d+) generated in (\d+) ms \(([\d.]+) tok/s\), drafts accepted (\d+) of (\d+)(?:, (\d+) checkpoint)?")
RE_DONE = re.compile(r"done: (\d+) tokens in ([\d.]+) s \(([\d.]+) tok/s\) \((\w+), cancel=(\w+)\), "
                     r"expert cache ([\d.]+)% hit \(\+([\d.]+)% of the routed experts over PCIe\)")
RE_BAD = re.compile(r"out of memory|Traceback|unrecognized|unknown option|unknown argument|CUDA error|Segmentation fault|"
                    r"standard exception|terminating with", re.I)
# стартовые сообщения движка — по ним сверяются фактически применённые параметры
RE_START = {
    "workers": re.compile(r"(\d+) pool workers on logical processors ([\d,]+), the host thread on (\d+)"),
    "aux": re.compile(r"strata aux cpus: (.*)"),
    "draft": re.compile(r"(DFlash2 drafter on .*?windows up to \d+ tokens)|(\bMTP\b[^;\n]*?windows up to \d+ tokens)|(drafting: [^\n]*)"),
    "slots": re.compile(r"expert cache (\d+) slots, ([\d.]+) GiB of VRAM"),
    "split": re.compile(r"layer split: (.*)"),
    "chunk": re.compile(r"prompt chunk (auto: )?(\d+) tokens"),
    "pcie": re.compile(r"PCIe share: start ([\d.]+) from (\d+) pool workers"),
    "free": re.compile(r"(\d+) MiB of VRAM free with everything loaded"),
    "spec": re.compile(r"--spec (\d+)"),
}
ENGINE_KEYS = ("prompt_tokens", "reused", "read", "prefill_ms", "prompt_tok_s", "generated", "gen_ms", "tok_s",
               "drafts_ok", "drafts_n", "checkpoints")
GPUQ = "index,memory.used,memory.total,temperature.gpu,power.draw"


def sh(cmd):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True)


def gpus():
    """[{index, used_mib, total_mib, temp, power_w}] — пусто, если nvidia-smi не ответил."""
    out = sh("nvidia-smi --query-gpu=%s --format=csv,noheader,nounits" % GPUQ).stdout
    rows = []
    for ln in out.strip().splitlines():
        p = [x.strip() for x in ln.split(",")]
        if len(p) == 5:
            rows.append({"index": int(p[0]), "used_mib": int(p[1]), "total_mib": int(p[2]), "temp": float(p[3]), "power_w": float(p[4])})
    return rows


def http_code(port, path="/health"):
    r = sh("curl -s -m 5 -o /dev/null -w %%{http_code} http://127.0.0.1:%d%s" % (port, path))
    try:
        return int(r.stdout.strip() or 0)
    except ValueError:
        return 0


def parse_engine(lines):
    e = {}
    for ln in lines:
        m = RE_PROMPT.search(ln)
        if m:
            g = m.groups()
            e.update(zip(ENGINE_KEYS, [int(g[0]), int(g[1]), int(g[2]), int(g[3]), float(g[4]), int(g[5]), int(g[6]),
                                       float(g[7]), int(g[8]), int(g[9]), int(g[10] or 0)]))
            continue
        m = RE_DONE.search(ln)
        if m:
            g = m.groups()
            e.update({"done_tok": int(g[0]), "done_s": float(g[1]), "done_tok_s": float(g[2]), "done_finish": g[3],
                      "cache_hit_pct": float(g[5]), "pcie_extra_pct": float(g[6])})
    return e


def blocks(text):
    """Полный журнал движка -> блоки строк по запросам (блок начинается строкой «prompt N tokens = ...»)."""
    out, cur = [], None
    for ln in text.splitlines():
        if RE_PROMPT.search(ln):
            cur = [ln]
            out.append(cur)
        elif cur is not None:
            cur.append(ln)
    return out


def engine_lines(elog, off):
    """Новые строки журнала движка с позиции off; возвращает (строки, новая позиция)."""
    try:
        with open(elog, "rb") as f:
            f.seek(off)
            data = f.read()
    except OSError:
        return [], off
    return data.decode("utf-8", "replace").splitlines(), off + len(data)


def startup(text):
    got = {}
    for k, rx in RE_START.items():
        m = rx.search(text)
        if m:
            got[k] = m.group(0)[:300] if k == "draft" else int(m.group(1)) if k == "free" else list(m.groups())
    return got


def chat(port, msg, max_tokens, model="qwen3.8", timeout=3600):
    """Один запрос /v1/chat/completions (stream, temperature 0) с полным текстом ответа и точным временем токенов.
    msg — строка (одно сообщение user) либо список messages."""
    body = {"model": model, "messages": [{"role": "user", "content": msg}] if isinstance(msg, str) else msg,
            "max_tokens": max_tokens, "temperature": 0.0, "stream": True, "stream_options": {"include_usage": True}}
    req = urllib.request.Request("http://127.0.0.1:%d/v1/chat/completions" % port, data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    r = {"t_send": time.time(), "t_first": None, "t_last": None, "usage": {}, "chunks": 0, "finish": None, "error": None,
         "content": "", "reasoning": "", "n_pieces": 0}
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            for raw in resp:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                d = line[5:].strip()
                if d == "[DONE]":
                    break
                try:
                    ch = json.loads(d)
                except ValueError:
                    continue
                if ch.get("usage"):
                    r["usage"] = ch["usage"]
                r["chunks"] += 1
                for c in ch.get("choices", []):
                    dl = c.get("delta") or {}
                    cc, rc = dl.get("content"), dl.get("reasoning_content") or dl.get("reasoning")
                    if cc or rc:
                        t = time.time()
                        if r["t_first"] is None:
                            r["t_first"] = t
                        r["t_last"] = t
                        r["n_pieces"] += 1
                        r["content"] += cc or ""
                        r["reasoning"] += rc or ""
                    if c.get("finish_reason"):
                        r["finish"] = c["finish_reason"]
    except Exception as ex:  # ошибка сети / HTTP / таймут — записывается, серия не обрывается
        r["error"] = str(ex)[:300]
    r["t_end"] = time.time()
    return r


def metrics(r):
    """Производные величины запроса: TTFT, скорость decode по API, время prefill по разнице."""
    u = r.get("usage") or {}
    gen = u.get("completion_tokens")
    ttft = (r["t_first"] - r["t_send"]) if r["t_first"] else None
    dec = ((r["n_pieces"] - 1) / (r["t_last"] - r["t_first"])) if r["t_first"] and r["n_pieces"] > 1 else None
    return {"prompt_tokens": u.get("prompt_tokens"), "completion_tokens": gen, "ttft_s": round(ttft, 3) if ttft is not None else None,
            "decode_tok_s_api": round(dec, 2) if dec else None,
            "total_s": round(r["t_end"] - r["t_send"], 3), "n_pieces": r["n_pieces"]}


def tail(path, n=600):
    try:
        with open(path, errors="replace") as f:
            return f.read()[-n:].replace("\n", " | ")
    except OSError:
        return ""
