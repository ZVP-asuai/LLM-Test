#!/bin/bash
# runopt.sh — вечерний оптимизационный раунд ТЗ от 10.12 (варианты A/B/C на 360K) без хост-обвязки Power
# Limit: мощность уже выставлена в 300 Вт, движки перезагружаются внутри CT128.
# Варианты идут строго по одному изменению: каждый — своя загрузка движка (перезапуск сбрасывает KV/prefix-кэш).
# Гигиена RAM (FLASH_KV_ARCHIVE_GB=12, QE_MEM_MARGIN_GB=16 в OPT_HYGIENE) одинакова для всех вариантов —
# это не тюнинг скорости, а защита хоста от OOM (см. docs/RAM-GROWTH-RU.md).
# Использование: runopt.sh [a b c]   (по умолчанию: a b c)
# Запускается отсоединённо (setsid nohup) файлом-скриптом, а не «nohup ... &» в хвосте ssh-команды (баг №9):
# завершение помечается строкой OPT_DONE в results/opt.out, каждый вариант — отдельной строкой VARIANT_<v> rc=<код>.
set -u
LAB=/root/q4lab
VARS="${*:-a b c}"
cd "$LAB" || exit 2
# shellcheck disable=SC1091
. "$LAB/env.sh"
# Термика 360K с длинной генерацией (опыт 10.12, 15:18): прогон 50 c prefill + 3-4k токенов decode
# разогревает карту до 66-70 °C; дефолтный cooldown (старт при <=48 °C, но не дольше 240 с, и раньше —
# если охлаждение «залёг») успевал не всегда, третий прогон встал по 70 °C. Для opt-серии: ждём <=50 °C
# до 15 минут, «залегаем» позже (90 с вместо 30). Порог останова 70 °C не меняем (ТЗ/HANDOFF).
export Q4_COOL_TO="${Q4_COOL_TO:-50}" Q4_COOL_MAX_S="${Q4_COOL_MAX_S:-900}" Q4_COOL_STABLE_S="${Q4_COOL_STABLE_S:-90}"
# STOP НЕ удаляем безусловно (см. runextra.sh): его мог выставить защитник хоста или человек.
if [ -e "$LAB/STOP" ]; then
  echo "ВНИМАНИЕ: $LAB/STOP уже существует — серия встанет на первой безопасной точке; удалить вручную." >&2
fi
OUT=$LAB/results/opt.out
{
  echo "=== opt round start $(date -Is): варианты $VARS, ctx 360000, 300 W, reps 3"
  for v in $VARS; do
    bash "$LAB/battery.sh" 300 "opt:$v" --reps 3
    echo "VARIANT_$v rc=$?"
  done
} > "$OUT" 2>&1
echo "OPT_DONE" >> "$OUT"
