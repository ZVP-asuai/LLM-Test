#!/bin/bash
# ct130-cleanup.sh — очистка CT130 от прежних версий Strata после успешного запуска новой конфигурации. Внутри CT130, от root:
#   pct exec 130 -- bash /var/lib/strata-data/final-20261209/ct130/ct130-cleanup.sh --dry   # инвентаризация и список; ничего не удаляет
#   pct exec 130 -- bash /var/lib/strata-data/final-20261209/ct130/ct130-cleanup.sh --yes   # удалить ровно то, что перечислено в списке --dry
# Правила: удаляются только объекты, опознанные как прежние версии Strata, установщики, архивы, кэши загрузки, копии
# моделей внутри корневой файловой системы. Всё неопознанное сохраняется и показывается в списке как UNKNOWN.
# Не удаляются в любом случае: новая конфигурация /var/lib/strata-data/final-20261209, сам каталог
# /var/lib/strata-data, файл ключа /etc/strata/strata.env, юнит strata-final.service и его ссылка автозапуска,
# смонтированные хранилища, /opt/nvidia-host, системные библиотеки и пакеты.
# После очистки вернуть прежний экземпляр Strata можно только из внешней резервной копии контейнера (vzdump на HDD-BACKUP).
# Версия 2 (10.12.2026): перечень охватывает фактический прежний экземпляр CT130 — юнит qwen-3.8v-flash-u-256k.service,
# его копии-файлы (.bak-*), таймеры «strata*» и их ссылки автозапуска, вспомогательный сценарий прежнего юнита
# /usr/local/sbin/vram-reserve-apply.sh (только если на него не ссылается остающийся юнит).
set -u
F=/var/lib/strata-data/final-20261209
OLDUNIT=qwen-3.8v-flash-u-256k.service
LIST=$F/ct130/state/cleanup-list.txt; UNKNOWN=$F/ct130/state/cleanup-list.unknown.txt; DONE=$F/ct130/state/cleanup-done.txt
MODE=${1:-}
[ "$MODE" = --dry ] || [ "$MODE" = --yes ] || { echo "использование: ct130-cleanup.sh --dry | --yes"; exit 2; }
[ "$(id -u)" = 0 ] || { echo "нужен root (pct exec 130 -- bash ...)"; exit 2; }
mkdir -p "$F/ct130/state"
echo "=== ct130-cleanup $MODE $(date '+%F %T') host=$(hostname)"
# новая конфигурация должна работать: иначе очищать нельзя
if systemctl is-active --quiet strata-final && [ "$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | awk '$1 >= 15000' | wc -l)" = 2 ]; then
  echo "      новая служба strata-final активна, модель на обеих картах"
else
  echo "ОТКАЗ: strata-final не работает или модель не загружена на обеих картах — сначала завершите перенос и проверку (ct130-verify.sh)"; exit 3
