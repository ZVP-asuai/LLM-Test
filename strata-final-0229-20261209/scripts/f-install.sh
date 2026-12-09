#!/bin/bash
# f-install.sh — CT128: установка официальных компонентов Strata 0.2.29 в отдельный каталог (Control 0.1.78, AppImage 0.2.29,
# копия официального Engine 0.1.73, копия официального пакета DFlash2). Существующие установки, модели, конфигурации и
# результаты не трогаются. До всего — резервные копии действующей конфигурации и описания юнита прода.
set -u
F=/var/lib/strata-data/final-20261209
OLD=/var/lib/strata-data/ct128-lab-20261130/engines/strata-engine-0.1.73-official
REL=https://github.com/Niko1221/Strata/releases/download/v0.2.29
mkdir -p $F/backup $F/dl $F/terminal $F/engine $F/dflash2 $F/tests $F/logs $F/bin
date +%s > $F/LAB_CLOCK_START
date "+%F %T" > $F/LAB_CLOCK_START_HUMAN
echo "== F_INSTALL start $(date +%T)"
echo "== 1. backup $(date +%T)"
cp -a /var/lib/strata-data/strata-restored-20261208/config-run-pin.json $F/backup/config-run-pin.json.before
systemctl show strata-restored.service > $F/backup/prod-unit-show.txt 2>&1
systemctl cat strata-restored.service > $F/backup/prod-unit-cat.txt 2>&1
systemctl list-units --all 'strata*' --no-pager > $F/backup/strata-units-before.txt 2>&1
cp -a /etc/systemd/system/strata@.service $F/backup/strata@.service.ct128-template-copy 2>/dev/null
cp -a /root/strata-research-20261208/c5-arm-restore.sh $F/backup/
(cd $F/backup && sha256sum * > SHA256SUMS.backup.txt)
ls -la $F/backup
df -h / | tail -1
echo "== 2. download $(date +%T)"
cd $F/dl
curl -fsSL --retry 3 -m 600 -o strata-control-0.1.78-linux-x86_64.tar.gz $REL/strata-control-0.1.78-linux-x86_64.tar.gz || { echo "DL_FAIL control"; exit 2; }
echo "5b240a63b304ef15f5d02eb7997ff4a3a58aaa01675b412de74243d9f169eaa8  strata-control-0.1.78-linux-x86_64.tar.gz" | sha256sum -c - || { echo "SHA_FAIL control"; exit 3; }
# AppImage (само приложение 0.2.29 — GUI; сервис работает на компоненте Control из того же релиза) качается в фоне,
# чтобы не задерживать установку; итог — в tests/appimage-dl.log
( curl -fsSL --retry 3 -m 600 -o $F/dl/Strata-0.2.29-linux-x86_64.AppImage $REL/Strata-0.2.29-linux-x86_64.AppImage
  echo "300b7f3008de8647ceecf46f265fe26804826bd53e0880660ad7e46c0ef66ddb  $F/dl/Strata-0.2.29-linux-x86_64.AppImage" | sha256sum -c -
  chmod 755 $F/dl/Strata-0.2.29-linux-x86_64.AppImage
  mkdir -p $F/dl/appimage && cd $F/dl/appimage && rm -rf squashfs-root
  timeout 60 $F/dl/Strata-0.2.29-linux-x86_64.AppImage --appimage-extract '*.desktop' > extract.out 2>&1; echo "extract rc=$?"
  find squashfs-root -name '*.desktop' -exec grep -H -i -E '^(Name|X-AppImage-Version|Version)=' {} \; 2>/dev/null | head -8
  rm -rf $F/dl/appimage; echo "APPIMAGE_DONE" ) > $F/tests/appimage-dl.log 2>&1 &
ls -la $F/dl
echo "== 3. control $(date +%T)"
mkdir -p $F/terminal/0.1.78
tar -xzf $F/dl/strata-control-0.1.78-linux-x86_64.tar.gz -C $F/terminal/0.1.78
if [ ! -f $F/terminal/0.1.78/bin/strata ] && [ "$(ls -A $F/terminal/0.1.78 | wc -l)" = 1 ]; then
  d=$(ls -A $F/terminal/0.1.78); mv $F/terminal/0.1.78/$d $F/terminal/0.1.78.tmp && rmdir $F/terminal/0.1.78 && mv $F/terminal/0.1.78.tmp $F/terminal/0.1.78
