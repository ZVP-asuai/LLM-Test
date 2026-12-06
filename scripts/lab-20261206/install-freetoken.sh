#!/bin/bash
# install-freetoken.sh — uv + install-linux.sh freetoken (патчи qwen4 + dflash2) + параллельная
# сверка SHA пинованных файлов с тем, что уже лежит на models-store (переиспользование UD).
set -u
export PATH=/usr/local/cuda-13.5/bin:/root/.local/bin:$PATH
LOG=/root/lab-20261206/logs/ft-install.log
SHALOG=/root/lab-20261206/logs/ft-sha-check.log
STORE=/mnt/models-store/Qwen4-35B-A3B/llamacpp-test-b12977
# 1) SHA-проверка переиспользуемых файлов (долгие чтения NVMe — в фоне)
{
  echo "shard1 $(sha256sum $STORE/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf)"
  echo "shard2 $(sha256sum $STORE/Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf)"
  echo "mtp    $(sha256sum /mnt/models-store/Qwen4-variants/ggml-org/Qwen4-35B-A3B-GGUF/mtp-Qwen4-35B-A3B-Q8_0.gguf)"
  echo SHA_CHECK_DONE
} > "$SHALOG" 2>&1 &
# 2) uv (один бинарник)
if ! command -v uv >/dev/null 2>&1; then
  curl -LsSf https://astral.sh/uv/install.sh | sh >> "$LOG" 2>&1
  echo "UV_EXIT=$?" >> "$LOG"
fi
uv --version >> "$LOG" 2>&1
# 3) установщик FreeToken с обоими патчами (MTP + DFlash2 пути)
cd /root/models-dl/qwen4-freetoken-mtp/runtime || exit 1
echo "=== install freetoken $(date) ===" >> "$LOG"
bash install-linux.sh freetoken "$PWD/runtimes/freetoken" \
  ../port/freetoken-qwen4-public.patch ../port/freetoken-qwen4-dflash2.patch >> "$LOG" 2>&1
echo "FT_INSTALL_EXIT=$?" >> "$LOG"
echo "FT_INSTALL_SCRIPT_DONE" >> "$LOG"
