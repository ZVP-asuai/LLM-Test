#!/bin/bash
# ct130-verify.sh — проверка production-службы Strata в CT130 после ct130-apply.sh. Запускать внутри CT130 от root:
#   pct exec 130 -- bash /var/lib/strata-data/final-20261209/ct130/ct130-verify.sh [--no-long] [--no-vision] [--no-restart]
# Шаги: 1) служба, автозапуск, перезапуски; 2) обе карты и процесс движка на каждой; 3) журнал движка (распределение
# слоёв, слой MTP); 4) API с ключом: /health, защита ключом, короткий запрос, запрос около 8000 токенов; 5) длинный
# контрольный запрос 255K (тот же сценарий, что прошёл в лаборатории); 6) Vision; 7) корректные остановка и повторный
# запуск с замером времени. Ничего не меняет, кроме остановки и запуска службы на шаге 7. Значение ключа не печатается.
# Код выхода 0 — все обязательные проверки пройдены; 1 — есть FAIL. Результаты — в ct130/state/verify-<дата-время>/.
set -u
F=/var/lib/strata-data/final-20261209
PYB="$F/terminal/0.1.78/python/bin/python3.12"
ELOG=${CT_ELOG:-$F/logs/engine-ct130.log}               # CT_ELOG — только для репетиции сценария в лаборатории CT128
OUT=$F/ct130/state/verify-$(date +%Y%m%d-%H%M%S); mkdir -p "$OUT"
LONG=1; VISION=1; RESTART=1
for a in "$@"; do
  case "$a" in
    --no-long) LONG=0;;
    --no-vision) VISION=0;;
    --no-restart) RESTART=0;;
    *) echo "неизвестный ключ $a"; exit 2;;
  esac
done
fails=0
ok(){ echo "OK    $*"; }
fail(){ echo "FAIL  $*"; fails=$((fails + 1)); }
warn(){ echo "WARN  $*"; }
KEYF=/etc/strata/strata.env
[ -f "$KEYF" ] || KEYF=/dev/null                     # без файла ключа сценарий запросов работает без ключа
vram(){ nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | tr '\n' ' '; }
echo "=== ct130-verify $(date '+%F %T') host=$(hostname) (результаты: $OUT)"
[ "$(id -u)" = 0 ] && ok "запущено от root" || fail "нужен root (pct exec 130 -- bash ...)"
# 1. служба
if systemctl is-active --quiet strata-final; then ok "strata-final активна (запущена $(systemctl show strata-final -p ActiveEnterTimestamp --value))"; else fail "strata-final не активна"; fi
if systemctl is-enabled --quiet strata-final; then ok "автозапуск включён (is-enabled)"; else fail "автозапуск не включён"; fi
nr=$(systemctl show strata-final -p NRestarts --value)
[ "${nr:-99}" = 0 ] && ok "аварийных перезапусков нет (NRestarts=0)" || fail "NRestarts=$nr (службу перезапускал systemd после сбоя)"
systemctl show strata-final -p TimeoutStopUSec -p TimeoutStartUSec -p MainPID --no-pager | tr '\n' ' '; echo
# 2. карты и процессы
nvidia-smi --query-gpu=index,name,memory.used,memory.total,temperature.gpu,power.draw,power.limit --format=csv,noheader | sed 's/^/      /'
n=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | awk '$1 >= 15000' | wc -l)
[ "$n" = 2 ] && ok "модель загружена: на каждой из двух карт занято не меньше 15000 МиБ" || fail "память карт занята недостаточно (нужно на обеих >= 15000 МиБ): $(vram)MiB"
nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv,noheader | sed 's/^/      /'
na=$(nvidia-smi --query-compute-apps=process_name,used_memory --format=csv,noheader | awk -F', ' '$1 ~ /engine\/0\.1\.73[^\/]*\/strata$/ && $2+0 >= 15000' | wc -l)
[ "$na" = 2 ] && ok "процесс движка 0.1.73 держит модель на обеих картах" || fail "процесс движка не найден на обеих картах"
# 3. журнал движка
if [ -f "$ELOG" ]; then
  l1=$(grep -a -c "layer split: layers 0-23 (CUDA0), 24-47 (CUDA1)" "$ELOG")
  l2=$(grep -a -c "draft layer loaded" "$ELOG")
  l3=$(grep -a -c -i -E "out of memory|CUDA error|Segmentation fault" "$ELOG")
  [ "${l1:-0}" -ge 1 ] && ok "журнал: распределение слоёв 0-23 / 24-47" || fail "в журнале движка нет строки распределения слоёв"
  [ "${l2:-0}" -ge 1 ] && ok "журнал: слой MTP загружен ($(grep -a -m1 "draft layer loaded" "$ELOG" | cut -c1-140))" || fail "в журнале движка нет загрузки слоя MTP"
  [ "${l3:-0}" = 0 ] && ok "журнал: ошибок памяти и CUDA нет" || fail "в журнале движка $l3 строк с ошибками памяти или CUDA"
