#!/bin/bash
# ct131-prepare.sh — подготовка CT131 (остановлен, rootfs примонтирован) под
# QEngine 1.7.4 + Qwen4 A-KF: python-зависимости из CT128, ingress nft на 8085,
# unit qengine-qwen4-akf, архив старого Strata-стека. Запускать на HOST.
set -eu
R=/var/lib/lxc/131/rootfs

# A) Python-зависимости сервера QEngine (те же файлы, что в верифицированной лаборатории CT128)
mkdir -p "$R/usr/local/lib/python3.12"
pct exec 128 -- tar -C /usr/local/lib/python3.12 -cf - dist-packages | tar -xf - -C "$R/usr/local/lib/python3.12/"
echo "PY-DEPS: $(du -sh "$R/usr/local/lib/python3.12/dist-packages" | cut -f1)"
ls -l "$R/sbin/nft" >/dev/null && echo "NFT-OK"

# B) ingress nft: доверенные хосты -> 8085 (API) и 8100 (agent); всё прочее на эти порты — drop
mkdir -p "$R/etc/qengine" "$R/etc/systemd/system/ct131-model-ingress.service.d"
cat > "$R/etc/qengine/ingress.nft" <<'EOF'
table inet ct131_model_ingress {
    chain input {
        type filter hook input priority -5; policy accept;
        iifname "lo" accept
        ip saddr { 192.168.1.2, 192.168.1.135, 192.168.1.206 } tcp dport { 8085, 8100 } accept
        tcp dport { 8080, 8085, 8100 } drop
    }
}
EOF
cat > "$R/etc/systemd/system/ct131-model-ingress.service.d/qengine.conf" <<'EOF'
[Service]
ExecStart=
ExecStart=/sbin/nft -f /etc/qengine/ingress.nft
EOF

# C) Сервис QEngine (порт 8085, bind 0.0.0.0, KV4, MAX_SEQS=1, xhigh, vision, 384K)
cat > "$R/etc/systemd/system/qengine-qwen4-akf.service" <<'EOF'
[Unit]
Description=QEngine 1.7.4 Qwen4-35B-A3B A-KF (KV4, 384K, RTX 3090 slot1)
After=network-online.target ct131-model-ingress.service
Wants=network-online.target
Requires=ct131-model-ingress.service
ConditionPathExists=/mnt/models-akf/config.json
StartLimitIntervalSec=0

[Service]
WorkingDirectory=/opt/QEngine-174
Environment=QE_DEVICES=0
Environment=FLASH_KV_BITS=4
Environment=FLASH_MAX_SEQS=1
Environment=QE_REASONING_EFFORT=xhigh
Environment=LD_LIBRARY_PATH=/opt/nvidia-host:/usr/local/lib
ExecStart=/bin/bash -c 'exec server/run.sh 8085 --host 0.0.0.0 --model /mnt/models-akf --vision 1 --max-ctx 384K'
Restart=on-failure
RestartSec=15
TimeoutStartSec=1800
TimeoutStopSec=90
LimitMEMLOCK=infinity
User=root
Group=root

[Install]
WantedBy=multi-user.target
EOF
ln -sf /etc/systemd/system/qengine-qwen4-akf.service \
  "$R/etc/systemd/system/multi-user.target.wants/qengine-qwen4-akf.service"

# D) Архив старого Strata-стека (не удаляем до подтверждения работоспособности)
rm -f "$R/etc/systemd/system/multi-user.target.wants/qwen4-35b-a3b.service"
mkdir -p "$R/opt/archive-20261208"
mv "$R/opt/strata-qwen4" "$R/opt/archive-20261208/"
mv "$R/etc/strata-qwen4" "$R/opt/archive-20261208/etc-strata-qwen4"
mv "$R/etc/systemd/system/qwen4-35b-a3b.service" "$R/opt/archive-20261208/"
mv "$R/etc/systemd/system/qwen4-35b-a3b.service.d" "$R/opt/archive-20261208/"
echo "PREPARE_OK"
