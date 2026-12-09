#!/usr/bin/env python3
# pf-vision.py — проверка Vision (CT128, CT130): описание фотографии, точное чтение текста с изображения, элементы и
# связи на схеме. Для каждого запроса: память обеих карт до/во время/после, процессы на картах, строки журнала движка,
# ошибки, состояние модели после (health + контрольный текстовый запрос).
# Требуется Pillow (есть в Python комплекта Control). usage:
#   pf-vision.py --port 8080 --elog <журнал движка> --out <каталог> --photo <фото1> [--photo2 <фото2>] [--key-file /etc/strata/strata.env]
import argparse, base64, hashlib, io, json, math, os, re, subprocess, sys, threading, time, urllib.request, urllib.error
from PIL import Image, ImageDraw, ImageFont

RE_PROMPT = re.compile(r"prompt (\d+) tokens = (\d+) reused \+ (\d+) read in (\d+) ms \(([\d.]+) tok/s\), "
                       r"(\d+) generated in (\d+) ms \(([\d.]+) tok/s\), drafts accepted (\d+) of (\d+)(?:, (\d+) checkpoint)?")
RE_DONE = re.compile(r"done: (\d+) tokens in ([\d.]+) s \(([\d.]+) tok/s\) \((\w+), cancel=(\w+)\), "
                     r"expert cache ([\d.]+)% hit \(\+([\d.]+)% of the routed experts over PCIe\)")
RE_HARD = re.compile(r"out of memory|Traceback|CUDA error|Segmentation fault|standard exception|terminating with|"
                     r"illegal memory access", re.I)
RE_VIS = re.compile(r"vision|mmproj|image|picture|embed", re.I)
RE_WARN = re.compile(r"fail|error|cannot|unable|unsupported|fallback|refus", re.I)
CYR2LAT = str.maketrans("АВСЕНКМОРТХУ", "ABCEHKMOPTXY")
FB = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

BLOCKS = ["CLIENT", "SERVER", "DATABASE", "CACHE", "BACKUP"]
RELATIONS = [("CLIENT", "SERVER", "REQUEST"), ("SERVER", "DATABASE", "SQL"), ("SERVER", "CACHE", "READ/WRITE"),
             ("DATABASE", "BACKUP", "DAILY COPY")]
OCR_LINES = ["STRATA PRODUCTION CHECK", "CODE: VK-4729-QM", "VALUE: 61803", "STATUS: READY", "LANE: CT-130"]
OCR_TOKENS = ["STRATA", "PRODUCTION", "CHECK", "VK-4729-QM", "61803", "READY", "CT-130"]


def lat(s):
    return s.upper().translate(CYR2LAT)


def cyr(s):
    return s.upper().replace("Ё", "Е")


def rx_match(patterns, text):
    """Все ли регулярные выражения из списков найдены; каждый элемент — список синонимов (достаточно одного)."""
    return all(any(re.search(p, text) for p in group) for group in patterns)


def font(size):
    return ImageFont.truetype(FB, size)


def box(d, xy, label, f):
    d.rounded_rectangle(xy, radius=14, fill=(226, 238, 255), outline=(20, 40, 90), width=4)
    x0, y0, x1, y1 = xy
    d.text(((x0 + x1) / 2 - d.textlength(label, font=f) / 2, (y0 + y1) / 2 - 24), label, font=f, fill=(10, 20, 60))


