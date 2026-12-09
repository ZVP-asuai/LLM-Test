#!/usr/bin/env bash
# ct128.sh — единственный разрешённый путь в контейнер CT128.
# Делает ровно одно: ssh на Proxmox HOST и выполняет там pct exec 128 -- <команда>.
# Никаких других команд на HOST эта обёртка не умеет.
#
# Использование:
#   ct128.sh '<команда внутри CT128>'            выполнить в CT128 через bash -lc
#   ct128.sh --status                            только pct status 128 (чтение)
set -euo pipefail

HOST_ALIAS=proxmox
CT=128
LOG="$(cd "$(dirname "$0")" && pwd)/ct128-commands.log"
SSH_OPTS=(-o BatchMode=yes -o ConnectTimeout=10 -o ServerAliveInterval=15 -o ServerAliveCountMax=4)

log() {
  printf '%s\t%s\t%s\n' "$(date +%FT%T%z)" "$1" "$2" >> "$LOG"
}

case "${1:-}" in
  ''|--help|-h)
    sed -n '2,10p' "$0"
    exit 0
    ;;
  --status)
    log "pct status $CT" "-"
    exec ssh "${SSH_OPTS[@]}" "$HOST_ALIAS" "pct status $CT"
    ;;
  --stdin)
    # Локальный stdin передаётся в CT128: команда читает его как обычно.
    [ $# -ge 2 ] || { echo "ct128.sh --stdin '<команда>'" >&2; exit 2; }
    log "pct exec $CT [stdin]" "$2"
    exec ssh "${SSH_OPTS[@]}" "$HOST_ALIAS" "pct exec $CT -- bash -lc $(printf '%q' "$2")"
    ;;
  -*)
    echo "ct128.sh: неизвестный ключ '$1'" >&2
    exit 2
    ;;
  *)
    # %q — экранирование для удалённого bash: команда уходит одним аргументом,
    # удалённая оболочка не разбирает её повторно.
    log "pct exec $CT" "$1"
    exec ssh "${SSH_OPTS[@]}" "$HOST_ALIAS" "pct exec $CT -- bash -lc $(printf '%q' "$1")"
    ;;
esac
