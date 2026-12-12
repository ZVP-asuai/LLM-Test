#!/usr/bin/env bash
# cache3.sh — ТЗ №3 Этап C: сравнение кэширования llama.cpp и TensorFold на одинаковом
# трёхходовом диалоге с документом NS32 (~32K) в первом ходе.
# llama.cpp: cache_prompt=false vs true; реальное переиспользование подтверждается полем
# timings.cache_n (число переиспользованных токенов) — не «поверим слову».
# TensorFold: --prompt-cache-gib 8; режима отключения кэша нет (ограничение фиксируем);
# cold = свежий сервер, warm = тот же процесс, повтор того же диалога.
set -uo pipefail
TZ3=/opt/ct128-lab/tz3; LAB=/opt/ct128-lab; LOG=$LAB/logs
RES=$TZ3/results-cache.jsonl
KEY=$TZ3/docs/answers-key-speed.json
tempC() { nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | cut -d. -f1; }
waitcool() { for i in $(seq 1 24); do [ "$(tempC)" -le 65 ] && return 0; sleep 10; done; }
row() { # row <engine> <mode> <dialog_json_file>
  python3 -I - "$RES" "$1" "$2" "$3" <<'PYR'
import json, sys, datetime
res, eng, mode, f = sys.argv[1:5]
d = json.load(open(f, encoding="utf-8"))
row = {"engine": eng, "mode": mode, "facts_ok": d.get("facts_ok"),
       "expected_sum": d.get("expected_sum"), "turns": d.get("turns"),
       "ts": datetime.datetime.now().isoformat(timespec="seconds")}
open(res, "a", encoding="utf-8").write(json.dumps(row, ensure_ascii=False) + "\n")
print(f"{eng}/{mode}: facts_ok={row['facts_ok']} t1_ttft={row['turns']['t1']['ttft_s']} "
      f"t2_ttft={row['turns']['t2']['ttft_s']} (cache_n={row['turns']['t2']['cache_n']}) "
      f"t3_ttft={row['turns']['t3']['ttft_s']} (cache_n={row['turns']['t3']['cache_n']})")
PYR
}

waitcool
echo "=== llama.cpp ctrl: cache OFF $(date +%H:%M:%S) ==="
LC_B=2048 LC_UB=2048 LC_KV=f16 LC_SPEC=none bash $LAB/lab/start-llamacpp.sh f16 > "$LOG/start-tz3-c-off.log" 2>&1 || { echo START_FAIL; exit 3; }
nohup bash $TZ3/mon3.sh "$(cat $LOG/llamacpp.pid)" 2 "$TZ3/thermal.csv" "cacheC-llama-off" >/dev/null 2>&1 < /dev/null &
MP1=$!
python3 -I "$TZ3/dialog3.py" http://127.0.0.1:8081/v1 false "$TZ3/answers/cache_llama_off" "$KEY" NS32 > /tmp/tz3-c-off.json
row llamacpp cache-off /tmp/tz3-c-off.json
kill $MP1 2>/dev/null

echo "=== llama.cpp ctrl: cache ON, свежий сервер $(date +%H:%M:%S) ==="
pkill -f 'llama-serve[r]' 2>/dev/null; sleep 4
LC_B=2048 LC_UB=2048 LC_KV=f16 LC_SPEC=none bash $LAB/lab/start-llamacpp.sh f16 > "$LOG/start-tz3-c-on.log" 2>&1 || { echo START_FAIL; exit 3; }
nohup bash $TZ3/mon3.sh "$(cat $LOG/llamacpp.pid)" 2 "$TZ3/thermal.csv" "cacheC-llama-on" >/dev/null 2>&1 < /dev/null &
MP2=$!
python3 -I "$TZ3/dialog3.py" http://127.0.0.1:8081/v1 true "$TZ3/answers/cache_llama_on" "$KEY" NS32 > /tmp/tz3-c-on.json
row llamacpp cache-on /tmp/tz3-c-on.json
kill $MP2 2>/dev/null
pkill -f 'llama-serve[r]' 2>/dev/null; sleep 4

waitcool
echo "=== TensorFold --prompt-cache-gib 8: cold + повтор в том же процессе $(date +%H:%M:%S) ==="
TF_ARGS="--prompt-cache-gib 8" bash $LAB/lab/start-tensorfold.sh 131072 > "$LOG/start-tz3-c-tf.log" 2>&1 || { echo TF_START_FAIL; exit 3; }
nohup bash $TZ3/mon3.sh "$(cat $LOG/tensorfold.pid)" 2 "$TZ3/thermal.csv" "cacheC-tf" >/dev/null 2>&1 < /dev/null &
MP3=$!
python3 -I "$TZ3/dialog3.py" http://127.0.0.1:8082/v1 true "$TZ3/answers/cache_tf_cold" "$KEY" NS32 > /tmp/tz3-c-tf1.json
row tensorfold tf-cold /tmp/tz3-c-tf1.json
echo "--- тот же процесс, повтор того же диалога (тёплый префикс) ---"
python3 -I "$TZ3/dialog3.py" http://127.0.0.1:8082/v1 true "$TZ3/answers/cache_tf_warm" "$KEY" NS32 > /tmp/tz3-c-tf2.json
row tensorfold tf-warm /tmp/tz3-c-tf2.json
kill $MP3 2>/dev/null
pkill -f 'tensorfold-nativ[e]' 2>/dev/null
echo CACHEC_DONE
