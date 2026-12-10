#!/bin/bash
# ct130-precheck.sh — проверка готовности CT130 к переносу (только чтение, ничего не меняет; единственная запись —
# временный файл со списком контрольных сумм модели). Запускать внутри CT130:
#   pct exec 130 -- bash /var/lib/strata-data/final-20261209/ct130/ct130-precheck.sh [--full-sha] [--before-stop] [--allow-no-key]
# Код выхода 0 — все обязательные проверки пройдены; 1 — есть препятствие (строки FAIL).
#   --full-sha     контрольные суммы всех четырёх частей модели (читается 112 ГБ, несколько минут); без него — первой части и mmproj
#   --before-stop  занятую память карт и занятый порт 8080 считать предупреждением, а не препятствием (так вызывает
#                  ct130-apply.sh: прежний экземпляр Strata он останавливает сам и дожидается освобождения памяти)
#   --allow-no-key отсутствие файла ключа API считать предупреждением, а не препятствием (так вызывает ct130-apply.sh --no-key;
#                  только по решению владельца: сервис будет доступен без ключа всем, кто достигает порта 8080)
# Версия 2 (10.12.2026): прежний экземпляр CT130 работает под юнитом qwen-3.8v-flash-u-256k.service (не «strata*») — он
# показывается в перечне юнитов вместе с «strata*»; добавлен ключ --allow-no-key.
set -u
F=/var/lib/strata-data/final-20261209
MODEL="/mnt/models-store/Qwen 3.8V Flash Next/Qwen 3.8V Flash (Q4) U"
LAB_CPUSET="0,4,18-20,22,36,42-44,46-50,52-53,56,58-63"
LAB_DRIVER="620.70.06"
FULL=0; BEFORE=0; NOKEY=0
OLDUNIT=qwen-3.8v-flash-u-256k.service
for a in "$@"; do
  case "$a" in
    --full-sha) FULL=1;;
    --before-stop) BEFORE=1;;
    --allow-no-key) NOKEY=1;;
    *) echo "неизвестный ключ $a"; exit 2;;
  esac
done
fails=0
ok(){ echo "OK    $*"; }
fail(){ echo "FAIL  $*"; fails=$((fails + 1)); }
warn(){ echo "WARN  $*"; }
echo "=== CT130 precheck $(date '+%F %T') host=$(hostname)"
[ "$(id -u)" = 0 ] && ok "запущено от root" || fail "нужен root (pct exec 130 -- bash ...)"
# 1. целостность доставленного комплекта
if [ -f "$F/ct130/SHA256SUMS.bundle" ]; then
  if (cd /var/lib/strata-data && sha256sum --quiet -c "$F/ct130/SHA256SUMS.bundle") > "$F/ct130/.sha.errors" 2>&1; then
    ok "контрольные суммы доставленных файлов совпадают ($(wc -l < "$F/ct130/SHA256SUMS.bundle") файлов)"
  else
    fail "не совпадают контрольные суммы доставленных файлов (первые строки):"; head -n 10 "$F/ct130/.sha.errors" | sed 's/^/        /'
  fi
else
  fail "нет $F/ct130/SHA256SUMS.bundle — комплект доставлен не полностью"
fi
rm -f "$F/ct130/.sha.errors"
# 2. GPU — те же две карты, что были в лаборатории
nvidia-smi -L 2>&1 | sed 's/^/      /'
[ "$(nvidia-smi -L 2>/dev/null | grep -c 'RTX 3080')" = 2 ] && ok "видны две RTX 3080" || fail "ожидались две RTX 3080"
drv=$(nvidia-smi --query-gpu=driver_version --format=csv,noheader 2>/dev/null | sort -u | tr '\n' ' ')
if [ "$drv" = "$LAB_DRIVER " ]; then ok "драйвер $LAB_DRIVER — как в лаборатории"; else warn "драйвер '$drv' отличается от лабораторного $LAB_DRIVER"; fi
used=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits 2>/dev/null | tr '\n' ' ')
vmax=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits 2>/dev/null | sort -n | tail -n 1)
if [ "${vmax:-9999}" -lt 1024 ]; then
  ok "память карт свободна: $used MiB"
elif [ "$BEFORE" = 1 ]; then
  warn "память карт занята ($used MiB): прежний экземпляр Strata будет остановлен, дальнейшее — только после освобождения памяти"
