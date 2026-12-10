#!/bin/bash
# run.sh — имитационные испытания сценариев переноса CT130 (версия 2) без обращения к серверам.
# Сценарии копируются с подменой абсолютных путей на каталог /tmp/ct130t; systemctl, nvidia-smi, ss, hostname — подделки
# (файлы рядом); API службы — подделка на 127.0.0.1:18080; встроенный Python-блок ct130-apply.sh исполняется настоящим
# Python. Ничего вне /tmp/ct130t (и одного файла просмотра /tmp/strata-final.service.ct130.preview) не трогает.
set -u
SRC=${SRC:-"C:/Users/WIN-TEST-AI/Documents/CT128/LLM-Test-qwen38/strata-production-final-20261209/scripts"}
PYEXE=${PYEXE:-"/c/Users/WIN-TEST-AI/AppData/Roaming/uv/python/cpython-3.14.9-windows-x86_64-none/python.exe"}
HERE=$(cd "$(dirname "$0")" && pwd)
T=/tmp/ct130t; S=$T/state; L=$T/log; PORT=18080; OLDU=qwen-3.8v-flash-u-256k.service
export no_proxy=127.0.0.1,localhost NO_PROXY=127.0.0.1,localhost
export MSYS=winsymlinks:nativestrict PYTHONUTF8=1   # настоящие символические ссылки; исходник Python из stdin — как UTF-8
pass=0; failed=0
ok(){ echo "  PASS $*"; pass=$((pass + 1)); }
bad(){ echo "  FAIL $*"; failed=$((failed + 1)); }
eq(){ if [ "$2" = "$3" ]; then ok "$1 = $3"; else bad "$1: ожидалось «$2», фактически «$3»"; fi; }
has(){ if grep -q -- "$2" "$1" 2>/dev/null; then ok "$3: есть «$2»"; else bad "$3: нет «$2»"; fi; }
lacks(){ if grep -q -- "$2" "$1" 2>/dev/null; then bad "$3: не должно быть «$2»"; else ok "$3: нет «$2»"; fi; }
exists(){ if [ -e "$1" ] || [ -L "$1" ]; then ok "есть $1"; else bad "нет $1"; fi; }
gone(){ if [ -e "$1" ] || [ -L "$1" ]; then bad "не удалено: $1"; else ok "удалено $1"; fi; }

rm -rf "$T"; mkdir -p "$T/bin" "$T/src" "$S" "$L" "$T/var-lib/strata-data/final-20261209/ct130"
F=$T/var-lib/strata-data/final-20261209
cp "$HERE/systemctl" "$HERE/nvidia-smi" "$HERE/ss" "$HERE/hostname" "$HERE/id" "$HERE/install" "$HERE/chown" "$T/bin/"; chmod +x "$T/bin/"*
printf '#!/bin/bash\nexec "%s" "$@"\n' "$PYEXE" > "$T/bin/python3"; chmod +x "$T/bin/python3"
export PATH="$T/bin:$PATH"
sub(){ sed -e "s#/var/lib/strata-data#$T/var-lib/strata-data#g" -e "s#/etc/systemd/system#$T/etc-systemd#g" -e "s#/etc/strata#$T/etc-strata#g" \
  -e "s#/usr/local/sbin/vram-reserve-apply.sh#$T/usr-local-sbin/vram-reserve-apply.sh#g" -e "s#/opt/nvidia-host#$T/opt/nvidia-host#g" \
  -e "s#/opt/strata\*#$T/opt/strata*#g" -e "s#/opt/Strata\*#$T/opt/Strata*#g" -e "s#/var/lib/strata\*#$T/var-lib/strata*#g" \
  -e "s#/usr/local/strata\*#$T/usr-local/strata*#g" -e "s#/srv/strata\*#$T/srv/strata*#g" \
  -e "s#/tmp/strata\*#$T/tmp/strata*#g" -e "s#/tmp/Strata\*#$T/tmp/Strata*#g" -e "s#/tmp/\*strata\*#$T/tmp/*strata*#g" \
  -e "s#/var/tmp/strata\*#$T/var-tmp/strata*#g" -e "s#/var/tmp/Strata\*#$T/var-tmp/Strata*#g" -e "s# /root /home/\*# $T/homedir/*#g" \
  -e "s#find / -xdev#find $T/rootfs -xdev#g" -e 's/^\( *\)sleep [25]$/\1sleep 0.05/' "$@"; }
