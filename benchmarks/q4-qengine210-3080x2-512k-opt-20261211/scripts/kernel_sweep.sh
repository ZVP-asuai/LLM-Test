#!/bin/bash
# kernel_sweep.sh -- свип ядерных параметров ТЗ Phase 4 (RQ_TA, JOBS_NB, QD_KV1_DEC, TAILPF_MB).
# Профиль идентичен cfinal (MAX_SEQS=2, xhigh из дефолта q4_engine.sh), screening-контексты 8K+128K.
# Каждый параметр меняет один запуск движка (читаются при старте). Авто-возврат базы через trap.
cd /root/q4lab || exit 2

restore() {
  echo "=== restore base ==="
  systemctl stop q4-engine.service 2>/dev/null || true
  sleep 3
  rm -f /run/systemd/transient/q4-engine.service
  if [ -f /root/q4-engine.service.ksweep ]; then
    mv /root/q4-engine.service.ksweep /etc/systemd/system/q4-engine.service
    systemctl daemon-reload
    echo "unit restored"
  fi
  systemctl enable q4-engine.service 2>/dev/null || true
  systemctl start q4-engine.service
  local i
  for i in $(seq 1 90); do
    curl -fsS -m 5 http://127.0.0.1:8085/v1/models >/dev/null 2>&1 && break
    sleep 5
  done
  echo "BASE_RESTORED:"
  curl -fsS -m 5 http://127.0.0.1:8085/v1/models || echo NO_RESPONSE
  echo KSWEEP_ALL_DONE
}
trap restore EXIT

echo "=== kernel sweep start $(date -Is) ==="
systemctl stop q4-engine.service || true
sleep 3
if [ -f /etc/systemd/system/q4-engine.service ]; then
  cp /etc/systemd/system/q4-engine.service /root/q4-engine.service.ksweep-src
  mv /etc/systemd/system/q4-engine.service /root/q4-engine.service.ksweep
  systemctl daemon-reload
  echo "unit moved aside"
fi

# Каждый запуск: Q4_ADD с одним меняемым параметром поверх базового профиля (MAX_SEQS=2).
run_case() {
  local name="$1"
  local add="$2"
  echo "===== CASE $name  Q4_ADD=$add ====="
  Q4_ADD="$add" python3 rsweep.py "$name" 260 8192,131072
  echo "----- CASE $name rc=$? -----"
  # Выгрузить transient-юнит, чтобы следующий systemd-run мог переиспользовать имя
  systemctl stop q4-engine.service 2>/dev/null || true
  sleep 3
  rm -f /run/systemd/transient/q4-engine.service
  systemctl daemon-reload
}

run_case ks-base      "{\"FLASH_MAX_SEQS\": \"2\"}"
run_case ks-rqta2     "{\"FLASH_MAX_SEQS\": \"2\", \"FLASH_RQ_TA\": \"2\"}"
run_case ks-rqta3     "{\"FLASH_MAX_SEQS\": \"2\", \"FLASH_RQ_TA\": \"3\"}"
run_case ks-rqta4     "{\"FLASH_MAX_SEQS\": \"2\", \"FLASH_RQ_TA\": \"4\"}"
run_case ks-jobs8     "{\"FLASH_MAX_SEQS\": \"2\", \"FLASH_JOBS_NB\": \"8\"}"
run_case ks-jobs32    "{\"FLASH_MAX_SEQS\": \"2\", \"FLASH_JOBS_NB\": \"32\"}"
run_case ks-qdkv2     "{\"FLASH_MAX_SEQS\": \"2\", \"FLASH_QD_KV1_DEC\": \"2\"}"
run_case ks-tpf0      "{\"FLASH_MAX_SEQS\": \"2\", \"FLASH_TAILPF_MB\": \"0\"}"

echo "=== kernel sweep end $(date -Is) ==="