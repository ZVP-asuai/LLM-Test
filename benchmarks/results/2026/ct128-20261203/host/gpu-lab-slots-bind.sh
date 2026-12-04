#!/usr/bin/env bash
# gpu-lab-slots-bind.sh — привязка узлов GPU контейнеров CT127 и CT128 к текущим /dev/nvidiaN по слоту (PCI-адресу).
#
# 04.12.2026: после замены карт владельцем и перезагрузок HOST номера /dev/nvidiaN сместились, конфигурации
# контейнеров остались прежними — CT128 получил карту слота 7 вместо RTX 3090, а CT127 — RTX 3090 вместо своей карты.
# Номера minor выдаются драйвером в порядке инициализации и между загрузками не сохраняются.
#
# Распределение владельца (04.12.2026 18:09): CT127 — карта слота 7; CT128 — остальные три (слоты 1, 5, 6).
# Что делает: для каждого узла находит по PCI-адресу слота текущий minor и, если он другой, исправляет конфигурацию
# через pct set. Работающий контейнер не трогается. Идемпотентно. Карта в слоте сверяется с ожидаемой:
# расхождение — предупреждение и код возврата 1 (юнит виден как failed), привязка при этом всё равно по слоту.
#
#   gpu-lab-slots-bind.sh [--dry-run]
#   CT=128 CONF=/путь/к/копии.conf gpu-lab-slots-bind.sh --dry-run     — проверка логики на копии, без pct
set -u
DRY=0; [ "${1:-}" = --dry-run ] && DRY=1
ONLY=${CT:-}                                     # пусто — все контейнеры списка
PCT=${PCT:-/usr/sbin/pct}
# контейнер:узел → PCI-адрес слота
declare -A SLOT=(
  [128:dev0]="0000:82:00.0"   # CT128, слот 1: RTX 3090
  [128:dev4]="0000:c1:00.0"   # CT128, слот 5: RTX 3080 20 GB
  [128:dev5]="0000:01:00.0"   # CT128, слот 6: RTX 3080 20 GB
  [127:dev0]="0000:81:00.0"   # CT127, слот 7: RTX 3080 20 GB
)
# ожидаемая карта в слоте на 04.12.2026 (только для предупреждения)
declare -A CARD=(
  [0000:82:00.0]="GPU-c09aac19-fd84-407a-8c4c-064b2b6eb6f2"
  [0000:c1:00.0]="GPU-b7699725-1a85-e056-dfc3-74c6495187b6"
  [0000:01:00.0]="GPU-367a0837-21e4-64b8-d522-5cc3cf7297b2"
  [0000:81:00.0]="GPU-aa42097d-2b47-ab10-22a4-dd204c234933"
)

# ожидание драйвера при загрузке: до 60 с
for _ in $(seq 1 30); do
  ls /proc/driver/nvidia/gpus >/dev/null 2>&1 && break
  sleep 2
done
declare -A NODE=() UUID_AT=()                     # PCI-адрес → /dev/nvidiaN и UUID карты в слоте
for gdir in /proc/driver/nvidia/gpus/*; do
  [ -f "$gdir/information" ] || continue
  bus=$(basename "$gdir" | tr 'A-F' 'a-f')
  minor=$(sed -n 's/^Device Minor:[[:space:]]*//p' "$gdir/information")
  uuid=$(sed -n 's/^GPU UUID:[[:space:]]*//p' "$gdir/information")
  [ -n "${minor:-}" ] && NODE[$bus]=/dev/nvidia$minor
  [ -n "${uuid:-}" ] && UUID_AT[$bus]=$uuid
done
[ "${#NODE[@]}" -gt 0 ] || { echo "no NVIDIA GPUs in /proc/driver/nvidia after 60 s: configs untouched"; exit 1; }

containers() { [ -n "$ONLY" ] && echo "$ONLY" || printf '%s\n' "${!SLOT[@]}" | cut -d: -f1 | sort -un; }
rc=0
for ct in $(containers); do
  conf=${CONF:-/etc/pve/lxc/$ct.conf}
  real=/etc/pve/lxc/$ct.conf
  [ -f "$conf" ] || { echo "CT$ct: $conf not found"; rc=1; continue; }
  if [ "$conf" = "$real" ] && [ "$DRY" = 0 ] && [ "$("$PCT" status "$ct" 2>/dev/null | awk '{print $2}')" = running ]; then
    echo "CT$ct is running: config untouched (devices of a running container are not rebound)"
    continue
  fi
  args=()                                        # индексный массив: чередование --devN и значения
  for key in $(printf '%s\n' "${!SLOT[@]}" | grep "^$ct:" | sort); do
    dev=${key#*:}
    bus=${SLOT[$key]}
    want=${NODE[$bus]:-}
    if [ -z "$want" ]; then
      echo "CT$ct: $dev: no GPU at $bus, line untouched"
      rc=1
      continue
    fi
    if [ "${UUID_AT[$bus]:-}" != "${CARD[$bus]:-}" ]; then
      echo "WARNING CT$ct: $dev: slot $bus holds ${UUID_AT[$bus]:-unknown}, expected ${CARD[$bus]:-unknown} — cards were moved again"
      rc=1
    fi
    line=$(sed -n "s/^$dev: \(.*\)$/\1/p" "$conf" | head -1)
    if [ -z "$line" ]; then
      echo "CT$ct: $dev line not found in $conf: nothing to bind"
      continue
    fi
    cur=$(printf '%s\n' "$line" | sed -n 's/^path=\(\/dev\/nvidia[0-9]*\).*/\1/p')
    mode=$(printf '%s\n' "$line" | sed -n 's/^[^,]*\(,mode=[0-9]*\).*/\1/p')
    if [ "$cur" = "$want" ]; then
      echo "CT$ct: $dev already $want ($bus)"
      continue
    fi
    echo "CT$ct: $dev ${cur:-?} -> $want ($bus)"
    args+=(--"$dev" "path=$want$mode")
  done
  if [ "$DRY" = 1 ]; then
    [ "${#args[@]}" -gt 0 ] && echo "dry run: would run: pct set $ct ${args[*]}"
    continue
  fi
  if [ "${#args[@]}" -gt 0 ]; then
    [ "$conf" = "$real" ] && cp "$conf" "/root/ct$ct-conf-backup-$(date +%Y%m%d-%H%M%S)-slots-bind.conf"
    "$PCT" set "$ct" "${args[@]}" || { echo "CT$ct: pct set failed"; rc=1; continue; }
    echo "CT$ct: rebound ${#args[@]} device(s) by slot"
  fi
done
exit $rc
