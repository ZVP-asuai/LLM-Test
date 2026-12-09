# c5-finalize.sh — CT128 (stdin), конец цикла 5: основной конфиг прода config-run.json := PIN (только если он побайтно равен
# резервной копии config-run.json.pre-cycle5-20261209), разбор окон, сводный анализ, итоговое состояние, проверка «хвостов».
R=/var/lib/strata-data/strata-restored-20261208; D=/root/strata-research-20261208; D2=/var/lib/strata-data/strata-research-20261208
echo "=== FINALIZE $(date +%T)"
if cmp -s $R/config-run.json $R/config-run.json.pre-cycle5-20261209; then
  cp -f $D2/c2-PIN.json $R/config-run.json && chmod 644 $R/config-run.json && echo "config-run.json := PIN; исходный сохранён как config-run.json.pre-cycle5-20261209"
else
  echo "config-run.json НЕ равен резервной копии — оставлен без изменений"
fi
sha256sum $R/config-run.json $R/config-run-pin.json $R/config-run.json.pre-cycle5-20261209 | cut -c1-110
cmp -s $R/config-run.json $D2/c2-PIN.json && echo "config-run.json == c2-PIN.json (побайтно)"
python3 $D/c5-windows-analyze.py > $D/c5-windows.txt 2>&1; echo "windows RC=$?"
bash $D/c5-analysis.sh > $D/c5-analysis.txt 2>&1; echo "analysis RC=$?"
bash $D/c5-fin.sh > $D/c5-fin.txt 2>&1; echo "fin RC=$?"
sed -n '/clean windows/,$p' $D/c5-windows.txt | cut -c1-150
cat $D/c5-fin.txt | cut -c1-230
echo "-- leftovers:"; pgrep -fa "while :; do|timeout 70|c5-synth|parC2|stageQ|chain-cycle|c5-arm" | cut -c1-120; echo "leftover_check_done $(date +%T)"