for s in ct130-precheck.sh ct130-rollback.sh ct130-cleanup.sh; do sub "$SRC/$s" > "$T/src/$s"; done
sub "$SRC/ct130-apply.sh" | sed -e "s/8080/$PORT/g" > "$T/src/ct130-apply.sh"
for s in "$T/src/"*; do bash -n "$s" || { echo "синтаксическая ошибка в испытательной копии $s"; exit 9; }; done
echo "подмен путей: $(grep -c "$T" "$T/src/ct130-cleanup.sh") строк в cleanup, $(grep -c "$T" "$T/src/ct130-apply.sh") в apply"
echo "без подмены осталось: $(grep -c '/var/lib/strata-data\|/etc/systemd/system\|/etc/strata' "$T/src/ct130-cleanup.sh" "$T/src/ct130-apply.sh" "$T/src/ct130-precheck.sh" "$T/src/ct130-rollback.sh" | tr '\n' ' ')"

MOCK_STATE="$(cygpath -m "$S")/apimode" MOCK_PORT=$PORT node "$HERE/mockapi.js" > "$L/mockapi.log" 2>&1 &
APIPID=$!
sleep 2
trap 'kill $APIPID 2>/dev/null' EXIT

# KEEPLOG=1 — журналы каждого сценария сохраняются в /tmp/ct130t/log-<номер> (для разбора непройденных проверок)
N=${N:-0}
reset(){ if [ "${KEEPLOG:-0}" = 1 ] && [ -d "$L" ]; then N=$((N + 1)); rm -rf "$T/log-$N"; mv "$L" "$T/log-$N"; fi
  rm -rf "$S" "$L" "$T/etc-systemd" "$T/etc-strata" "$T/opt" "$T/usr-local-sbin" "$T/var-lib" "$T/tmp" "$T/rootfs" "$T/homedir"
  mkdir -p "$S" "$L" "$T/etc-systemd/multi-user.target.wants" "$T/etc-systemd/timers.target.wants" "$T/etc-strata" "$T/opt/nvidia-host" \
           "$T/usr-local-sbin" "$T/var-lib/strata-data/final-20261209/ct130" "$T/tmp" "$T/rootfs" "$T/homedir"
  mkdir -p "$S/active" "$S/enabled"; touch "$S/active/$OLDU" "$S/enabled/$OLDU" "$S/port"; printf '0, 500\n1, 500\n' > "$S/vram"
  printf '[Unit]\nDescription=old\n[Service]\nExecStart=/bin/true\n[Install]\nWantedBy=multi-user.target\n' > "$T/etc-systemd/$OLDU"
  echo '{}' > "$F/config-ct130.json"
  printf '#!/bin/bash\necho "precheck-stub $*" >> %s/log/precheck.log\nexit ${PRECHECK_RC:-0}\n' "$T" > "$F/ct130/ct130-precheck.sh"
  cp "$T/src/ct130-apply.sh" "$T/src/ct130-rollback.sh" "$F/ct130/"; }
run(){ local name=$1 script=$2; shift 2; ( cd "$T" && bash "$F/ct130/$script" "$@" > "$L/$name.out" 2>&1 ); echo $? > "$L/$name.rc"; }
rc(){ cat "$L/$1.rc"; }
keyfile(){ printf 'STRATA_API_KEY=dummy-key-for-imitation-only\n' > "$T/etc-strata/strata.env"; }
A=$L/actions.log

