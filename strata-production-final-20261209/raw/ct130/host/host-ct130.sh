#!/usr/bin/env bash
# host-ct130.sh — операции переноса финальной конфигурации Strata 0.2.29 в CT130 на Proxmox HOST.
# Разрешено владельцем 09.12.2026 (финальное задание, шаги 0–11 scripts/README-ct130.md): «Да, выполняй сам».
# Каждая команда пишется в общий журнал host-commands.log. Обёртка пропускает ТОЛЬКО команды этого переноса
# и отклоняет всё прочее локально, без SSH:
#   - pct status …; pct config 130 …
#   - pct exec 128 -- bash …/ct130/make-bundle.sh            (сборка комплекта)
#   - pct exec 130 -- …; pct push 130 <комплект> …
#   - pct set 130 --mp0 /mnt/ai-models/models,mp=/mnt/models-store,backup=0,ro=1   (точная строка)
#   - pct resize 130 rootfs +20G                             (точная строка)
#   - vzdump 130 --storage HDD-BACKUP --compress zstd        (точная строка)
#   - llm-gpu status; llm-gpu prod
#   - чтение: df ls du lvs pvs vgs uptime date free hostname; журналы и комплект в /root хоста; tee в /root/ct130-*.log
# CT131 и CT132 недоступны. Перезагрузка и выключение HOST, действия с устройствами PCI отклоняются.
#
# Использование:
#   host-ct130.sh '<команда на HOST>'            выполнить через bash -lc
#   host-ct130.sh --stdin '<команда на HOST>'    то же, локальный stdin передаётся команде
set -euo pipefail

HOST_ALIAS=proxmox
LOG="$(cd "$(dirname "$0")" && pwd)/host-commands.log"
SSH_OPTS=(-o BatchMode=yes -o ConnectTimeout=10 -o ServerAliveInterval=15 -o ServerAliveCountMax=4)

log() {
    printf '%s\t%s\t%s\n' "$(date +%FT%T%z)" "$1" "$2" >> "$LOG"
}

deny() {
    echo "host-ct130.sh: ОТКАЗАНО: $1" >&2
    log "DENIED" "$1 :: $2"
    exit 3
}

ok_segment() {
    local s="$1" w rest
    s="${s#"${s%%[![:space:]]*}"}"
    [ -z "$s" ] && return 0
    read -r w rest <<< "$s"
    case "$s" in
        "pct status"*) return 0;;
        "pct config 130"*) return 0;;
        "pct exec 128 -- bash /var/lib/strata-data/final-20261209/ct130/make-bundle.sh"*) return 0;;
        "pct exec 130 -- "*) return 0;;
        "pct push 130 /root/strata-final-0229-bundle.tar /root/strata-final-0229-bundle.tar"*) return 0;;
        "pct set 130 --mp0 /mnt/ai-models/models,mp=/mnt/models-store,backup=0,ro=1") return 0;;
        "pct set 130 --mp0 /mnt/ai-models/models,mp=/mnt/models-store,backup=0") return 0;;   # исходная строка: восстановление после ошибки 09.12.2026 23:23:53
        "pct resize 130 rootfs +20G") return 0;;
        "vzdump 130 --storage HDD-BACKUP --compress zstd") return 0;;
        "llm-gpu status"|"llm-gpu prod") return 0;;
        "pvesm status"|"pvesm list "*) return 0;;
        "cat /root/ct130-"*|"cat /root/strata-final-0229-bundle.tar"*) return 0;;
        "tail -n "*" /root/ct130-"*) return 0;;
        "sha256sum /root/strata-final-0229-bundle.tar"*) return 0;;
        "tee /root/ct130-"*".log"*) return 0;;
    esac
    case "$w" in
        df|ls|du|lvs|pvs|vgs|uptime|date|free|hostname|grep|head) return 0;;
    esac
    return 1
}

guard() {
    local text="$1" seg
    printf '%s' "$text" | grep -qE '(pct|vzctl)[[:space:]]+[a-z-]+[[:space:]]+13[12]([^0-9]|$)' \
        && deny "CT131 и CT132 не затрагиваются" "$text"
    if printf '%s' "$text" | grep -qE '(^|[;&({])[[:space:]]*(sudo[[:space:]]+)?(reboot|poweroff|halt)[[:space:]]*($|[;&|)])|systemctl[[:space:]]+(reboot|poweroff|halt)'; then
        deny "перезагрузка/выключение HOST не входит в перенос" "$text"
    fi
    if printf '%s' "$text" | grep -Eq '[0-9a-fA-F]{2}:[0-9a-fA-F]{2}\.[0-9a-fA-F]'; then
        deny "действия с PCI-устройствами не входят в перенос" "$text"
    fi
    while IFS= read -r seg; do
        ok_segment "$seg" || deny "команда не входит в перечень переноса" "$text"
    done < <(printf '%s\n' "$text" | sed -e 's/&&/\n/g; s/||/\n/g; s/;/\n/g; s/|/\n/g')
}

case "${1:-}" in
    ''|--help|-h)
        sed -n '2,20p' "$0"
        exit 0
        ;;
    --check)
        # только проверка перечня, без подключения к HOST — для проверки самой обёртки
        [ $# -ge 2 ] || { echo "host-ct130.sh --check '<команда>'" >&2; exit 2; }
        guard "$2"; echo "разрешено: $2"; exit 0;;
    --stdin)
        [ $# -ge 2 ] || { echo "host-ct130.sh --stdin '<команда>'" >&2; exit 2; }
        tmp="$(mktemp)"
        cat > "$tmp"
        guard "$2"
        log "HOST-CT130 [stdin $(wc -c < "$tmp") bytes]" "$2"
        ssh "${SSH_OPTS[@]}" "$HOST_ALIAS" "bash -lc $(printf '%q' "$2")" < "$tmp"
        rc=$?
        rm -f "$tmp"
        exit $rc
        ;;
    -*)
        echo "host-ct130.sh: неизвестный ключ '$1'" >&2
        exit 2
        ;;
    *)
        guard "$1"
        log "HOST-CT130" "$1"
        exec ssh "${SSH_OPTS[@]}" "$HOST_ALIAS" "bash -lc $(printf '%q' "$1")"
        ;;
esac
