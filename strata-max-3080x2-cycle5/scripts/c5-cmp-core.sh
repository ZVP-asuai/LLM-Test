D=/root/strata-research-20261208
cmpjson() { python3 - "$1" <<'EOF'
import json,sys
for l in open(sys.argv[1]):
    r=json.loads(l); t=r['tag']
    if isinstance(r.get('code_check'),dict): r['code_check']=r['code_check'].get('code_check')
    if r.get('tool_calls'): r['tool_calls']=[(x['function']['name'],x['function'].get('arguments')) for x in r['tool_calls']]
    print(t, 'fin=%s ct=%s pt=%s vis=%s reas=%s t=%s' % (r.get('finish_reason'), r.get('completion_tokens'), r.get('prompt_tokens'), r.get('visible_chars'), r.get('reasoning_chars'), r.get('total_s')), r.get('code_check',''), r.get('needle_check',''), r.get('tool_calls',''), r.get('error',''))
EOF
}
vis() { sed -n '/=== VISIBLE ===/,/=== REASONING ===/p' "$1" | grep -v "=== REASONING ==="; }
echo "##### HISTORY"
for f in /root/strata-phase2-20261208/stageC/qualityC.jsonl $D/stageq2/qualityQ.jsonl; do echo "== $f"; [ -f "$f" ] && cmpjson "$f" | cut -c1-330; done
echo "##### ROUND C9"
for T in BASE PIN; do echo "== $T"; cmpjson $D/c5-q-C9-$T/qualityQ.jsonl | cut -c1-330; done
if [ -n "${TASKS:-}" ]; then
  IFS=, read -ra A <<< "$TASKS"
  for t in "${A[@]}"; do for T in BASE PIN; do echo "##### $T $t"; vis $D/c5-q-C9-$T/answers/$t.txt | head -c ${LIM:-1500}; echo; done; done
fi