echo "== A. ct130-apply.sh"
reset; keyfile; run A1 ct130-apply.sh --dry
eq "A1 код выхода" 0 "$(rc A1)"
has "$L/precheck.log" "precheck-stub --before-stop" "A1 вызов precheck"; lacks "$L/precheck.log" "allow-no-key" "A1 вызов precheck"
has "$L/A1.out" "которые будут остановлены и отключены: $OLDU" "A1 план"
has "$L/A1.out" "EnvironmentFile=-$T/etc-strata/strata.env" "A1 юнит"
has "$L/A1.out" "STRATA_ALLOWED_HOSTS=192.168.1.130,127.0.0.1" "A1 юнит"
lacks "$L/A1.out" "192.168.1.128" "A1 юнит"
has "$L/A1.out" "=== --dry: ничего не изменено" "A1"
lacks "$L/systemctl.log" " stop " "A1 systemctl"; lacks "$L/systemctl.log" " disable " "A1 systemctl"
exists /tmp/strata-final.service.ct130.preview

reset; run A2 ct130-apply.sh --dry --no-key
eq "A2 код выхода" 0 "$(rc A2)"
has "$L/precheck.log" "precheck-stub --before-stop --allow-no-key" "A2 вызов precheck"
has "$L/A2.out" "БЕЗ ключа API (--no-key)" "A2"

reset; keyfile; run A3 ct130-apply.sh --yes --no-key
eq "A3 код выхода" 2 "$(rc A3)"
has "$L/A3.out" "ключ --no-key неприменим" "A3"
exists "$S/active/$OLDU"

reset; echo ok-nokey > "$S/apimode"; echo 3 > "$S/conn"; run A4 ct130-apply.sh --yes --no-key
eq "A4 код выхода" 0 "$(rc A4)"
eq "A4 порядок действий" "stop $OLDU|disable $OLDU|daemon-reload|enable strata-final.service|start strata-final.service|" "$(tr '\n' '|' < "$A")"
eq "A4 сохранённое состояние" "$OLDU enabled active" "$(cat "$F/ct130/state/old-units.txt")"
has "$L/A4.out" "открытых соединений клиентов с портом $PORT перед остановкой: 3" "A4"
has "$T/etc-systemd/strata-final.service" "EnvironmentFile=-$T/etc-strata/strata.env" "A4 установленный юнит"
has "$L/A4.out" "КОНТРОЛЬ ДОСТУПА БЕЗ КЛЮЧА (127.0.0.1:$PORT): без ключа -> 200" "A4"
has "$L/A4.out" "КОНТРОЛЬ ОТВЕТА: ожидается 391 — СОВПАЛО" "A4"
has "$L/A4.out" "ВНИМАНИЕ: сервис работает без ключа API" "A4"
has "$L/A4.out" "=== ct130-apply завершён" "A4"
eq "A4 запрос к API без Authorization" '{"mode":"ok-nokey","auth":"no"' "$(head -n 1 "$S/apimode.requests" | cut -c1-30)"
exists "$S/active/strata-final.service"; exists "$S/enabled/strata-final.service"
gone "$S/active/$OLDU"; gone "$S/enabled/$OLDU"

reset; echo wrong > "$S/apimode"; run A5 ct130-apply.sh --yes --no-key
eq "A5 код выхода" 1 "$(rc A5)"
has "$L/A5.out" "НЕ СОВПАЛО" "A5"; has "$L/A5.out" "нет ответа 391" "A5"; has "$L/A5.out" "=== ct130-rollback" "A5"
has "$L/A5.out" "снова запущен $OLDU" "A5 откат"
exists "$S/active/$OLDU"; exists "$S/enabled/$OLDU"
gone "$S/active/strata-final.service"; gone "$S/enabled/strata-final.service"

