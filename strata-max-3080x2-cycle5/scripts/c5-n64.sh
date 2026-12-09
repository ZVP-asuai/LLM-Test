D=/root/strata-research-20261208
A=$D/c5-q-C9-BASE/answers
echo "=== needle_64k visible"; sed -n '/=== VISIBLE ===/,/=== REASONING ===/p' $A/needle_64k.txt | head -c 1500
echo; echo "=== needle_64k reasoning tail"; tail -c 1800 $A/needle_64k.txt
echo; echo "=== math visible"; sed -n '/=== VISIBLE ===/,/=== REASONING ===/p' $A/C_math.txt | head -c 1200
echo; echo "=== prompt math"; cat /root/q-strata/q_reason_math.txt
