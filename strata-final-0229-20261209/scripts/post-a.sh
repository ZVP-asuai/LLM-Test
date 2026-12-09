#!/bin/bash
# post-a.sh — фиксация после окончания лимита лабораторных работ (без экспериментов): конечное состояние CT128,
# последовательный пересчёт SHA256 файлов основной модели, конфигурация для CT130, суммы компонентов и конфигураций.
F=/var/lib/strata-data/final-20261209; T=$F/tests
M="/mnt/models/Qwen 3.8V Flash Next/Qwen 3.8V Flash (Q4) U"
echo "POST_A start $(date '+%F %T') seconds after lab limit: $(( $(date +%s) - ($(cat $F/LAB_CLOCK_START) + 3600) ))"
echo "--- unit"
systemctl is-active strata-final; systemctl is-enabled strata-final
systemctl show strata-final -p NRestarts -p Result -p ExecMainStatus -p ExecMainCode -p ActiveEnterTimestamp | tr '\n' ' '; echo
nvidia-smi --query-gpu=index,memory.used,temperature.gpu,power.draw --format=csv,noheader
curl -s -o /dev/null -w "health=%{http_code}\n" http://127.0.0.1:8080/health
echo "--- model provenance (Opisanie.md)"
head -n 40 "/mnt/models/Qwen 3.8V Flash Next/Opisanie.md"
echo "--- model sha256 sequential (background)"
nohup bash -c 'cd "$1" || exit 1; for f in Qwen3.8-Flash-Next-UD-Q4_K_XL-0000{1,2,3,4}-of-00004.gguf "Qwen 3.8V Flash (Q4) U mmproj BF16.gguf"; do s=$(date +%s); h=$(sha256sum "$f" | cut -d" " -f1); echo "$h  $f  $(stat -c %s "$f") B  $(( $(date +%s) - s )) s  $(date +%T)"; done; echo MODEL_SHA_END $(date +%T)' _ "$M" > $T/model-sha256-seq.txt 2>&1 &
echo "started pid $!"
echo "--- ct130 config"
python3 $F/ct130/make-ct130-config.py
echo "--- components sha256"
{
  sha256sum $F/config-prev.json $F/config-rollback.json $F/config-df2.json $F/config-mtp.json $F/config-mtpr.json $F/config-final.json $F/config-ct130.json $F/strata-final.service.copy /etc/systemd/system/strata-final.service /var/lib/strata-data/expert-profile.bin
  sha256sum $F/engine/0.1.73-linux-x86_64-cuda-cuda13/strata $F/engine/0.1.73-linux-x86_64-cuda-cuda13/strata-split-2-sm86 $F/engine/0.1.73-linux-x86_64-cuda-cuda13/strata-vision $F/dflash2/draft_vocab.bin $F/dflash2/*.pack $F/dl/*
  sha256sum /var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06/* /var/lib/strata-data/ct128-lab-20261201/mtp-qwen38/rt-q4_0/*
  sha256sum $F/bin/* $F/ct130/*
} > $T/component-sha256.txt 2>&1
wc -l $T/component-sha256.txt; grep -v "/bin/\|/ct130/" $T/component-sha256.txt
echo "--- df"; df -h / /mnt/models-store | tail -n 2
echo "--- soak summary"; cat $T/soak-final.json
echo
echo "--- unit"; systemctl cat strata-final | tail -n +2 > $T/strata-final.service.installed.txt; wc -l $T/strata-final.service.installed.txt
echo POST_A_END $(date +%T)