fi
safe(){   # путь можно удалять только если он не входит в защищённый набор
  local p=$1
  [ -n "$p" ] && [ "$p" != / ] && [ "${#p}" -ge 5 ] || return 1
  case "$p" in
    /var/lib/strata-data|/var/lib/strata-data/final-20261209|/var/lib/strata-data/final-20261209/*|/mnt|/mnt/*|/opt/nvidia-host|/opt/nvidia-host/*|/etc/strata/strata.env|/etc/systemd/system/strata-final.service|/etc/systemd/system/multi-user.target.wants/strata-final.service|/proc/*|/sys/*|/dev/*|/bin|/bin/*|/sbin|/sbin/*|/lib|/lib/*|/usr/lib/*|/boot/*|/etc/strata) return 1;;
    *) return 0;;
  esac
}
sz(){ du -sx --block-size=1M "$1" 2>/dev/null | cut -f1 | sed 's/$/ MiB/'; }
covered(){   # путь уже попадает под удалаемый родитель из списка
  awk -F'\t' -v f="$1" '$1 != "UNIT" && index(f, $1 "/") == 1 { c = 1 } END { exit c ? 0 : 1 }' "$LIST"
}
if [ "$MODE" = --dry ]; then
  : > "$LIST"; : > "$UNKNOWN"
  add(){ local p=$1 why=$2; [ -e "$p" ] || [ -L "$p" ] || return 0; covered "$p" && return 0
         safe "$p" || { echo "KEEP   $p (защищённый путь)"; return 0; }
         printf '%s\t%s\t%s\n' "$p" "$(sz "$p")" "$why" >> "$LIST"; echo "DELETE $p ($(sz "$p")) — $why"; }
  unk(){ local p=$1 why=$2; [ -e "$p" ] || [ -L "$p" ] || return 0; covered "$p" && return 0
         printf '%s\t%s\t%s\n' "$p" "$(sz "$p")" "$why" >> "$UNKNOWN"; echo "UNKNOWN $p ($(sz "$p")) — $why"; }
  echo "--- прежние юниты Strata (всё, кроме strata-final.service): файлы юнитов и таймеров, фрагменты, ссылки автозапуска, копии файлов"
  for u in /etc/systemd/system/strata*.service /etc/systemd/system/strata*.timer /etc/systemd/system/strata*.service.d \
           /etc/systemd/system/"$OLDUNIT" /etc/systemd/system/"$OLDUNIT".d /etc/systemd/system/"$OLDUNIT".bak-* \
           /etc/systemd/system/multi-user.target.wants/strata* /etc/systemd/system/multi-user.target.wants/"$OLDUNIT" \
           /etc/systemd/system/timers.target.wants/strata*; do
    [ -e "$u" ] || [ -L "$u" ] || continue
    b=$(basename "$u")
    case "$b" in strata-final.service|strata-final.service.d) continue;; esac
    if [ -d "$u" ] || [ -L "$u" ] || [ "${b%.service}" = "$b" -a "${b%.timer}" = "$b" ]; then
      add "$u" "фрагмент, ссылка автозапуска или копия файла прежнего юнита Strata: ${b%%.service*}"
    else
      printf 'UNIT\t%s\t-\tпрежний юнит Strata\n' "$b" >> "$LIST"
      echo "UNIT  $b ($(systemctl is-enabled "$b" 2>/dev/null)/$(systemctl is-active "$b" 2>/dev/null)) — прежний юнит Strata"
    fi
  done
  echo "--- вспомогательный сценарий прежнего юнита (резерв VRAM через /v1/vram)"
  V=/usr/local/sbin/vram-reserve-apply.sh
  if [ -e "$V" ]; then
    keep=0
    while read -r f; do
      [ -n "$f" ] || continue
      awk -F'\t' -v p="$f" -v b="$(basename "$f")" '$1 == p || ($1 == "UNIT" && $2 == b) { found = 1 } END { exit found ? 0 : 1 }' "$LIST" || keep=1
    done < <(grep -rl 'vram-reserve-apply' /etc/systemd/system 2>/dev/null)
    if [ "$keep" = 1 ]; then unk "$V" "на него ссылается юнит, который не удаляется: $(grep -rl 'vram-reserve-apply' /etc/systemd/system 2>/dev/null | tr '\n' ' ')"
    else add "$V" "вспомогательный сценарий прежнего юнита: резерв VRAM через /v1/vram (ExecStartPost)"; fi
  fi
  echo "--- данные и версии Strata вне final-20261209"
  for d in /var/lib/strata-data/* /var/lib/strata* /opt/strata* /opt/Strata* /usr/local/strata* /srv/strata*; do
    [ -e "$d" ] || [ -L "$d" ] || continue; add "$d" "прежняя версия или данные Strata"; done
  for u in /root /home/*; do
    for d in "$u"/.local/share/strata* "$u"/.local/share/Strata* "$u"/.cache/strata* "$u"/.cache/Strata* "$u"/.config/strata* "$u"/.config/Strata* "$u"/.cache/huggingface "$u"/strata* "$u"/Strata* "$u"/*strata*.tar* "$u"/*Strata*.tar* "$u"/*strata*.AppImage "$u"/*Strata*.AppImage "$u"/*trata*.deb "$u"/*trata*.run; do
      [ -e "$d" ] || [ -L "$d" ] || continue; add "$d" "файл пользователя: установщик, архив, кэш или данные прежнего Strata"; done
  done
  for d in /tmp/strata* /tmp/Strata* /tmp/*strata* /var/tmp/strata* /var/tmp/Strata* /var/cache/apt/archives/*.deb; do
    [ -e "$d" ] || [ -L "$d" ] || continue; add "$d" "временный файл или кэш установщика"; done
  for f in /usr/local/bin/strata* /usr/bin/strata* /usr/local/bin/Strata*; do [ -e "$f" ] || [ -L "$f" ] || continue; add "$f" "исполняемый файл прежнего Strata"; done
  echo "--- копии моделей внутри корневой файловой системы (не на смонтированном хранилище)"
  find / -xdev -type f \( -name '*.gguf' -o -name '*.safetensors' -o -name '*.bin' \) -size +512M 2>/dev/null | LC_ALL=C sort | while read -r f; do
    case "$f" in *.gguf|*.safetensors) add "$f" "файл модели внутри корневой ФС (новая конфигурация читает модель только с /mnt/models-store)";;
                 *) unk "$f" "большой файл .bin внутри корневой ФС — возможно веса; решение за владельцем";; esac; done
  echo "--- прочие объекты с «strata» в имени (не опознаны — сохраняются)"
  find / -xdev \( -path /proc -o -path /sys -o -path /dev -o -path /var/lib/strata-data/final-20261209 -o -path /mnt -o -path /opt/nvidia-host \) -prune -o -iname '*strata*' -print 2>/dev/null | LC_ALL=C sort | head -n 600 | while read -r f; do
    if safe "$f"; then unk "$f" "имя содержит «strata»; вне перечней выше"; else echo "KEEP   $f (защищённый путь)"; fi; done
  echo "--- итог: удалить $(grep -c -v '^UNIT' "$LIST") объектов и $(grep -c '^UNIT' "$LIST") юнитов; неизвестных: $(wc -l < "$UNKNOWN")"
  echo "      список: $LIST; неизвестное: $UNKNOWN. Проверьте их, затем выполните --yes."
  exit 0
fi
# --yes: удаляется ровно содержимое списка, записанного последним --dry
[ -s "$LIST" ] || { echo "ОТКАЗ: нет списка $LIST — сначала выполните --dry"; exit 3; }
: > "$DONE"
while IFS=$'\t' read -r p s why; do
  [ -n "$p" ] || continue
  if [ "$p" = UNIT ]; then
    n=$s; u=/etc/systemd/system/$n
    case "$n" in strata-final|strata-final.service|strata-final.timer) echo "ПРОПУЩЕН юнит $n (новая конфигурация)"; continue;; esac
    [ "$n" = strata@ ] || systemctl disable --now "$n" 2>&1 | grep -v '^$' | sed 's/^/      /'
    for f in "$u" "$u.d" "/etc/systemd/system/multi-user.target.wants/$n" "/etc/systemd/system/timers.target.wants/$n"; do
      [ -e "$f" ] || [ -L "$f" ] || continue; safe "$f" || continue
      rm -rf --one-file-system -- "$f" && printf 'УДАЛЁН юнит %s — прежний юнит Strata\n' "$f" | tee -a "$DONE"; done
    continue
  fi
  safe "$p" || { echo "ПРОПУЩЕН защищённый путь $p"; continue; }
  if [ -e "$p" ] || [ -L "$p" ]; then
    rm -rf --one-file-system -- "$p" && printf 'УДАЛЁН %s (%s) — %s\n' "$p" "$s" "$why" | tee -a "$DONE" || printf 'ОШИБКА удаления %s\n' "$p" | tee -a "$DONE"
  fi
done < "$LIST"
systemctl daemon-reload
echo "--- юниты Strata после очистки:"; systemctl list-unit-files --no-legend --plain 'strata*' "$OLDUNIT" 2>/dev/null | sed 's/^/      /'
echo "--- свободное место: $(df -h /var/lib/strata-data | awk 'NR==2 {print $4 " из " $2}')"
if systemctl is-active --quiet strata-final && [ -f "$F/config-ct130.json" ]; then echo "      новая служба strata-final по-прежнему активна; журнал удаления: $DONE"
else echo "ВНИМАНИЕ: после очистки служба strata-final не активна или нет конфигурации — восстановьте из внешней резервной копии"; exit 1; fi
echo "=== ct130-cleanup завершён $(date '+%F %T')"
