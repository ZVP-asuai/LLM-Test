#!/usr/bin/env python3
# c6-probe.py — регистратор запросов лабораторного экземпляра (CT128, только стандартная библиотека).
# На каждый запрос: время отправки / первого токена / последнего токена / завершения (эпоха, мс), точное число входных и
# выходных токенов (usage API и строки движка), TTFT, время prefill, decode tok/s, состояние кэша (переиспользованный
# префикс, expert cache, KV, доля PCIe), сокращённая выдержка из строк движка за время запроса.
# usage: c6-probe.py --port 8084 --elog <журнал движка этого экземпляра> --out req.jsonl --run <id> --cfg <метка>
#               [--seq std|short] [--passes 1] [--pid PID] [--t-launch EPOCH] [--skip-cold]
# Категории (фиксированный порядок, поле i и prev позволяют проверить эффект последовательности запросов):
#   cold      первый запрос после старта экземпляра (вместе с загрузкой модели)
#   warm      тот же промпт повторно — префикс переиспользован
#   new       новая первая строка + тот же промпт — новый контекст
#   short     очень короткий промпт
#   8k_new    длинный промпт (≈8K токенов), новый контекст
#   8k_reuse  тот же длинный промпт — повтор префикса
#   after_long короткий промпт сразу после длинного
#   longgen   длинная генерация (скорость в зависимости от длины ответа)
#   image     запрос с изображением
#   warm_end  короткий промпт в конце серии
import argparse, base64, io, json, os, re, sys, time, urllib.request

P_SHORT = "/root/q-strata/q_code_python.txt"
P_8K = "/root/qe-lab/prompts/fill_8k.txt"
TINY = "Напиши одно предложение о море."
SEQ = {
    "std": [("cold", "same:short", 384), ("warm", "same:short", 384), ("new", "nonce:short", 384), ("short", "tiny", 128),
            ("8k_new", "nonce:8k", 512), ("8k_reuse", "same:8k", 512), ("after_long", "same:short", 384),
            ("longgen", "nonce:short", 1536), ("image", "image", 256), ("warm_end", "same:short", 384)],
    "short": [("cold", "same:short", 384), ("warm", "same:short", 384), ("new", "nonce:short", 384), ("8k_new", "nonce:8k", 512)],
}
RE_PROMPT = re.compile(r"prompt (\d+) tokens = (\d+) reused \+ (\d+) read in (\d+) ms \(([\d.]+) tok/s\), "
                       r"(\d+) generated in (\d+) ms \(([\d.]+) tok/s\), drafts accepted (\d+) of (\d+)(?:, (\d+) checkpoint)?")
RE_DONE = re.compile(r"done: (\d+) tokens in ([\d.]+) s \(([\d.]+) tok/s\) \((\w+), cancel=(\w+)\), "
                     r"expert cache ([\d.]+)% hit \(\+([\d.]+)% of the routed experts over PCIe\)")
RE_DEC = re.compile(r"decode expert cache hit rate: ([\d.]+)% \((\d+) hits / (\d+) lookups\); (\d+) more read .*?"
                    r"\(([\d.]+)% of all (\d+) routed\)")
RE_KV = re.compile(r"KV streaming: ([\d.]+)% of (\d+) block reads hit VRAM, ([\d.]+) MiB read from RAM")
RE_PCIE = re.compile(r"the CPU pool takes (\d+) us per missed expert \(([\d.]+) GB/s of expert bytes\), "
                     r"the link ([\d.]+) GB/s -> pcie_frac ([\d.]+)")
RE_SLOTS = re.compile(r"the expert caches hold (\d+) of (\d+) slots.*?CUDA0 (\d+) MiB free now")
RE_BAD = re.compile(r"out of memory|Traceback|unrecognized|unknown option|CUDA error", re.I)
# стартовые сообщения движка — по ним контроллер сверяет фактически применённые параметры
RE_START = {
    "workers": re.compile(r"(\d+) pool workers on logical processors ([\d,]+), the host thread on (\d+)"),
    "aux": re.compile(r"strata aux cpus: (.*)"),
    "draft": re.compile(r"(DFlash2 drafter on .*?windows up to \d+ tokens)|(\bMTP\b[^;]*?windows up to \d+ tokens)|(drafting: [^\n]*)"),
    "slots": re.compile(r"expert cache (\d+) slots, ([\d.]+) GiB of VRAM"),
    "split": re.compile(r"layer split: (.*)"),
    "chunk": re.compile(r"prompt chunk (auto: )?(\d+) tokens"),
    "pcie": re.compile(r"PCIe share: start ([\d.]+) from (\d+) pool workers"),
    "free": re.compile(r"(\d+) MiB of VRAM free with everything loaded"),
    "spec": re.compile(r"--spec (\d+)"),
}
ENGINE_KEYS = ("prompt_tokens", "reused", "read", "prefill_ms", "prompt_tok_s", "generated", "gen_ms", "tok_s",
               "drafts_ok", "drafts_n", "checkpoints")


