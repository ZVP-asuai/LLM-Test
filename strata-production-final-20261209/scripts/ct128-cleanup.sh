#!/bin/bash
# ct128-cleanup.sh — очистка лаборатории CT128. По заданию выполняется после подтверждённого запуска CT130 и проверки
# production API; 09.12.2026 владелец разрешил выполнить её раньше, в лабораторном режиме хоста (CT128 запущен):
#   pct exec 128 -- bash /var/lib/strata-data/final-20261209/bin/ct128-cleanup.sh --dry
#   --dry                    только перечень (класс, МиБ, путь, причина); ничего не удаляет — по умолчанию
#   --yes --list ФАЙЛ        удалить по перечню, полученному ранее командой --dry; служба останавливается и запускается снова
#   --with-qengine           удалить и класс DECIDE-QENGINE (экспериментальные данные QEngine — решение владельца)
#   --with-models-dl         удалить и класс DECIDE-MODELS (/root/models-dl — загрузки моделей в корневой ФС — решение владельца)
# Классы: DELETE — удаляется по --yes; DECIDE-* — только с соответствующим ключом; UNIT — прежние юниты; TMP — временные
# файлы; UNKNOWN — неопознанное, остаётся; KEEP — защищено. Остаются ровно файлы окончательной конфигурации (то, на что
# ссылается config-final.json и юнит strata-final), смонтированное хранилище модели, библиотеки драйвера и системные
# файлы. Модели на хранилище не трогаются. Каждый путь перед удалением проверяется против списка защищённых.
set -u
DRY=1; YES=0; QE=0; MD=0; LISTIN=""
while [ $# -gt 0 ]; do
  case "$1" in
    --dry) DRY=1;; --yes) YES=1; DRY=0;; --list) LISTIN="${2:-}"; shift;;
    --with-qengine) QE=1;; --with-models-dl) MD=1;;
    -h|--help) sed -n '2,14p' "$0"; exit 0;;
    *) echo "неизвестный ключ $1"; exit 2;;
  esac; shift
done
R=/var/lib/strata-data; F=$R/final-20261209; E=$F/engine/0.1.73-linux-x86_64-cuda-cuda13
TS=$(date '+%Y%m%d-%H%M%S'); OUT=$F/ct130/state/ct128-cleanup-$TS
echo "=== ct128-cleanup $(date '+%F %T') host=$(hostname) dry=$DRY with-qengine=$QE with-models-dl=$MD"
[ "$(hostname)" = llm-test-128 ] || { echo "ОТКАЗ: это не CT128"; exit 2; }
for p in "$F/config-final.json" "$E/strata" "$R/expert-profile.bin" "$R/packs/unsloth-ud-q4_k_xl-ablm06/dense.bin" \
         "$R/ct128-lab-20261201/mtp-qwen38/rt-q4_0/experts.bin" /etc/systemd/system/strata-final.service "$F/bin/final-ready.py" \
         "$F/bin/final-lib.py"; do
  [ -e "$p" ] || { echo "ОТКАЗ: нет $p — окончательная конфигурация не на месте"; exit 2; }
done
bad=0
while read -r h p; do
  a=$(sha256sum "$p" 2>/dev/null | cut -c1-64); [ "$a" = "$h" ] || { echo "ОТКАЗ: сумма не совпала: $p"; bad=1; }
done <<'SUMS'
8848fc9ba1d90f444ac5395b64122894d4d300d8a686020132574a55759aa731  /var/lib/strata-data/final-20261209/config-final.json
56be46b0bca100d7d08fae9a5618e7081812ed87a2101ea6ef880c093fa04bbc  /var/lib/strata-data/final-20261209/engine/0.1.73-linux-x86_64-cuda-cuda13/strata
734cbb55f6bd9123491f29f2c9908cde5f1d59b28818bfbc71411821a1b47fdc  /var/lib/strata-data/final-20261209/engine/0.1.73-linux-x86_64-cuda-cuda13/strata-vision
8f59b4aa8873209dff11c11e37bcda9529a1335b724a1afeea37bf6388975baf  /var/lib/strata-data/expert-profile.bin
f53174059b262ed342b82e143af62056081948ef5e5f1903a1a70eeb73fa4a23  /var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06/dense.bin
cb101ab35f946698ef09dddc942c41620ac03de40483a661ea07052b59ff16c5  /var/lib/strata-data/ct128-lab-20261201/mtp-qwen38/rt-q4_0/experts.bin
c724dc0b0822ada5d2977bf5bde821605feabaa64ea2e0045b67ca656329070a  /var/lib/strata-data/ct128-lab-20261201/mtp-qwen38/rt-q4_0/dense.bin
5967e5cacd8f05614df9607067d5f08116021b6d9fc98d7249e43a9fc01432fb  /etc/systemd/system/strata-final.service
821330c3ba55f2d764c8df607bda8c63967616b9813fe20fe818f433f2e2b321  /var/lib/strata-data/final-20261209/bin/final-lib.py
SUMS
[ "$bad" = 0 ] || exit 2
echo "окончательная конфигурация на месте, суммы сошлись"
DF0=$(df -m / | tail -n 1 | awk '{print $3" занято, "$4" свободно (МиБ)"}'); echo "диск до: $DF0"

