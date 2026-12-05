#!/bin/bash
# stage3_run.sh <запись> [<запись> ...] - GPU LAB, этап 3: длинный пакет по одной записи за раз (движок этапа 3,
# конфигурации A / B / C). Матричные прогоны - run_golden.py (окна 32/64/128/253k; при EXTRA - и части prefix /
# matched / parallel), наборы качества - run_quality_variant.py.
#   запись = [<режим>:]<id>:<повторов>:<окна>    например vram-1024:5:32k,64k,128k,253k  |  3080s5:control:5:32k,64k
#          | quality:[<режим>:]<id>              набор качества 30 заданий
# <режим> - 3090 (A, по умолчанию) | 3080s5 (B) | pair (C); <id> - строка таблицы $TABLE (файл варианта создаётся
# из фактических файлов: exe + sha256 движка, Control 0.1.74) либо готовый variants/<id>.json - тогда берётся как есть.
# Результаты: runs/<RUN>/<режим>-<id>/<режим>/…; качество - runs/<RUN>-quality-<режим>-<id>/; журналы - logs/<RUN>-*.log.
# Сбой одной записи не останавливает пакет (причина пишется в журнал; следующие записи сами проверяют, что карты
# свободны), кроме защитного останова GUARD_STOP - тогда стоп (код 4).
# Переменные: RUN - имя прогона (каталог не перезаписывается); EXTRA - аргументы run_golden.py (по умолчанию "--parts=matrix");
# TABLE - таблица вариантов (по умолчанию stage3-variants.json). Запускать только при свободных GPU и без идущей сборки.
# STAGE3_GEN_ONLY=1 - собрать файлы вариантов из таблицы (сверка путей и SHA-256 движка) и выйти без прогонов.
set -u
L=/ct128-lab-20261203
S=/var/lib/strata-data/ct128-lab-20261204/stage2
RUN=${RUN:-stage3-20261205a}
EXTRA=${EXTRA:---parts=matrix}
TABLE=${TABLE:-stage3-variants.json}
PY=/var/lib/strata-data/ct128-lab-20261130/engines/strata-control-0.1.70-linux-x86_64/python/bin/python3.12
OUT=$L/runs/$RUN
VD=$L/harness/variants
say() { echo "$(date +%H:%M:%S) $*"; }
mkdir -p "$OUT"
cd $L/harness || exit 2
[ -s "$VD/$TABLE" ] || { say "no $VD/$TABLE"; exit 2; }