else
  fail "память карт занята ($used MiB): другой экземпляр Strata уже работает — сначала остановить его"
fi
# 3. процессоры и память — как в лаборатории (привязка потоков задаётся в конфигурации номерами логических процессоров)
cp=$(cat /sys/fs/cgroup/cpuset.cpus.effective 2>/dev/null)
if [ "$cp" = "$LAB_CPUSET" ]; then ok "набор процессоров как в лаборатории: $cp"; else warn "набор процессоров отличается: '$cp' (в лаборатории $LAB_CPUSET)"; fi
# предел памяти берётся из /proc/meminfo (в контейнере memory.max корневой группы показывает «max»)
memtotal=$(awk '/^MemTotal:/ {print $2}' /proc/meminfo 2>/dev/null)
if [ -n "$memtotal" ] && [ "$((memtotal / 1024))" -ge 190000 ]; then ok "память контейнера $((memtotal / 1048576)) ГиБ (в лаборатории экземпляр на MTP занимал до 116 ГиБ)"; else warn "память контейнера: $((memtotal / 1048576)) ГиБ (MemTotal)"; fi
# 4. место на диске
avail=$(df -Pk "$F" 2>/dev/null | awk 'NR==2 {print $4}')
if [ "${avail:-0}" -ge 3145728 ]; then ok "свободно $((avail / 1048576)) ГиБ в $F"; else fail "свободно только $((avail / 1024)) МиБ в $F (нужно не меньше 3 ГиБ под журналы)"; fi
# 5. пользователь, интерпретатор, монтирования
if id strata > /dev/null 2>&1; then ok "пользователь strata есть: $(id strata)"; else fail "нет пользователя strata"; fi
command -v python3 > /dev/null 2>&1 && ok "python3: $(command -v python3)" || fail "нет python3"
mountpoint -q /mnt/models-store && ok "/mnt/models-store смонтировано" || fail "/mnt/models-store не смонтировано"
if [ "$(findmnt -no OPTIONS /mnt/models-store 2>/dev/null | tr ',' '\n' | grep -c -x ro)" -ge 1 ]; then
  ok "/mnt/models-store смонтировано только на чтение (ro) — модель защищена от изменения"
else
  fail "/mnt/models-store смонтировано на запись; хранилище модели должно быть только для чтения: pct set 130 --mp0 /mnt/ai-models/models,mp=/mnt/models-store,backup=0,ro=1"
fi
[ -d /opt/nvidia-host ] && ok "/opt/nvidia-host есть" || fail "нет /opt/nvidia-host (библиотеки драйвера)"
# встроенные Python и движок комплекта должны запускаться в системе CT130 (движку нужны glibc не ниже 2.34 и libstdc++
# с GLIBCXX 3.4.30; в лаборатории Ubuntu 24.04, glibc 2.39) — проверяется до остановки прежнего экземпляра
echo "      система: $(. /etc/os-release 2>/dev/null && echo "$PRETTY_NAME"); $(ldd --version 2>/dev/null | head -n 1)"
PYB="$F/terminal/0.1.78/python/bin/python3.12"; ENG="$F/engine/0.1.73-linux-x86_64-cuda-cuda13/strata"
if v=$("$PYB" -c 'import sys, ssl, sqlite3; print(sys.version.split()[0])' 2>&1) && [ -n "$v" ]; then ok "встроенный Python комплекта запускается: $v"; else fail "встроенный Python комплекта не запускается: $v"; fi
if e=$("$ENG" --version 2>&1) && [ -n "$e" ]; then ok "движок комплекта запускается: $e"; else fail "движок комплекта не запускается: $e"; fi
# 6. модель — те же файлы, что проверены в лаборатории
while read -r size name; do
  if [ -f "$MODEL/$name" ]; then
    a=$(stat -c %s "$MODEL/$name")
    if [ "$a" = "$size" ]; then ok "модель: $name ($size Б)"; else fail "модель: $name — размер $a Б, ожидался $size Б"; fi
  else
    fail "модели нет: $MODEL/$name"
  fi
