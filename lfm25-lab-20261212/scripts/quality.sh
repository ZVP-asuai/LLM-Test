#!/usr/bin/env bash
# quality.sh — проверка качества: 3 коротких задания. Использование: quality.sh <ENGINE_TAG> <URL>
set -uo pipefail
ENGINE=$1; URL=$2; LOG=/opt/ct128-lab/logs; mkdir -p "$LOG"
RES=$LOG/quality.jsonl

q() { # q <имя> <вопрос>
python3 -I - "$URL" "$1" "$2" "$ENGINE" <<'PYEOF'
import json, sys, time, urllib.request
url, name, q, engine = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
req = urllib.request.Request(url + "/chat/completions",
    json.dumps({"messages": [{"role": "user", "content": q}], "max_tokens": 4096,
                "temperature": 0, "cache_prompt": False}).encode(),
    {"Content-Type": "application/json"})
t0 = time.time()
with urllib.request.urlopen(req, timeout=600) as r:
    data = json.load(r)
ans = data["choices"][0]["message"]["content"]
cjk = sum(1 for ch in ans if "\u4e00" <= ch <= "\u9fff" or "\u3040" <= ch <= "\u30ff")
print(json.dumps({"engine": engine, "task": name, "wall_s": round(time.time() - t0, 2),
                  "cjk_chars": cjk, "answer": ans}, ensure_ascii=False))
PYEOF
}

q ru_tech "Объясни по-русски, чем отличается протокол TCP от UDP, и когда какой применять. Ответ строго на русском языке." >> "$RES"
q coding "Напиши на Python функцию mean_absolute_error(y_true, y_pred) без numpy: принимает два списка чисел равной длины, возвращает среднюю абсолютную ошибку; при пустых списках возбуждает ValueError." >> "$RES"
q logic "У Маши было 12 яблок. Она отдала брату треть, потом купила ещё 5, потом раздала подругам половину всех имеющихся. Сколько яблок осталось у Маши? Поясни шаги." >> "$RES"
echo "== quality DONE =="; tail -3 "$RES" | cut -c1-200
