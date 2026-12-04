#!/bin/bash
# stage2_run2.sh <запись> [<запись> ...] - GPU LAB, этап 2: тот же пакет, что stage2_run.sh, но прогон идёт через
# run_golden.py (окно 64k в матрице; при EXTRA - и части prefix / matched / parallel). Файлы вариантов создаются
# из фактических файлов (SHA-256 бинарника вычисляется перед запуском; стенд сверяет его сам).
#   запись = <id>:<повторов>:<окна>      например s2-stock:1:32k (смоук) или s3-four:3:32k,64k,128k,253k
# Переменные: RUN - имя прогона (каталог не перезаписывается); EXTRA - аргументы run_golden.py
# (напр. "--parts=matrix" или "--parts=matrix,prefix,matched,parallel --parallel=2 --prefix-reps=1").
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
IDS=$(printf '%s ' "$@" | sed -E 's/:.*//' | tr -d ' ')          # только запрошенные id: остальные движки могут быть ещё не собраны
[ -n "$IDS" ] || { say "no entries"; exit 2; }
$PY -I - "$S" "$VD" "$IDS" <<'EOF' || exit 2
import hashlib, json, sys
from pathlib import Path
S, VD = Path(sys.argv[1]), Path(sys.argv[2])
wanted = set(sys.argv[3].split(','))
table = json.loads((VD / 'stage2-variants.json').read_text(encoding='utf-8'))
unknown = wanted - {v['id'] for v in table}
if unknown:
    raise SystemExit(f'ids not in stage2-variants.json: {sorted(unknown)}')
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
    out = {'id': v['id'], 'hypothesis': v['hypothesis'], 'args': args,      # версия движка — одна правка, аргументы — по числу
           'factors': 1 + len(args),
           'engine': {'control': str(ctl), 'exe': str(exe),
                      'sha256': hashlib.sha256(exe.read_bytes()).hexdigest(),
                      'lib_dirs': [str(exe.parent), '/opt/nvidia-host']}}
    (VD / f"{v['id']}.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('VARIANT_FILE', v['id'], out['engine']['sha256'][:16])
EOF
for e in "$@"; do
  IFS=: read -r v reps cases <<< "$e"
  LOG=$L/logs/$RUN-$v.log
  say "START $v reps=$reps cases=$cases extra=[$EXTRA]"
  # shellcheck disable=SC2086 - EXTRA раскрывается в отдельные аргументы
  taskset -c 52 $PY -I run_golden.py "variants/$v.json" "$OUT/$v" 3090 "$L/runs/variants-20261204" "$reps" --cases="$cases" $EXTRA > "$LOG" 2>&1
  RC=$?
  say "END $v rc=$RC valid=$(grep -c '^RESULT .*valid=True' "$LOG") of $(grep -c '^RESULT' "$LOG") batches=$(grep -c '^BATCH' "$LOG")"
  grep -E '^(RESULT|BATCH|COMPLETE|STOP)' "$LOG" | cut -c1-220
  if grep -q -E '^(SESSION_ERROR|SESSION_INTERRUPTED|ABORT|GUARD_STOP|VARIANT_ERROR|RUN_ERROR|Traceback)' "$LOG"; then
    say "STAGE2_ENTRY_FAILED: $v"
    grep -E '^(SESSION_ERROR|SESSION_INTERRUPTED|ABORT|GUARD_STOP|VARIANT_ERROR|RUN_ERROR|Traceback)' "$LOG" | head -n 3 | cut -c1-220
    exit 3
  fi
done
say "STAGE2_BATCH_DONE"
