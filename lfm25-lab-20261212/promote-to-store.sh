#!/usr/bin/env bash
# promote-to-store.sh — ВЫПОЛНЯЕТСЯ НА ХОСТЕ PROXMOX.
# Перенос комплектов LFM2.5 из песочницы CT128 (/mnt/ai-models/work/lfm25) на склад
# /mnt/ai-models/models по регламенту (раздел 3/4: одна папка, без пробелов, Opisanie.md, SHA256SUMS).
set -euo pipefail
W=/mnt/ai-models/work/lfm25
S=/mnt/ai-models/models
TS=$(date +%F)

# --- Комплект 1: GGUF ---
mkdir -p "$S/LFM2.5-24B-A2B-GGUF"
mv "$W/LFM2.5-24B-A2B-QAD-Q4_0.gguf" "$S/LFM2.5-24B-A2B-GGUF/"
[ -f "$W/SHA256SUMS.lab" ] && grep 'QAD-Q4_0' "$W/SHA256SUMS.lab" > "$S/LFM2.5-24B-A2B-GGUF/SHA256SUMS.txt" || true
[ -f "$W/Opisanie-GGUF.md" ] && cp "$W/Opisanie-GGUF.md" "$S/LFM2.5-24B-A2B-GGUF/Opisanie.md"

# --- Комплект 2: MLX-4bit (+embed4, формат для tensorfold-native) ---
mkdir -p "$S/LFM2.5-24B-A2B-MLX-4bit"
mv "$W/mlx4bit/"* "$S/LFM2.5-24B-A2B-MLX-4bit/"
[ -f "$W/SHA256SUMS.lab" ] && grep 'embed4\|tensorfold' "$W/SHA256SUMS.lab" >> "$S/LFM2.5-24B-A2B-MLX-4bit/SHA256SUMS.txt" || true
[ -f "$W/Opisanie-MLX.md" ] && cp "$W/Opisanie-MLX.md" "$S/LFM2.5-24B-A2B-MLX-4bit/Opisanie.md"

# --- Остатки песочницы (бинарник движка — в контейнер не на склад) ---
rm -rf "$W"

echo "=== СКЛАД ПОСЛЕ ПЕРЕНОСА ==="
ls -la "$S/LFM2.5-24B-A2B-GGUF" "$S/LFM2.5-24B-A2B-MLX-4bit"
df -h /mnt/ai-models | tail -1
echo PROMOTE_DONE