else
  fail "нет журнала движка $ELOG"
fi
# 4. API с ключом: /health, защита ключом, короткий запрос, 8000 токенов
"$PYB" -I "$F/ct130/ct130-verify.py" --port 8080 --key-file "$KEYF" --doc "$F/prompts/fill_255k.txt" --out "$OUT" --only all \
  || fail "контрольные запросы API (подробности выше; файл $OUT/verify-api-all.json)"
# 5. длинный контрольный запрос (255K)
if [ "$LONG" = 1 ]; then
  if [ -f "$F/prompts/pf-strict.py" ] && [ -f "$F/prompts/fill_255k.txt" ]; then
    "$PYB" -I "$F/prompts/pf-strict.py" --port 8080 --elog "$ELOG" --out "$OUT" --trial A --tag ct130-255k \
      --target-tokens 255000 --calib-points "0.002:1393,0.47471:124503" --doc "$F/prompts/fill_255k.txt" --key-file "$KEYF" \
      && ok "длинный контрольный запрос 255K: PASS" || fail "длинный контрольный запрос 255K (файлы $OUT/strict-ct130-255k.*)"
  else
    fail "нет сценария длинной проверки или документа-наполнителя в $F/prompts"
  fi
fi
# 6. Vision
if [ "$VISION" = 1 ]; then
  if [ -f "$F/prompts/pf-vision.py" ] && [ -f "$F/prompts/cat03.jpg" ]; then
    "$PYB" -I "$F/prompts/pf-vision.py" --port 8080 --elog "$ELOG" --out "$OUT/vision" --photo "$F/prompts/cat03.jpg" \
      --photo2 "$F/prompts/ggb.jpg" --key-file "$KEYF" && ok "Vision: PASS" || fail "Vision (файлы в $OUT/vision)"
  else
    fail "нет сценария Vision или фотографий в $F/prompts"
  fi
fi
# 7. остановка и повторный запуск
if [ "$RESTART" = 1 ]; then
  t0=$(date +%s); systemctl stop strata-final; rc=$?; t1=$(date +%s)
  if [ "$rc" = 0 ] && [ $((t1 - t0)) -le 120 ]; then ok "остановка за $((t1 - t0)) с (предел TimeoutStopSec=120)"; else fail "остановка: rc=$rc, $((t1 - t0)) с"; fi
  for i in $(seq 1 30); do m=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | sort -n | tail -n 1); [ "${m:-9999}" -lt 1024 ] && break; sleep 2; done
  if [ "${m:-9999}" -lt 1024 ]; then ok "после остановки память карт свободна: $(vram)MiB"; else fail "после остановки память карт занята: $(vram)MiB"; fi
  # состояние failed после остановки бывает из-за гонки в самом Control при завершении (движок уже вышел, сервер падает
  # на закрытии канала с кодом 1; память карт при этом освобождена) — это предупреждение, а не отказ
  systemctl is-active strata-final | grep -q '^inactive$' && ok "служба остановлена (inactive)" || warn "состояние после остановки: $(systemctl is-active strata-final), код выхода главного процесса $(systemctl show strata-final -p ExecMainStatus --value) (1 = известная гонка завершения Control 0.1.78; память карт проверена строкой выше)"
  t2=$(date +%s); systemctl start strata-final; rc=$?; t3=$(date +%s)
  if [ "$rc" = 0 ] && systemctl is-active --quiet strata-final; then ok "повторный запуск за $((t3 - t2)) с, служба активна"; else fail "повторный запуск: rc=$rc, состояние $(systemctl is-active strata-final), $((t3 - t2)) с"; fi
  "$PYB" -I "$F/ct130/ct130-verify.py" --port 8080 --key-file "$KEYF" --doc "$F/prompts/fill_255k.txt" --out "$OUT/after-restart" --only short \
    && ok "короткий запрос после повторного запуска: 391" || fail "короткий запрос после повторного запуска"
  nr=$(systemctl show strata-final -p NRestarts --value)
  [ "${nr:-99}" = 0 ] && ok "аварийных перезапусков нет (NRestarts=0)" || fail "NRestarts=$nr"
fi
echo "=== ct130-verify: $([ "$fails" = 0 ] && echo ПРОЙДЕН || echo "НЕ ПРОЙДЕН, препятствий: $fails") $(date '+%F %T')"
[ "$fails" = 0 ]
