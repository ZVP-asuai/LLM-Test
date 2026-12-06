#!/bin/bash
# dl-qengine2.sh — A-KF checkpoint QEngine (97 файлов, 46.15 GB) напрямую с HF resolve через curl -C -.
# huggingface_hub недоступен (в Ubuntu 24.04 ensurepip отключён, pip появится позже через apt), curl надёжнее.
# Список файлов — из /tmp/qe-tree.json (HF API tree?recursive=true).
set -u
D=/root/models-dl/qengine-akf
LOG=/root/lab-20261206/logs/dl-qengine.log
mkdir -p "$D"
cd "$D" || exit 1
python3 - <<'PY' > /tmp/qe-files.txt 2>>"$LOG"
import json
t = json.load(open("/tmp/qe-tree.json"))
for x in t:
    if x["type"] == "file":
        print(x["path"], x.get("size", 0))
PY
while read -r path size; do
  mkdir -p "$(dirname "$path")" 2>/dev/null
  got=$(stat -c%s "$path" 2>/dev/null || echo 0)
  [ "$got" = "$size" ] && continue
  for attempt in 1 2 3 4 5; do
    curl -sL --retry 5 -C - -o "$path" "https://huggingface.co/bpx03/Qwen4-35B-A3B-KF4-DenseINT8-QEngine/resolve/main/$path" 2>>"$LOG"
    got=$(stat -c%s "$path" 2>/dev/null || echo 0)
    [ "$got" = "$size" ] && break
    sleep 2
  done
  echo "$path $got/$size" >> "$LOG"
  [ "$got" = "$size" ] || echo "FAIL $path" >> "$LOG"
done < /tmp/qe-files.txt
echo "QENGINE_CKPT_DONE" >> "$LOG"
df -h /root/models-dl | tail -1 >> "$LOG"
