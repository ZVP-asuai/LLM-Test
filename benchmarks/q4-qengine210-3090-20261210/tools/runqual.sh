#!/bin/bash
# runqual.sh -- точечный запуск quality-серии (этап «качество»: длинные контексты 32K/128K, русские задачи,
# программирование, логика, Function Calling, Vision на обоих движках) без хост-обвязки Power Limit:
# мощность уже выставлена в 300 Вт, движки перезагружаются внутри CT128.
# Запускается отсоединённо (setsid nohup), завершение помечается строкой QUAL_DONE rc=<код> в results/qual.out.
# Нужен именно файл-скрипт, а не «nohup ... &» в конце ssh-команды: иначе в фон уходит вся цепочка,
# и загрузка файла обрывается на середине.
set -u
LAB=/root/q4lab
cd "$LAB" || exit 2
# shellcheck disable=SC1091
. "$LAB/env.sh"
# STOP НЕ удаляем безусловно (см. runextra.sh): защитник хоста мог выставить его на время ООМ-давления.
if [ -e "$LAB/STOP" ]; then
  echo "ВНИМАНИЕ: $LAB/STOP уже существует — серия встанет на первой безопасной точке; удалить вручную." >&2
fi
bash "$LAB/battery.sh" 300 qual > "$LAB/results/qual.out" 2>&1
echo "QUAL_DONE rc=$?" >> "$LAB/results/qual.out"
