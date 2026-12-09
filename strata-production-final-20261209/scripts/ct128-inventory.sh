#!/bin/bash
# ct128-inventory.sh — инвентаризация лаборатории CT128 перед очисткой (только чтение, ничего не меняет). Внутри CT128:
#   pct exec 128 -- bash /var/lib/strata-data/final-20261209/ct130/ct128-inventory.sh > /root/ct128-inventory-<дата>.txt
# Печатает: занятое место; размеры всех каталогов лаборатории; юниты и исполняемые файлы Strata и QEngine; пути, на которые
# ссылается окончательная конфигурация; суммы файлов, которые должны остаться (компоненты окончательной конфигурации).
set -u
F=/var/lib/strata-data/final-20261209
echo "=== ct128-inventory $(date '+%F %T') host=$(hostname) (только чтение)"
echo "--- диски"; df -h / /mnt/models-store 2>/dev/null
echo "--- 1. /var/lib/strata-data (МиБ, путь) — всё, кроме final-20261209 (оно ниже)"
for d in /var/lib/strata-data/* /var/lib/strata-data/.[!.]*; do
  [ -e "$d" ] || continue; [ "$d" = "$F" ] && continue
  printf '%s\t%s\n' "$(du -sx --block-size=1M "$d" 2>/dev/null | cut -f1)" "$d"
done | sort -n
echo "--- 1a. packs и слой MTP окончательной конфигурации (МиБ)"
for d in /var/lib/strata-data/packs/* /var/lib/strata-data/ct128-lab-20261201/mtp-qwen38/*; do
  [ -e "$d" ] || continue; printf '%s\t%s\n' "$(du -sx --block-size=1M "$d" 2>/dev/null | cut -f1)" "$d"
done | sort -n
echo "--- 2. $F (МиБ, путь)"
for d in "$F"/* "$F"/.[!.]*; do
  [ -e "$d" ] || continue; printf '%s\t%s\n' "$(du -sx --block-size=1M "$d" 2>/dev/null | cut -f1)" "$d"
done | sort -n
echo "--- 2a. $F/bin (файлы)"; ls -la "$F/bin" 2>/dev/null | cut -c1-140
echo "--- 2b. $F/engine, $F/terminal, $F/dl, $F/dflash2, $F/backup, $F/tests (первый уровень)"
for d in "$F/engine" "$F/terminal" "$F/dl" "$F/dflash2" "$F/backup" "$F/tests"; do [ -d "$d" ] && ls -la "$d" | cut -c1-140; done
echo "--- 3. домашний каталог root: первый уровень (МиБ, путь), кроме скрытых"
for d in /root/*; do [ -e "$d" ] || continue; printf '%s\t%s\n' "$(du -sx --block-size=1M "$d" 2>/dev/null | cut -f1)" "$d"; done | sort -n
echo "--- 3a. /root: скрытые каталоги, связанные со Strata, QEngine, моделями и кэшами (МиБ)"
for d in /root/.local/share/strata* /root/.local/share/Strata* /root/.cache/* /root/.config/strata* /root/.config/Strata* /root/.local/bin/*; do
  [ -e "$d" ] || continue; printf '%s\t%s\n' "$(du -sx --block-size=1M "$d" 2>/dev/null | cut -f1)" "$d"
done | sort -n
echo "--- 4. прочие места (МиБ, путь)"
for d in /opt/* /srv/* /usr/local/src/* /usr/local/bin/* /tmp/* /var/tmp/* /home/*; do
  [ -e "$d" ] || continue; s=$(du -sx --block-size=1M "$d" 2>/dev/null | cut -f1); [ "${s:-0}" -ge 1 ] && printf '%s\t%s\n' "$s" "$d"
done | sort -n
echo "--- 5. юниты и исполняемые файлы"
systemctl list-unit-files --no-legend --plain 'strata*' 'qe*' 'qengine*' 2>/dev/null
systemctl list-units --all --no-legend --plain 'strata*' 'qe*' 'qengine*' 2>/dev/null
ls -la /etc/systemd/system/ | grep -i -E 'strata|qengine|qe-' | cut -c1-140
for b in strata strata-vision qengine QEngine qe; do command -v "$b" > /dev/null 2>&1 && echo "в PATH: $(command -v "$b")"; done
echo "--- 6. пути, на которые ссылается окончательная конфигурация ($F/config-final.json)"
grep -o -E '"/[^"]*"' "$F/config-final.json" | tr -d '"' | sort -u
echo "--- 7. файлы окончательной конфигурации, которые остаются (sha256)"
sha256sum "$F/config-final.json" /etc/systemd/system/strata-final.service /var/lib/strata-data/expert-profile.bin 2>&1
sha256sum "$F"/engine/0.1.73-linux-x86_64-cuda-cuda13/{strata,strata-vision,strata-split-2-sm86} 2>&1
sha256sum /var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06/* /var/lib/strata-data/ct128-lab-20261201/mtp-qwen38/rt-q4_0/* 2>&1 | cut -c1-200
echo "--- 8. прочие движки: QEngine и другое (каталоги и файлы с именем)"
find / -xdev \( -path /proc -o -path /sys -o -path /mnt -o -path /opt/nvidia-host \) -prune -o \( -iname '*qengine*' -o -iname '*llama*' -o -iname '*ik_llama*' -o -iname '*ggml-*' \) -print 2>/dev/null | head -n 80
echo "--- 9. хранилище моделей (не удаляется): первый уровень"; ls -la /mnt/models-store/ 2>/dev/null | cut -c1-140
echo "--- 10. состояние службы"; systemctl is-active strata-final; systemctl show strata-final -p NRestarts
echo "=== ct128-inventory завершён $(date '+%F %T')"
