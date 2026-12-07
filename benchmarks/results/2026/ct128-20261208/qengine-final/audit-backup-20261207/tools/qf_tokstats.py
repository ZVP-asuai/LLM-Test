#!/usr/bin/env python3
"""qf_tokstats.py RESULTS_DIR [RESULTS_DIR...] — reasoning/visible токен-разбивка.

visible_tokens — точный подсчёт HF-tokenizer'ом (tokenizer.json A-KF, CPU,
библиотека tokenizers) по видимому ответу; reasoning_tokens_est =
completion_tokens - visible_tokens (engine usage учитывает их вместе).
Пишет tokens.json рядом с raw.jsonl. Полный текст reasoning в runner не
хранится (только excerpt) — оценка точна с точностью склейки токенов.
"""
import json
import os
import sys

from tokenizers import Tokenizer

TOK_PATH = "/mnt/models-store/Qwen4-35B-A3B/tokenizer/tokenizer.json"
tok = Tokenizer.from_file(TOK_PATH)


def process(d):
    raw = os.path.join(d, "raw.jsonl")
    if not os.path.exists(raw):
        print("SKIP", d)
        return
    out = {}
    for line in open(raw, encoding="utf-8"):
        try:
            j = json.loads(line)
        except json.JSONDecodeError:
            continue
        if j.get("status") != "ok":
            continue
        k = "%s-r%d" % (j["task_id"], j["repeat_id"])
        ans = j.get("answer") or ""
        comp = (j.get("usage") or {}).get("completion_tokens")
        vis = len(tok.encode(ans, add_special_tokens=False).ids) if ans else 0
        out[k] = {"visible_tokens": vis,
                  "completion_tokens": comp,
                  "reasoning_tokens_est": (comp - vis) if comp is not None else None}
    with open(os.path.join(d, "tokens.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("WROTE", os.path.join(d, "tokens.json"), len(out))


if __name__ == "__main__":
    for dd in sys.argv[1:]:
        process(dd)
