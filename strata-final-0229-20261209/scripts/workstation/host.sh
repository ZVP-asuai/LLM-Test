#!/usr/bin/env bash
# host.sh — путь на Proxmox HOST (разрешено владельцем 04.12.2026, MASTER TASK GPU LAB).
# Каждая команда пишется в журнал. Обёртка отказывает локально, без SSH, если команда:
#   - обращается к production-контейнерам CT130/CT132 иначе как на чтение (pct status|config);
#   - перезагружает или выключает HOST без ключа --allow-reboot (нужно согласованное окно);
#   - делает PCI reset / setpci / remove на устройстве 81:00.0 (слот 7 исключён из испытаний).
#
# Использование:
#   host.sh '<команда на HOST>'            выполнить через bash -lc
#   host.sh --stdin '<команда на HOST>'    то же, локальный stdin передаётся команде
#   host.sh --allow-reboot '<команда>'     разрешить перезагрузку/выключение HOST
set -euo pipefail

HOST_ALIAS=proxmox
LOG="$(cd "$(dirname "$0")" && pwd)/host-commands.log"
SSH_OPTS=(-o BatchMode=yes -o ConnectTimeout=10 -o ServerAliveInterval=15 -o ServerAliveCountMax=4)
ALLOW_REBOOT=0
[ "${1:-}" = "--allow-reboot" ] && { ALLOW_REBOOT=1; shift; }

log() {
    printf '%s\t%s\t%s\n' "$(date +%FT%T%z)" "$1" "$2" >> "$LOG"
}

deny() {
    echo "host.sh: ОТКАЗАНО: $1" >&2
    log "DENIED" "$1 :: $2"
    exit 3
}

# guard <текст команды> [текст stdin]
guard() {
    local text="$1"$'\n'"${2:-}"
    local m sub id
    while read -r m; do
        [ -n "$m" ] || continue
        sub="$(printf '%s' "$m" | awk '{print $2}')"
        id="$(printf '%s' "$m" | awk '{print $3}')"
        case "$id" in
            130)
                # ТЗ 07.12 (qwen38-qengine-3080x2): CT130 разрешено останавливать/запускать
                # после полного резервного копирования Strata (vzdump 2026-12-07 18:16).
                case "$sub" in
                    status|config|shutdown|start|stop) ;;
                    *) deny "CT$id — production: разрешено чтение и stop/start/shutdown (ТЗ 07.12), получено 'pct $sub $id'" "$text" ;;
                esac ;;
            132)
                case "$sub" in
                    status|config) ;;
                    *) deny "CT$id — production: разрешено только чтение (pct status|config), получено 'pct $sub $id'" "$text" ;;
                esac ;;
        esac
    done < <(printf '%s' "$text" | grep -oE '(pct|vzctl)[[:space:]]+[a-z-]+[[:space:]]+[0-9]+' || true)
    # Слово reboot/shutdown внутри grep-альтернатив ('a|reboot|b') — не команда: перед ней должен стоять
    # начало строки, ; & ( { , а не |.
    if [ "$ALLOW_REBOOT" -eq 0 ] && printf '%s' "$text" | grep -qE '(^|[;&({])[[:space:]]*(sudo[[:space:]]+)?(reboot|poweroff|halt)[[:space:]]*($|[;&|)])|(^|[;&({])[[:space:]]*shutdown[[:space:]]+(-[rhfcF][[:space:]]+)?([0-9]+[[:space:]]+)?now|systemctl[[:space:]]+(reboot|poweroff|halt)'; then
        deny "перезагрузка/выключение HOST — только в согласованное окно (ключ --allow-reboot)" "$text"
    fi
    if printf '%s' "$text" | grep -E '81:00\.0' | grep -qiE 'reset|setpci|/remove|rescan|echo 1 >'; then
        deny "действие с устройством 81:00.0 (слот 7 исключён)" "$text"
    fi
}

case "${1:-}" in
    ''|--help|-h)
        sed -n '2,14p' "$0"
        exit 0
        ;;
    --stdin)
        [ $# -ge 2 ] || { echo "host.sh --stdin '<команда>'" >&2; exit 2; }
        tmp="$(mktemp)"
        cat > "$tmp"
        guard "$2" "$(cat "$tmp")"
        log "HOST [stdin $(wc -c < "$tmp") bytes]" "$2"
        ssh "${SSH_OPTS[@]}" "$HOST_ALIAS" "bash -lc $(printf '%q' "$2")" < "$tmp"
        rc=$?
        rm -f "$tmp"
        exit $rc
        ;;
    -*)
        echo "host.sh: неизвестный ключ '$1'" >&2
        exit 2
        ;;
    *)
        guard "$1"
        log "HOST" "$1"
        exec ssh "${SSH_OPTS[@]}" "$HOST_ALIAS" "bash -lc $(printf '%q' "$1")"
        ;;
esac