fi
ls $F/terminal/0.1.78 | tr '\n' ' '; echo
echo "VERSION=$(cat $F/terminal/0.1.78/VERSION 2>/dev/null) COMMIT=$(cat $F/terminal/0.1.78/COMMIT 2>/dev/null)"
du -sh $F/terminal/0.1.78
echo "== 4. engine $(date +%T)"
cp -a $OLD $F/engine/0.1.73-linux-x86_64-cuda-cuda13
E=$F/engine/0.1.73-linux-x86_64-cuda-cuda13
cd $E && python3 - <<'PY'
import hashlib, json, os
m = json.load(open("engine-component.json"))
bad = 0
for f in m["files"]:
    h = hashlib.sha256()
    with open(f["path"], "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    ok = h.hexdigest() == f["sha256"] and os.path.getsize(f["path"]) == f["bytes"]
    bad += not ok
    print(("OK   " if ok else "BAD  ") + h.hexdigest()[:16] + " " + f["path"])
print("ENGINE_FILES %d checked, %d bad; version %s build %s min_driver %s" % (len(m["files"]), bad, m["version"], m["build_id"], m["min_driver"]))
PY
sha256sum engine-component.json BUILD.json
LD_LIBRARY_PATH=$E:/opt/nvidia-host ./strata --version; echo "version rc=$?"
echo "== 5. dflash2 $(date +%T)"
cp -a /var/lib/strata-data/ct128-tuned-lab/qwen3.8-flash-next-dflash2.strata1.q4_0-selq4.pack $F/dflash2/
cp -a /var/lib/strata-data/dflash2/draft_vocab.bin $F/dflash2/
echo "4df2e5ab2b47c064afbe662e16e4f06569877125c2d0e2123a4ac755266c664c  $F/dflash2/qwen3.8-flash-next-dflash2.strata1.q4_0-selq4.pack" | sha256sum -c -
sha256sum $F/dflash2/draft_vocab.bin; ls -la $F/dflash2
echo "== 6. control version $(date +%T)"
C=$F/terminal/0.1.78
mkdir -p $F/home && chown strata:strata $F/home && chmod 755 $F/home
chown strata:strata $F/tests $F/logs; chmod 775 $F/tests $F/logs
touch $F/logs/engine.log; chmod 666 $F/logs/engine.log
setpriv --reuid=strata --regid=strata --clear-groups env HOME=$F/home timeout 90 $C/bin/strata --version > $F/tests/control-version.txt 2>&1; echo "control --version rc=$?"
head -5 $F/tests/control-version.txt
setpriv --reuid=strata --regid=strata --clear-groups env HOME=$F/home timeout 90 $C/python/bin/python3.12 -m serve.server --help > $F/tests/control-0178-help.txt 2>&1; echo "serve --help rc=$? lines=$(wc -l < $F/tests/control-0178-help.txt)"
echo "== 7. env names known to the official engine $(date +%T)"
grep -a -o 'STRATA_[A-Z_0-9]*' $E/strata | sort -u > $F/tests/engine-0173-env-names.txt; echo "names=$(wc -l < $F/tests/engine-0173-env-names.txt)"
python3 - <<'PY'
import json
F = "/var/lib/strata-data/final-20261209"
known = set(open(F + "/tests/engine-0173-env-names.txt").read().split())
env = json.load(open("/var/lib/strata-data/strata-restored-20261208/config-run-pin.json")).get("env") or {}
print("ENV known to official engine: %s" % sorted(k for k in env if k in known))
print("ENV not in official engine (local patches): %s" % sorted(k for k in env if k not in known))
open(F + "/tests/keep-env.txt", "w").write(",".join(sorted(k for k in env if k in known)))
PY
for s in final-lib.py final-run.py final-needle.py final-soak.py final-ready.py final-mkcfg.py; do python3 -m py_compile $F/bin/$s && echo "compiled $s"; done
echo "== 8. configs $(date +%T)"
python3 $F/bin/final-mkcfg.py "$(cat $F/tests/keep-env.txt)" | tee $F/tests/mkcfg.out
df -h / | tail -1
echo "F_INSTALL_DONE $(date +%T)"