# --- защита: 0 — удалять можно, 1 — защищено
PROT_SUB="/mnt /proc /sys /dev /run /boot /bin /sbin /lib /lib64 /usr /opt/nvidia /opt/nvidia-host $F/terminal $F/engine $F/home $F/logs $F/prompts $R/packs/unsloth-ud-q4_k_xl-ablm06 $R/ct128-lab-20261201/mtp-qwen38/rt-q4_0"
PROT_ONE="/ /mnt /opt /root /tmp /var /var/lib /var/tmp /usr /etc /home /srv /media /boot $R $F $R/packs $R/expert-profile.bin $R/ct128-lab-20261201 $F/config-final.json $F/config-ct130.json $F/README.txt $F/bin $F/bin/final-ready.py $F/bin/final-lib.py $F/bin/ct128-cleanup.sh"
safe() {
  local p="$1" q
  case "$p" in ""|"/"|*..*|*" "*) return 1;; esac
  [ -n "${p#/}" ] && [ "${p#/}" != "$p" ] || return 1
  for q in $PROT_SUB; do [ "$p" = "$q" ] && return 1; case "$p" in "$q"/*) return 1;; esac; done
  for q in $PROT_ONE; do [ "$p" = "$q" ] && return 1; case "$q" in "$p"/*) return 1;; esac; done
  case "$p" in "$F"/ct130/state/*|"$F"/ct130/__pycache__|"$F"/ct130/__pycache__/*) ;; "$F"/ct130/*) return 1;; esac   # сценарии переноса защищены
  case "$p" in
    "$R"/*|/opt/*|/root/*|/tmp/*|/var/tmp/*|/var/cache/apt/archives/*|/usr/local/bin/strata*|/usr/bin/strata*) return 0;;
    /etc/systemd/system/*.service|/etc/systemd/system/*.service.*|/etc/systemd/system/*.wants/*) ;;
    *) return 1;;
  esac
  case "$p" in *strata-final.service*) return 1;; esac   # новый юнит и его автозапуск не трогаются
  return 0
}

# --- перечень
LIST=$OUT/list.tsv; mkdir -p "$OUT"; : > "$LIST"
add() {  # класс, путь
  local cls="$1" p="$2" sz=""
  [ -e "$p" ] || [ -L "$p" ] || return 0
  grep -q -F -- "	$p" "$LIST" && return 0   # путь уже в перечне (совпадение двух правил)
  sz=$(du -sm -- "$p" 2>/dev/null | cut -f1)
  printf '%s\t%s\t%s\n' "$cls" "${sz:-?}" "$p" >> "$LIST"
  printf '%-14s %8s МиБ  %s\n' "$cls" "${sz:-?}" "$p" >> "$OUT/list.txt"
}
KEEPF="final-ready.py final-lib.py ct128-cleanup.sh"   # final-lib.py подгружается сценарием готовности (final-ready.py, строка 9)
for p in "$R"/*; do [ -e "$p" ] || continue; case "${p##*/}" in final-20261209|packs|expert-profile.bin|ct128-lab-20261201) ;; *) add DELETE "$p";; esac; done
for p in "$R"/ct128-lab-20261201/*; do [ -e "$p" ] || continue; case "${p##*/}" in mtp-qwen38) ;; *) add DELETE "$p";; esac; done
for p in "$R"/ct128-lab-20261201/mtp-qwen38/*; do [ -e "$p" ] || continue; case "${p##*/}" in rt-q4_0) ;; *) add DELETE "$p";; esac; done
for p in "$R"/packs/*; do [ -e "$p" ] || continue; case "${p##*/}" in unsloth-ud-q4_k_xl-ablm06) ;; *) add DELETE "$p";; esac; done
for p in "$F"/*; do [ -e "$p" ] || continue; case "${p##*/}" in terminal|engine|home|logs|ct130|prompts|config-final.json|config-ct130.json|README.txt|bin) ;; *) add DELETE "$p";; esac; done
for p in "$F"/bin/*; do [ -e "$p" ] || continue; case " $KEEPF " in *" ${p##*/} "*) ;; *) add DELETE "$p";; esac; done
for p in "$F"/ct130/state/* "$F"/ct130/__pycache__; do [ -e "$p" ] || continue; [ "$p" = "$OUT" ] && continue; add DELETE "$p"; done
for p in /opt/strata* /opt/Strata* /opt/llamacpp* /opt/cudart-b12977 /opt/bench; do add DELETE "$p"; done
add UNKNOWN /opt/seppia-050
for p in /root/src /root/.local/share/strata /root/.cache/pip /root/.cache/uv /root/.cache/matplotlib /root/.cache/puppeteer \
         /root/.cache/huggingface /root/.cache/rusting_strata /root/.local/share/rusting_strata /root/.config/strata /root/.local/bin/strata /root/.local/bin/rustingstrata \
         /root/.local/bin/uv /root/.local/bin/uvx /root/dl-strata-* /root/ab-2026* /root/lab-* /root/strata-* /root/final-research-* \
         /root/ct128-* /root/lc128k /root/e1-3080x2 /root/q-strata /root/strata-install; do add DELETE "$p"; done
for p in /root/qe-lab /root/qefinal /root/qeopt /root/.cache/qengine /root/.local/state/qengine; do add DECIDE-QENGINE "$p"; done
for p in /root/models-dl/* /root/models-dl/.[!.]*; do   # загрузки моделей внутрь корневой ФС; исходники и сборки QEngine — отдельный класс
  [ -e "$p" ] || [ -L "$p" ] || continue
  case "${p##*/}" in QEngine|QEngine-174|QEngine-pr56) add DECIDE-QENGINE "$p";; *) add DECIDE-MODELS "$p";; esac