reset; echo needkey-after-first > "$S/apimode"; run A6 ct130-apply.sh --yes --no-key
eq "A6 код выхода" 1 "$(rc A6)"
has "$L/A6.out" "из сети сервис не отвечает без ключа" "A6"; has "$L/A6.out" "снова запущен $OLDU" "A6 откат"
exists "$S/active/$OLDU"; gone "$S/active/strata-final.service"
eq "A6 порядок действий при откате" "stop $OLDU|disable $OLDU|daemon-reload|enable strata-final.service|start strata-final.service|disable --now strata-final.service|enable $OLDU|start $OLDU|" "$(tr '\n' '|' < "$A")"

reset; echo needkey > "$S/apimode"; run A6b ct130-apply.sh --yes --no-key
eq "A6b код выхода" 1 "$(rc A6b)"
has "$L/A6b.out" "КОНТРОЛЬ API: запрос не прошёл — HTTP 401 Unauthorized" "A6b причина"; has "$L/A6b.out" "сервис не ответил на запрос API" "A6b"
has "$L/A6b.out" "снова запущен $OLDU" "A6b откат"; exists "$S/active/$OLDU"; gone "$S/active/strata-final.service"

reset; keyfile; echo ok-nokey > "$S/apimode"; run A7 ct130-apply.sh --yes
eq "A7 код выхода" 1 "$(rc A7)"
has "$L/A7.out" "и без ключа, и с неверным ключом" "A7"; has "$L/A7.out" "снова запущен $OLDU" "A7 откат"

reset; keyfile; echo ok-key > "$S/apimode"; run A8 ct130-apply.sh --yes
eq "A8 код выхода" 0 "$(rc A8)"
has "$L/A8.out" "КОНТРОЛЬ КЛЮЧА (127.0.0.1:$PORT): без ключа -> 401; с неверным ключом -> 401" "A8"
has "$L/A8.out" "=== ct130-apply завершён" "A8"
has "$S/apimode.requests" '"auth":"yes"' "A8 запрос с ключом"

reset; echo ok-nokey > "$S/apimode"; touch "$S/start_fail_strata-final.service"; run A9 ct130-apply.sh --yes --no-key
eq "A9 код выхода" 1 "$(rc A9)"
has "$L/A9.out" "юнит не перешёл в рабочее состояние" "A9"; has "$L/A9.out" "снова запущен $OLDU" "A9 откат"
exists "$S/active/$OLDU"

reset; echo ok-nokey > "$S/apimode"; printf '0, 18000\n1, 18500\n' > "$S/vram"; touch "$S/keepvram"; run A10 ct130-apply.sh --yes --no-key
eq "A10 код выхода" 1 "$(rc A10)"
has "$L/A10.out" "память карт не освободилась" "A10"; has "$L/A10.out" "снова запущен $OLDU" "A10 откат"
if [ -e "$T/etc-systemd/strata-final.service" ]; then bad "A10 юнит новой службы установлен после сбоя"; else ok "A10 юнит новой службы не установлен"; fi

reset; echo ok-nokey > "$S/apimode"; PRECHECK_RC=1 run A11 ct130-apply.sh --yes --no-key
eq "A11 код выхода" 1 "$(rc A11)"
has "$L/A11.out" "предварительная проверка не пройдена — ничего не меняется" "A11"
[ -s "$A" ] && bad "A11 что-то выполнялось после неготовности: $(tr '\n' ';' < "$A")" || ok "A11 ничего не менялось"
exists "$S/active/$OLDU"; exists "$S/enabled/$OLDU"

reset; echo ok-nokey > "$S/apimode"; run A12 ct130-apply.sh --no-key
eq "A12 код выхода" 0 "$(rc A12)"
has "$L/A12.out" "без --yes ничего не изменено" "A12"
[ -s "$A" ] && bad "A12 что-то выполнялось" || ok "A12 ничего не менялось"

reset; run A13 ct130-apply.sh --yes --bogus
eq "A13 код выхода" 2 "$(rc A13)"; has "$L/A13.out" "неизвестный ключ --bogus" "A13"

