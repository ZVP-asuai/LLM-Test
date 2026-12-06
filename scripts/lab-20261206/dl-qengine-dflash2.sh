#!/bin/bash
# dl-qengine-dflash2.sh — блоковый драфтер DFlash2 (RadixArk/Qwen4-35B-A3B-Dflash2, ~0.23 G)
# в <модель>/dflash2 — QEngine использует его по умолчанию, когда файл найден (иначе MTP head).
set -u
D=/root/models-dl/qengine-akf/dflash2
LOG=/root/lab-20261206/logs/dl-qengine.log
mkdir -p "$D" && cd "$D" || exit 1
curl -s "https://huggingface.co/api/models/RadixArk/Qwen4-35B-A3B-Dflash2/tree/main?recursive=true" -o /tmp/dflash-tree.json
python3 - <<'PY' > /tmp/dflash-files.txt
import json
t = json.load(open("/tmp/dflash-tree.json"))
for x in t:
    if x["type"] == "file" and not x["path"].startswith("."):
        print(x["path"], x.get("size", 0))
PY
while read -r path size; do
  got=$(stat -c%s "$path" 2>/dev/null || echo 0)
  [ "$got" = "$size" ] && continue
  curl -sL --retry 5 -C - -o "$path" "https://huggingface.co/RadixArk/Qwen4-35B-A3B-Dflash2/resolve/main/$path"
  echo "$path $(stat -c%s "$path" 2>/dev/null || echo 0)/$size" >> "$LOG"
done < /tmp/dflash-files.txt
echo "DFLASH2_DONE" >> "$LOG"