def now():
    return time.time()


def read_pid(pid):
    try:
        with open("/proc/%d/stat" % pid) as f:
            t = f.read()
        return {"pid_start_ticks": int(t[t.rfind(")") + 1:].split()[19])}
    except Exception:
        return {"pid_start_ticks": None}


def build(kind, run, i):
    """Текст промпта по категории источника."""
    if kind == "tiny":
        return TINY
    text = open(P_SHORT if kind.endswith(":short") else P_8K, encoding="utf-8").read()
    if kind.startswith("nonce"):
        return "nonce-%s-%d-%d\n%s" % (run, i, time.time_ns(), text)
    return text


def image_message():
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (512, 512), "white")
    dr = ImageDraw.Draw(img)
    dr.ellipse([60, 180, 220, 340], fill="red")
    dr.rectangle([300, 180, 460, 340], fill="blue")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return [{"role": "user", "content": [
        {"type": "text", "text": "Опиши, какие фигуры и какого цвета расположены на этой картинке и где (слева/справа)."},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()}}]}]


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
            continue
        m = RE_DEC.search(ln)
        if m:
            g = m.groups()
            e.update({"dec_hit_pct": float(g[0]), "dec_hits": int(g[1]), "dec_lookups": int(g[2]),
                      "dec_pcie": int(g[3]), "dec_pcie_pct": float(g[4]), "routed": int(g[5])})
            continue
        m = RE_KV.search(ln)
        if m:
            e.update({"kv_hit_pct": float(m.group(1)), "kv_reads": int(m.group(2)), "kv_ram_mib": float(m.group(3))})
            continue
        m = RE_PCIE.search(ln)
        if m:
            e.update({"us_per_expert": int(m.group(1)), "pcie_link_gbs": float(m.group(3)), "pcie_frac": float(m.group(4))})
            continue
        m = RE_SLOTS.search(ln)
        if m:
            e["slots_held"] = "%s of %s" % (m.group(1), m.group(2))
        if "conversation cache:" in ln:
            e["conv"] = ln.split("conversation cache:", 1)[1].strip()[:200]
    return e


def blocks(text):
    """Полный журнал движка -> блоки строк по запросам. Блок начинается строкой «prompt N tokens = ...», которую движок
    печатает уже после генерации, поэтому порядок блоков = порядок завершения запросов."""
    out, cur = [], None
    for ln in text.splitlines():
        if RE_PROMPT.search(ln):
            cur = [ln]
            out.append(cur)
        elif cur is not None:
            cur.append(ln)
    return out