def arrow(d, p0, p1, label, f, color=(170, 30, 30)):
    d.line([p0, p1], fill=color, width=6)
    ang = math.atan2(p1[1] - p0[1], p1[0] - p0[0])
    L = 24
    a1 = (p1[0] - L * math.cos(ang - 0.42), p1[1] - L * math.sin(ang - 0.42))
    a2 = (p1[0] - L * math.cos(ang + 0.42), p1[1] - L * math.sin(ang + 0.42))
    d.polygon([p1, a1, a2], fill=color)
    mx, my = (p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2
    tw = d.textlength(label, font=f)
    d.rectangle([mx - tw / 2 - 8, my - 36, mx + tw / 2 + 8, my - 2], fill="white")
    d.text((mx - tw / 2, my - 34), label, font=f, fill=color)


def make_ocr(path):
    im = Image.new("RGB", (1024, 520), "white")
    d = ImageDraw.Draw(im)
    f = font(46)
    for i, ln in enumerate(OCR_LINES):
        d.text((50, 40 + i * 94), ln, font=f, fill="black")
    im.save(path)
    return {"file": os.path.basename(path), "size": im.size, "sha256": hashlib.sha256(open(path, "rb").read()).hexdigest()}


def make_diagram(path):
    im = Image.new("RGB", (1200, 760), "white")
    d = ImageDraw.Draw(im)
    fb_, fl = font(34), font(28)
    box(d, (50, 60, 290, 160), "CLIENT", fb_)
    box(d, (480, 60, 720, 160), "SERVER", fb_)
    box(d, (910, 60, 1150, 160), "DATABASE", fb_)
    box(d, (480, 330, 720, 430), "CACHE", fb_)
    box(d, (910, 580, 1150, 680), "BACKUP", fb_)
    arrow(d, (290, 110), (480, 110), "REQUEST", fl)
    arrow(d, (720, 110), (910, 110), "SQL", fl)
    arrow(d, (600, 160), (600, 330), "READ/WRITE", fl)
    arrow(d, (1030, 160), (1030, 580), "DAILY COPY", fl)
    im.save(path)
    return {"file": os.path.basename(path), "size": im.size, "blocks": BLOCKS, "relations": RELATIONS,
            "sha256": hashlib.sha256(open(path, "rb").read()).hexdigest()}


def jpeg_b64(path, max_side=768):
    im = Image.open(path).convert("RGB")
    w, h = im.size
    if max(w, h) > max_side:
        k = max_side / max(w, h)
        im = im.resize((int(w * k), int(h * k)), Image.LANCZOS)
    b = io.BytesIO()
    im.save(b, "JPEG", quality=88)
    return base64.b64encode(b.getvalue()).decode("ascii"), im.size, len(b.getvalue())


def sh(cmd):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout.strip()


def gpus():
    rows = []
    for ln in sh("nvidia-smi --query-gpu=index,memory.used,memory.total,temperature.gpu,power.draw --format=csv,noheader,nounits").splitlines():
        p = [x.strip() for x in ln.split(",")]
        if len(p) == 5:
            rows.append({"index": int(p[0]), "used_mib": int(p[1]), "total_mib": int(p[2]), "temp": float(p[3]), "power_w": float(p[4])})
    return rows


def apps():
    """Процессы на картах: 'pid | name | МиБ' (nvidia-smi)."""
    return sorted(set(" | ".join(x.strip() for x in ln.split(",")[:3]) for ln in
                      sh("nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv,noheader").splitlines() if ln.strip()))


class Sampler(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.stop = threading.Event()
        self.max = {}
        self.apps = set()
        self.samples = 0

    def run(self):
        while not self.stop.is_set():
            for g in gpus():
                m = self.max.setdefault(g["index"], {"temp": 0.0, "power_w": 0.0, "used_mib": 0})
                m["temp"], m["power_w"], m["used_mib"] = max(m["temp"], g["temp"]), max(m["power_w"], g["power_w"]), max(m["used_mib"], g["used_mib"])
            self.apps.update(apps())
            self.samples += 1
            self.stop.wait(0.5)


def http(port, path, key=None):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), headers={"Authorization": "Bearer " + key} if key else {})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as ex:
        return ex.code, ex.read().decode("utf-8", "replace")[:300]
    except Exception as ex:
        return 0, str(ex)[:300]


def chat(port, content, max_tokens, model, think_budget, key=None, timeout=1800):
    body = {"model": model, "messages": [{"role": "user", "content": content}], "max_tokens": max_tokens, "temperature": 0.0,
            "stream": True, "stream_options": {"include_usage": True}}
    if think_budget:
        body["reasoning_budget_tokens"] = think_budget
    hdr = {"Content-Type": "application/json"}
    if key:
        hdr["Authorization"] = "Bearer " + key
    req = urllib.request.Request("http://127.0.0.1:%d/v1/chat/completions" % port, data=json.dumps(body).encode("utf-8"), headers=hdr)
    r = {"t_send": time.time(), "t_first": None, "t_last": None, "t_first_content": None, "usage": {}, "finish": None, "error": None,
         "content": "", "reasoning": "", "n_pieces": 0}
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            for raw in resp:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:") or line[5:].strip() == "[DONE]":
                    continue
                try:
                    ch = json.loads(line[5:].strip())
                except ValueError:
                    continue
                if ch.get("usage"):
                    r["usage"] = ch["usage"]
                for c in ch.get("choices", []):
                    dl = c.get("delta") or {}
                    cc, rc = dl.get("content"), dl.get("reasoning_content") or dl.get("reasoning")
                    if cc or rc:
                        t = time.time()
                        if r["t_first"] is None:
                            r["t_first"] = t
                        r["t_last"] = t
                        r["n_pieces"] += 1
                        if cc and r["t_first_content"] is None:
                            r["t_first_content"] = t
                        r["content"] += cc or ""
                        r["reasoning"] += rc or ""
                    if c.get("finish_reason"):
                        r["finish"] = c["finish_reason"]
    except Exception as ex:
        r["error"] = str(ex)[:300]
    r["t_end"] = time.time()
    return r


