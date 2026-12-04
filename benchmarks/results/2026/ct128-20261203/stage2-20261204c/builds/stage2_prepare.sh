#!/bin/bash
# stage2_prepare.sh - GPU LAB, программа GOLDEN BASELINE (04.12), этап 2: деревья исходников Strata v0.2.26
# (архив GitHub, commit 119f81f2) в НОВЫХ каталогах stage2/ — S2 (stock) и варианты с отдельными патчами
# квалифицированной сборки REF-0 (final-qualified-20261130/patches, сверка SHA-256). Здесь же распаковываются
# пакеты Control 0.1.74 и готового движка 0.1.73 (сверка SHA-256 с записями загрузки). Только распаковка и
# наложение; сборка — отдельно (stage2_build.sh) и только при свободных GPU. Существующее не меняется.
# Можно перезапускать: готовое дерево (есть applied.diff и patched-files.txt) и распакованные пакеты пропускаются;
# неполное дерево не трогается — его удаляют вручную.
set -eu -o pipefail
test "$(hostname)" = llm-test-128
S=/var/lib/strata-data/ct128-lab-20261204/stage2
Q=/var/lib/strata-data/ct128-lab-20261130/qwen-256k/final-qualified-20261130
TGZ=$S/dl/strata-v0.2.26-src-119f81f2.tar.gz
CTL=$S/dl/strata-control-0.1.74-linux-x86_64.tar.gz
ENG=$S/dl/strata-engine-0.1.73-linux-x86_64-cuda-cuda13.tar.gz
COMMIT=119f81f2eff98c9a4516fe563c90cb51ff9fd9f3
CTL_SHA=4ccab654f1fb1bd43389e299fe2b0073db3e14f3be20aa2b6d12da3d39d9c752      # хеши активов релиза v0.2.26 / v0.2.25 (GitHub)
ENG_SHA=cb26b74a4e62b0f820e600e3dad0d30d33bb69f8de0f2ad3916f9c882cee41a2
NAMES="staging.patch foresight-retry.patch equal-tail.patch pr7015.diff"
PD=$S/patches                     # читаемые копии патчей: оригиналы доступны только root (каталог patches/ 750)
RUN="/usr/sbin/runuser -u strata --"
say() { echo "$(date +%H:%M:%S) $*"; }
GITC="-c user.name=GPU-LAB-CT128 -c user.email=gpulab@llm-test-128"

(cd "$Q" && sha256sum -c patches.sha256 > /dev/null) && say "REF-0 patch files match the recorded hashes"
(cd "$S/dl" && sha256sum -c strata-v0.2.26-src-119f81f2.tar.gz.sha256 > /dev/null) && say "source archive matches the recorded hash"
test "$(df --output=avail -B1 "$S" | tail -1)" -gt 42949672960 || { say "less than 40 GiB free"; exit 5; }

