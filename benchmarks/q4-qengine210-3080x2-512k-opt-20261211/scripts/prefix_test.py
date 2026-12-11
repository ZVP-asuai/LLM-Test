#!/usr/bin/env python3
# prefix_test.py -- проверка prefix-кэша движка: один и тот же промпт дважды (cold vs warm).
import json, time, urllib.request

URL = "http://127.0.0.1:8085/v1/chat/completions"
MODEL = "qwen4-35b-a3b-qengine"
block = ("Отдел архитектуры. Сервер AI-01. Узел NU-1000. Служба О-10. Пароль СИГМА-ЛИНИЯ-1100. "
         "Инцидент И-1000 закрыт. Отдел архитектуры. Сервер AI-02. Узел NU-1001. Служба О-11. "
         "Инцидент И-1001 закрыт. ")
prompt = ("Ты — инференс-инженер. Контекст ниже повторяется в каждом запросе сессии. " + block * 40 +
          "Вопрос: сколько инцидентов упомянуто в контексте? Ответь одним словом.")

def once(tag):
    body = json.dumps({"model": MODEL, "messages": [{"role": "user", "content": prompt}],
                       "max_tokens": 64, "temperature": 0}).encode()
    req = urllib.request.Request(URL, data=body, headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=300) as r:
        data = json.loads(r.read())
    dt = time.time() - t0
    u = data.get("usage", {})
    det = u.get("prompt_tokens_details") or {}
    pt = u.get("prompt_tokens")
    ct = det.get("cached_tokens", u.get("cached_tokens", 0))
    cpt = u.get("completion_tokens")
    print(tag + ": total " + format(dt, ".2f") + "s | prompt_tokens " + str(pt) + " | cached_tokens " + str(ct) + " | completion " + str(cpt))
    return dt, ct

t1, c1 = once("COLD")
time.sleep(1)
t2, c2 = once("WARM")
if t2 > 0:
    print("RESULT: cold " + format(t1, ".2f") + "s cached=" + str(c1) + " | warm " + format(t2, ".2f") + "s cached=" + str(c2) + " | ускорение " + format(t1 / t2, ".2f") + "x")
print("PREFIX_DONE")
