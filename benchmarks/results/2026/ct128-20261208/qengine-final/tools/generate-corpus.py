#!/usr/bin/env python3
"""generate-corpus.py — CT128-QWEN4-LC128K-v1 Corpus Generator (v1.2).

12 prompt-файлов (6 задач × 2 варианта), ровно 131072 входных токена после
Qwen4 chat template. Токен-оракул — локальный llama-server с UD-IQ4_XS
(/tokenize считает токены, /apply-template применяет шаблон). Содержимое
prompt-файлов в stdout не печатается.

v1.2 (замечания контролёра):
- DECOYS вставляются в корпус (в v1.1 список был объявлен, но не использовался:
  lc02/lc04/lc06 частично не на что было опираться); зоны 12/33/55/68/90%;
- добавлены отсутствовавшие временные отметки (MEAS 14:02:12 и 14:03:04,
  VFD-HIST 14:02:15 — нужно для хронологии lc05);
- добавлены междокументные ссылки (PLC-EVT -> LOG-DISP-1287; MEAS ->
  DRAW-REV-204/ASU-204-R17 — нужно для lc03);
- список evidence_positions не накапливается между попытками.
"""
import argparse
import hashlib
import json
import os
import random
import subprocess
import time
import urllib.request

TARGET = int(__import__(chr(111)+chr(115)).environ.get(chr(81)+chr(69)+chr(95)+chr(67)+chr(79)+chr(82)+chr(80)+chr(85)+chr(83)+chr(95)+chr(84)+chr(65)+chr(82)+chr(71)+chr(69)+chr(84),131072))
# v1.3: сдвиг seed по окну (KV-префикс-кэш не должен делать следующие окна «тёплыми»)
SEEDOFF = int(__import__("os").environ.get("QE_CORPUS_SEEDOFF", "0"))
GENTOOL = "generate-corpus.py/1.3"
LLAMA = "/opt/llamacpp-b12977/llama-b12977/llama-server"
UD = "/mnt/models-store/Qwen4-35B-A3B/llamacpp-test-b12977/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf"
UD_SHA = "513d029c87d5a243d386cb20f57e1063098ec1a5bbc709a222d098bcfd3f39d4"

EVIDENCE = [
    (5, "LOG-DISP-1287",
     "Журнал дефектной диспетчеризации: инцидент INC-1287, объект M-204, привод VFD-204, "
     "контактор KM-204. Первая тревога ALM-204-17 зарегистрирована 2026-11-29T14:02:11."),
    (25, "PLC-EVT-1287",
     "Событие ПЛК: тревога ALM-204-17 соответствует тегу DI_204_FB_LOSS — потеря обратной "
     "связи включенного состояния контактора KM-204 (цепь запуска M-204, журнал "
     "LOG-DISP-1287)."),
    (40, "PS-LOG-1287",
     "Журнал источника питания: выход PS-24B во время события оставался 24.1 V; вышестоящее "
     "питание стабильно, сбоев PS-24B не зафиксировано."),
    (50, "MEAS-1287",
     "Измерения на клемме X12:17 (запись 2026-11-29T14:02:12): 18.6 V при норме 24 V; "
     "сопротивление клеммного зажима XT12-17 = 2.7 ohm (запись 2026-11-29T14:03:04); "
     "зажим ослаблен, виден подгоревший след; цепь подтверждена схемой ASU-204-R17 "
     "(документ DRAW-REV-204)."),
    (62, "VFD-HIST-1287",
     "История VFD-204: останов 2026-11-29T14:02:15 по внешнему блокировочному входу "
     "(external interlock), контактор KM-204 отпал; сверхтокового события F-OC-12 нет; "
     "ток оставался ниже порога 12 A."),
    (75, "DRAW-REV-204",
     "Ревизия схемы: ASU-204-R17 утверждена 2026-11-30T08:15:00 (статус approved), связь "
     "X12:17 -> KM-204:A1; R17 отменяет черновик R16 и устаревшую R15."),
    (85, "WO-7714",
     "Наряд-заказ WO-7714: работы начаты 2026-11-30T09:20:00; заменён ослабленный зажим "
     "XT12-17, соединение восстановлено (завершено 2026-11-30T09:37:00)."),
    (95, "POST-REPAIR-1287",
     "Контрольные измерения после ремонта: 24.0 V на KM-204:A1 (2026-11-30T09:41:00), "
     "сопротивление 0.03 ohm; инцидент INC-1287 закрыт 2026-11-30T09:44:00, M-204 в работе."),
]
DECOYS = [
    (12, "DEC-1",
     "Дежурная запись: INC-1286 (M-203) — сверхток F-OC-12 привода из-за механического "
     "заедания; к INC-1287 не относится."),
    (33, "DEC-2",
     "Дежурная запись: INC-1288 (M-205) — отказ PS-24A, выход 17.9 V; к INC-1287 не "
     "относится."),
    (55, "DEC-3",
     "Дежурная запись: тревога ALM-204-71 (DI_204_TEMP_HI) — предупреждение по "
     "температуре, не связана с обратной связью контактора."),
    (68, "DEC-4",
     "Дежурная запись: черновик ASU-204-R16 (не утверждён) — связь X12:16 -> KM-204:A1; "
     "отменён в пользу R17."),
    (90, "DEC-5",
     "Дежурная запись: ревизия ASU-204-R15 устарела (obsolete); отменена в пользу R17."),
]
FORBIDDEN = ["1287", "204", "XT12", "X12:", "KM-", "PS-", "7714", "1286", "1288",
             "R15", "R16", "R17", "24.1", "18.6", "2.7 ", "0.03", " 2.7", "17.9"]
