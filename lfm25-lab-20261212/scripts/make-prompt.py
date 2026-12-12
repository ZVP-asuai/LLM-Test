#!/usr/bin/env python3 -I
# make-prompt.py — собрать промпты тестов A/B/C точного размера РЕАЛЬНЫМ токенизатором
# (через llama-server POST /tokenize). Выполняется в CT128.
# Использование: make-prompt.py <server_url> <outdir>
import json, sys, urllib.request

URL, OUT = sys.argv[1], sys.argv[2]
# оверхед чат-шаблона (токены, добавляемые сервером вокруг контента) — аргумент 3;
# итоговый размер СЕРВЕРНОГО промпта (шаблон+контент) = целевому из ТЗ
OVERHEAD = int(sys.argv[3]) if len(sys.argv) > 3 else 0
TARGETS = {"A": 32512 - OVERHEAD, "B": 65280 - OVERHEAD, "C": 130816 - OVERHEAD}
HEAD = ("Ты инженер по тестированию локальных LLM. Ниже идёт длинный "
        "служебный текст. В самом конце будет вопрос.\n\n[НАЧАЛО СЛУЖЕБНОГО ТЕКСТА]\n")
FILL = ("Абзац {n}: локальный стенд измеряет скорость prefill и decode на контекстах 32K/64K/128K. "
        "Сервер размещает веса и KV-cache в VRAM 20 ГБ без CPU offload. Замер выполняется дважды, "
        "первый прогон прогревочный. Учитываются TTFT, пиковая память и температура карты.\n")
TAIL = "\n[КОНЕЦ СЛУЖЕБНОГО ТЕКСТА]\n\nКакое контрольное число указано в строке «Абзац {m}»? Ответь одной фразой."

def tok_count(s):
    req = urllib.request.Request(URL + "/tokenize", json.dumps({"content": s}).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return len(json.load(r)["tokens"])

def build(n_target):
    marker = max(1, n_target // 1024)  # уникальный номер абзаца-маркера
    tail = TAIL.replace("{m}", str(marker))
    def full(p):
        return HEAD + "".join(FILL.format(n=i + 1) for i in range(p)) + tail
    # бинарный поиск по числу абзацев
    lo, hi = 1, max(2, int(n_target / 85)) * 2 + 2
    while tok_count(full(hi)) < n_target:
        hi *= 2
    while lo < hi:
        mid = (lo + hi) // 2
        if tok_count(full(mid)) >= n_target: hi = mid
        else: lo = mid + 1
    # теперь full(lo-1) < target <= full(lo): подрезаем последний абзац
    # бинарным поиском по числу символов в нём
    p = lo - 1
    head_txt = HEAD + "".join(FILL.format(n=i + 1) for i in range(p))
    last = FILL.format(n=p + 1)
    base = tok_count(head_txt + tail)
    a, b = 0, len(last)  # префикс длины a < target <= префикс длины b
    while a < b:
        mid = (a + b) // 2
        if tok_count(head_txt + last[:mid] + tail) >= n_target: b = mid
        else: a = mid + 1
    return head_txt + last[:a] + tail

for name, n in TARGETS.items():
    t = build(n)
    c = tok_count(t)
    with open(f"{OUT}/prompt-{name}.txt", "w", encoding="utf-8") as f:
        f.write(t)
    print(f"{name}: target={n} actual={c} delta={c-n} chars={len(t)}")
    assert abs(c - n) <= 2, f"{name}: не удалось выйти на {n} токенов (получено {c})"
print("OK")
