#!/bin/bash
# stage2_run3.sh <запись> [<запись> ...] - GPU LAB, этап 2, длинный пакет: матричные прогоны через run_golden.py
# (окно 64k; при EXTRA - и части prefix / matched / parallel) и наборы качества (run_quality_variant.py).
#   запись = <id>:<повторов>:<окна>      например s2-stock:3:32k,64k,128k,253k
#          | quality:<id>               набор качества 30 заданий для версии движка / профиля <id>
# <id> — строка таблицы stage2-variants.json (файл варианта создаётся из фактических файлов) либо готовый variants/<id>.json
# (например control-repeat — REF-0), тогда он берётся без изменений.
# В отличие от stage2_run.sh / stage2_run2.sh сбой одной записи не останавливает пакет (причина пишется в журнал;
# следующие записи сами проверяют, что карты свободны), кроме защитного останова GUARD_STOP - тогда стоп.
# Переменные: RUN - имя прогона (каталог не перезаписывается); EXTRA - аргументы run_golden.py (например "--parts=matrix").
# Запускать только при свободных GPU и без идущей сборки; по одной записи за раз, конфигурация A (RTX 3090).
set -u
L=/ct128-lab-20261203
S=/var/lib/strata-data/ct128-lab-20261204/stage2
RUN=${RUN:-stage2-20261204a}
EXTRA=${EXTRA:-}
PY=/var/lib/strata-data/ct128-lab-20261130/engines/strata-control-0.1.70-linux-x86_64/python/bin/python3.12
OUT=$L/runs/$RUN
VD=$L/harness/variants
say() { echo "$(date +%H:%M:%S) $*"; }
mkdir -p "$OUT"
cd $L/harness || exit 2
[ -s "$VD/stage2-variants.json" ] || { say "no $VD/stage2-variants.json"; exit 2; }
IDS=$(printf '%s\n' "$@" | sed -E 's/^quality://' | sed -E 's/:.*//' | tr -d ' ' | sort -u | tr '\n' ',' | sed 's/,$//')
[ -n "$IDS" ] || { say "no entries"; exit 2; }
$PY -I - "$S" "$VD" "$IDS" <<'EOF' || exit 2
import hashlib, json, sys
from pathlib import Path
S, VD = Path(sys.argv[1]), Path(sys.argv[2])
wanted = set(sys.argv[3].split(','))
table = json.loads((VD / 'stage2-variants.json').read_text(encoding='utf-8'))
# id вне таблицы (например control-repeat) — берётся готовый файл variants/<id>.json без изменений
unknown = wanted - {v['id'] for v in table} - {f.stem for f in VD.glob('*.json') if f.name != 'stage2-variants.json'}
if unknown:
    raise SystemExit(f'ids not in stage2-variants.json and no ready variant file: {sorted(unknown)}')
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
    out = {'id': v['id'], 'hypothesis': v['hypothesis'], 'args': args, 'env': v.get('env') or {},   # версия движка — одна правка, остальное — по числу
           'factors': 1 + len(args) + len(v.get('env') or {}),
           'engine': {'control': str(ctl), 'exe': str(exe),
                      'sha256': hashlib.sha256(exe.read_bytes()).hexdigest(),
                      'lib_dirs': [str(exe.parent), '/opt/nvidia-host']}}
    (VD / f"{v['id']}.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('VARIANT_FILE', v['id'], out['engine']['sha256'][:16])
EOF
FAILED=0
for e in "$@"; do
  v=${e%%:*}
  if [ "$v" = quality ]; then
    v=${e#quality:}
    LOG=$L/logs/$RUN-quality-$v.log
    say "START quality $v"
    taskset -c 52 $PY -I run_quality_variant.py "variants/$v.json" "$OUT-quality-$v" 3090 > "$LOG" 2>&1
    RC=$?
    say "END quality $v rc=$RC passed=$(grep -c '^QUALITY .*passed=True' "$LOG") of $(grep -c '^QUALITY ' "$LOG")"
    grep -E '^(QUALITY .*passed=False|SESSION_ERROR|SESSION_INTERRUPTED|ABORT|GUARD_STOP|VARIANT_ERROR|Traceback)' "$LOG" | head -n 5 | cut -c1-220
    if grep -q '^GUARD_STOP' "$LOG"; then say "STAGE2_GUARD: quality $v"; exit 4; fi
    [ "$RC" -eq 0 ] || FAILED=$((FAILED + 1))
    continue
  fi
  reps=${e#*:}; reps=${reps%%:*}
  cases=${e##*:}
  LOG=$L/logs/$RUN-$v.log
  say "START $v reps=$reps cases=$cases extra=[$EXTRA]"
  # shellcheck disable=SC2086 - EXTRA раскрывается в отдельные аргументы
  taskset -c 52 $PY -I run_golden.py "variants/$v.json" "$OUT/$v" 3090 "$L/runs/variants-20261204" "$reps" --cases="$cases" $EXTRA > "$LOG" 2>&1
  RC=$?
  say "END $v rc=$RC valid=$(grep -c '^RESULT .*valid=True' "$LOG") of $(grep -c '^RESULT' "$LOG") batches=$(grep -c '^BATCH' "$LOG")"
  grep -E '^(RESULT|BATCH|COMPLETE|STOP)' "$LOG" | cut -c1-220
  if grep -q '^GUARD_STOP' "$LOG"; then say "STAGE2_GUARD: $v - batch stopped"; exit 4; fi
  if [ "$RC" -ne 0 ] || grep -q -E '^(SESSION_ERROR|SESSION_INTERRUPTED|ABORT|VARIANT_ERROR|RUN_ERROR|Traceback)' "$LOG"; then
    FAILED=$((FAILED + 1))
    say "STAGE2_ENTRY_FAILED: $v - going on with the next entry"
    grep -E '^(SESSION_ERROR|SESSION_INTERRUPTED|ABORT|VARIANT_ERROR|RUN_ERROR|Traceback|STOP)' "$LOG" | head -n 3 | cut -c1-220
  fi
done
say "STAGE2_BATCH_DONE failed=$FAILED of $#"