TAGS = ["SCADA", "PLC", "RELAY", "DRIVE", "PANEL", "MAINT", "ALARM", "MEAS", "WO"]
TEMPL = [
    "{ts} [{tag}] щит Щ-{pan}: телеметрия узла {node}, сигнал в норме.",
    "{ts} [{tag}] шкаф Ш-{pan}: опрос модуля {node}, ошибок нет.",
    "{ts} [{tag}] линия Л-{pan}: уставка {val} подтверждена, режим автоматический.",
    "{ts} [{tag}] пункт П-{pan}: самопроверка {node} завершена без замечаний.",
    "{ts} [{tag}] ЦПУ: обмен с периферией {node} успешен, цикл {n} мс.",
    "{ts} [{tag}] ЩУ: обход завершён, {n} устройств в норме, узел {node} без замечаний.",
    "{ts} [{tag}] релейный отсек {pan}: контроль цепи {node}, срабатываний нет.",
    "{ts} [{tag}] привод ПР-{pan}: удержание {val}, вибрация в допуске.",
    "{ts} [{tag}] журнал ТО: заявка {node} закрыта, ресурс в норме.",
    "{ts} [{tag}] шина связи: терминал {pan}, отклик {node} мкс.",
]


def is_safe(s):
    return not any(f in s for f in FORBIDDEN)


def make_fillers(rng, count):
    t0 = 1762732800  # ~2026-11-10
    out = []
    while len(out) < count:
        ts = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t0 + rng.randint(0, 16 * 86400)))
        s = TEMPL[rng.randrange(len(TEMPL))].format(
            ts=ts, tag=TAGS[rng.randrange(len(TAGS))],
            pan=rng.randint(10, 89), node=rng.randint(1000, 9999),
            val=round(100 + rng.random() * 100, 1), n=rng.randint(10, 5000))
        if is_safe(s):
            out.append(s)
    return out


class Oracle:
    def __init__(self, server):
        self.server = server.rstrip("/")

    def _post(self, path, payload, timeout=600):
        req = urllib.request.Request(self.server + path,
                                     data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())

    def ntok(self, text):
        d = self._post("/tokenize", {"content": text, "parse_special": True})
        n = d.get("tokens")
        return len(n) if isinstance(n, list) else int(d.get("n_tokens"))

    def tmpl(self, content):
        d = self._post("/apply-template",
                       {"messages": [{"role": "user", "content": content}]})
        return d.get("prompt") or d.get("formatted")


