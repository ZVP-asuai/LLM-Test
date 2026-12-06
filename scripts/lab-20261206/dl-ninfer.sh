#!/bin/bash
# dl-ninfer.sh — движок NInfer (linux-x64 cuda13.4 sm86) + артефакты Qwen4 UD-IQ4_XS + ngram IQ4_NL.
# Всё на диск контейнера в /root/models-dl (models-store внутри CT128 — ro). curl -C - с возобновлением.
set -u
ENG=/root/models-dl/ninfer
MOD=/root/models-dl/ninfer-models
mkdir -p "$ENG" "$MOD"
LOG=/root/lab-20261206/logs/dl-ninfer.log
RL=https://github.com/iamwavecut/ninfer-all/releases/download/2026-12-06.2
E=ninfer-linux-x64-cuda13.4-sm75-80-86-89-120a-bd9571385781.tar.gz.001
# Движок: cuda13.4 sm86-таргет, единый шар (см. релиз). Если появится .002 — подкачаем.
curl -sL --retry 6 --retry-delay 3 -C - -o "$ENG/$E" "$RL/$E" >>"$LOG" 2>&1
echo "ENGINE_EXIT=$?" >>"$LOG"
HF=https://huggingface.co
curl -sL --retry 6 --retry-delay 3 -C - -o "$MOD/Qwen4-35B-A3B-UD-IQ4_XS-ninfer-v3.ninfer" \
  "$HF/WaveCut/Qwen4-35B-A3B-UD-IQ4_XS-NInfer-v3/resolve/main/Qwen4-35B-A3B-UD-IQ4_XS-ninfer-v3.ninfer" >>"$LOG" 2>&1
echo "MODEL_EXIT=$?" >>"$LOG"
curl -sL --retry 6 --retry-delay 3 -C - -o "$MOD/Qwen4-35B-A3B-ngram-table-IQ4_NL-ninfer-v3.ninfer" \
  "$HF/WaveCut/Qwen4-35B-A3B-ngram-table-NInfer-v3/resolve/main/Qwen4-35B-A3B-ngram-table-IQ4_NL-ninfer-v3.ninfer" >>"$LOG" 2>&1
echo "NGRAM_EXIT=$?" >>"$LOG"
( cd "$MOD" && sha256sum *.ninfer > SHA256SUMS.local ) >>"$LOG" 2>&1
# достаем движок
tar xzf "$ENG/$E" -C "$ENG" >>"$LOG" 2>&1
echo "TAR_EXIT=$?" >>"$LOG"
echo "NINFER_DL_DONE" >>"$LOG"
