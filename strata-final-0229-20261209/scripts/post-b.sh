#!/bin/bash
# post-b.sh — проверка комплекта переноса CT130 без записи на диск лаборатории: tar-поток make-bundle.sh распаковывается
# в /dev/shm, сверяется с манифестом sha256 (как это будет делать ct130-precheck.sh), каталог удаляется. Дополнительно:
# итог последовательного пересчёта сумм модели, размеры комплекта, сверка размеров частей модели с conversions.json пакета.
F=/var/lib/strata-data/final-20261209; T=$F/tests
M="/mnt/models/Qwen 3.8V Flash Next/Qwen 3.8V Flash (Q4) U"
P=/var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06
echo "POST_B start $(date '+%F %T')"
echo "--- model sha256 sequential"; cat $T/model-sha256-seq.txt
echo "--- model files"; ls -l "$M" | sed 's/^/      /'
echo "--- shard entries in conversions.json"
python3 - <<'PY'
import json
P = "/var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06"
d = json.load(open(P + "/conversions.json", encoding="utf-8"))
def walk(x, path=""):
    if isinstance(x, dict):
        if any(isinstance(v, str) and "of-00004" in v for v in x.values()):
            print("   ", path, {k: v for k, v in x.items() if not isinstance(v, (dict, list))})
        for k, v in x.items():
            walk(v, path + "/" + str(k))
    elif isinstance(x, list):
        for i, v in enumerate(x):
            walk(v, path + "[%d]" % i)
walk(d)
PY
echo "--- shm"; df -h /dev/shm | tail -n 1
echo "--- bundle component sizes"
du -sh $F/terminal/0.1.78 $F/engine/0.1.73-linux-x86_64-cuda-cuda13 $F/home $F/bin $F/ct130 $P /var/lib/strata-data/ct128-lab-20261201/mtp-qwen38/rt-q4_0 2>/dev/null
echo "--- bundle test"
TD=/dev/shm/final-bundle-test; rm -rf $TD; mkdir -p $TD/var/lib/strata-data
T0=$(date +%s)
bash $F/ct130/make-bundle.sh 2> $T/bundle-make.log | tar -C $TD/var/lib/strata-data -xf -; RC=${PIPESTATUS[0]}
echo "bundle rc=$RC $(( $(date +%s) - T0 )) s"; cat $T/bundle-make.log
( cd $TD/var/lib/strata-data && sha256sum --quiet -c $F/ct130/SHA256SUMS.bundle ) 2> $T/bundle-verify.log; VRC=$?
echo "verify rc=$VRC lines_in_manifest=$(wc -l < $F/ct130/SHA256SUMS.bundle) mismatches=$(wc -l < $T/bundle-verify.log)"; head -n 10 $T/bundle-verify.log
echo "--- extracted"; ls $TD/var/lib/strata-data $TD/var/lib/strata-data/final-20261209 | sed 's/^/      /'; du -sh $TD
echo "--- symlinks in extracted ($(find $TD -type l | wc -l))"; find $TD -type l | sed "s#$TD/var/lib/strata-data/##" | head -n 30
echo "--- files by top dir"; ( cd $TD/var/lib/strata-data/final-20261209 && for d in *; do [ -d "$d" ] && echo "      $d: $(find "$d" -type f | wc -l) files, $(du -sh "$d" | cut -f1)"; done )
cp $F/ct130/SHA256SUMS.bundle $T/bundle-manifest-test.txt
rm -rf $TD; echo "test dir removed"
echo "--- test launch of the bundled control (python from the bundle was in tmpfs; here the same files in place)"
$F/terminal/0.1.78/python/bin/python3.12 -c "import sys; print('python', sys.version.split()[0])"
$F/terminal/0.1.78/python/bin/python3.12 -m serve.server --help 2>&1 | grep -c "" | sed 's/^/      serve.server --help lines: /'
echo POST_B_END $(date +%T)
