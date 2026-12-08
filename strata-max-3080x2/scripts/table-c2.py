#!/usr/bin/env python3
# table-c2.py <jsonl>... <regex-тегов>  — построчно: тег, decode tok/s, токены, TTFT, finish (из строк summary parN.py)
import json, sys, re
files = [a for a in sys.argv[1:-1]]; pat = re.compile(sys.argv[-1])
for f in files:
    for line in open(f, encoding='utf-8'):
        try: s = json.loads(line).get('summary')
        except Exception: continue
        if not s or not pat.search(s['tag']): continue
        print(f"{s['tag']:22s} {s['agg_decode_correct_tok_s']:>6} tok/s  {s['total_tokens']:>4} tok  ttft {s['ttfts_s'][0]:>7.2f}s  {','.join(s['finishes'])}{' ERR' if s['errors'] else ''}")
