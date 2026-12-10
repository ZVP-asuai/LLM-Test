set -u
F=/var/lib/strata-data/final-20261209; S=$F/ct130/state
mkdir -p "$S"
echo "=== шаг 7b (сверка комплекта версии 2, сценарий запуска отключённо от сеанса) $(date '+%F %T') host=$(hostname)"
# В доставляющем сценарии забыт переход в /var/lib/strata-data перед общей сверкой (файлы записаны и сверены каждый сам)
cd /var/lib/strata-data
t0=$(date +%s); sha256sum -c final-20261209/ct130/SHA256SUMS.bundle > /tmp/v2check.txt; rc=$?
echo "--- сверка комплекта с манифестом версии 2: rc=$rc, строк OK: $(grep -c ': OK$' /tmp/v2check.txt), всего строк: $(wc -l < /tmp/v2check.txt), $(( $(date +%s) - t0 )) с"
grep -v ': OK$' /tmp/v2check.txt | head -n 20
rm -f /tmp/v2check.txt
echo "манифест: $(sha256sum final-20261209/ct130/SHA256SUMS.bundle | cut -c1-64)"
cat > "$S/det.sh" <<'DEOF'
#!/bin/bash
# det.sh ИМЯ -- КОМАНДА — выполнить команду в CT130 отключённо от сеанса (журнал state/ИМЯ.out, код выхода state/ИМЯ.rc)
set -u
S=/var/lib/strata-data/final-20261209/ct130/state; mkdir -p "$S"
n=$1; shift; [ "${1:-}" = -- ] && shift
case "$n" in ""|*[!A-Za-z0-9._-]*) echo "недопустимое имя: $n"; exit 2;; esac
rm -f "$S/$n.out" "$S/$n.rc"
printf '%s\n' "$*" > "$S/$n.cmd"
setsid nohup bash -c "$*; echo \$? > '$S/$n.rc'" > "$S/$n.out" 2>&1 < /dev/null &
echo "запущено отключённо от сеанса: $n, pid $!, $(date '+%F %T'); журнал $S/$n.out"
DEOF
chmod 755 "$S/det.sh"
bash "$S/det.sh" detach-test -- sleep 20
echo "=== шаг 7b завершён $(date '+%F %T')"
