#!/bin/bash
# needle2-wait.sh — повторная проверка 256K с полным запасом токенов на ответ (3000 вместо 1200): ждёт, когда финальный юнит
# снова будет запущен по завершении финальной проверки, и выполняет тот же промпт. Запускается только внутри лимита
# лабораторных работ (иначе пишется SKIPPED). Если финальная конфигурация не прошла и возвращён прежний прод — выход.
F=/var/lib/strata-data/final-20261209; T=$F/tests
DL=$(( $(cat $F/LAB_CLOCK_START) + 3600 ))
while ! grep -q "FINAL_STATE" $T/endstate.out 2>/dev/null; do
  [ "$(date +%s)" -gt $((DL + 120)) ] && { echo "SKIPPED: no end state within $(date +%T)" > $T/needle2.log; exit 0; }
  sleep 2
done
if grep -q "previous-prod-restore" $T/endstate.out; then
  echo "SKIPPED: final unit is not the end state ($(tail -n 1 $T/endstate.out))" > $T/needle2.log; exit 0
fi
if [ $(( $(date +%s) + 130 )) -gt "$DL" ]; then echo "SKIPPED: lab time limit ($(date +%T))" > $T/needle2.log; exit 0; fi
echo "NEEDLE2 start $(date +%T)" > $T/needle2.log
python3 $F/bin/final-needle.py --port 8080 --elog $F/logs/engine.log --out $T --tag final-full --max-tokens 3000 >> $T/needle2.log 2>&1
echo "NEEDLE2 end $(date +%T)" >> $T/needle2.log
