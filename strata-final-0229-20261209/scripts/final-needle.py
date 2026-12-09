#!/usr/bin/env python3
# final-needle.py — проверка длинного контекста (CT128): промпт заданного размера с тремя контрольными заметками
# в начале, середине и конце, затем длинный ответ. Промпт — начало готового документа-«методички» (fill_255k.txt,
# 261452 токена в исходном виде), доля --frac даёт нужное число токенов; фактическое число берётся из usage API.
# usage: final-needle.py --port 8080 --elog <журнал движка экземпляра> --out <каталог> [--frac 0.937] [--max-tokens 1200]
import argparse, hashlib, importlib.util, json, os, time

F = "/var/lib/strata-data/final-20261209"
spec = importlib.util.spec_from_file_location("lib", F + "/bin/final-lib.py")
lib = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lib)

FACTS = [("ALPHA", "GH-8317-VB", 8317), ("BETA", "WD-4026-KL", 4026), ("GAMMA", "SX-1568-JM", 1568)]
QUESTION = ("В документе три официальные заметки [CALIBRATION-FINAL] про каналы ALPHA, BETA и GAMMA (в начале, в середине и в конце). "
            "Перечисли все три кодовых слова точно, символ в символ, и вычисли сумму их числовых частей. Не выдумывай: если заметок "
            "в тексте нет — так и скажи. Сначала приведи по одному предложению о том, где стояла каждая заметка (что шло вокруг неё), "
            "затем заполни таблицу из трёх строк (канал, кодовое слово, число), затем приведи сумму столбиком и проверь её вторым "
            "способом, затем перечисли 10 пунктов, как надо хранить и учитывать такие контрольные записи. Заверши ответ строкой вида: "
            "ОТВЕТ: <кодовое слово ALPHA>, <кодовое слово BETA>, <кодовое слово GAMMA>, <сумма>.")


def build(frac):
    doc = open("/root/qe-lab/prompts/fill_255k.txt", encoding="utf-8").read()
    doc = doc[:int(len(doc) * frac)]
    n = len(doc)
    parts, prev = [], 0
    for i, pos in enumerate((int(n * 0.02), int(n * 0.50), int(n * 0.98))):
        parts.append(doc[prev:pos])
        name, code, num = FACTS[i]
        parts.append("\n[CALIBRATION-FINAL] Control note %d: channel %s, codeword %s, numeric part %d. Official control record.\n"
                     % (i + 1, name, code, num))
        prev = pos
    parts.append(doc[prev:])
    return "nonce-needle-final-%d\n" % time.time_ns() + "".join(parts) + "\n\n" + QUESTION


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--elog", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--frac", type=float, default=0.937)
    ap.add_argument("--max-tokens", type=int, default=1200)
    ap.add_argument("--tag", default="needle")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    prompt = build(a.frac)
    off = os.path.getsize(a.elog) if os.path.exists(a.elog) else 0
    g0 = lib.gpus()
    r = lib.chat(a.port, prompt, a.max_tokens, timeout=1800)
    lines, _ = lib.engine_lines(a.elog, off)
    time.sleep(1.0)
    lines, _ = lib.engine_lines(a.elog, off)  # строки движка пишутся с запаздыванием — перечитать
    e = {}
    for b in lib.blocks("\n".join(lines)):
        e = lib.parse_engine(b) or e
    text = r["reasoning"] + "\n" + r["content"]
    found = [c for (_, c, _) in FACTS if c in text]
    total = str(sum(f[2] for f in FACTS))
    m = lib.metrics(r)
    pt = m["prompt_tokens"]
    rec = {"tag": a.tag, "frac": a.frac, "chars": len(prompt), **m, "finish": r["finish"], "error": r["error"],
           "vram_before_mib": [g["used_mib"] for g in g0], "vram_after_mib": [g["used_mib"] for g in lib.gpus()],
           "engine": e, "engine_lines": [x[:420] for x in lines if lib.RE_PROMPT.search(x) or lib.RE_DONE.search(x) or lib.RE_BAD.search(x)][:8],
           "codes_found": found, "codes_n": "%d/3" % len(found), "sum_expected": total, "sum_present": total in text,
           "final_line_ok": ("ОТВЕТ:" in r["content"]) and all(c in r["content"].split("ОТВЕТ:")[-1][:200] for c in (f[1] for f in FACTS)),
           "reasoning_chars": len(r["reasoning"]), "content_chars": len(r["content"])}
    rec["in_range"] = bool(pt and 240000 <= pt <= 250000)
    rec["gen_ge_500"] = bool(m["completion_tokens"] and m["completion_tokens"] >= 500)
    rec["verdict"] = "PASS" if rec["in_range"] and len(found) == 3 and total in text and rec["gen_ge_500"] and not r["error"] else "FAIL"
    json.dump(rec, open("%s/%s.json" % (a.out, a.tag), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    with open("%s/%s.txt" % (a.out, a.tag), "w", encoding="utf-8") as f:
        f.write("=== PROMPT sha256 %s chars %d\n=== REASONING ===\n%s\n\n=== CONTENT ===\n%s\n" % (
            hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:16], len(prompt), r["reasoning"], r["content"]))
    print("NEEDLE %s prompt_tokens=%s ttft_s=%s prefill=%s completion=%s finish=%s codes=%s sum=%s gen_ge_500=%s verdict=%s err=%s" % (
        a.tag, pt, m["ttft_s"], e.get("prompt_tok_s"), m["completion_tokens"], r["finish"], rec["codes_n"], rec["sum_present"],
        rec["gen_ge_500"], rec["verdict"], r["error"]), flush=True)
    return 0 if rec["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
