D=/root/strata-research-20261208; A=$D/c5-q-C9-PIN
echo "##### PIN C_debug VISIBLE"; sed -n '/=== VISIBLE ===/,/=== REASONING ===/p' $A/answers/C_debug.txt | head -c 5200
echo; echo "##### PIN model_code.py (extracted) head"; head -c 1500 $A/iso/C_debug/model_code.py
echo; echo "##### defs in answer"; grep -n -E "def |class " $A/answers/C_debug.txt | cut -c1-160
echo "##### BASE C_debug VISIBLE (code part)"; sed -n '/=== VISIBLE ===/,/=== REASONING ===/p' $D/c5-q-C9-BASE/answers/C_debug.txt | grep -n -E "def |class |```" | cut -c1-160
echo "##### progress"; grep -aE "^=== |^--- |^STAGEQ5" $D/chain-C9.console | cut -c1-160; tail -n 2 $D/c5-q-C9-PIN.console | cut -c1-400; echo "NOW $(date +%T)"
