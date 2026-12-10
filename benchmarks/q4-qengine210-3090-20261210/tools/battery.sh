#!/bin/bash
# battery.sh <Ватт> <sweep> [доп. аргументы] -- точка входа внутри CT128, которую host-скрипт вызывает как
#   pct exec 128 -- bash /root/q4lab/battery.sh 280 matrix1
# Мощность к этому моменту уже выставлена на хосте по UUID карты; батарея Power Limit не меняет, только
# проверяет, что выставлено ровно столько, сколько заявлено (иначе rc=2 — стой не готов).
# Каждый прогон дописывается в /root/q4lab/results/runs.jsonl сразу по окончании, телеметрия — в results/tele.
# sweep: ab300 | matrix1 | matrix2 | ctl | qual | opt:<a|b|c> | soak | extra:<что именно>.
# Коды выхода: 0 — всё валидно; 1 — часть прогонов не валидна; 2 — ошибка подготовки; 3 — файл STOP;
# 10 — перегрев (70 °C). Хост по коду 10 останавливает серию и возвращает 300 Вт.
set -u
LAB=/root/q4lab
[ $# -ge 2 ] || {
  echo "usage: battery.sh <watts> <ab300|matrix1|matrix2|ctl|qual|extra:what> [--ctx ...] [--blocks N]" >&2
  exit 2
}
case $1 in
  '' | *[!0-9]*) echo "battery.sh: мощность '$1' — не число" >&2; exit 2 ;;
esac
cd "$LAB" || exit 2
[ -f q4_bench.py ] || { echo "battery.sh: нет $LAB/q4_bench.py" >&2; exit 2; }
# Q4_IMAGE/Q4_IMAGE2 (vision test images) live in env.sh; q4_engine.sh loads it too, harmless to source again.
# shellcheck disable=SC1091
[ -f "$LAB/env.sh" ] && . "$LAB/env.sh"
exec python3 -u q4_bench.py battery --pl "$1" --sweep "$2" "${@:3}"
