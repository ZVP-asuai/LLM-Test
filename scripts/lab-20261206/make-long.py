#!/usr/bin/env python3
# make-long.py — детерминированные длинные промпты для лестницы контекста.
# Использование: python3 make-long.py <outdir> [8k 32k 64k 128k 256k 384k 512k]
# Формат: псевдодокумент из ~4.3 симв/токен (оценка по словарю), три иглы в начале/середине/конце.
import sys, os, random
WORDS = ("реле шкаф питание линия трансформатор защита уставка сигнал шина кабель двигатель "
         "датчик контроллер сеть протокол обмен статус режим уставка измерение ток напряжение "
         "частота мощность обмотка магистраль дискрет аналог порога срабатывание отправка прием").split()
def filler(n_words):
    rnd = random.Random(20261206)
    out = []
    for i in range(n_words // 12):
        line = " ".join(rnd.choice(WORDS) for _ in range(12))
        out.append(f"Раздел {i:04d}. {line}.")
    return "\n".join(out)
NEEDLES = ["ЛИСА", "МЕДЬ", "ОРБИТА"]
def build(target_tokens):
    # 2026-12-06: калибровка по факту prompt_tokens у движков: ~2 токена на слово
    # для этого словаря (русская морфология дробится). Правится после первого замера.
    n_words = int(target_tokens * 0.5)
    body = filler(n_words)
    mid = body[: len(body) // 2]
    rest = body[len(body) // 2:]
    return (
        f"МЕТОДИЧКА ПАРТ-А: в тексте спрятаны {NEEDLES[0]}, {NEEDLES[1]}, {NEEDLES[2]}. "
        f"Запомни их. Далее: {mid}\n"
        f"МЕТОДИЧКА ПАРТ-B: середина документа помечена словом {NEEDLES[1]}. {rest}\n"
        f"КОНЕЦ: в самом конце написано слово {NEEDLES[2]}. "
        f"Вопрос: назови три спрятанных слова через запятую в том порядке, в каком они были объявлены. "
        f"Ответ дай одной строкой без пояснений."
    )
def main():
    outdir = sys.argv[1]
    sizes = sys.argv[2:] or ["8k", "32k", "64k", "128k", "256k", "384k", "512k"]
    os.makedirs(outdir, exist_ok=True)
    for s in sizes:
        n = int(s[:-1]) * 1024
        txt = build(n)
        p = os.path.join(outdir, f"fill_{s}.txt")
        with open(p, "w", encoding="utf-8") as f:
            f.write(txt)
        print(f"{p}: {len(txt)} симв")
if __name__ == "__main__":
    main()