done <<'EOF'
10946624 Qwen3.8-Flash-Next-UD-Q4_K_XL-00001-of-00004.gguf
49859583136 Qwen3.8-Flash-Next-UD-Q4_K_XL-00002-of-00004.gguf
49376141504 Qwen3.8-Flash-Next-UD-Q4_K_XL-00003-of-00004.gguf
12087983520 Qwen3.8-Flash-Next-UD-Q4_K_XL-00004-of-00004.gguf
907543008 Qwen 3.8V Flash (Q4) U mmproj BF16.gguf
EOF
# модель должна открываться и от пользователя сервиса (strata), а не только от root
RD=$(runuser -u strata -- head -c 4 "$MODEL/Qwen3.8-Flash-Next-UD-Q4_K_XL-00001-of-00004.gguf" 2>&1 | LC_ALL=C tr -c '[:print:]' '.')
if [ "$RD" = GGUF ]; then ok "модель открывается от пользователя strata (сигнатура GGUF)"; else fail "модель не открывается от пользователя strata: '$RD'"; fi
hashes="4448186216b3af4cc558bbce2c3213f01608f8f8b2e5267a9767971dd3ec8082  Qwen3.8-Flash-Next-UD-Q4_K_XL-00001-of-00004.gguf
b1a82259702816a5330d7bd7607cd9676b11780e79ff7348c21103ff3ce49bd0  Qwen 3.8V Flash (Q4) U mmproj BF16.gguf"
[ "$FULL" = 1 ] && hashes="$hashes
6f3e21a5ae10c9124c2405061d89f90b575a0704b2927f059621b7936850b276  Qwen3.8-Flash-Next-UD-Q4_K_XL-00002-of-00004.gguf
bb24c1d9c42c129ad93d427d3be6ca9a8d5ca6bf07ca9a50ddca03328d08c702  Qwen3.8-Flash-Next-UD-Q4_K_XL-00003-of-00004.gguf
3d6a9aee4ade5740394da9bcb9fa22ea9343471f246af6914f8fcc8327ceab8e  Qwen3.8-Flash-Next-UD-Q4_K_XL-00004-of-00004.gguf"
printf '%s\n' "$hashes" > "$F/ct130/.sha-model.expected"
while read -r want name; do
  [ -f "$MODEL/$name" ] || continue
  got=$(sha256sum "$MODEL/$name" | cut -d' ' -f1)
  if [ "$got" = "$want" ]; then ok "sha256 совпадает: $name"; else fail "sha256 отличается: $name — $got (в лаборатории $want)"; fi
done < "$F/ct130/.sha-model.expected"
rm -f "$F/ct130/.sha-model.expected"
# 7. ключ API (не печатается), действующие юниты Strata, порт
ENVF=/etc/strata/strata.env
if [ -f "$ENVF" ] && grep -q '^STRATA_API_KEY=..*' "$ENVF"; then ok "$ENVF задаёт STRATA_API_KEY"
elif [ "$NOKEY" = 1 ]; then warn "$ENVF не найден или не задаёт STRATA_API_KEY — сервис будет запущен БЕЗ ключа API (--allow-no-key): им сможет воспользоваться любой, кто достигает порта 8080"
else fail "$ENVF не найден или не задаёт STRATA_API_KEY — сервис в сети без ключа не запускается (без ключа — только по решению владельца: --allow-no-key)"; fi
echo "---  юниты Strata в CT130 (их останавливает ct130-apply.sh, возвращает ct130-rollback.sh):"
systemctl list-units --all --no-legend --plain 'strata*' "$OLDUNIT" 2>/dev/null | sed 's/^/      /'
systemctl list-unit-files --no-legend --plain 'strata*.service' "$OLDUNIT" 2>/dev/null | sed 's/^/      /'
echo "---  кто слушает порт 8080:"; ss -Hltnp 'sport = :8080' 2>/dev/null | cut -c1-200 | sed 's/^/      /'
if [ -n "$(ss -Hltn 'sport = :8080' 2>/dev/null)" ]; then
  if systemctl is-active --quiet strata-final; then ok "порт 8080 слушает strata-final"
  elif [ "$BEFORE" = 1 ]; then warn "порт 8080 занят прежним экземпляром — он будет остановлен"
  else warn "порт 8080 уже занят — после остановки прежних экземпляров он должен освободиться"; fi
else
  ok "порт 8080 свободен"
fi
echo "=== precheck: $([ "$fails" = 0 ] && echo ПРОЙДЕНА || echo "НЕ ПРОЙДЕНА, препятствий: $fails")"
[ "$fails" = 0 ]
