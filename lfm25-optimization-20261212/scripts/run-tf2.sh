#!/usr/bin/env bash
# run-tf2.sh — ТЗ№2 Этап 4: TensorFold native (1.0.5, M3TiS; upstream релизов Linux/CUDA не имеет,
# head 17ce68f0...). Проверки: cold-start, --prompt-cache-gib (тёплый прогон без рестарта),
# TENSORFOLD_LFM2_KV_PAGES=0, диалог-продолжение (3 хода, память контекста).
set -uo pipefail
LAB=/opt/ct128-lab; LOG=$LAB/logs; RES=$LOG/results.jsonl
tempC() { nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | cut -d. -f1; }
for i in $(seq 1 18); do [ "$(tempC)" -le 68 ] && break; sleep 10; done
# урок 12.12: после pkill llama-server VRAM освобождается с задержкой — жду <2 ГиБ, иначе CUDA OOM
for i in $(seq 1 45); do
  U=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1)
  [ "${U:-99999}" -lt 2000 ] 2>/dev/null && break
  sleep 2
done

row() { echo "{\"engine\":\"tensorfold\",\"cfg\":\"$1\",\"test\":\"$2\",\"run\":$3,\"ts\":\"$(date -Iseconds)\",\"result\":$4}" >> "$RES"; }

# --- 1: cold start + baseline A (прогрев) ---
echo "=== TF cold start $(date +%H:%M:%S) ==="
T0=$(date +%s)
bash $LAB/lab/start-tensorfold.sh 131072 > $LOG/start-tf2-base.log 2>&1 || { echo TF_START_FAIL; exit 3; }
LOAD_S=$(( $(date +%s) - T0 ))
GREP_LOAD=$(grep -aoE 'loaded in [0-9.]+s' $LOG/tensorfold-server.log | tail -1)
echo "{\"engine\":\"tensorfold\",\"cfg\":\"cold-start\",\"test\":\"load\",\"run\":0,\"ts\":\"$(date -Iseconds)\",\"result\":{\"ok\":true,\"err\":null,\"ttft_s\":null,\"wall_s\":$LOAD_S,\"prompt_n\":null,\"gen_n\":null,\"timings\":null,\"usage\":null,\"answer_tail\":\"$GREP_LOAD\",\"think_tail\":\"\"}}" >> "$RES"
VRAM=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits)
echo "TF vram_after_load=$VRAM MiB; $GREP_LOAD; start_wall=${LOAD_S}s"

# --- 2: baseline A x2 (рестарт перед каждым — чистый кэш, методика ТЗ№1) ---
for R in 1 2; do
  pkill -f tensorfold-native; sleep 3
  bash $LAB/lab/start-tensorfold.sh 131072 > /dev/null 2>&1
  BENCH_CFG=tf-base BENCH_TESTS="A" BENCH_RUN_FILTER=$R bash $LAB/lab/bench.sh tensorfold http://127.0.0.1:8082/v1 2
done
pkill -f tensorfold-native; sleep 3

# --- 3: --prompt-cache-gib 8: холодный + ТЁПЛЫЙ прогон (рестарт НЕ делаем) ---
echo "=== TF cache-gib $(date +%H:%M:%S) ==="
TF_ARGS="--prompt-cache-gib 8" bash $LAB/lab/start-tensorfold.sh 131072 > $LOG/start-tf2-cachegib.log 2>&1 || { echo TF_CACHGIB_START_FAIL; }
BENCH_CFG=tf-cachegib-cold BENCH_TESTS="A" BENCH_RUN_FILTER=1 bash $LAB/lab/bench.sh tensorfold http://127.0.0.1:8082/v1 2
echo "--- теплый (тот же процесс, тот же промпт) ---"
BENCH_CFG=tf-cachegib-warm BENCH_TESTS="A" BENCH_RUN_FILTER=2 bash $LAB/lab/bench.sh tensorfold http://127.0.0.1:8082/v1 2
pkill -f tensorfold-native; sleep 3