reset; echo ok-nokey > "$S/apimode"; run A14a ct130-apply.sh --yes --no-key; : > "$A"; echo wrong > "$S/apimode"; run A14b ct130-apply.sh --yes --no-key
eq "A14 первый запуск: код выхода" 0 "$(rc A14a)"
eq "A14 повторный запуск: код выхода" 0 "$(rc A14b)"
has "$L/A14b.out" "strata-final уже работает — повторный перенос не нужен" "A14 повторный запуск"
[ -s "$A" ] && bad "A14 при повторном запуске что-то выполнялось: $(tr '\n' ';' < "$A")" || ok "A14 при повторном запуске ничего не выполнялось"
lacks "$L/A14b.out" "КОНТРОЛЬ" "A14 повторный запуск"
eq "A14 сохранённое состояние не переписано" "$OLDU enabled active" "$(cat "$F/ct130/state/old-units.txt")"
exists "$S/active/strata-final.service"; gone "$S/active/$OLDU"

echo "== R. ct130-rollback.sh"
reset; echo x > "$T/etc-systemd/strata-final.service"; touch "$S/active/strata-final.service" "$S/enabled/strata-final.service"
mkdir -p "$F/ct130/state"; printf '%s\n' "$OLDU enabled active" > "$F/ct130/state/old-units.txt"
rm -f "$S/active/$OLDU" "$S/enabled/$OLDU"
run R1 ct130-rollback.sh
eq "R1 код выхода" 0 "$(rc R1)"
eq "R1 действия" "disable --now strata-final.service|enable $OLDU|start $OLDU|" "$(tr '\n' '|' < "$A")"
has "$L/R1.out" "снова запущен $OLDU (до переноса был: enabled, active)" "R1"
gone "$S/active/strata-final.service"; gone "$S/enabled/strata-final.service"

reset; mkdir -p "$F/ct130/state"; run R2 ct130-rollback.sh
eq "R2 код выхода" 0 "$(rc R2)"
has "$L/R2.out" "список прежних юнитов не найден" "R2"; has "$L/R2.out" "например $OLDU" "R2"

echo "== P. ct130-precheck.sh (настоящий, окружение неполное — оцениваются строки о ключе и юнитах)"
pset(){ reset; printf '[Unit]\nDescription=old\n[Service]\nExecStart=/bin/true\n[Install]\nWantedBy=multi-user.target\n' > "$T/etc-systemd/$OLDU"
  printf '[Unit]\nDescription=night\n[Service]\nExecStart=/bin/true\n' > "$T/etc-systemd/strata-night-unload.service"
  cp "$T/src/ct130-precheck.sh" "$F/ct130/"
  ( cd "$T/var-lib/strata-data" && sha256sum final-20261209/config-ct130.json > "$F/ct130/SHA256SUMS.bundle" ); }
pset; run P1 ct130-precheck.sh --before-stop
eq "P1 код выхода" 1 "$(rc P1)"
has "$L/P1.out" "FAIL  $T/etc-strata/strata.env не найден или не задаёт STRATA_API_KEY — сервис в сети без ключа не запускается" "P1"
has "$L/P1.out" "=== precheck: НЕ ПРОЙДЕНА" "P1"
has "$L/P1.out" "$OLDU enabled enabled" "P1 перечень юнитов"
has "$L/P1.out" "strata-night-unload.service static" "P1 перечень юнитов"
has "$L/P1.out" "python3\",pid=332" "P1 кто слушает 8080"
has "$L/P1.out" "WARN  порт 8080 занят прежним экземпляром" "P1"

pset; run P2 ct130-precheck.sh --before-stop --allow-no-key
has "$L/P2.out" "WARN  $T/etc-strata/strata.env не найден или не задаёт STRATA_API_KEY — сервис будет запущен БЕЗ ключа API" "P2"
lacks "$L/P2.out" "FAIL  $T/etc-strata/strata.env" "P2"

