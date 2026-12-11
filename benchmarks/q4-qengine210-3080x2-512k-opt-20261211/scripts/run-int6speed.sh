#!/bin/bash
# run-int6speed.sh -- замер скорости INT6 (8K + 520K), профиль идентичен cfinal,
# с автоматическим возвратом постоянной базы (trap EXIT).
cd /root/q4lab || exit 2

restore() {
  echo "=== restore base ==="
  systemctl stop q4-engine.service 2>/dev/null || true
  sleep 3
  if [ -f env.sh.bak-int6speed ]; then cp env.sh.bak-int6speed env.sh; fi
  echo "model restored:"
  grep "^export Q4_MODEL" env.sh
  if [ -f /root/q4-engine.service.moved ]; then
    mv /root/q4-engine.service.moved /etc/systemd/system/q4-engine.service
    systemctl daemon-reload
    echo "unit file restored"
  fi
  systemctl start q4-engine.service
  local i
  for i in $(seq 1 90); do
    if curl -fsS -m 5 http://127.0.0.1:8085/v1/models >/dev/null 2>&1; then break; fi
    sleep 5
  done
  echo "BASE_RESTORED:"
  curl -fsS -m 5 http://127.0.0.1:8085/v1/models || echo "NO_RESPONSE"
  echo INT6SPEED_ALL_DONE
}
trap restore EXIT

echo "=== INT6 speed test start $(date -Is) ==="

# Остановить постоянную базу
systemctl stop q4-engine.service || true
sleep 3

# Освободить имя юнита для systemd-run (проверено на soak)
if [ -f /etc/systemd/system/q4-engine.service ]; then
  cp /etc/systemd/system/q4-engine.service /root/q4-engine.service.int6speedbak
  mv /etc/systemd/system/q4-engine.service /root/q4-engine.service.moved
  systemctl daemon-reload
  echo "unit moved aside"
fi

# Переключить модель на INT6
cp env.sh env.sh.bak-int6speed
sed -i "s#^export Q4_MODEL=.*#export Q4_MODEL=/mnt/models/qengine-int6#" env.sh

# Дождаться наличия каталога модели (монтирование хранилища иногда отскакивает)
for i in $(seq 1 12); do
  if [ -d /mnt/models/qengine-int6 ]; then break; fi
  echo "waiting for /mnt/models/qengine-int6..."; sleep 5
done
echo "model now:"
grep "^export Q4_MODEL" env.sh

# Замер: тот же путь кода, что и cfinal (rsweep battery_matrix), PL 260, ctx 8192+520000
Q4_ADD="{\"FLASH_MAX_SEQS\": \"2\"}" python3 rsweep.py int6speed 260 8192,520000
echo "=== rsweep rc=$? ==="

echo "=== INT6 speed test end $(date -Is) ==="
echo INT6SPEED_DONE