done
for p in /root/* /root/.[!.]*; do   # отдельные файлы в /root: сценарии и журналы экспериментов; служебные файлы контейнера остаются
  [ -f "$p" ] || continue
  case "${p##*/}" in restore.sh|setuser.py|orig-hostkeys|station-key.pub|.*|*.pub) ;; *) add DELETE "$p";; esac
done
for u in strata@.service strata@.service.bak-20261105-visionB test-strata-0215.service; do
  add UNIT "/etc/systemd/system/$u"
  for p in /etc/systemd/system/*.wants/"$u"; do [ -e "$p" ] || [ -L "$p" ] && add UNIT "$p"; done
done
for p in /usr/local/bin/strata* /usr/bin/strata*; do add DELETE "$p"; done
for p in /tmp/strata-vision-* /tmp/strata-* /tmp/strata*.* /tmp/q.tar.gz /tmp/apply-test.sh /tmp/c[3-6]* /tmp/nfill_*.txt /tmp/n2_*.txt \
         /tmp/soak_p*.txt /tmp/final-model-sha256.txt /tmp/b.txt /tmp/c.txt /tmp/p.txt /tmp/m.txt /tmp/t.txt /tmp/codepy.txt /tmp/f-help.out \
         /var/tmp/ceb-owner-r4-*; do add TMP "$p"; done
echo "--- перечень (класс, МиБ, путь):"
cat "$OUT/list.txt"
echo "--- итого по классам (объектов, МиБ):"
awk -F'\t' '{n[$1]++; if ($2 ~ /^[0-9]+$/) s[$1]+=$2} END {for (c in n) printf "  %-14s %5d  %9d МиБ\n", c, n[c], s[c]}' "$LIST" | sort
echo "защищённых путей в перечне: $(awk -F'\t' '{print $3}' "$LIST" | while read -r p; do safe "$p" || echo x; done | wc -l) (должно быть 0)"
echo "перечень: $LIST  sha256=$(sha256sum "$LIST" | cut -c1-16)  $(wc -l < "$LIST") строк"
[ "$DRY" = 1 ] && { echo "=== --dry: ничего не удалено"; exit 0; }

# --- удаление по перечню
[ -f "${LISTIN:-}" ] || { echo "ОТКАЗ: для --yes нужен --list ФАЙЛ с перечнем от --dry"; exit 2; }
L="$LISTIN"; echo "удаляется по перечню $L (sha256 $(sha256sum "$L" | cut -c1-16), $(wc -l < "$L") строк)"
bad=0; n=0
while IFS=$'\t' read -r cls sz p; do
  case "$cls" in DELETE|UNIT|TMP) ;; DECIDE-QENGINE) [ "$QE" = 1 ] || continue;; DECIDE-MODELS) [ "$MD" = 1 ] || continue;; *) continue;; esac
  n=$((n+1)); safe "$p" || { echo "ОТКАЗ: защищённый путь в перечне: $cls $p"; bad=1; }
  [ -e "$p" ] || [ -L "$p" ] || { echo "  пропущен (уже нет): $p"; continue; }
  case "$p" in "$R"/final-20261209|"$R"/final-20261209/terminal|"$R"/final-20261209/engine|"$R"/packs/unsloth-ud-q4_k_xl-ablm06|/mnt/*) echo "ОТКАЗ: $p"; bad=1;; esac
done < "$L"
[ "$bad" = 0 ] || { echo "ничего не удалено"; exit 1; }
echo "к удалению: $n объектов"
systemctl stop strata-final; echo "служба остановлена: $(systemctl is-active strata-final)"
for i in $(seq 1 60); do m=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | sort -n | tail -n 1); [ "${m:-9999}" -lt 1024 ] && break; sleep 2; done
if [ "${m:-9999}" -ge 1024 ]; then echo "ОТКАЗ: память карт не освободилась ($(nvidia-smi --query-gpu=memory.used --format=csv,noheader | tr '\n' ' ')MiB); systemctl start strata-final && service перезапущена"; systemctl start strata-final; exit 1; fi
fail=0; done_n=0
while IFS=$'\t' read -r cls sz p; do
  case "$cls" in DELETE|UNIT|TMP) ;; DECIDE-QENGINE) [ "$QE" = 1 ] || continue;; DECIDE-MODELS) [ "$MD" = 1 ] || continue;; *) continue;; esac
  [ -e "$p" ] || [ -L "$p" ] || continue
  if [ "$cls" = UNIT ]; then u=$(basename "$p" | sed 's/\.bak-.*//'); systemctl stop "$u" 2>/dev/null; systemctl disable "$u" 2>/dev/null; rm -f --one-file-system -- "$p"; rc=$?
  else rm -rf --one-file-system -- "$p"; rc=$?; fi
  done_n=$((done_n+1)); [ "$rc" = 0 ] || { fail=$((fail+1)); echo "  НЕ УДАЛЕНО (rc=$rc): $p"; }
