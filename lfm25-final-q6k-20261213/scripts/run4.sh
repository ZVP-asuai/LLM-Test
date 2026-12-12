#!/usr/bin/env bash
# run4.sh — ТЗ №4: главный конвейер Этапов A→B→C→E→F. Запускается после подготовки моделей.
# Активные испытания: контроль времени ведёт оператор по TZ4_T_* маркерам и logs.
set -uo pipefail
TZ4=/opt/ct128-lab/tz4; LOG=/opt/ct128-lab/logs; S=$TZ4/scripts
Q6K=/opt/ct128-lab/models-q6k/LFM2.5-24B-A2B-Q6_K.gguf
Q40=/mnt/models/LFM2.5-24B-A2B-GGUF/LFM2.5-24B-A2B-QAD-Q4_0.gguf
echo "TZ4_T_CLOCK_RESTART $(date -Iseconds)"

# --- активы заданий (файлы, не испытания) ---
mkdir -p $TZ4/tasks
cat > $TZ4/tasks/unittest.txt <<'EOF'
Напиши функцию на Python:

def is_strong_password(p: str) -> bool

Правила ("сильный" пароль): длина >= 10; есть хотя бы одна цифра; есть хотя бы одна заглавная латинская буква;
есть хотя бы одна строчная латинская буква; нет пробелов. Иначе — False.
Ответ: код в одном блоке ```python ... ``` (только функция, без тестов и без ввода/вывода).
EOF
cat > $TZ4/tasks/math4.txt <<'EOF'
Реши три задачи по порядку. Для каждой дай краткое решение и в конце отдельной строкой «Ответ N: <число>».

1) На складе было 1248 коробок. Отгрузили 23 машины по 36 коробок в каждой, затем приняли ещё 575 коробок. Сколько коробок стало на складе?

2) Насос перекачивает 42 литра в минуту и уже работал 90 минут. Объём резервуара 7560 литров. Сколько литров осталось накачать до полного резервуара?

3) Логика: если сигнал A активен, то блок B выключен. Наблюдаем, что блок B включён. Вопрос: активен ли сигнал A? Ответь одним словом с пояснением в одну строку.
EOF
python3 -I - <<'PYT'
src = open("/opt/ct128-lab/tz3/docs/prompt-B32.txt", encoding="utf-8").read()
plain = src.split("\n\nВопрос:")[0]
q = ("\n\nПроанализируй этот журнал эксплуатации: определи три самых частых типа записей по формату, "
     "приведи по одному короткому примеру каждого типа, затем предложи три конкретные меры по снижению "
     "времени простоя оборудования. Ответ — структурированный текст на русском (нумерованные разделы), "
     "объём 300–600 слов.")
open("/opt/ct128-lab/tz4/tasks/docgen-B32.txt", "w", encoding="utf-8").write(plain + q)
print("ASSETS docgen-B32 ok, chars:", len(plain + q))
PYT

echo "TZ4_T_STAGE_A $(date -Iseconds)"
bash $S/audit4.sh > "$LOG/tz4-audit-run.log" 2>&1; tail -3 "$LOG/tz4-audit-run.log"

# --- генерация новых документов C8/C128 (нужен работающий сервер для /tokenize) ---
echo "TZ4_T_DOCS $(date -Iseconds)"
LC_MODEL=$Q40 bash $S/start4.sh > "$LOG/tz4-docs.log" 2>&1
for i in $(seq 1 60); do curl -s -m 3 http://127.0.0.1:8081/health >/dev/null 2>&1 && break; sleep 3; done
mkdir -p $TZ4/docs
python3 -I "$S/gen-docs4.py" > "$LOG/tz4-docs-gen.log" 2>&1 || echo DOCS_FAIL
tail -3 "$LOG/tz4-docs-gen.log"
pkill -f 'llama-serve[r]' 2>/dev/null; sleep 4

echo "TZ4_T_STAGE_B $(date -Iseconds)"
bash $S/place4.sh 2>&1 | tail -8

echo "TZ4_T_STAGE_B_DECIDE $(date -Iseconds)"
python3 -I - <<'PYBEST'
import json
rows = []
for l in open("/opt/ct128-lab/tz4/results-memory.jsonl", encoding="utf-8"):
    r = json.loads(l)
    if r.get("status") == "ok":
        rows.append(r)
best = None
for r in rows:  # минимальный N с резервом VRAM >= 1 ГиБ после генерации
    free = 20480 - r.get("vram_after_gen_mib", 20480)
    if free >= 1024:
        best = r; break
if best is None and rows:
    best = rows[-1]
print("TZ4_BEST_N", best["ncmoe"] if best else "NONE")
PYBEST
BEST_N=$(python3 -I - <<'PYBEST2'
import json
rows = [json.loads(l) for l in open("/opt/ct128-lab/tz4/results-memory.jsonl", encoding="utf-8") if json.loads(l).get("status") == "ok"]
best = None
for r in rows:
    if 20480 - r.get("vram_after_gen_mib", 20480) >= 1024:
        best = r; break
print(best["ncmoe"] if best else (rows[-1]["ncmoe"] if rows else 8))
PYBEST2
)
echo "TZ4_T_STAGE_C $(date -Iseconds) best_ncmoe=$BEST_N"
bash $S/moecache4.sh "$BEST_N" > "$LOG/tz4-moe-run.log" 2>&1; tail -5 "$LOG/tz4-moe-run.log"
BEST_MIB=$(python3 -I - <<'PYMIB'
import json
best, bw = None, 1e9
for l in open("/opt/ct128-lab/tz4/results-cache.jsonl", encoding="utf-8"):
    r = json.loads(l)
    if r.get("mode") == "moe-cache" and r.get("share") == 0:
        w = r.get("cold", {}).get("wall_s", 1e9)
        if w < bw: bw, best = w, r.get("mib")
print(best if best else "")
PYMIB
)
echo "TZ4_BEST_MIB $BEST_MIB"
if [ -n "$BEST_MIB" ]; then
  SKIP_SIZES=1 bash $S/moecache4.sh "$BEST_N" "$BEST_MIB" > "$LOG/tz4-moe-share-run.log" 2>&1
  tail -5 "$LOG/tz4-moe-share-run.log"
fi

echo "TZ4_T_STAGE_E $(date -Iseconds)"
bash $S/quality4.sh q4_0 > "$LOG/tz4-q-q4_0-run.log" 2>&1; tail -6 "$LOG/tz4-q-q4_0-run.log"
Q6K_ENV=(LC_MODEL=$Q6K LC_NCMOE=$BEST_N)
[ -n "${BEST_MIB:-}" ] && Q6K_ENV+=(LC_MOE_MIB=$BEST_MIB)
bash $S/quality4.sh q6k "${Q6K_ENV[@]}" > "$LOG/tz4-q-q6k-run.log" 2>&1; tail -8 "$LOG/tz4-q-q6k-run.log"

echo "TZ4_T_STAGE_F $(date -Iseconds)"
bash $S/ctx4.sh q4_0 > "$LOG/tz4-ctx-q4_0-run.log" 2>&1; tail -3 "$LOG/tz4-ctx-q4_0-run.log"
bash $S/ctx4.sh q6k "${Q6K_ENV[@]}" > "$LOG/tz4-ctx-q6k-run.log" 2>&1; tail -3 "$LOG/tz4-ctx-q6k-run.log"

echo "TZ4_T_CLOCK_END $(date -Iseconds)"
pkill -f 'llama-serve[r]' 2>/dev/null
echo TZ4_RUN_DONE