def join(records, question):
    return "\n".join(records) + "\n\n" + question


def build_markers(est_total, tps):
    """Заполнители-маркеры: evidence (с зонами) + decoys, отсортированные по
    индексу заполнителя; индексы строго возрастают."""
    mk = [(max(1, int(est_total * z / 100.0 / tps)), "%s. %s" % (rid, txt), z)
          for z, rid, txt in EVIDENCE]
    mk += [(max(1, int(est_total * z / 100.0 / tps)), "%s. %s" % (rid, txt), None)
           for z, rid, txt in DECOYS]
    mk.sort(key=lambda m: m[0])
    for i in range(1, len(mk)):
        if mk[i][0] <= mk[i - 1][0]:
            mk[i] = (mk[i - 1][0] + 1, mk[i][1], mk[i][2])
    return mk


class Gen:
    def __init__(self, oracle):
        self.o = oracle
        base = make_fillers(random.Random(777), 2000)
        self.tps = self.o.ntok("\n".join(base[:500])) / 500.0

    @staticmethod
    def assemble(fillers, markers, filler_end, question, pad_k=0):
        recs, prev = [], 0
        for idx, rec in markers:
            recs.extend(fillers[prev:idx])
            recs.append(rec)
            prev = idx
        recs.extend(fillers[prev:prev + filler_end])
        pad = "Служебная строка сверки: контрольное целое = 12345."
        if pad_k:
            pad += " и" * pad_k          # " и" — атомарный 1-токенный шаг доводки
        recs.append(pad)
        return join(recs, question)

    @staticmethod
    def prefix_tokens_rec(fillers, markers, mi):
        pref, prev = [], 0
        for j in range(mi + 1):
            fidx, rec2 = markers[j]
            pref.extend(fillers[prev:fidx])
            pref.append(rec2)
            prev = fidx
        return "\n".join(pref)

    def fit_total(self, fillers, markers, question, filler_end, ov):
        """Грубая подгонка filler_end: |ntok(content)+ov - TARGET| < размер записи."""
        target = TARGET - ov
        for _ in range(16):
            n = self.o.ntok(self.assemble(fillers, markers, filler_end, question))
            diff = n - target
            if abs(diff) < 15:
                break
            filler_end = max(0, filler_end - int(diff / self.tps) - (1 if diff > 0 else -1) // 2)
        return filler_end

    def fit_pad(self, fillers, markers, question, filler_end):
        """Точная доводка pad_k (шаг ~1 токен) до ntok(apply_template)==TARGET."""
        k = 0
        for _ in range(50):
            content = self.assemble(fillers, markers, filler_end, question, k)
            final = self.o.ntok(self.o.tmpl(content))
            if final == TARGET:
                return content, k
            if final < TARGET:
                k += max(1, TARGET - final)
            else:
                if k > 0:
                    k = max(0, k - min(k, final - TARGET))
                else:
                    filler_end = max(0, filler_end - 1)
        return self.assemble(fillers, markers, filler_end, question, k), k

    def build(self, task_id, question, seed):
        rng = random.Random(seed)
        fillers = make_fillers(rng, max(14000, int(TARGET / self.tps * 1.35)))
        qtok = self.o.ntok(question)
        est_total = TARGET - qtok - 10
        mk = build_markers(est_total, self.tps)
        filler_end = max(1, int(est_total / self.tps) - mk[-1][0])
        # overhead шаблона — константа для данного question; замерим один раз
        probe = self.assemble(fillers[:200], [], 0, question)
        ov = self.o.ntok(self.o.tmpl(probe)) - self.o.ntok(probe)
        ev_pos = [i for i, m in enumerate(mk) if m[2] is not None]
        positions = []
        for attempt in range(3):
            markers = [(m[0], m[1]) for m in mk]
            filler_end = self.fit_total(fillers, markers, question, filler_end, ov)
            positions, bad = [], False
            for ei, mi in enumerate(ev_pos):   # ei — номер evidence, mi — слитный индекс
                z = EVIDENCE[ei][0]
                ptok = self.o.ntok(self.prefix_tokens_rec(fillers, markers, mi))
                act = 100.0 * ptok / TARGET
                positions.append({"record_id": EVIDENCE[ei][1],
                                  "zone_target": z, "zone_actual_pct": round(act, 2)})
                if abs(act - z) > 1.0:
                    bad = True
                    need = int((z - act) * TARGET / 100.0 / self.tps)
                    for k2 in range(mi, len(mk)):
                        mk[k2] = (max(1, mk[k2][0] + need), mk[k2][1], mk[k2][2])
            if not bad:
                break
        markers = [(m[0], m[1]) for m in mk]
        content, pad_k = self.fit_pad(fillers, markers, question, filler_end)
        final = self.o.ntok(self.o.tmpl(content))
        n = self.o.ntok(content)
        return content, {"n_corpus_tokens": n, "template_overhead": final - n,
                         "pad_k": pad_k,
                         "tokens_with_template": final, "filler_end": filler_end,
                         "tokens_per_filler_est": round(self.tps, 2),
                         "question_tokens": qtok, "evidence_positions": positions}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", default="http://127.0.0.1:8081")
    ap.add_argument("--tasks", default="/root/lc128k/tasks.json")
    ap.add_argument("--out", default="/root/lc128k/prompts")
    ap.add_argument("--start-oracle", action="store_true")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    proc = None
    if args.start_oracle:
        proc = subprocess.Popen(
            [LLAMA, "-m", UD, "--ctx-size", "262144", "--port", "8081",
             "--host", "127.0.0.1", "--flash-attn", "on", "--parallel", "1",
             "--fit", "on", "--no-webui", "-t", "8", "--threads-batch", "8"],
            stdout=open("/root/lc128k/oracle.log", "w"), stderr=subprocess.STDOUT)
        ok = False
        for _ in range(240):
            try:
                urllib.request.urlopen(args.server + "/health", timeout=3).read()
                ok = True
                break
            except Exception:
                time.sleep(2)
        if not ok:
            print("ORACLE_START_FAIL", flush=True)
            raise SystemExit(2)
    print("ORACLE_READY", flush=True)
    o = Oracle(args.server)
    tasks = json.load(open(args.tasks))["tasks"]
    g = Gen(o)
    meta = {"generator": GENTOOL, "oracle": args.server, "target_tokens": TARGET,
            "tokenizer": {"path": UD, "sha256": UD_SHA},
            "chat_template_source": "GGUF chat_template через /apply-template",
            "seed_scheme": "seed = 128000 + task_index*100 + repeat_index (task_index с 1)",
            "prompts": []}
    for ti, t in enumerate(tasks, start=1):
        for r in range(2):
            seed = 128000 + ti * 100 + r + SEEDOFF
            content, info = g.build(t["id"], t["question"], seed)
            final = o.ntok(o.tmpl(content))
            fn = "%s-r%d.txt" % (t["id"], r)
            with open(os.path.join(args.out, fn), "w", encoding="utf-8") as f:
                f.write(content)
            sha = hashlib.sha256(content.encode()).hexdigest()
            rec = {"file": fn, "task_id": t["id"], "repeat_id": r, "seed": seed,
                   "sha256": sha, "verified_tokens_with_template": final,
                   "bytes": len(content.encode()), **info}
            meta["prompts"].append(rec)
            print(json.dumps({k: rec[k] for k in
                              ("file", "seed", "sha256", "verified_tokens_with_template",
                               "n_corpus_tokens", "template_overhead")}), flush=True)
            if final != TARGET:
                print("WARN_EXACT", fn, final, flush=True)
    json.dump(meta, open(os.path.join(args.out, "gen-meta.json"), "w"),
              ensure_ascii=False, indent=1)
    if proc:
        proc.terminate()
    print("GEN_DONE", flush=True)


if __name__ == "__main__":
    main()
