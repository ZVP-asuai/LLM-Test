#!/usr/bin/env python3 -I
# make-quality-prompts.py — ТЗ№2 Этап 5: НЕповторяющиеся needle-документы 32/64/128K.
# Запускается ВНУТРИ CT128 при работающем llama-server (калибровка по POST /tokenize).
# Выход: logs/prompts/prompt-Q{32,64,128}.txt (документ+вопрос одним user-сообщением)
#        logs/answers-key.json (коды/эталоны/позиции игл, prompt_n каждого).
# Иглы (3 шт, ~10%/50%/90%): «ВАЖНО (инцидент <CODE>): контрольное значение параметра = <VALUE>».
# Q128 укорочен до ~126.6K токенов: контекст 131072 должен вместить вопрос + >=4096 генерации
# (ТЗ№2: не обрезать генерацию посреди размышлений).
import json, random, sys, time, urllib.request

BASE = "http://127.0.0.1:8081"
OUTP = "/opt/ct128-lab/logs/prompts"
KEYF = "/opt/ct128-lab/logs/answers-key.json"
TARGETS = {"Q32": 32500, "Q64": 65300, "Q128": 126200}

HOSTS = [f"{a}-{b}-{i:02d}" for i, (a, b) in enumerate(
    [("core", "sw"), ("edge", "fw"), ("db", "node"), ("app", "srv"), ("cache", "nd"),
     ("mail", "gw"), ("mon", "col"), ("bkp", "sto"), ("k8s", "wrk"), ("vpn", "hub")]) for _ in range(6)]
PKGS = ["nginx", "postgres", "redis", "haproxy", "consul", "vault", "grafana", "promtail",
        "kernel", "openssl", "curl", "glibc", "systemd", "docker", "etcd", "minio"]
USERS = ["a.ivanov", "m.petrova", "s.kuznetsov", "d.orlova", "v.smirnov", "n.fedorova",
         "p.nikolaev", "e.morozova", "k.zaytsev", "l.ivanova"]
FORMATS = 10  # число форматов записей (чередуются, чтобы структура не зацикливалась)

def entries(rng, n, t0):
    out, t = [], t0
    for i in range(n):
        t += rng.randint(40, 1500)
        ts = time.strftime("%Y-%m-%d %H:%M", time.gmtime(t))
        h = rng.choice(HOSTS); f = i % FORMATS
        if f == 0:
            s = f"[{ts}] {h}: обновление {rng.choice(PKGS)} до {rng.randint(1,9)}.{rng.randint(0,49)}.{rng.randint(0,20)} завершено, простой {rng.randint(2,90)} с."
        elif f == 1:
            s = f"[{ts}] {h}: снапшот {rng.choice(PKGS)}-data — {rng.randint(8, 900)} ГиБ, дедупликация {rng.randint(11, 68)} %."
        elif f == 2:
            s = f"[{ts}] {h}: ротация ключей {rng.choice(USERS)}, срок жизни {rng.randint(30, 400)} дн., алгоритм AES-{rng.choice([128,192,256])}."
        elif f == 3:
            s = f"[{ts}] {h}: пиковая нагрузка {rng.randint(120, 9800)} rps, p99 = {rng.randint(3, 480)} мс, потери 0."
        elif f == 4:
            s = f"[{ts}] {h}: чистка очередей, удалено {rng.randint(1, 5000)} сообщений, размер до операции {rng.randint(1, 40)} ГиБ."
        elif f == 5:
            s = f"[{ts}] {h}: инвентаризация — добавлен диск {rng.randint(1, 24)} ТБ SAS, серийный {rng.randint(10**8, 10**9-1)}."
        elif f == 6:
            s = f"[{ts}] {h}: тест отказоустойчивости — восстановление заняло {rng.randint(4, 180)} с, реплика отстала на {rng.randint(1, 90)} операций."
        elif f == 7:
            s = f"[{ts}] {h}: настройка бэкапа {rng.choice(PKGS)} по расписанию {rng.randint(0, 23):02d}:30, retention {rng.randint(7, 180)} дн."
        elif f == 8:
            s = f"[{ts}] {h}: аудит доступа — {rng.randint(2, 60)} записей, администратор {rng.choice(USERS)}, режим read-only."
        else:
            s = f"[{ts}] {h}: замер температур стойки — вход {rng.randint(14, 24)} C, выход {rng.randint(30, 48)} C, вентиляторы {rng.randint(30, 95)} %."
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

def wait_server(sec=180):
    for _ in range(sec // 3):
        try:
            urllib.request.urlopen(BASE + "/health", timeout=3)
            return True
        except Exception:
            time.sleep(3)
    return False

def build(size, rng):
    target = TARGETS[size]
    # 1) прикинуть среднюю длину записи в токенах по выборке 200
    probe = entries(rng, 200, 1_700_000_000)
    avg = tokenize("\n".join(probe)) / 200.0
    n_est = int(target / avg) + 20
    # 2) собрать с иглами, откалибровать до +-1% за 3 итерации
    plain = entries(rng, n_est + 40, 1_700_000_000)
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
        plain = entries(rng, n_est + 40, 1_700_000_000)
    q = ("\n\nВопрос: в журнале есть записи с пометкой [ВАЖНО] и кодами инцидентов "
         + ", ".join(c for c, _ in codes)
         + ". Для каждого кода выведи ровно одну строку формата «<КОД>: <контрольное значение параметра>» "
           "и ничего, кроме этих трёх строк.")
    full = "\n".join(doc) + q
    tok_full = tokenize(full)
    return full, codes, tok_full, i10, i50, i90

def main():
    if not wait_server():
        print("NO_SERVER"); sys.exit(3)
    key = {}
    for size in ("Q32", "Q64", "Q128"):
        rng = random.Random(20261212)  # детерминированно
        full, codes, tok, i10, i50, i90 = build(size, rng)
        open(f"{OUTP}/prompt-{size}.txt", "w", encoding="utf-8").write(full)
        key[size] = {"codes": [c for c, _ in codes], "values": [v for _, v in codes],
                     "prompt_n": tok, "needle_pos_tok_pct": [i10, i50, i90]}
        print(f"{size}: prompt_n={tok} codes={[c for c,_ in codes]} values={[v for _,v in codes]}")
    json.dump(key, open(KEYF, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("KEYS_WRITTEN")

if __name__ == "__main__":
    main()
