#!/bin/bash
# runextra.sh -- этап «оптимизация длинного контекста» (пункт 3 задания): по одному A/B на каждый тюнинг-режим
# 2.1.0. Контекст только 262K: 360K в текущем соседстве со strata (CT130, ~110 ГБ) хост уже не переваривает —
# на 360K был OOM в 12:22. Порядок важен: A/B идут первыми, а последней поднимается ЧИСТАЯ 2.1.0 (штатный
# профиль без экспериментального окружения) — это и есть разворачиваемый движок.
# Завершение помечается EXTRA_DONE; коды выходов каждой части — отдельными строками.
set -u
LAB=/root/q4lab
cd "$LAB" || exit 2
# shellcheck disable=SC1091
. "$LAB/env.sh"
# STOP НЕ удаляем безусловно: его мог выставить защитник хоста (q4-memguard.sh) или человек, и автоснятие
# включало серию ровно тогда, когда останавливаться ещё рано. Флаг убирает человек перед новым стартом.
if [ -e "$LAB/STOP" ]; then
  echo "ВНИМАНИЕ: $LAB/STOP уже существует — серия встанет на первой безопасной точке; удалить вручную." >&2
fi
OUT=$LAB/results/extra.out
{
  echo "=== part A: FLASH_DYN_SLOTS 0 vs 1, ctx 262K, 300 W ==="
  bash "$LAB/battery.sh" 300 extra:dynslots --ctx 262144
  echo "PART_A rc=$?"
  echo "=== part B: --prefill-chunk-idle default vs 16384, ctx 262K, 300 W ==="
  bash "$LAB/battery.sh" 300 extra:chunk --ctx 262144
  echo "PART_B rc=$?"
  echo "=== part C: поднимаем чистую 210 (штатный профиль) + vision как дешёвую проверку живости ==="
  bash "$LAB/battery.sh" 300 extra:vision
  echo "PART_C rc=$?"
} > "$OUT" 2>&1
echo "EXTRA_DONE" >> "$OUT"