def engine_lines(elog, off):
    try:
        with open(elog, "rb") as f:
            f.seek(off)
            data = f.read()
    except OSError:
        return [], off
    return data.decode("utf-8", "replace").splitlines(), off + len(data)


def parse_engine(lines):
    e = {}
    for ln in lines:
        m = RE_PROMPT.search(ln)
        if m:
            g = m.groups()
            e.update({"prompt_tokens": int(g[0]), "read": int(g[2]), "prefill_ms": int(g[3]), "prompt_tok_s": float(g[4]),
                      "generated": int(g[5]), "tok_s": float(g[7]), "drafts_ok": int(g[8]), "drafts_n": int(g[9])})
        m = RE_DONE.search(ln)
        if m:
            e.update({"done_tok": int(m.group(1)), "done_s": float(m.group(2)), "done_tok_s": float(m.group(3)), "done_finish": m.group(4)})
    return e


def one(port, elog, key, model, name, content, max_tokens, think_budget, with_image):
    off = os.path.getsize(elog)
    g0 = gpus()
    smp = Sampler()
    smp.start()
    r = chat(port, content, max_tokens, model, think_budget, key)
    smp.stop.set()
    smp.join(5)
    time.sleep(1.0)
    lines, _ = engine_lines(elog, off)
    for _ in range(8):
        if any(RE_DONE.search(x) for x in lines) or r["error"]:
            break
        time.sleep(0.5)
        lines, _ = engine_lines(elog, off)
    code, body = http(port, "/health", key)
    try:
        loaded = json.loads(body).get("loaded")
    except ValueError:
        loaded = None
    g1 = gpus()
    e = parse_engine(lines)
    u = r.get("usage") or {}
    vis = [x[:300] for x in lines if RE_VIS.search(x)]
    bad = [x[:300] for x in lines if RE_HARD.search(x)]
    warn = [x[:300] for x in lines if RE_VIS.search(x) and RE_WARN.search(x)]
    rec = {"test": name, "with_image": with_image, "finish": r["finish"], "error": r["error"],
           "prompt_tokens_api": u.get("prompt_tokens"), "completion_tokens": u.get("completion_tokens"),
           "ttft_s": round(r["t_first"] - r["t_send"], 3) if r["t_first"] else None,
           "tt_first_answer_s": round(r["t_first_content"] - r["t_send"], 3) if r["t_first_content"] else None,
           "total_s": round(r["t_end"] - r["t_send"], 3), "engine": e,
           "gpus_before": g0, "gpus_after": g1, "gpu_max_during": smp.max, "gpu_samples": smp.samples, "apps_during": sorted(smp.apps),
           "apps_after": apps(),
           "vram_delta_after_mib": {g["index"]: g["used_mib"] - next((x["used_mib"] for x in g0 if x["index"] == g["index"]), 0) for g in g1},
           "min_vram_after_mib": min((g["used_mib"] for g in g1), default=0), "loaded_after": loaded,
           "engine_vision_lines": vis[:12], "engine_bad_lines": bad[:8], "engine_vision_warn_lines": warn[:8],
           "reasoning_chars": len(r["reasoning"]), "answer": r["content"]}
    print("VISION %-10s prompt=%s completion=%s finish=%s ttft=%ss first_answer=%ss total=%ss vram_after=%s max_during=%s loaded=%s err=%s" % (
        name, e.get("prompt_tokens", u.get("prompt_tokens")), u.get("completion_tokens"), r["finish"], rec["ttft_s"], rec["tt_first_answer_s"],
        rec["total_s"], [(g["index"], g["used_mib"]) for g in g1], {k: v["used_mib"] for k, v in smp.max.items()}, loaded, r["error"]), flush=True)
    print("VISION %-10s ANSWER: %s" % (name, json.dumps(r["content"][:1500], ensure_ascii=False)), flush=True)
    if vis:
        print("VISION %-10s ENGINE LINES: %s" % (name, json.dumps(vis[:6], ensure_ascii=False)), flush=True)
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--elog", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--photo", required=True)
    ap.add_argument("--photo2", default="")
    ap.add_argument("--key-file", default=None)
    ap.add_argument("--model", default="qwen3.8")
    ap.add_argument("--think-budget", type=int, default=512)
    ap.add_argument("--max-tokens", type=int, default=900)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    key = None
    if a.key_file:
        for ln in open(a.key_file, encoding="utf-8"):
            if ln.startswith("STRATA_API_KEY="):
                key = ln.split("=", 1)[1].strip().strip('"').strip("'")
    meta = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "ocr_image": make_ocr(os.path.join(a.out, "ocr.png")),
            "diagram_image": make_diagram(os.path.join(a.out, "diagram.png")), "tests": []}
    photos = [("photo-cat", a.photo, "Опиши коротко, что на фотографии: главный объект, его окрас, детали. Три-четыре предложения.",
               [[r"\bCAT\b|КОТ\b|КОШК|КОТЁН|КОТЕН|КОТ\b"], [r"\bORANGE|GINGER|\bRED\b|РЫЖ|ОРАНЖ|ЖЕЛТ-ОРАНЖ|РЫЖЕВ"]], [[r"\bGREEN|ЗЕЛЕН"], [r"\bLEASH|ПОВОД|ШНУР"]]),
              ("photo-bridge", a.photo2, "Что изображено на фотографии? Назови объект, цвет конструкции, что находится вокруг. Три-четыре предложения.",
               [[r"\bBRIDGE|МОСТ"], [r"\bRED\b|\bORANGE|КРАСН|ОРАНЖ|РЫЖ|КОРИЧН"]], [[r"GOLDEN|GATE|ГОЛДЕН|ГЕЙТ|ЗОЛОТ"], [r"\bWATER|\bSEA|\bBAY|ВОД|ЗАЛИВ|МОР|ПРОЛИВ"]])]
    verdict = {}
    imgs = {}
    for name, path, q, need, bonus in photos:
        if not path:
            continue
        b64, size, nbytes = jpeg_b64(path)
        content = [{"type": "text", "text": q}, {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}}]
        rec = one(a.port, a.elog, key, a.model, name, content, a.max_tokens, a.think_budget, True)
        t = cyr(rec["answer"])
        rec["checks_required"] = {str(i): any(re.search(p, t) for p in grp) for i, grp in enumerate(need)}
        rec["checks_bonus"] = {str(i): any(re.search(p, t) for p in grp) for i, grp in enumerate(bonus)}
        rec["ok"] = all(rec["checks_required"].values()) and rec["finish"] == "stop" and not rec["error"]
        rec["source_image"] = {"path": path, "sha256": hashlib.sha256(open(path, "rb").read()).hexdigest(), "sent_size": size, "sent_bytes": nbytes}
        meta["tests"].append(rec)
        verdict[name] = bool(rec["ok"])
    b64, size, nbytes = jpeg_b64(os.path.join(a.out, "ocr.png"), max_side=1024)
    content = [{"type": "text", "text": "Прочитай ВЕСЬ текст на этом изображении точно, строка за строкой, в том виде, как он написан. "
                                         "Выведи только строки текста, ничего не добавляй и не поясняй."},
               {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}}]
    rec = one(a.port, a.elog, key, a.model, "ocr", content, a.max_tokens, a.think_budget, True)
    t = lat(rec["answer"])
    rec["tokens_expected"], rec["tokens_found"] = OCR_TOKENS, [x for x in OCR_TOKENS if x in t]
    rec["ok"] = len(rec["tokens_found"]) == len(OCR_TOKENS) and rec["finish"] == "stop" and not rec["error"]
    meta["tests"].append(rec)
    verdict["ocr"] = bool(rec["ok"])
    b64, size, nbytes = jpeg_b64(os.path.join(a.out, "diagram.png"), max_side=1024)
    content = [{"type": "text", "text": "Это техническая схема. Напиши по-русски, строго в таком формате, без лишнего текста:\n"
                                         "БЛОКИ: <названия всех блоков через запятую> (всего: <число>)\n"
                                         "СТРЕЛКИ — по одной строке на каждую стрелку, в виде: <из какого блока> -> <в какой блок>, надпись: <текст на стрелке точно как на схеме>"},
               {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}}]
    rec = one(a.port, a.elog, key, a.model, "diagram", content, a.max_tokens, a.think_budget, True)
    t = lat(rec["answer"])
    lines = t.replace("->", " -> ").splitlines()
    blocks_found = [b for b in BLOCKS if re.search(r"(?<![A-Z])%s(?![A-Z])" % b, t)]
    rel = []
    for src, dst, label in RELATIONS:
        words = [w for w in label.split("/") if w]
        hit = False
        order = None
        for i, ln in enumerate(lines):
            if all(re.search(r"(?<![A-Z])%s(?![A-Z])" % w, ln) for w in words):
                ctx = " ".join(lines[max(0, i - 1):i + 2])
                if re.search(r"(?<![A-Z])%s(?![A-Z])" % src, ln) and re.search(r"(?<![A-Z])%s(?![A-Z])" % dst, ln):
                    hit = True
                    order = ln.find(src) < ln.rfind(dst)
                    break
        rel.append({"from": src, "to": dst, "label": label, "found": hit, "from_before_to": order})
    rec["blocks_found"], rec["relations"] = blocks_found, rel
    rec["count_stated"] = bool(re.search(r"ВСЕГО\D{0,5}5\b|всего\D{0,5}5", rec["answer"], re.I))
    rec["ok"] = len(blocks_found) == len(BLOCKS) and all(x["found"] for x in rel) and rec["finish"] == "stop" and not rec["error"]
    meta["tests"].append(rec)
    verdict["diagram"] = bool(rec["ok"])
    # контроль: модель не выгружена — текстовый запрос без изображения
    # («цифрами»: в репетиции 22:26 на просьбу «одним словом» модель ответила «Сорокдва» — верно, но сценарий не засчитал;
    #  поэтому ответ словами тоже принимается)
    rec = one(a.port, a.elog, key, a.model, "text-after", "Ответь цифрами: сколько будет 7 умножить на 6?", 200, 64, False)
    verdict["text_after"] = bool(re.search(r"\b42\b|СОРОК[\s\-]*ДВА|FORTY[\s\-]*TWO", rec["answer"].upper().replace("Ё", "Е"))) and not rec["error"]
    by = {x["test"]: x for x in meta["tests"]}
    meta["verdicts"] = verdict
    meta["min_vram_after_mib"] = min(x["min_vram_after_mib"] for x in meta["tests"])
    meta["all_loaded_after"] = all(x["loaded_after"] is True for x in meta["tests"])
    meta["engine_bad_total"] = sum(len(x["engine_bad_lines"]) for x in meta["tests"])
    meta["engine_vision_warn_total"] = sum(len(x["engine_vision_warn_lines"]) for x in meta["tests"])
    meta["vision_ok"] = (verdict.get("photo-cat", True) and verdict.get("photo-bridge", True) and verdict["ocr"] and verdict["diagram"]
                         and verdict["text_after"] and meta["min_vram_after_mib"] >= 15000 and meta["all_loaded_after"]
                         and meta["engine_bad_total"] == 0)
    json.dump(meta, open(os.path.join(a.out, "vision.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    with open(os.path.join(a.out, "vision.txt"), "w", encoding="utf-8") as fh:
        for x in meta["tests"]:
            fh.write("=== %s (изображение: %s)\n%s\n\n" % (x["test"], x["with_image"], x["answer"]))
    print("VISION RESULT photos=%s ocr_tokens=%d/%d diagram_blocks=%d/%d diagram_relations=%d/%d text_after=%s min_vram=%s loaded=%s "
          "bad=%d vision_warn=%d => %s" % (
              {k: v for k, v in verdict.items() if k.startswith("photo")}, len(by["ocr"]["tokens_found"]), len(OCR_TOKENS),
              len(by["diagram"]["blocks_found"]), len(BLOCKS), sum(1 for x in by["diagram"]["relations"] if x["found"]), len(RELATIONS),
              verdict["text_after"], meta["min_vram_after_mib"], meta["all_loaded_after"], meta["engine_bad_total"],
              meta["engine_vision_warn_total"], "PASS" if meta["vision_ok"] else "FAIL"), flush=True)
    return 0 if meta["vision_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
