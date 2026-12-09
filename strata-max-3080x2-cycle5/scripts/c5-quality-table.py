#!/usr/bin/env python3
# c5-quality-table.py — сводная таблица качества BASE против PIN (цикл 5): батарея C9 (stageQ5), перепроверка кода
# точным именем (c5-recheck.txt) и повтор иголки 255K на PIN (c5-q-ARM-PIN).
import json
D = '/root/strata-research-20261208'
def load(p):
    try:
        return [json.loads(l) for l in open(p)]
    except FileNotFoundError:
        return []
B = load(D + '/c5-q-C9-BASE/qualityQ.jsonl'); P = load(D + '/c5-q-C9-PIN/qualityQ.jsonl')
R = load(D + '/c5-q-ARM-PIN/qualityQ.jsonl')
exact = {}
for l in open(D + '/c5-recheck.txt'):
    a = l.split()
    exact[(a[0], a[1].rstrip(':'))] = l.split('->')[1].strip()
def fmt(r):
    if 'error' in r:
        return 'ERROR ' + r['error'][:60]
    s = 'fin=%s ct=%s vis=%s' % (r.get('finish_reason'), r.get('completion_tokens'), r.get('visible_chars'))
    cc = r.get('code_check')
    if isinstance(cc, dict):
        cc = cc.get('code_check')
    if cc:
        s += ' code=%s' % cc
    if r.get('needle_check'):
        n = r['needle_check']
        s += ' needle: codes %s, sum %s -> %s' % (n['codes_found'], 'yes' if n['sum_present'] else 'NO', n['verdict'])
    if r.get('tool_calls'):
        s += ' tool=%s(%s)' % (r['tool_calls'][0]['function']['name'], r['tool_calls'][0]['function']['arguments'])
    return s
print('task | BASE | PIN')
for b, p in zip(B, P):
    print(b['tag'], '|', fmt(b), '|', fmt(p))
    if b['tag'] in ('C_code', 'C_debug'):
        print('   exact-name recheck:', exact.get(('BASE', b['tag'])), '|', exact.get(('PIN', b['tag'])))
for r in R:
    print('PIN retry |', r['tag'], 'fin=%s ct=%s pt=%s vis=%s reas=%s ttft=%s total=%s' % (
        r.get('finish_reason'), r.get('completion_tokens'), r.get('prompt_tokens'), r.get('visible_chars'),
        r.get('reasoning_chars'), r.get('ttft_s'), r.get('total_s')), r.get('needle_check'), r.get('error', ''))
