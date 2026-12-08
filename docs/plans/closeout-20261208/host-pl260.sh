#!/usr/bin/env bash
# host-pl260.sh — Power Limit 260 Вт для двух RTX 3080 лаборатории (CT128, слоты 5 и 6).
#
# Выполняется на Proxmox HOST (вне контейнеров). OTHER GPUs не затрагивает:
# отбор только по шинам слотов 5 (C1:00.0) и 6 (01:00.0) И проверке имени «3080»;
# RTX 3090 (CT131, шина 82:00.0) и RTX 5060 Ti (CT127, слот 7) скрипт отказывается трогать.
#
# Использование (HOST):
#   host-pl260.sh --dry-run   # показать, какие карты будут выбраны, ничего не менять
#   host-pl260.sh             # установить PL 260 Вт
#
# Откат: nvidia-smi -i <index> -pl 320 (заводской PL) или перезагрузка HOST.
set -euo pipefail

PL_W=260
BUSES=("c1:00.0" "01:00.0")   # слот 5 и слот 6 (RTX 3080 20 GB, CT128)
DRY=0
case "${1:-}" in
  --dry-run) DRY=1 ;;
  "") ;;
  *) echo "Использование: $0 [--dry-run]" >&2; exit 2 ;;
esac

command -v nvidia-smi >/dev/null 2>&1 || { echo "ERROR: nvidia-smi не найден (запускать на HOST?)" >&2; exit 1; }

# Собираем соответствие «шина -> index, имя»
declare -A BUS_INDEX BUS_NAME
while IFS=',' read -r idx name bus; do
  idx="${idx//[[:space:]]/}"
  bus="${bus//[[:space:]]/}"
  name="${name#"${name%%[![:space:]]*}"}"          # trim left
  BUS_INDEX["${bus,,}"]="$idx"
  BUS_NAME["${bus,,}"]="$name"
done < <(nvidia-smi --query-gpu=index,name,pci.bus_id --format=csv,noheader)

matched=()
for b in "${BUSES[@]}"; do
  # bus_id может идти с доменом: 00000000:c1:00.0 — сравниваем по суффиксу
  for bus in "${!BUS_INDEX[@]}"; do
    if [[ "$bus" == *"$b" ]]; then
      matched+=("${BUS_INDEX[$bus]}")
      if [[ "${BUS_NAME[$bus],,}" != *3080* ]]; then
        echo "ERROR: на шине лаборатории ($bus) не RTX 3080: ${BUS_NAME[$bus]} — останов, ничего не изменено" >&2
        exit 1
      fi
    fi
  done
done

if [ "${#matched[@]}" -ne 2 ]; then
  echo "ERROR: ожидалось ровно 2 карты на шинах ${BUSES[*]}, найдено ${#matched[@]} (${matched[*]:-none}) — останов, ничего не изменено" >&2
  echo "Проверьте на HOST: nvidia-smi --query-gpu=index,name,pci.bus_id --format=csv" >&2
  exit 1
fi

for idx in "${matched[@]}"; do
  cur=$(nvidia-smi -i "$idx" --query-gpu=power.limit --format=csv,noheader,nounits)
  if [ "$DRY" -eq 1 ]; then
    echo "DRY-RUN: GPU $idx — текущий PL ${cur} Вт, был бы установлен ${PL_W} Вт"
  else
    nvidia-smi -i "$idx" -pl "$PL_W"
    echo "OK: GPU $idx — PL ${cur} Вт -> ${PL_W} Вт"
  fi
done
[ "$DRY" -eq 1 ] || echo "Готово. Проверка: nvidia-smi --query-gpu=index,name,power.limit --format=csv"