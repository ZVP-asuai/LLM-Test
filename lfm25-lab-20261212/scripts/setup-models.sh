#!/usr/bin/env bash
# setup-models.sh — выполняется ВНУТРИ CT128.
# Загрузка моделей — ТОЛЬКО на общий диск /mnt/models-work (не в rootfs!).
# Бинарники движков — /opt/ct128-lab.
set -euo pipefail
MODELS_DIR=/mnt/models-work/lfm25
LAB=/opt/ct128-lab
REV=667408d494bde191c2cb9dd4f4549827816b9275
HF=https://huggingface.co
mkdir -p "$MODELS_DIR/mlx4bit" "$MODELS_DIR/extra" "$LAB/llamacpp" "$LAB/logs" "$LAB/prompts"

fetch() { # fetch <url> <dest> [min-bytes]
  local url="$1" dest="$2" min="${3:-100}"
  case "$dest" in
    *.gguf|*.safetensors|*.tar.gz) min="${3:-1000}";;
  esac
  # докачка при обрыве (-C -), .part -> финальное имя после контроля размера
  local part="$dest.part"
  if [ -f "$dest" ]; then echo "SKIP $(basename "$dest") (есть)"; return 0; fi
  for a in 1 2 3; do
    curl -L -C - --fail --retry 3 --retry-delay 2 -o "$part" "$url" || true
    if [ -f "$part" ] && [ "$(stat -c%s "$part")" -ge "$min" ]; then
      mv "$part" "$dest"; echo "OK   $(basename "$dest") ($(stat -c%s "$dest") bytes)"; return 0
    fi
    echo "retry $a: $(basename "$dest")"; sleep 3
  done
  echo "FAIL $url" >&2; return 1
}

echo "== 1. GGUF QAD-Q4_0 (12.65 GiB) =="
fetch "$HF/LiquidAI/LFM2.5-24B-A2B-GGUF/resolve/main/LFM2.5-24B-A2B-QAD-Q4_0.gguf" \
      "$MODELS_DIR/LFM2.5-24B-A2B-QAD-Q4_0.gguf" 13578190880

echo "== 2. llama.cpp b13171 CUDA x64 =="
fetch "https://github.com/ggml-org/llama.cpp/releases/download/b13171/llama-b13171-bin-ubuntu-cuda-13.5-x64.tar.gz" "$LAB/llama-b13171.tar.gz" 1000000
fetch "https://github.com/ggml-org/llama.cpp/releases/download/b13171/cudart-llama-b13171-bin-ubuntu-cuda-13.5-x64.tar.gz" "$LAB/cudart-b13171.tar.gz" 1000000
tar -xzf "$LAB/llama-b13171.tar.gz" -C "$LAB/llamacpp" --strip-components=1
tar -xzf "$LAB/cudart-b13171.tar.gz" -C "$LAB/llamacpp"
export LD_LIBRARY_PATH="$LAB/llamacpp:${LD_LIBRARY_PATH:-}"
"$LAB/llamacpp/llama-server" --version

echo "== 3. MLX-4bit LiquidAI (rev $REV) =="
for f in config.json generation_config.json chat_template.jinja tokenizer.json tokenizer_config.json model.safetensors.index.json; do
  fetch "$HF/LiquidAI/LFM2.5-24B-A2B-MLX-4bit/resolve/$REV/$f" "$MODELS_DIR/mlx4bit/$f"
done
for i in 1 2 3; do
  fetch "$HF/LiquidAI/LFM2.5-24B-A2B-MLX-4bit/resolve/$REV/model-0000$i-of-00003.safetensors" \
        "$MODELS_DIR/mlx4bit/model-0000$i-of-00003.safetensors" 100000000
done

echo "== 4. M3TiS дополнения: tensorfold-native + embed4 =="
for f in bin/tensorfold-native embed4.safetensors; do
  fetch "$HF/CanadaApollo6/LFM2.5-24B-A2B-M3TiS-3090/resolve/main/$f" "$MODELS_DIR/extra/$(basename "$f")" 1000
done
chmod +x "$MODELS_DIR/extra/tensorfold-native"
cp "$MODELS_DIR/extra/embed4.safetensors" "$MODELS_DIR/mlx4bit/embed4.safetensors"

echo "== 5. SHA256 (долго, только для фиксации отчёта) =="
( cd "$MODELS_DIR" && sha256sum LFM2.5-24B-A2B-QAD-Q4_0.gguf mlx4bit/embed4.safetensors extra/tensorfold-native > SHA256SUMS.lab ) || true
echo "== DONE =="
ls -la "$MODELS_DIR" "$LAB/llamacpp" | head -50
