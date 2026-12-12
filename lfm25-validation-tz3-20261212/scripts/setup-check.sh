#!/usr/bin/env bash
# setup-check.sh — ТЗ №3: проверка фактического окружения ДО начала.
# GPU (шина/UUID/PL/температура), версии движков, SHA256 бинарников; SHA256 моделей — фоном.
set -uo pipefail
TZ3=/opt/ct128-lab/tz3; mkdir -p "$TZ3"
echo "=== GPU (внутри CT128) ==="
nvidia-smi --query-gpu=name,memory.total,pci.bus_id,uuid,power.limit,power.draw,temperature.gpu,memory.used,driver_version --format=csv,noheader
echo "=== Движки ==="
/opt/ct128-lab/llamacpp/llama-server --version 2>/dev/null | head -1
/opt/ct128-lab/tensorfold-native --version 2>/dev/null | head -1
echo "=== SHA256 бинарники ==="
sha256sum /opt/ct128-lab/llamacpp/llama-server /opt/ct128-lab/tensorfold-native | awk '{print substr($1,1,16), $2}'
echo "=== SHA256 моделей (фоном, в $TZ3/sha-models.txt) ==="
(nohup bash -c "sha256sum /mnt/models/LFM2.5-24B-A2B-GGUF/LFM2.5-24B-A2B-QAD-Q4_0.gguf /mnt/models/LFM2.5-24B-A2B-GGUF/LFM2.5-24B-A2B-Q4_K_M.gguf > $TZ3/sha-models.txt; echo DONE >> $TZ3/sha-models.txt" >/dev/null 2>&1 < /dev/null &)
echo "=== Слушающие порты (не должно быть 0.0.0.0 API) ==="
(ss -tlnp 2>/dev/null || netstat -tlnp 2>/dev/null) | grep -aE '8081|8082' || echo "порты 8081/8082 свободны"
echo SETUP_CHECK_DONE
