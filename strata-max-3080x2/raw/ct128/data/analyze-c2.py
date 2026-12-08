#!/usr/bin/env python3
# analyze-c2.py — сводка по пробам цикла 2 из jsonl (строки summary от parN.py): decode tok/s, TTFT, токены, finish.
# usage: analyze-c2.py <jsonl>... [--skip PREFIX]   (--skip TAGPREFIX: отбросить записи с этим префиксом, напр. ложные ярлыки)
import json, sys, re
files = [a for a in sys.argv[1:] if not a.startswith('--')]
skip = [sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == '--skip']
rows = {}
order = []
for f in files:
    for line in open(f, encoding='utf-8'):
        try:
            d = json.loads(line)
        except Exception:
            continue
        s = d.get('summary')
        if not s:
            continue
        tag = s['tag']
        if any(tag.startswith(p) for p in skip):
            continue
        m = re.match(r'(R\d+)-(.+?)-(\d+k-r\d+|128k-r\d+|warm|ru_grammar|reason_math|code_python|tech_kv|s[1-5])$', tag)
        if not m:
            continue
        rnd, var, probe = m.groups()
        rows.setdefault((var, probe), []).append((rnd, s))
        if (var, probe) not in order:
            order.append((var, probe))
probes = ['warm', 's1', 's2', 's3', 's4', 's5', 'ru_grammar', 'reason_math', 'code_python', 'tech_kv', '8k-r1', '8k-r2', '8k-r3', '128k-r1','128k-r2','128k-r3']
variants = []
for v, p in order:
    if v not in variants:
        variants.append(v)
print('probe | variant: decode tok/s (ttft s, tokens, finish) per round')
for p in [q for q in probes if q != "128k-r1"] + ["128k-r1"] + ["128k-r2", "128k-r3"]:
    for v in variants:
        if (v, p) not in rows:
            continue
        cells = []
        for rnd, s in rows[(v, p)]:
            t = s['ttfts_s'][0]
            cells.append(f"{s['agg_decode_correct_tok_s']:>6} ({t:6.2f}s, {s['total_tokens']}, {','.join(s['finishes'])}){' ERR' if s['errors'] else ''}")
        print(f"{p:12s} {v:7s} " + ' | '.join(cells))
print('--- means per variant (all rounds pooled)')
for v in variants:
    def vals(keys):
        out = []
        for (vv, p), lst in rows.items():
            if vv == v and p in keys:
                out += [s['agg_decode_correct_tok_s'] for _, s in lst]
        return out
    def tt(keys):
        out = []
        for (vv, p), lst in rows.items():
            if vv == v and p in keys:
                out += [s['ttfts_s'][0] for _, s in lst]
        return out
    short = vals(['ru_grammar', 'reason_math', 'code_python', 'tech_kv'])
    k8 = vals(['8k-r1', '8k-r2', '8k-r3','8k-r4','8k-r5'])
    k128 = vals(['128k-r1','128k-r2','128k-r3'])
    ds = vals(['s2','s3','s4','s5']); ds1 = vals(['s1'])
    mean = lambda a: (sum(a) / len(a)) if a else float('nan')
    print(f"{v:7s} DET short s2-s5 {mean(ds):6.1f} (n={len(ds)}) | s1 {mean(ds1):6.1f} | 8K {mean(k8):6.1f} (n={len(k8)}) | 128K {mean(k128):6.1f} (n={len(k128)}) | ttft 8K {mean(tt(['8k-r1','8k-r2','8k-r3','8k-r4'])):5.2f}s ttft 128K r1 {mean(tt(['128k-r1'])):6.2f}s r2 {mean(tt(['128k-r2'])):5.2f}s")
    print(f"{v:7s} short {mean(short):6.1f} (n={len(short)})  8K {mean(k8):6.1f} (n={len(k8)})  128K {mean(k128):6.1f} (n={len(k128)})  "
          f"ttft 8K {mean(tt(['8k-r1','8k-r2','8k-r3','8k-r4','8k-r5'])):5.2f}s  ttft 128K {mean(tt(['128k-r1','128k-r2','128k-r3'])):6.2f}s  "
          f"tok128 {[s['total_tokens'] for (vv,p),l in rows.items() if vv==v and p=='128k-r1' for _,s in l]}")