pset; keyfile; run P3 ct130-precheck.sh --before-stop
has "$L/P3.out" "OK    $T/etc-strata/strata.env задаёт STRATA_API_KEY" "P3"

pset; printf 'STRATA_API_KEY=\n' > "$T/etc-strata/strata.env"; run P4 ct130-precheck.sh --before-stop
has "$L/P4.out" "FAIL  $T/etc-strata/strata.env не найден" "P4"

pset; run P5 ct130-precheck.sh --bogus
eq "P5 код выхода" 2 "$(rc P5)"

echo "== C. ct130-cleanup.sh (настоящий)"
cset(){ reset; E=$T/etc-systemd
  printf '[Unit]\nDescription=old\n[Service]\nExecStart=/bin/true\nExecStartPost=/usr/local/sbin/vram-reserve-apply.sh\n[Install]\nWantedBy=multi-user.target\n' > "$E/$OLDU"
  cp "$E/$OLDU" "$E/$OLDU.bak-20261118-prod0215"
  printf '[Unit]\nDescription=night\n[Service]\nExecStart=/bin/true\n' > "$E/strata-night-unload.service"
  printf '[Unit]\nDescription=night timer\n[Timer]\nOnCalendar=*-*-* 04:10:00\n[Install]\nWantedBy=timers.target\n' > "$E/strata-night-unload.timer"
  printf '[Unit]\nDescription=new\n[Service]\nExecStart=/bin/true\n[Install]\nWantedBy=multi-user.target\n' > "$E/strata-final.service"
  ln -s "$E/strata-final.service" "$E/multi-user.target.wants/strata-final.service"
  ln -s "$E/$OLDU" "$E/multi-user.target.wants/$OLDU"
  ln -s "$E/strata-night-unload.timer" "$E/timers.target.wants/strata-night-unload.timer"
  printf '[Unit]\nDescription=other\n[Service]\nExecStart=/bin/true\n' > "$E/ssh.service"
  echo '#!/bin/bash' > "$T/usr-local-sbin/vram-reserve-apply.sh"
  mkdir -p "$F/ct130/state" "$T/var-lib/strata-data/mtp" "$T/var-lib/strata-data/packs" "$T/var-lib/strata-data/prod-qwen/engine" \
           "$T/opt/strata-0221" "$T/opt/nvidia-host/lib" "$T/opt/something-else" "$T/rootfs/data"
  echo x > "$T/var-lib/strata-data/mtp/x.bin"; echo x > "$F/config-ct130.json"; echo x > "$T/opt/strata-0221/a"
  echo x > "$T/opt/nvidia-host/lib/libcuda.so"; echo x > "$T/rootfs/data/strata-notes.txt"
  touch "$S/active/strata-final.service"; printf '0, 18000\n1, 18500\n' > "$S/vram"
  mkdir -p "$T/homedir/user/.cache/strata"; echo x > "$T/homedir/user/.cache/strata/cache.bin"; echo keep > "$T/homedir/user/.bashrc"
  cp "$T/src/ct130-cleanup.sh" "$F/ct130/"; }
LIST=$F/ct130/state/cleanup-list.txt