def reconcile(path, elog):
    """После остановки экземпляра дополнить записи запросов строками движка из полного журнала: журнал пишется
    с запаздыванием, и «живой» съём сразу после ответа может ничего не увидеть. Блоки сопоставляются запросам по
    порядку (курсор не даёт поменять местами одинаковые соседние запросы) и сверяются по числу сгенерированных
    токенов (строка движка против usage API). Возвращает (число сопоставленных записей, число записей)."""
    rows = [json.loads(x) for x in open(path, encoding="utf-8")]
    bl = blocks(open(elog, errors="replace").read()) if os.path.exists(elog) else []
    k = n = 0
    for row in rows:
        want = (row.get("usage") or {}).get("completion_tokens")
        j = k
        while j < len(bl) and parse_engine(bl[j]).get("generated") != want:
            j += 1
        if j >= len(bl):
            continue
        row.update(parse_engine(bl[j]))
        row["eng_src"] = "full log, block %d" % j
        row["eng_lines"] = [x[:420] for x in bl[j] if RE_PROMPT.search(x) or RE_DONE.search(x) or RE_BAD.search(x)][:6]
        k, n = j + 1, n + 1
    with open(path, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return n, len(rows)


class Rec:
    def __init__(self, a):
        self.a = a
        self.off = os.path.getsize(a.elog) if os.path.exists(a.elog) else 0

    def engine(self):
        """Строки движка, появившиеся с прошлой выборки; ждёт строку done не дольше 4 с."""
        end = time.time() + getattr(self.a, "eng_wait", 4)
        while True:
            with open(self.a.elog, "rb") as f:
                f.seek(self.off)
                data = f.read()
            self.off += len(data)
            lines = data.decode("utf-8", "replace").splitlines()
            if lines and (any(RE_DONE.search(x) for x in lines) or any(RE_BAD.search(x) for x in lines)) or time.time() > end:
                return lines
            time.sleep(0.1)

    def chat(self, msg, max_tokens):
        body = {"model": self.a.model, "messages": [{"role": "user", "content": msg}] if isinstance(msg, str) else msg,
                "max_tokens": max_tokens, "temperature": 0.0, "stream": True, "stream_options": {"include_usage": True}}
        req = urllib.request.Request("http://127.0.0.1:%d/v1/chat/completions" % self.a.port, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        r = {"t_send": now(), "t_first": None, "t_last": None, "usage": {}, "chunks": 0, "finish": None,
             "reasoning_chars": 0, "content_chars": 0, "text": "", "error": None, "chunk_dt": []}
        # chunk_dt — моменты прихода кусочков ответа (с, от первого токена): посекундная шкала хода генерации
        try:
            with urllib.request.urlopen(req, timeout=3600) as resp:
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
                            t = now()
                            if r["t_first"] is None:
                                r["t_first"] = t
                            r["t_last"] = t
                            r["chunk_dt"].append(round(t - r["t_first"], 4))
                            r["reasoning_chars"] += len(rc or "")
                            r["content_chars"] += len(cc or "")
                            if cc and len(r["text"]) < 240:
                                r["text"] += cc
                        if c.get("finish_reason"):
                            r["finish"] = c["finish_reason"]
        except Exception as ex:
            r["error"] = str(ex)[:200]
        r["t_end"] = now()
        return r


def run_sequence(rec, a, pas, out):
    seq = [s for s in SEQ[a.seq] if not (a.skip_cold and s[0] == "cold" and pas == 1)]
    prev, i = None, 0
    for cat, kind, mt in seq:
        if pas > 1 and cat == "cold":
            continue
        i += 1
        msg = image_message() if kind == "image" else build(kind, a.run, i)
        r = rec.chat(msg, mt)
        lines = rec.engine()
        row = {"run": a.run, "cfg": a.cfg, "pass": pas, "i": i, "cat": cat, "prev": prev,
               "max_tokens": mt, "prompt_kind": kind, **r, **read_pid(a.pid)}
        e = parse_engine(lines)
        if e.get("generated") != r["usage"].get("completion_tokens"):
            e = {}  # строки чужого запроса (журнал пишется с запаздыванием) либо ничего; дополнит reconcile()
        row.update(e)
        row["eng_src"] = "live" if e else None
        row["eng_lines"] = [x[:420] for x in lines if RE_PROMPT.search(x) or RE_DONE.search(x) or RE_BAD.search(x)][:6]
        if a.t_launch:
            row["pid_uptime_s"] = round(r["t_send"] - a.t_launch, 1)
        with open(out, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print("%-10s i=%d tok_s=%s ttft=%.3f gen=%s/%s finish=%s err=%s" % (
            cat, i, row.get("tok_s"), (r["t_first"] or r["t_end"]) - r["t_send"],
            row.get("generated"), r["usage"].get("completion_tokens"), r["finish"], r["error"]), flush=True)
        prev = cat


def startup(text):
    """Разобрать стартовые сообщения движка: фактически применённые параметры экземпляра."""
    got = {}
    for k, rx in RE_START.items():
        m = rx.search(text)
        if m:
            got[k] = m.group(0)[:300] if k == "draft" else list(m.groups()) if k != "free" else int(m.group(1))
    return got


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, required=True)
    for k in ("elog", "out", "run", "cfg"):
        ap.add_argument("--" + k, required=True)
    ap.add_argument("--seq", default="std", choices=sorted(SEQ))
    ap.add_argument("--passes", type=int, default=1)
    ap.add_argument("--pid", type=int, default=0)
    ap.add_argument("--t-launch", type=float, default=0)
    ap.add_argument("--model", default="qwen3.8")
    ap.add_argument("--skip-cold", action="store_true")
    a = ap.parse_args()
    rec = Rec(a)
    for pas in range(1, a.passes + 1):
        run_sequence(rec, a, pas, a.out)


if __name__ == "__main__":
    main()
