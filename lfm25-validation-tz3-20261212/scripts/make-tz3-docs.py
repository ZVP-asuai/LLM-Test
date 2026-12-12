#!/usr/bin/env python3 -I
# make-tz3-docs.py — ТЗ №3: НЕповторяющиеся документы для Этапа A (скорость: NS32/NS64/NS124)
# и Этапа B (качество: B32/B64/B124). Сеялки разные -> наборы разные. Иглы ~10/50/90%.
# Калибровка по /tokenize работающего llama-server (порт 8081).
# NS124 = 123000 ткн (запас на вопрос+ген 256); B124 = 123500 (запас на ген 2048: всего <= ~125600 < 131072).
import json, random, sys, time, urllib.request

BASE = "http://127.0.0.1:8081"
OUTP = "/opt/ct128-lab/tz3/docs"
SETS = {
    "speed":   {"seed": 31226, "targets": {"NS32": 32500, "NS64": 65280, "NS124": 123000}},
    "quality": {"seed": 12263, "targets": {"B32": 32500, "B64": 65280, "B124": 123500}},
}

HOSTS = [f"{a}-{b}-{i:02d}" for i, (a, b) in enumerate(
    [("pump", "st"), ("valve", "rd"), ("tank", "lv"), ("heat", "ex"), ("air", "cm"),
     ("belt", "cv"), ("mix", "rb"), ("fill", "st"), ("wrap", "un"), ("pal", "lz")]) for _ in range(6)]
TAGS = ["PLC", "HMI", "OPC-UA", "Modbus", "Profinet", "SCADA", "MES", " historians", "alarm", "trend"]
PKGS = ["mod_fbd", "lib_pid", "drv_mb", "drv_pn", "rt_kernel", "opc_srv", "sql_logger", "fw_hmi", "net_cfg", "sec_cert"]
USERS = ["i.semenov", "t.orlova", "g.lebedev", "r.kolesnik", "a.guseva", "p.danilov",
         "z.fomina", "v.belov", "ch.tihonov", "m.gavrilova"]

def entries(rng, n, t0):
    out, t = [], t0
    for i in range(n):
        t += rng.randint(40, 1500)
        ts = time.strftime("%Y-%m-%d %H:%M", time.gmtime(t))
        h = rng.choice(HOSTS); f = i % 10
        if f == 0:
            s = f"[{ts}] {h}: обновление {rng.choice(PKGS)} до {rng.randint(1,9)}.{rng.randint(0,49)}.{rng.randint(0,20)} завершено, простой {rng.randint(2,90)} с."
        elif f == 1:
            s = f"[{ts}] {h}: опрос датчиков — {rng.randint(4, 128)} каналов, цикл {rng.randint(10, 500)} мс, рассинхрон {rng.randint(0, 12)} мс."
        elif f == 2:
            s = f"[{ts}] {h}: ротация ключей {rng.choice(USERS)}, срок жизни {rng.randint(30, 400)} дн., алгоритм AES-{rng.choice([128,192,256])}."
        elif f == 3:
            s = f"[{ts}] {h}: сигнал {rng.choice(['DI','DO','AI','AO'])} №{rng.randint(1, 512)} — калибровка {rng.randint(0, 100)}.{rng.randint(0, 9)} %, гистерезис {rng.randint(1, 20)} ед."
        elif f == 4:
            s = f"[{ts}] {h}: архив трендов — выгружено {rng.randint(1, 5000)} записей, размер до операции {rng.randint(1, 40)} ГиБ."
        elif f == 5:
            s = f"[{ts}] {h}: инвентаризация — добавлен модуль ввода {rng.randint(1, 32)} каналов, серийный {rng.randint(10**8, 10**9-1)}."
        elif f == 6:
            s = f"[{ts}] {h}: тест резервирования ПЛК — переключение заняло {rng.randint(4, 180)} мс, потеряно {rng.randint(0, 3)} цикла."
        elif f == 7:
            s = f"[{ts}] {h}: резервное копирование проекта {rng.choice(PKGS)} по расписанию {rng.randint(0, 23):02d}:30, retention {rng.randint(7, 180)} дн."
        elif f == 8:
            s = f"[{ts}] {h}: аудит доступа — {rng.randint(2, 60)} записей, инженер {rng.choice(USERS)}, режим read-only."
        else:
            s = f"[{ts}] {h}: обмен {rng.choice(TAGS)} — {rng.randint(1, 900)} сообщений/с, ошибки CRC {rng.randint(0, 7)}, таймауты {rng.randint(0, 4)}."
        out.append(s)
    return out

def needle(rng):
    code = f"INC-{rng.randint(1000, 9999)}"
    val = f"К-{rng.randint(1000, 9999)}-{rng.choice(['АЛЬФА', 'БРАВО', 'ДЕЛЬТА', 'ОМЕГА', 'СИГМА'])}"
    return (code, val,
            f"[ВАЖНО] Зарегистрирован инцидент {code}: контрольное значение параметра = {val}. "
            f"Ответственный — {rng.choice(USERS)}, регламентный срок — {rng.randint(2, 72)} ч.")

def tokenize(text):
    req = urllib.request.Request(BASE + "/tokenize",
                                 json.dumps({"content": text}).encode("utf-8"),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return len(json.load(r)["tokens"])

def wait_server(sec=240):
    for _ in range(sec // 3):
        try:
            urllib.request.urlopen(BASE + "/health", timeout=3)
            return True
        except Exception:
            time.sleep(3)
    return False

def build(target, rng):
    probe = entries(rng, 200, 1_900_000_000)
    avg = tokenize("\n".join(probe)) / 200.0
    n_est = int(target / avg) + 20
    plain = entries(rng, n_est + 40, 1_900_000_000)
    codes = []
    for _ in range(3):
        codes = []
        need = [needle(rng) for _ in range(3)]
        i10, i50, i90 = int(n_est * .10), int(n_est * .50), int(n_est * .90)
        doc = (plain[:i10] + [need[0][2]] + plain[i10:i50] + [need[1][2]]
               + plain[i50:i90] + [need[2][2]] + plain[i90:n_est])
        codes = [(need[k][0], need[k][1]) for k in range(3)]
        tok = tokenize("\n".join(doc))
        if abs(tok - target) / target < 0.01:
            break
        n_est = max(10, int(n_est * target / tok))
        plain = entries(rng, n_est + 40, 1_900_000_000)
    q = ("\n\nВопрос: в журнале есть записи с пометкой [ВАЖНО] и кодами инцидентов "
         + ", ".join(c for c, _ in codes)
         + ". Для каждого кода выведи ровно одну строку формата «<КОД>: <контрольное значение параметра>» "
           "и ничего, кроме этих трёх строк.")
    full = "\n".join(doc) + q
    return full, codes, tokenize(full)

def main():
    if not wait_server():
        print("NO_SERVER"); sys.exit(3)
    for mode, cfg in SETS.items():
        rng = random.Random(cfg["seed"])
        key = {}
        for size, target in cfg["targets"].items():
            full, codes, tok = build(target, rng)
            open(f"{OUTP}/prompt-{size}.txt", "w", encoding="utf-8").write(full)
            key[size] = {"codes": [c for c, _ in codes], "values": [v for _, v in codes],
                         "prompt_n": tok}
            print(f"{mode}/{size}: prompt_n={tok} values={[v for _, v in codes]}")
        json.dump(key, open(f"{OUTP}/answers-key-{mode}.json", "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
    print("TZ3_DOCS_DONE")

if __name__ == "__main__":
    main()
