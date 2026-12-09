#!/bin/bash
# make-bundle.sh — комплект переноса финальной конфигурации в CT130: поток tar в stdout, сообщения и итог — в stderr.
# Запуск на хосте Proxmox, пока CT128 запущен (лабораторный режим):
#   pct exec 128 -- bash /var/lib/strata-data/final-20261209/ct130/make-bundle.sh > /root/strata-final-0229-bundle.tar
# В комплекте: Control 0.1.78, Engine 0.1.73, конфигурация CT130, сценарии (проверка, применение, контроль, очистка,
# откат), материалы контрольных запросов (документ-наполнитель, сценарии 255K и Vision, две фотографии), а также копии
# пакета модели (dense.bin, индекс, tokenizer), профиля экспертов и, если выбран MTP, слоя MTP — всё внутри каталога
# final-20261209, чтобы в CT130 не перезаписывалось ничего из существующего. Лабораторные сценарии измерений, конфигурация
# CT128 и запасные копии юнита в комплект не входят. Пакет DFlash2 в комплект не входит: по результатам сравнения выбран MTP.
# Контрольные суммы всех файлов — в ct130/SHA256SUMS.bundle внутри комплекта; их проверяет ct130-precheck.sh.
set -u
F=/var/lib/strata-data/final-20261209; R=/var/lib/strata-data
PACK=unsloth-ud-q4_k_xl-ablm06
MTPSRC=ct128-lab-20261201/mtp-qwen38/rt-q4_0
cd "$R" || exit 1
[ -f "$F/config-ct130.json" ] || { echo "make-bundle: нет $F/config-ct130.json (сначала make-ct130-config.py)" >&2; exit 2; }
ITEMS=("final-20261209/terminal/0.1.78" "final-20261209/engine/0.1.73-linux-x86_64-cuda-cuda13"
       "final-20261209/home" "final-20261209/ct130" "final-20261209/config-ct130.json" "final-20261209/prompts"
       "packs/$PACK" "expert-profile.bin")
TRANSFORM=("s,^packs/$PACK,final-20261209/pack/$PACK," "s,^expert-profile.bin,final-20261209/expert-profile.bin,")
if grep -q "final-20261209/mtp/rt-q4_0" "$F/config-ct130.json"; then
  ITEMS+=("$MTPSRC"); TRANSFORM+=("s,^$MTPSRC,final-20261209/mtp/rt-q4_0,")
fi
for it in "${ITEMS[@]}"; do [ -e "$it" ] || { echo "make-bundle: нет $R/$it" >&2; exit 3; }; done
MF="$F/ct130/SHA256SUMS.bundle"
{
  for it in "${ITEMS[@]}"; do
    mapped="$it"
    [ "$it" = "packs/$PACK" ] && mapped="final-20261209/pack/$PACK"
    [ "$it" = "expert-profile.bin" ] && mapped="final-20261209/expert-profile.bin"
    [ "$it" = "$MTPSRC" ] && mapped="final-20261209/mtp/rt-q4_0"
    if [ -d "$it" ]; then
      # домашний каталог службы содержит изменяемое состояние самой службы (записи запусков, блокировки, кэш CUDA):
    # в комплект и в манифест оно не входит — иначе после первого запуска сверка манифеста давала бы ложное расхождение
    # (пути здесь относительные — от $R, поэтому образцы привязаны к $it, а не к абсолютному пути)
    find "$it" -type f ! -path '*/__pycache__/*' ! -name 'SHA256SUMS.bundle' ! -name '.sha*' ! -path '*/ct130/state/*' \
         ! -path "$it/.local/state/*" ! -path "$it/.nv/*" | LC_ALL=C sort | while read -r f; do
        printf '%s  %s\n' "$(sha256sum "$f" | cut -d' ' -f1)" "$mapped${f#"$it"}"
      done
    else
      printf '%s  %s\n' "$(sha256sum "$it" | cut -d' ' -f1)" "$mapped"
    fi
  done
} > "$MF"
TARGS=(); for t in "${TRANSFORM[@]}"; do TARGS+=(--transform="$t"); done
echo "make-bundle: $(wc -l < "$MF") файлов, манифест sha256=$(sha256sum "$MF" | cut -d' ' -f1); комплект пишется в stdout, $(date '+%F %T')" >&2
tar --exclude='__pycache__' --exclude='final-20261209/ct130/.sha*' --exclude='final-20261209/ct130/state' \
    --exclude='final-20261209/home/.local/state' --exclude='final-20261209/home/.nv' "${TARGS[@]}" -cf - "${ITEMS[@]}"
TRC=$?
echo "make-bundle: завершено $(date '+%F %T'), rc=$TRC" >&2
exit $TRC
