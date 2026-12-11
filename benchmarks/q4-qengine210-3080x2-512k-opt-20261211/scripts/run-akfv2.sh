#!/bin/bash
# run-akfv2.sh -- quality-гейт A-KF v2 (ревизия 11.12: исправлены layer-35/39 против циклов reasoning).
# Swap слоёв -> env.sh на v2-модель -> рестарт движка (финальный профиль MAX_SEQS=2/512K) -> батарея qakfv2.
set -u
LAB=/root/q4lab
cd "$LAB" || exit 2
echo "=== AKF-V2 start $(date -Is) ==="
V2=/root/models-dl/q4-akf-v2
[ -d "$V2" ] || { echo "AKFV2_FAIL: no $V2"; exit 3; }
CNT=$(find "$V2" -type f | wc -l)
echo "files in v2: $CNT"
du -sh "$V2"
[ "$CNT" -ge 95 ] || { echo "AKFV2_FAIL: incomplete copy ($CNT files)"; exit 3; }
rm -f "$V2/layer-35.safetensors" "$V2/layer-39.safetensors"
mv /root/akf-v2/layer-35.safetensors "$V2/layer-35.safetensors"
mv /root/akf-v2/layer-39.safetensors "$V2/layer-39.safetensors"
echo "layer sha256 (expect 030c619c... / 7bd8280d...):"
sha256sum "$V2/layer-35.safetensors" "$V2/layer-39.safetensors"
cp "$LAB/env.sh" "$LAB/env.sh.bak-20261211-pre-v2"
sed -i "s#^export Q4_MODEL=.*#export Q4_MODEL=$V2#" "$LAB/env.sh"
grep "^export Q4_MODEL" "$LAB/env.sh"
bash "$LAB/q4_engine.sh" stop || true
sleep 2
Q4_ADD="{\"FLASH_MAX_SEQS\": \"2\"}" python3 "$LAB/qgate.py" qakfv2
RC=$?
echo "AKFV2_DONE rc=$RC $(date -Is)"