mk_patches() {                    # копии патчей, доступные пользователю strata; хеш каждой сверен с записями REF-0
  local p h
  if [ -e "$S/patches.sha256" ] && (cd "$PD" && sha256sum -c "$S/patches.sha256" > /dev/null 2>&1); then
    say "patch copies already verified: $PD"; return 0
  fi
  [ -e "$PD" ] && { say "exists but not verified: $PD - not touching it"; exit 2; }
  mkdir -p "$PD"
  for p in $NAMES; do cp "$Q/patches/$p" "$PD/$p"; done
  chown -R strata:strata "$PD"; chmod 755 "$PD"; chmod 644 "$PD"/*
  (cd "$PD" && sha256sum $NAMES) > "$S/patches.sha256"
  for p in $NAMES; do
    h=$(grep -F "/$p" "$Q/patches.sha256" | cut -d' ' -f1)
    test "$h" = "$(sha256sum "$PD/$p" | cut -d' ' -f1)" || { say "HASH MISMATCH: $p"; exit 4; }
  done
  say "patch copies match the recorded hashes: $PD"
}

mk_tree() {                      # mk_tree <имя> [файлы патчей...]
  local NAME=$1 D p
  shift
  D=$S/$NAME
  if [ -e "$D" ]; then
    if [ -e "$D/applied.diff" ] && [ -e "$D/patched-files.txt" ] && [ -e "$D/base-commit.txt" ]; then
      say "exists and complete: $D - skipping"; return 0
    fi
    say "exists and incomplete: $D - not touching it (remove it by hand)"; exit 2
  fi
  mkdir -p "$D/source"
  chown strata:strata "$D" "$D/source"
  $RUN tar -xzf "$TGZ" -C "$D/source" --strip-components=1
  echo "$COMMIT" > "$D/base-commit.txt"
  $RUN git -C "$D/source" init -q -b main
  $RUN git -C "$D/source" add -A
  $RUN git -C "$D/source" $GITC commit -q -m "Strata v0.2.26 source archive $COMMIT (github.com/Niko1221/Strata)"
  : > "$D/patches.sha256"
  for p in "$@"; do
    sha256sum "$p" >> "$D/patches.sha256"
    if $RUN git -C "$D/source" apply "$p"; then
      say "$NAME: applied $(basename "$p")"
    else
      say "$NAME: APPLY PROBLEM $(basename "$p")"; exit 4
    fi
  done
  $RUN git -C "$D/source" status --short > "$D/patched-files.txt"
  $RUN git -C "$D/source" diff > "$D/applied.diff"
  sha256sum "$D/applied.diff" >> "$D/patches.sha256"
  chown strata:strata "$D"/*.txt "$D"/*.sha256 "$D"/*.diff
  $RUN git -C "$D/source" diff --check
  say "$NAME: ready, $(wc -l < "$D/patched-files.txt") files changed, no whitespace errors"
}

mk_patches
mk_tree s2-stock
mk_tree s2-staging "$PD/staging.patch"
mk_tree s2-pr7015 "$PD/pr7015.diff"
mk_tree s2-equal-tail "$PD/equal-tail.patch"
mk_tree s3-four "$PD/staging.patch" "$PD/foresight-retry.patch" "$PD/equal-tail.patch" "$PD/pr7015.diff"

# --- пакеты Control 0.1.74 и готового движка 0.1.73 (эталон выпуска и запасной вариант)
C=$S/ctl/strata-control-0.1.74-linux-x86_64
E=$S/prebuilt-engine-0.1.73
[ -e "$S/ctl" ] || mkdir -p "$S/ctl"
if [ -x "$C/python/bin/python3.12" ] && [ -d "$C/serve" ]; then
  say "exists and complete: $C - skipping"
else
  [ -e "$C" ] && { say "exists and incomplete: $C - not touching it"; exit 2; }
  echo "$CTL_SHA  $CTL" | sha256sum -c > /dev/null && say "Control package matches the release hash"
  mkdir -p "$C"
  tar -xzf "$CTL" -C "$C"                # файлы в корне архива, без каталога-обёртки (strip-components нельзя)
  chown -R strata:strata "$S/ctl"
  test -x "$C/python/bin/python3.12" && test -d "$C/serve" || { say "Control package: unexpected layout"; exit 4; }
  say "Control 0.1.74 unpacked: $C"
fi
echo "$ENG_SHA  $ENG" | sha256sum -c > /dev/null && say "engine package matches the release hash"
if [ -n "$(find "$E" -maxdepth 1 -name strata -type f)" ] && [ -e "$E/binary.sha256" ]; then
  say "exists and complete: $E - skipping"
else
  [ -e "$E" ] && { say "exists and incomplete: $E - not touching it"; exit 2; }
  mkdir -p "$E"
  tar -xzf "$ENG" -C "$E"                # файлы в корне архива, без каталога-обёртки (strip-components нельзя)
  find "$E" -maxdepth 1 -name strata -type f -exec sha256sum {} \; | tee "$E/binary.sha256"
fi
say "PREP_DONE"