done < "$L"
echo "удалено объектов: $done_n, ошибок: $fail"
systemctl daemon-reload
echo "--- юниты Strata после очистки:"; systemctl list-unit-files --no-legend --plain 'strata*.service' 'test-strata*.service' 2>/dev/null | awk '{print "  "$1" "$2}'
T0=$(date +%s); systemctl start strata-final; RC=$?; echo "повторный запуск strata-final: rc=$RC, $(( $(date +%s) - T0 )) с, состояние $(systemctl is-active strata-final)"
if [ "$(systemctl is-active strata-final)" = active ]; then
  "$F/terminal/0.1.78/python/bin/python3.12" -I - <<'PY'
import json, re, urllib.request
h = json.load(urllib.request.urlopen("http://127.0.0.1:8080/health", timeout=15))
req = urllib.request.Request("http://127.0.0.1:8080/v1/chat/completions", data=json.dumps({"model": "qwen3.8", "messages": [{"role": "user", "content": "Вычисли 17 × 23. Ответь только числом, без пояснений."}], "temperature": 0.0, "max_tokens": 256, "reasoning_budget_tokens": 128}).encode(), headers={"Content-Type": "application/json"})
r = json.load(urllib.request.urlopen(req, timeout=120))
a = (r["choices"][0]["message"].get("content") or "").strip()
print("КОНТРОЛЬ ПОСЛЕ ОЧИСТКИ: loaded=%s max_context=%s; ответ=%r => %s" % (h.get("loaded"), h.get("max_context"), a[:40], "СОВПАЛО (391)" if re.sub(r"\D", "", a) == "391" else "НЕ СОВПАЛО"))
PY
fi
nvidia-smi --query-gpu=index,memory.used --format=csv,noheader | tr '\n' ' '; echo; systemctl show strata-final -p NRestarts
DF1=$(df -m / | tail -n 1 | awk '{print $3" занято, "$4" свободно (МиБ)"}'); echo "диск после: $DF1 (до: $DF0)"
echo "=== ct128-cleanup завершён $(date '+%F %T'): удалено $done_n, ошибок $fail; журнал перечня: $L"
exit $fail
