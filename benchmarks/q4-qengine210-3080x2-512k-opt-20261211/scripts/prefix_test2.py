#!/usr/bin/env python3
# prefix_test2.py -- prefix-кэш: системный префикс (~8K) + пользовательский (~16K), три одинаковых запроса.
import json, time, urllib.request

URL = "http://127.0.0.1:8085/v1/chat/completions"
MODEL = "qwen4-35b-a3b-qengine"
block = ("Отдел архитектуры. Сервер AI-01. Узел NU-1000. Служба О-10. Пароль СИГМА-ЛИНИЯ-1100. "
         "Инцидент И-1000 закрыт. Отдел архитектуры. Сервер AI-02. Узел NU-1001. Служба О-11. "
         "Инцидент И-1001 закрыт. ")
system = "Ты — инференс-инженер. Регламент ниже обязателен в каждой сессии. " + block * 80
user = block * 160 + "Вопрос: сколько инцидентов упомянуто в пользовательском тексте? Ответь одним словом."

def once(tag):
    body = json.dumps({"model": MODEL, "messages": [{"role": "system", "content": system},
                                                    {"role": "user", "content": user}],
                       "max_tokens": 48, "temperature": 0}).encode()
    req = urllib.request.Request(URL, data=body, headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=600) as r:
        data = json.loads(r.read())
    dt = time.time() - t0
    u = data.get("usage", {})
    det = u.get("prompt_tokens_details") or {}
    pt = u.get("prompt_tokens")
    ct = det.get("cached_tokens", u.get("cached_tokens", 0))
    print(tag + ": total " + format(dt, ".2f") + "s | prompt_tokens " + str(pt) + " | cached_tokens " + str(ct))
    return dt, ct

r = []
for i in range(3):
    r.append(once("R" + str(i + 1)))
print("PREFIX2_DONE")