cset; run C1 ct130-cleanup.sh --dry
eq "C1 код выхода" 0 "$(rc C1)"
has "$LIST" "UNIT	$OLDU	" "C1 список"; has "$LIST" "UNIT	strata-night-unload.service	" "C1 список"
has "$LIST" "UNIT	strata-night-unload.timer	" "C1 список"
has "$LIST" "$T/etc-systemd/$OLDU.bak-20261118-prod0215	" "C1 список"
has "$LIST" "$T/etc-systemd/multi-user.target.wants/$OLDU	" "C1 список"
has "$LIST" "$T/etc-systemd/timers.target.wants/strata-night-unload.timer	" "C1 список"
has "$LIST" "$T/usr-local-sbin/vram-reserve-apply.sh	" "C1 список"
has "$LIST" "$T/var-lib/strata-data/mtp	" "C1 список"; has "$LIST" "$T/var-lib/strata-data/packs	" "C1 список"
has "$LIST" "$T/var-lib/strata-data/prod-qwen	" "C1 список"; has "$LIST" "$T/opt/strata-0221	" "C1 список"
has "$LIST" "$T/homedir/user/.cache/strata	" "C1 список"
lacks "$LIST" "strata-final" "C1 список"; lacks "$LIST" "ssh.service" "C1 список"; lacks "$LIST" "nvidia-host" "C1 список"
lacks "$LIST" "something-else" "C1 список"; lacks "$LIST" "final-20261209/config-ct130.json" "C1 список"
lacks "$LIST" ".bashrc" "C1 список"; lacks "$LIST" "strata-notes.txt" "C1 список"
has "$L/C1.out" "KEEP   $T/var-lib/strata-data/final-20261209" "C1"
has "$F/ct130/state/cleanup-list.unknown.txt" "strata-notes.txt" "C1 неизвестное"
run C2 ct130-cleanup.sh --yes
eq "C2 код выхода" 0 "$(rc C2)"
eq "C2 действия с юнитами" "disable --now strata-night-unload.service|disable --now strata-night-unload.timer|disable --now $OLDU|daemon-reload|" "$(tr '\n' '|' < "$A")"
for p in "$T/etc-systemd/$OLDU" "$T/etc-systemd/$OLDU.bak-20261118-prod0215" "$T/etc-systemd/multi-user.target.wants/$OLDU" \
         "$T/etc-systemd/strata-night-unload.service" "$T/etc-systemd/strata-night-unload.timer" "$T/etc-systemd/timers.target.wants/strata-night-unload.timer" \
         "$T/usr-local-sbin/vram-reserve-apply.sh" "$T/var-lib/strata-data/mtp" "$T/var-lib/strata-data/packs" "$T/var-lib/strata-data/prod-qwen" \
         "$T/opt/strata-0221" "$T/homedir/user/.cache/strata"; do gone "$p"; done
for p in "$T/etc-systemd/strata-final.service" "$T/etc-systemd/multi-user.target.wants/strata-final.service" "$T/etc-systemd/ssh.service" \
         "$T/opt/nvidia-host/lib/libcuda.so" "$T/opt/something-else" "$F/config-ct130.json" "$T/var-lib/strata-data" \
         "$T/rootfs/data/strata-notes.txt" "$T/homedir/user/.bashrc" "$F/ct130/state/cleanup-done.txt"; do exists "$p"; done
exists "$S/active/strata-final.service"

cset; sed -i 's#ExecStart=/bin/true#ExecStartPost=/usr/local/sbin/vram-reserve-apply.sh#' "$T/etc-systemd/ssh.service"; run C3a ct130-cleanup.sh --dry; run C3b ct130-cleanup.sh --yes
has "$F/ct130/state/cleanup-list.unknown.txt" "vram-reserve-apply" "C3 сценарий под сомнением — в неизвестном"
exists "$T/usr-local-sbin/vram-reserve-apply.sh"

reset; cp "$T/src/ct130-cleanup.sh" "$F/ct130/"; touch "$S/active/strata-final.service"; printf '0, 18000\n1, 18500\n' > "$S/vram"
run C4 ct130-cleanup.sh --yes
eq "C4 код выхода" 3 "$(rc C4)"; has "$L/C4.out" "ОТКАЗ: нет списка" "C4"
reset; cp "$T/src/ct130-cleanup.sh" "$F/ct130/"; run C5 ct130-cleanup.sh --dry
eq "C5 код выхода" 3 "$(rc C5)"; has "$L/C5.out" "ОТКАЗ: strata-final не работает" "C5"

echo
echo "ИТОГ: пройдено $pass, не пройдено $failed"
[ "$failed" = 0 ]
