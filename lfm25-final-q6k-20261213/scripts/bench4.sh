#!/usr/bin/env bash
# bench4.sh <URL> — ТЗ №4: один инструментированный запрос (уроки аудита ТЗ №3):
# finish_reason, first_reasoning_s и first_content_s РАЗДЕЛЬНО, nonempty_content, usage, timings, gpu-снапшот.
# env: TEST, CFG, RUN, PREFIX, DOCFILE, MAXTOK, TEMP, SEED, CACHEPROMPT, RESFILE (дефолт results-speed.jsonl)
set -uo pipefail
TZ4=/opt/ct128-lab/tz4
URL=${1:-http://127.0.0.1:8081/v1}
DOCFILE=${DOCFILE:?DOCFILE required}
MAXTOK=${MAXTOK:-4096}; TEMP=${TEMP:-0}; SEED=${SEED:-4242}
CACHEPROMPT=${CACHEPROMPT:-false}
RES=$TZ4/${RESFILE:-results-speed.jsonl}
mkdir -p "$TZ4/answers"
TEST=${TEST:-t}; CFG=${CFG:-c}; RUN=${RUN:-1}; PREFIX=${PREFIX:-bench}
python3 -I - "$URL" "$TZ4" "$DOCFILE" "$RES" "$TEST" "$CFG" "$RUN" "$MAXTOK" "$TEMP" "$SEED" "$PREFIX" "$CACHEPROMPT" <<'PYB'
import json, sys, time, datetime, urllib.request, subprocess
url, tz4, docfile, res, test, cfg, run, maxtok, temp, seed, prefix, cachep = sys.argv[1:12]
run = int(run); maxtok = int(maxtok); temp = float(temp)
doc = open(docfile, encoding="utf-8").read()
body = {"messages": [{"role": "user", "content": doc}],
        "max_tokens": maxtok, "temperature": temp, "top_k": 50, "repeat_penalty": 1.05,
        "seed": int(seed), "cache_prompt": cachep == "true",
        "stream": True, "stream_options": {"include_usage": True}}
req = urllib.request.Request(url + "/chat/completions", json.dumps(body).encode("utf-8"),
                             {"Content-Type": "application/json"})
t0 = time.time(); tt_r = None; tt_c = None
text = []; think = []; usage = {}; timings = {}; finish = None
try:
    with urllib.request.urlopen(req, timeout=3600) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data: ") or line == "data: [DONE]":
                continue
            try: obj = json.loads(line[6:])
            except Exception: continue
            if isinstance(obj.get("usage"), dict): usage = obj["usage"]
            if isinstance(obj.get("timings"), dict): timings = obj["timings"]
            for ch in (obj.get("choices") or []):
                if ch.get("finish_reason"): finish = ch["finish_reason"]
                d = ch.get("delta") or {}
                rc = d.get("reasoning_content")
                if rc:
                    if tt_r is None: tt_r = time.time() - t0
                    think.append(rc)
                c = d.get("content")
                if c:
                    if tt_c is None: tt_c = time.time() - t0
                    text.append(c)
    ok = True; err = None
except Exception as e:
    ok = False; err = str(e)[:200]; finish = None
wall = time.time() - t0
ans = "".join(text); th = "".join(think)
open(f"{tz4}/answers/{prefix}.answer.txt", "w", encoding="utf-8").write(ans)
open(f"{tz4}/answers/{prefix}.think.txt", "w", encoding="utf-8").write(th)
dec_tps = timings.get("predicted_per_second")
if not dec_tps and wall:
    dec_tps = (usage.get("completion_tokens") or 0) / max(wall - (tt_r or tt_c or wall), 1e-6)
try:
    gpu = subprocess.run(["nvidia-smi", "--query-gpu=temperature.gpu,power.draw,utilization.gpu,memory.used,clocks.sm",
                          "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10).stdout.strip()
except Exception:
    gpu = "NA"
row = {"engine": "llamacpp", "cfg": cfg, "test": test, "run": run, "max_tokens": maxtok,
       "ok_http": ok, "err": err, "finish": finish,
       "first_reasoning_s": round(tt_r, 3) if tt_r is not None else None,
       "first_content_s": round(tt_c, 3) if tt_c is not None else None,
       "wall_s": round(wall, 3), "prompt_n": usage.get("prompt_tokens"),
       "gen_n": usage.get("completion_tokens"), "cache_n": timings.get("cache_n"),
       "decode_tps": round(dec_tps, 1) if dec_tps else None,
       "prefill_tps": timings.get("prompt_per_second"),
       "content_chars": len(ans), "nonempty": len(ans.strip()) > 0,
       "gpu": gpu, "ts": datetime.datetime.now().isoformat(timespec="seconds")}
with open(res, "a", encoding="utf-8") as f:
    f.write(json.dumps(row, ensure_ascii=False) + "\n")
print(json.dumps(row, ensure_ascii=False))
PYB
