#!/usr/bin/env bash
# accept6.sh — ТЗ №6 Этап A: приёмка окончательной конфигурации на CT128 (лимит активных испытаний 15 мин).
# ОДИН сеанс сервера (start6.sh — PID-управление, без глобального pkill); mon6 — непрерывная регистрация.
# Пункты §3: 1) холодный prefill 32K/64K/124K  2) повторный запрос с кэшем  3) переключение двух
# длинных диалогов и возврат  4) отсутствие смешивания контекстов  5) полное заполнение окна
# 6) рус.техтекст + программирование + FC  7) стабильность GPU (монитор + журнал).
set -uo pipefail
TZ6=/opt/ct128-lab/tz6; LOG=/opt/ct128-lab/logs; S=$TZ6/scripts
TZ3D=/opt/ct128-lab/tz3/docs; TZ4D=/opt/ct128-lab/tz4/docs
URL=http://127.0.0.1:8081/v1
T0=$(date +%s)
ELAPSED() { echo $(( $(date +%s) - T0 )); }
tempC() { nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits 2>/dev/null | cut -d. -f1; }
waitcool() { for i in $(seq 1 18); do [ "$(tempC)" -le 65 ] && return 0; sleep 10; done; }
waitup() { local i; sleep 5; for i in $(seq 1 200); do
    curl -sf -m 3 $URL/../health >/dev/null 2>&1 && return 0
    if [ -f "$LOG/tz6-llama.pid" ]; then kill -0 "$(cat "$LOG/tz6-llama.pid")" 2>/dev/null || { echo "SERVER_DIED"; return 1; }
    else echo "NO_PIDFILE"; return 1; fi
    sleep 3; done; return 2; }

mkdir -p "$TZ6/answers"
echo "TZ6_T_CLOCK_START $(date -Iseconds)"
bash $S/start6.sh || { echo "TZ6 START_FAIL"; echo "TZ6_T_CLOCK_END $(date -Iseconds)"; exit 3; }
W=0; waitup || W=$?
if [ $W -ne 0 ]; then echo "TZ6 WAITUP_FAIL w$W"; tail -5 "$LOG/tz6-llama.log" 2>/dev/null; bash $S/stop6.sh; echo "TZ6_T_CLOCK_END $(date -Iseconds)"; exit 3; fi
echo "TZ6 UP load=$(( $(date +%s) - T0 ))s"
curl -s http://127.0.0.1:8081/props | python3 -I -c "import json,sys;d=json.load(sys.stdin);g=d['default_generation_settings'];print('TZ6_PROPS n_ctx',g['n_ctx'],'n_ctx_slot',g.get('n_ctx_slot'))"
nohup bash $S/mon6.sh "$(cat "$LOG/tz6-llama.pid")" 2 "$TZ6/thermal.csv" "A6" >/dev/null 2>&1 < /dev/null &
MOP=$!

# (1) Холодная обработка контекста 32K/64K/124K (MAXTOK 256 — prefill-фокус, методика ТЗ №4/№5)
for D in NS32 NS64 B124; do
  OUT=$(CACHEPROMPT=0 TEST="A6-cold-$D" CFG=a6 RUN=1 PREFIX="a6_cold_$D" MAXTOK=256 \
        DOCFILE=$TZ3D/prompt-$D.txt RESFILE=$TZ6/results-speed.jsonl bash $S/bench6.sh $URL 2>&1 | tail -1)
  echo "TZ6 COLD $D: $(echo "$OUT" | python3 -I -c 'import json,sys
try:
 d=json.loads(sys.stdin.read());print("prefill",d.get("prefill_tps"),"decode",d.get("decode_tps"),"wall",d.get("wall_s"),"nonempty",d.get("nonempty"))
except Exception: print("BAD_ROW")' 2>/dev/null || echo BAD)"
  echo "TZ6 ELAPSED $(ELAPSED)s"
  waitcool
done
echo "TZ6 VRAM_MB $(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1)"

# (2) Повторный запрос с использованием кэша (s1: warm-строка = повтор; бюджет 4096 — контент непуст)
C5_MAXTOK=4096 python3 -I $S/cache6.py $URL $TZ6 s1 $TZ3D/prompt-NS32.txt NS32 32K >> $TZ6/results-cache.jsonl 2>> "$LOG/tz6-c-err.log"
echo "TZ6 ELAPSED $(ELAPSED)s after s1-NS32"
C5_MAXTOK=4096 python3 -I $S/cache6.py $URL $TZ6 s1 $TZ3D/prompt-B124.txt B124 124K >> $TZ6/results-cache.jsonl 2>> "$LOG/tz6-c-err.log"
echo "TZ6 ELAPSED $(ELAPSED)s after s1-B124"

# (3)+(4) Переключение двух длинных диалогов (B124<->C128), возврат к первому, отсутствие смешивания
C5_MAXTOK=4096 python3 -I $S/cache6.py $URL $TZ6 s4 $TZ3D/prompt-B124.txt B124 $TZ4D/prompt-C128.txt C128 a6-124K-correct4096 >> $TZ6/results-cache.jsonl 2>> "$LOG/tz6-c-err.log"
echo "TZ6 ELAPSED $(ELAPSED)s after s4"

# (5)+(6) Качество-минимум + полное заполнение окна; диалог — при запасе времени (<11 мин)
Q6_DIALOG=0; [ "$(ELAPSED)" -lt 660 ] && Q6_DIALOG=1
Q6_DIALOG=$Q6_DIALOG bash $S/q6.sh
echo "TZ6 ELAPSED $(ELAPSED)s after q6 (dialog=$Q6_DIALOG)"

# (7) Стабильность: RAM/SWAP, ошибки в журнале, VRAM
free -m | head -2 | tail -1
echo "TZ6 LOG_ERRORS $(grep -icE 'cuda error|out of memory|ggml_assert|failed to allocate' "$LOG/tz6-llama.log" || true)"
grep -inE 'cuda error|out of memory|ggml_assert|failed to allocate' "$LOG/tz6-llama.log" | head -5 || true
echo "TZ6 VRAM_MB $(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1)"

kill $MOP 2>/dev/null
bash $S/stop6.sh
sleep 2
echo "TZ6 GPU_FINAL $(nvidia-smi --query-gpu=temperature.gpu,power.draw,power.limit,memory.used --format=csv,noheader)"
echo "TZ6_T_CLOCK_END $(date -Iseconds) elapsed=$(ELAPSED)s"
echo TZ6_ACCEPT_DONE