# --- 4: TENSORFOLD_LFM2_KV_PAGES=0 (динамические страницы?) ---
echo "=== TF KV_PAGES=0 $(date +%H:%M:%S) ==="
if TENSORFOLD_LFM2_KV_PAGES=0 bash $LAB/lab/start-tensorfold.sh 131072 > $LOG/start-tf2-kvp0.log 2>&1; then
  VRAM=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits)
  echo "TF KV_PAGES=0 STARTED vram=$VRAM MiB"
  BENCH_CFG=tf-kvp0 BENCH_TESTS="A" BENCH_RUN_FILTER=1 bash $LAB/lab/bench.sh tensorfold http://127.0.0.1:8082/v1 2
else
  echo "{\"engine\":\"tensorfold\",\"cfg\":\"tf-kvp0\",\"test\":\"start\",\"run\":0,\"ts\":\"$(date -Iseconds)\",\"result\":{\"ok\":false,\"err\":\"start_failed\",\"ttft_s\":null,\"wall_s\":null,\"prompt_n\":null,\"gen_n\":null,\"timings\":null,\"usage\":null,\"answer_tail\":\"$(tail -3 $LOG/start-tf2-kvp0.log | tr '\n' ' ' | cut -c1-200)\",\"think_tail\":\"\"}}" >> "$RES"
  echo "TF KV_PAGES=0 FAILED — см. start-tf2-kvp0.log"
fi
pkill -f tensorfold-native; sleep 3

# --- 5: диалог-продолжение (3 хода, один сессионый процесс) ---
echo "=== TF dialog $(date +%H:%M:%S) ==="
bash $LAB/lab/start-tensorfold.sh 131072 > /dev/null 2>&1
python3 -I - http://127.0.0.1:8082/v1 > /tmp/tf-dialog.json <<'PYEOF'
import json, sys, time, urllib.request
url = sys.argv[1]
hist = []
def turn(user):
    hist.append({"role": "user", "content": user})
    body = {"messages": hist, "max_tokens": 2048, "temperature": 0.0, "cache_prompt": True,
            "stream": True, "stream_options": {"include_usage": True}}
    req = urllib.request.Request(url + "/chat/completions", json.dumps(body).encode("utf-8"),
                                 {"Content-Type": "application/json"})
    t0 = time.time(); ttft = None; text = []
    with urllib.request.urlopen(req, timeout=600) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data: ") or line == "data: [DONE]":
                continue
            try: obj = json.loads(line[6:])
            except Exception: continue
            for ch in (obj.get("choices") or []):
                d = ch.get("delta") or {}
                if d.get("content"):
                    if ttft is None: ttft = time.time() - t0
                    text.append(d["content"])
    a = "".join(text); hist.append({"role": "assistant", "content": a})
    return {"ttft_s": round(ttft, 2), "answer": a[-300:], "wall_s": round(time.time() - t0, 2)}
out = {
  "t1": turn("Запомни, пожалуйста: кодовое слово АРБУЗ-2027, номер ячейки 42. Повтори их."),
  "t2": turn("Добавь к номеру ячейки 58 и назови итоговое число."),
  "t3": turn("Назови кодовое слово, которое я просил запомнить, и итоговое число ячейки."),
}
full = (out["t1"]["answer"] + out["t2"]["answer"] + out["t3"]["answer"]).lower()
out["memory_ok"] = ("арбуз-2027" in full) and ("100" in full)
print(json.dumps(out, ensure_ascii=False))
PYEOF
python3 -I - > /tmp/tf-dialog-row.json <<'PYS'
import json
d = json.load(open("/tmp/tf-dialog.json", encoding="utf-8"))
print(json.dumps({"ok": True, "err": None, "ttft_s": d["t3"]["ttft_s"], "wall_s": d["t3"]["wall_s"],
                  "prompt_n": None, "gen_n": None, "timings": None, "usage": None,
                  "answer_tail": json.dumps({k: d[k] for k in ("t1", "t2", "t3", "memory_ok")},
                                            ensure_ascii=False)[:1000], "think_tail": ""}))
PYS
row tf-dialog dialog 0 "$(cat /tmp/tf-dialog-row.json)"
echo "TF dialog memory_ok: $(python3 -c "import json;print(json.load(open('/tmp/tf-dialog.json'))['memory_ok'])")"
pkill -f tensorfold-native
echo TF2_DONE