# разбор записей: tag (каталог и журнал), quality, mode, id, reps, cases
TAGS=(); QUAL=(); MODES=(); IDS=(); REPS=(); CASES=()
for e in "$@"; do
  q=0; v=$e
  case "$v" in quality:*) q=1; v=${v#quality:};; esac
  m=3090
  case "$v" in 3090:*|3080s5:*|pair:*) m=${v%%:*}; v=${v#*:};; esac
  id=${v%%:*}; r=1; c=
  if [ "$q" = 0 ]; then r=${v#*:}; r=${r%%:*}; c=${v##*:}; fi
  TAGS+=("$m-$id"); QUAL+=("$q"); MODES+=("$m"); IDS+=("$id"); REPS+=("$r"); CASES+=("$c")
done
IDS_LINE=$(printf '%s\n' "${IDS[@]}" | sort -u | tr '\n' ',' | sed 's/,$//')
$PY -I - "$S" "$VD" "$TABLE" "$IDS_LINE" <<'EOF' || exit 2
import hashlib, json, sys
from pathlib import Path
S, VD = Path(sys.argv[1]), Path(sys.argv[2])
wanted = set(sys.argv[4].split(','))
table = json.loads((VD / sys.argv[3]).read_text(encoding='utf-8'))
# id вне таблицы - берётся готовый файл variants/<id>.json без изменений
known = {v['id'] for v in table} | {f.stem for f in VD.glob('*.json') if not f.name.startswith('stage')}
unknown = wanted - known
if unknown:
    raise SystemExit(f'ids not in {sys.argv[3]} and no ready variant file: {sorted(unknown)}')
ctl = S / 'ctl/strata-control-0.1.74-linux-x86_64'
if not ((ctl / 'python/bin/python3.12').exists() and (ctl / 'serve').is_dir()):
    raise SystemExit(f'not a strata-control package: {ctl}')
for v in table:
    if v['id'] not in wanted:
        continue
    exe = Path(v['exe'])
    if not exe.is_file() or not exe.stat().st_mode & 0o111:
        raise SystemExit(f'engine exe not found: {exe}')
    args = v.get('args') or {}
    env = v.get('env') or {}
    out = {'id': v['id'], 'hypothesis': v['hypothesis'], 'args': args, 'env': env,   # версия движка - одна правка, остальное - по числу
           'factors': v.get('factors', 1 + len(args) + len(env)),
           'engine': {'control': str(ctl), 'exe': str(exe), 'sha256': hashlib.sha256(exe.read_bytes()).hexdigest(),
                      'lib_dirs': [str(exe.parent), '/opt/nvidia-host']}}
    (VD / f"{v['id']}.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('VARIANT_FILE', v['id'], v.get('mode', '*'), out['engine']['sha256'][:16], 'factors', out['factors'])
EOF
# STAGE3_GEN_ONLY=1 — только собрать файлы вариантов из таблицы (сверка путей и хешей) и выйти: прогонов нет
if [ "${STAGE3_GEN_ONLY:-0}" = 1 ]; then say "STAGE3_GEN_ONLY: файлы вариантов готовы, прогоны не запускаются"; exit 0; fi
FAILED=0
for i in "${!TAGS[@]}"; do
  tag=${TAGS[$i]}; q=${QUAL[$i]}; m=${MODES[$i]}; id=${IDS[$i]}
  if [ "$q" = 1 ]; then
    LOG=$L/logs/$RUN-quality-$tag.log
    say "START quality $tag"
    taskset -c 52 $PY -I run_quality_variant.py "variants/$id.json" "$OUT-quality-$tag" "$m" > "$LOG" 2>&1
    RC=$?
    say "END quality $tag rc=$RC passed=$(grep -c '^QUALITY .*passed=True' "$LOG") of $(grep -c '^QUALITY ' "$LOG")"
    grep -E '^(QUALITY .*passed=False|SESSION_ERROR|SESSION_INTERRUPTED|ABORT|GUARD_STOP|VARIANT_ERROR|Traceback)' "$LOG" | head -n 5 | cut -c1-220
    if grep -q '^GUARD_STOP' "$LOG"; then say "STAGE3_GUARD: quality $tag"; exit 4; fi
    [ "$RC" -eq 0 ] || FAILED=$((FAILED + 1))
    continue
  fi
  LOG=$L/logs/$RUN-$tag.log
  say "START $tag reps=${REPS[$i]} cases=${CASES[$i]} extra=[$EXTRA]"
  # shellcheck disable=SC2086 - EXTRA раскрывается в отдельные аргументы
  taskset -c 52 $PY -I run_golden.py "variants/$id.json" "$OUT/$tag" "$m" "$L/runs/variants-20261204" "${REPS[$i]}" --cases="${CASES[$i]}" $EXTRA > "$LOG" 2>&1
  RC=$?
  say "END $tag rc=$RC valid=$(grep -c '^RESULT .*valid=True' "$LOG") of $(grep -c '^RESULT' "$LOG") batches=$(grep -c '^BATCH' "$LOG")"
  grep -E '^(RESULT|BATCH|COMPLETE|STOP)' "$LOG" | cut -c1-220
  if grep -q '^GUARD_STOP' "$LOG"; then say "STAGE3_GUARD: $tag - batch stopped"; exit 4; fi
  if [ "$RC" -ne 0 ] || grep -q -E '^(SESSION_ERROR|SESSION_INTERRUPTED|ABORT|VARIANT_ERROR|RUN_ERROR|Traceback)' "$LOG"; then
    FAILED=$((FAILED + 1))
    say "STAGE3_ENTRY_FAILED: $tag - going on with the next entry"
    grep -E '^(SESSION_ERROR|SESSION_INTERRUPTED|ABORT|VARIANT_ERROR|RUN_ERROR|Traceback|STOP)' "$LOG" | head -n 3 | cut -c1-220
  fi
done
say "STAGE3_BATCH_DONE failed=$FAILED of $#"
