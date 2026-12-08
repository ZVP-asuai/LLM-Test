#!/usr/bin/env python3
"""probe-view.py — компактный просмотр probes jsonl (single + par2 aggregate).
usage: probe-view.py <file.jsonl> [...]"""
import json, sys

for path in sys.argv[1:]:
    print(f"=== {path} ===")
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        d = json.loads(line)
        tag = d.get("tag", "")
        if tag.endswith("-par2") or "records" in d:
            print(f"PAR2 {tag}: wall={d.get('wall_s')}s agg_dec={d.get('aggregate_decode_tok_s')} agg_pf={d.get('aggregate_prefill_tok_s')}")
            for r in d.get("records", []):
                print(f"   slot{r.get('slot')}: dec={r.get('decode_tok_s')} pf={r.get('prefill_tok_s')} "
                      f"ttft={r.get('ttft_s')} total={r.get('total_s')} ct={r.get('completion_tokens')} fin={r.get('finish_reason')}")
        else:
            print(f"SINGLE {tag}: pf={d.get('prefill_tok_s')} dec={d.get('decode_tok_s')} ttft={d.get('ttft_s')} "
                  f"fv={d.get('first_visible_s')} total={d.get('total_s')} pt={d.get('prompt_tokens')} "
                  f"ct={d.get('completion_tokens')} fin={d.get('finish_reason')}")