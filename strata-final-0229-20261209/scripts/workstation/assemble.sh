#!/bin/bash
# assemble.sh — собрать каталог публикации strata-final-0229-20261209 в локальном клоне репозитория LLM-Test
# из материалов финальной задачи на рабочей станции (каталог ../final). Журналы переименовываются *.log -> *.log.txt,
# потому что .gitignore репозитория пропускает *.log. Веса, двоичные файлы и секреты не включаются.
set -euo pipefail
SRC="C:/Users/WIN-TEST-AI/Documents/CT128/final"
WRAP="C:/Users/WIN-TEST-AI/Documents/CT128/tools"
REPO="C:/Users/WIN-TEST-AI/Documents/CT128/LLM-Test-qwen38"
D="$REPO/strata-final-0229-20261209"
C="$SRC/ct128/final-20261209"
rm -rf "$D"
mkdir -p "$D/configs" "$D/scripts/workstation" "$D/ct130" "$D/raw/ct128" "$D/raw/workstation" "$D/raw/upstream"
cp "$C"/config-prev.json "$C"/config-rollback.json "$C"/config-df2.json "$C"/config-mtp.json "$C"/config-mtpr.json "$C"/config-final.json "$C"/config-ct130.json "$D/configs/"
cp "$C/strata-final.service.copy" "$D/configs/strata-final.service"
cp -r "$C/tests" "$D/raw/ct128/tests"
# журнал финального юнита — последнее собранное состояние (20:57); промежуточный снимок logs/ (20:08) является его
# точным началом и отдельно не публикуется
cp -r "$C/logs-final" "$D/raw/ct128/logs"
cp -r "$C/backup" "$D/raw/ct128/backup"
cp "$C/LAB_CLOCK_START" "$C/LAB_CLOCK_START_HUMAN" "$C/README.txt" "$D/raw/ct128/"
cp "$C/ct130/"* "$D/ct130/"
cp "$SRC/bin/"* "$D/scripts/"
rm -f "$D/scripts/final-run.py.v1.bak"
cp "$SRC/tools/feed.js" "$SRC/tools/summ.js" "$SRC/tools/cfgdiff.js" "$SRC/tools/medians.js" "$SRC/tools/xcheck.js" \
   "$SRC/tools/req.js" "$SRC/tools/soak.js" "$SRC/tools/soak2.js" "$SRC/tools/state2.sh" "$SRC/tools/libc.sh" \
   "$SRC/tools/libc2.sh" "$SRC/tools/assemble.sh" "$D/scripts/workstation/"
cp "$WRAP/ct128.sh" "$WRAP/host.sh" "$D/scripts/workstation/"
cp "$SRC/data/"*.out "$SRC/data/"*.txt "$D/raw/workstation/"
rm -f "$D/raw/workstation/tmp-line8.txt" "$D"/raw/workstation/ct128-artifacts.*
cp "$SRC/data/upstream/SHA256SUMS.txt" "$SRC/data/upstream/latest.json" "$SRC/data/upstream/strata-feed.json" "$SRC/data/upstream/install-manifest.txt" "$D/raw/upstream/"
rm -f "$D"/raw/ct128/tests/.deadline.pid "$D"/raw/ct128/tests/.deadman.pid "$D"/raw/ct128/tests/bundle-manifest-test.txt
if [ -d "$SRC/pub" ]; then cp "$SRC/pub/"*.md "$D/"; fi
find "$D" -name '*.log' -print0 | while IFS= read -r -d '' f; do mv "$f" "$f.txt"; done
find "$D" -name '__pycache__' -type d -prune -exec rm -rf {} +
echo "assembled: $(find "$D" -type f | wc -l) files, $(du -sh "$D" | cut -f1)"
