#!/usr/bin/env python3
"""run_golden.py — профиль GOLDEN для одной конфигурации (GPU LAB, этап 3) на блоках контрольного harness.

Части (--parts), каждая может быть отключена:
- matrix   — то же, что run_variant.py: холодная загрузка, первый запрос и N действительных тёплых независимых
             повторов на каждое окно (32k / 64k / 128k / 253k; 253k — вход на границе native-окна 262144).
             run_matrix.py не меняется, добавлено окно 64k (исходная фикстура heldout есть у всех четырёх окон;
             если у какого-то окна её нет — первый запрос после загрузки берёт последний вариант, и он же не
             выдаётся за тёплый повтор);
- prefix   — тем же сервером (один запрос): на каждое окно — новый запрос (база), сразу повтор того же промпта
             (кэш разговора) и продолжение диалога (вопрос по предыдущему ответу): фактически переиспользованные
             токены, TTFT, восстановление ответа;
- matched  — тем же сервером: вывод фиксированного содержания без рассуждения (одинаков в любых прогонах) —
             скорость decode без разброса длины рассуждения; два сценария: matched (числа: запрос на русском,
             вывод цифрами — верхняя оценка decode) и matched-ru (связный русский текст: decode на кириллице —
             нагрузка лаборатории; сценарий для проверки черновика и его словаря);
- parallel — свой сервер на каждое число одновременных запросов (2, 3, 4; максимум по программе 4): разные
             фикстуры одного окна стартуют вместе; по-запросные TTFT / полное время / timings из финального куска
             потока, суммарная скорость пакета, ожидание вне prefill движка (TTFT минус prompt_ms), ошибки (OOM)
             и сколько слотов дал движок.

    taskset -c 52 python3 run_golden.py <профиль.json> <каталог_результатов> <режим> <каталог_вариантов> [повторов=5]
        [--cases=32k,64k,128k,253k] [--parts=matrix,prefix,matched,parallel] [--parallel=2,3,4] [--parallel-reps=2]
        [--prefix-reps=2] [--matched-reps=3] [--cool-max-s=900] [--top-up=3] [--pl=1:300,5:320,6:320]

Профиль — файл варианта run_variant.py (args / env / config / engine; "factors": "auto"). Каталог результатов
не перезаписывается. Матрица идёт целиком через run_variant.py → run_matrix.py; остальные части — сеансы из тех
же блоков (профиль, телеметрия, защита 68 °C, охлаждение, останов движка) с parallel=N. Итог каждой части —
её session.json, общая сводка — <каталог>/golden-summary.json.
"""
import contextlib
import fcntl
import hashlib
import json
import math
import re
import signal
import statistics
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))      # -I: каталог harness не в пути
import run_matrix as rm                                          # noqa: E402
import run_variant as rv                                         # noqa: E402

CASES = ('32k', '64k', '128k', '253k')
WINDOW = {'32k': 32768, '64k': 65536, '128k': 131072, '253k': 262144}     # 253k — вход на границе native-окна 262144
PARTS = ('matrix', 'prefix', 'matched', 'parallel')
PARALLEL_MAX = 4                     # максимум по программе (не 8)
MATCHED_PROMPT = 'Выведи подряд натуральные числа от 1 до 200 через запятую, без пояснений и другого текста.'
MATCHED_CAP = 1024
MATCHED_PROMPT_RU = ('Напиши связный текст на русском языке объёмом 700–800 слов о том, как устроена видеокарта: '
                     'из каких частей она состоит и зачем нужна каждая. Без списков, заголовков и таблиц, сплошными абзацами.')
MATCHED_RU_CAP = 1536                # 700–800 слов по-русски ≈ 1200–1500 токенов: вывод не должен упереться в лимит
DIALOGUE_CAP = 1024                  # на границе native-окна после промпта и ответа остаётся меньше 2048 токенов
FOLLOW_UP = 'Не перечитывая архив заново, выведи точно такой же JSON, что в твоём предыдущем ответе, без пояснений.'
FLAG = re.compile(r'(?:(?<=\s)|^)--[A-Za-z][\w-]*')      # флаг командной строки движка
NOTE = re.compile(r'batch_slots|--batch|\bslots?\b|drafting:|parallel|kv-resident|KV streaming|conversation cache')
BASE_PROFILE, BASE_WRITE = rm.make_profile, rm.write_json      # без подмен: их оборачивает каждая часть
BASE_ENGINE = (rm.CONFIG, rm.CONTROL, rm.HASH)                  # до подмены install_engine (матрица подменяет и удаляет временный config)


def parse_args(argv):
    """Позиционные: профиль, каталог, режим, варианты, [повторов]; именованные — см. docstring."""
    positional, opts = [], {'reps': 5, 'cases': CASES, 'parts': PARTS, 'parallel': (2, 3, 4), 'parallel_reps': 2,
                            'prefix_reps': 2, 'matched_reps': 3, 'cool_max_s': rm.COOL_MAX_S, 'top_up': 3, 'pl': {}}
    for a in argv:
        if not a.startswith('--'):
            positional.append(a)
            continue
        key, _, value = a[2:].partition('=')
        key = key.replace('-', '_')
        if not value:
            raise SystemExit(f'option {a} needs a value')
        if key == 'pl':
            opts['pl'] = {int(x.split(':')[0]): float(x.split(':')[1]) for x in value.split(',')}
        elif key in ('cases', 'parts'):
            opts[key] = tuple(value.split(','))
        elif key == 'parallel':
            opts[key] = tuple(int(x) for x in value.split(','))
        elif key == 'cool_max_s':
            opts[key] = float(value)
        elif key in ('reps', 'parallel_reps', 'prefix_reps', 'matched_reps', 'top_up'):
            opts[key] = int(value)
        else:
            raise SystemExit(f'unknown option {a}')
    if not 4 <= len(positional) <= 5:
        raise SystemExit(__doc__)
    if len(positional) == 5:
        opts['reps'] = int(positional[4])
    bad = [c for c in opts['cases'] if c not in CASES]
    if bad:
        raise SystemExit(f'unknown cases {bad}')
    bad = [p for p in opts['parts'] if p not in PARTS]
    if bad:
        raise SystemExit(f'unknown parts {bad}; known: {PARTS}')
    bad = [n for n in opts['parallel'] if not 2 <= n <= PARALLEL_MAX]
    if bad or ('parallel' in opts['parts'] and not opts['parallel']):
        raise SystemExit(f'parallel must list 2..{PARALLEL_MAX} (maximum {PARALLEL_MAX}, not 8): {opts["parallel"]}')
    if (min(opts['reps'], opts['parallel_reps'], opts['prefix_reps'], opts['matched_reps']) < 1 or opts['top_up'] < 0
            or opts['cool_max_s'] <= 0):
        raise SystemExit('bad reps / top-up / cool-max-s')
    return positional, opts


def first_variant(case):
    """Последний по нумерации вариант окна — «исходная фикстура» первого запроса, если в heldout её нет;
    None — если исходная фикстура есть или вариантов нет."""
    if (rm.FIXTURES / f'prompt-{case}.txt').exists():
        return None
    reps = [int(m.group(1)) for p in rm.VARIANTS.glob(f'prompt-{case}-v*.txt')
            for m in [re.fullmatch(rf'prompt-{re.escape(case)}-v(\d+)\.txt', p.name)] if m]
    return max(reps) if reps else None


def golden_tasks(original_load, original_exists):
    """load_task / variant_exists с правкой для окон без исходной фикстуры: запрос 0 — последний вариант, и он же
    больше не выдаётся как тёплый повтор (иначе повторил бы уже прочитанный промпт)."""
    def load_task(case, rep):
        first = first_variant(case)
        return original_load(case, first) if rep == 0 and first is not None else original_load(case, rep)
    def variant_exists(case, rep):
        return rep != first_variant(case) and original_exists(case, rep)
    return load_task, variant_exists


def ask_request(port, messages, cap, thinking, timeout=900):
    """Один потоковый запрос chat.completions → (строка результата, текст). timings — из финального куска потока:
    он свой у каждого запроса, поэтому годится и при одновременных (в run_matrix.ask — последний закончившийся)."""
    payload = dict(messages=messages, max_tokens=cap, temperature=0, stream=True,
                   stream_options={'include_usage': True},
                   chat_template_kwargs={'enable_thinking': thinking,
                                         'reasoning_effort': 'xhigh' if thinking else 'none'})
    req = urllib.request.Request(f'http://127.0.0.1:{port}/v1/chat/completions', json.dumps(payload).encode(),
                                 {'Content-Type': 'application/json'})
    started, wall_start = time.monotonic(), time.time()
    first = visible = None
    usage, timings, finish, text, done, hidden = {}, None, None, '', False, 0
    with urllib.request.urlopen(req, timeout=timeout) as response:
        for line in response:
            if line.strip() == b'data: [DONE]':
                done = True
                break
            if not line.startswith(b'data: '):
                continue
            item = json.loads(line[6:])
            if item.get('error'):
                raise RuntimeError(str(item['error']))
            usage = item.get('usage') or usage
            timings = item.get('timings') or timings
            for choice in item.get('choices', []):
                delta = choice.get('delta', {})
                thought = delta.get('reasoning') or delta.get('reasoning_content') or ''
                content = delta.get('content') or ''
                if first is None and (thought or content):
                    first = time.monotonic()
                if visible is None and content:
                    visible = time.monotonic()
                hidden += len(thought)
                text += content
                finish = choice.get('finish_reason') or finish
    ended, wall_end = time.monotonic(), time.time()
    if not done or not finish or not usage:
        raise RuntimeError('incomplete API stream')
    reasoning = (usage.get('completion_tokens_details') or {}).get('reasoning_tokens')
    tokens = usage.get('completion_tokens')
    return dict(usage=usage, finish=finish,
                ttft=round(first - started, 3) if first else None,
                visible_s=round(visible - started, 3) if visible else None,
                total_s=round(ended - started, 3), reasoning_chars=hidden,
                reasoning_tokens=reasoning, visible_tokens=tokens - reasoning if reasoning is not None else None,
                timings=timings, answer_sha256=rm.sha(text),
                t_start=round(started - rm.T0, 3), t_first=round(first - rm.T0, 3) if first else None,
                t_end=round(ended - rm.T0, 3), wall_start=round(wall_start, 3), wall_end=round(wall_end, 3)), text


def dist(values, digits=3):
    """Распределение значений (None пропускаются): n, p50, min, max, mean, p95 (ближайший ранг); пусто — None."""
    v = sorted(x for x in values if x is not None)
    if not v:
        return None
    return {'n': len(v), 'p50': round(statistics.median(v), digits), 'min': round(v[0], digits),
            'max': round(v[-1], digits), 'mean': round(statistics.mean(v), digits),
            'p95': round(v[math.ceil(0.95 * len(v)) - 1], digits)}


def engine_flags(line):
    """Флаги командной строки из строки «engine started: …» журнала движка — как движок запущен на самом деле
    (Control добавляет свои, например --batch N, и меняет значения под память карты). Флаг без значения — True."""
    marks = list(FLAG.finditer(line))
    out = {}
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(line)
        value = line[m.end():end].strip()
        out[m.group(0)] = value or True
    return out


def flag_changes(args, line):
    """Расхождения фактической командной строки движка со списком аргументов config.json."""
    want, got = engine_flags(' '.join(str(a) for a in args)), engine_flags(line)
    return [{'flag': k, 'config': want.get(k), 'engine': got.get(k)}
            for k in sorted(set(want) | set(got)) if want.get(k) != got.get(k)]


def started_line(directory):
    """Фактическая командная строка движка — из строки «engine started:» его журнала."""
    path = directory / 'engine.log'
    if not path.exists():
        return None
    with path.open('rb') as f:
        head = f.read(65536).decode('utf-8', 'replace')
    for line in head.splitlines():
        if 'engine started: ' in line:
            return line.split('engine started: ', 1)[1]
    return None


def session_notes(directory):
    """Строки журналов о слотах и черновике: сколько слотов дал движок, что поменял Control при parallel >= 2."""
    out = {}
    for name in ('server.log', 'engine.log'):
        path = directory / name
        if path.exists():
            out[name] = [line[:300] for line in path.read_text(encoding='utf-8', errors='replace').splitlines()
                         if NOTE.search(line)][:60]
    return out


def page_cache_state(meminfo=Path('/proc/meminfo'), stat=Path('/sys/fs/cgroup/memory.stat')):
    """Состояние страничного кэша перед холодным стартом. 05.12 (этап 2): скорость загрузки одних и тех же весов
    (1,5–4,7 ГиБ/с) зависит от того, остались ли страницы файла весов в кэше — за прогон движок наращивает
    анонимную память (кэш диалогов), и ядро вытесняет файл из кэша; недостающее читается с диска."""
    out = {'meminfo': {}, 'cgroup': {}}
    try:
        for line in meminfo.read_text().splitlines():
            key, _, value = line.partition(':')
            if key in ('MemTotal', 'MemFree', 'MemAvailable', 'Cached', 'Dirty'):
                out['meminfo'][key.lower() + '_mib'] = round(int(value.split()[0]) / 1024)
    except (OSError, ValueError, IndexError):
        out['meminfo'] = {'error': 'meminfo unavailable'}
    try:
        for line in stat.read_text().splitlines():
            key, _, value = line.partition(' ')
            if key in ('anon', 'file', 'inactive_file', 'active_file'):
                out['cgroup'][key + '_mib'] = round(int(value) / 2 ** 20)
    except (OSError, ValueError):
        out['cgroup'] = {'error': 'memory.stat unavailable'}
    return out


def server_start_parallel(mode, directory, config, n):
    """Запуск Control, как run_matrix.server_start, но с --parallel n (n запросов декодируют вместе)."""
    call = ['systemd-run', '--unit=' + rm.unit(mode), '--collect',
            '-p', 'User=strata', '-p', 'Group=strata', '-p', 'LimitMEMLOCK=infinity',
            '-p', 'RuntimeMaxSec=43200', '-p', 'TimeoutStopSec=6',
            '-p', 'WorkingDirectory=' + str(rm.CONTROL),
            '-p', 'StandardOutput=append:' + str(directory / 'server.log'),
            '-p', 'StandardError=append:' + str(directory / 'server.log'),
            '-E', 'HOME=/opt/strata-0221', '-E', 'CUDA_DEVICE_ORDER=PCI_BUS_ID',
            str(rm.CONTROL / 'python/bin/python3.12'), '-m', 'serve.server', '--engine', 'strata',
            '--config', str(config), '--tokenizer', rm.TOKENIZER, '--host', '127.0.0.1',
            '--port', str(rm.PORT[mode]), '--parallel', str(n), '--lazy', '--offline', '--no-fit-max-tokens']
    subprocess.run(call, check=True, timeout=12)


def profile_with_parallel(make_profile, n):
    """make_profile (уже с подменой варианта) + parallel=n в config.json режима."""
    def make(mode, s):
        directory, file = make_profile(mode, s)
        cfg = json.loads(file.read_text())
        cfg['parallel'] = n
        file.write_text(json.dumps(cfg, ensure_ascii=False, indent=2))   # тот же файл: владелец и права сохраняются
        return directory, file
    return make


def batch_variants(n, rep):
    """Номера фикстур пакета: n разных вариантов, со сдвигом на n в каждом повторе."""
    return [(rep - 1) * n + i + 1 for i in range(n)]


class Session:
    """Один запущенный сервер профиля: запросы, телеметрия, охлаждение и запись строк — для частей после матрицы."""

    def __init__(self, label, directory, port, parallel, uuids, pool, monitor, index_to_uuid, cool_max_s):
        self.label, self.directory, self.port, self.parallel = label, directory, port, parallel
        self.uuids, self.pool, self.monitor, self.index_to_uuid = uuids, pool, monitor, index_to_uuid
        self.cool_max_s = cool_max_s
        self.measure, self.batches, self.offset = directory / 'measure.jsonl', directory / 'batches.jsonl', 0

    def cooldown(self):
        return rm.cooldown(self.monitor, self.uuids, rm.COOL_C, self.cool_max_s)

    def engine(self):
        """Новые строки журнала движка с прошлого запроса; подозрительные — останов сеанса."""
        engine, self.offset = rm.engine_delta(self.directory / 'engine.log', self.offset)
        if engine['suspicious']:
            raise RuntimeError('suspicious engine log: ' + engine['suspicious'][0])
        if self.monitor.guard:
            raise RuntimeError('guard: ' + self.monitor.guard)
        return engine

    def windows(self, row):
        if row['t_first'] is not None:
            row['prefill_phase'] = rm.window_stats(self.monitor, row['t_start'], row['t_first'], self.uuids, self.pool)
            row['decode_phase'] = rm.window_stats(self.monitor, row['t_first'], row['t_end'], self.uuids, self.pool)
        row['whole'] = rm.window_stats(self.monitor, row['t_start'], row['t_end'], self.uuids, self.pool)

    def build(self, row, reply, engine, cool, case, rep, scenario, prompt, cap, thinking, quality, seed=None,
              reuse_expected=False, restored_of=None):
        """Достраивает строку запроса до вида строк матрицы и записывает её."""
        inp = row['usage'].get('prompt_tokens', 0)
        reuse = {'cached_tokens': (row['usage'].get('prompt_tokens_details') or {}).get('cached_tokens'),
                 'cache_n': (row['timings'] or {}).get('cache_n')}
        if engine.get('prompt'):                                    # строка движка известна только у последовательного запроса
            reuse['engine_reused'] = engine['prompt'].get('reused')
        zero = all(v == 0 for v in reuse.values())
        inp_ok = bool(inp and inp + cap <= rm.CONTEXT)
        reasoning_ok = row['reasoning_chars'] > 0 or not thinking       # без рассуждения (matched) — не проверяется
        self.windows(row)
        # повтор и продолжение диалога должны переиспользовать контекст: ноль переиспользования — находка, а не брак строки
        good, reasons = rm.validity(quality, inp_ok, reasoning_ok, True if reuse_expected else zero, cool,
                                    row['whole'].get('coverage_pct'))
        row.update(case=case, rep=rep, scenario=scenario, variant_seed=seed, prompt_sha256=rm.sha(prompt),
                   quality_pass=quality, input_window_ok=inp_ok, reasoning_present=row['reasoning_chars'] > 0,
                   reasoning_effort_requested='xhigh' if thinking else 'none', reuse_zero=zero, reuse=reuse,
                   reuse_expected=reuse_expected, valid=good, invalid_reasons=reasons, cooldown=cool, engine=engine,
                   reply=reply)
        if restored_of is not None:
            row['answer_restored'] = row['answer_sha256'] == restored_of
        row['pcie_traffic'] = rm.dmon_traffic(self.directory / 'dmon.txt', self.uuids, self.index_to_uuid, row)
        rm.record(self.measure, row)
        t = row['timings'] or {}
        print(f'RESULT {self.label} {scenario} {case} r{rep} valid={good} reasons={reasons} quality={quality} prompt={inp} '
              f'cached={reuse["cached_tokens"]} prefill={t.get("prompt_per_second")} decode={t.get("predicted_per_second")} '
              f'ttft={row.get("ttft")} total={row.get("total_s")}', flush=True)
        return row

    def one(self, scenario, case, rep, messages, prompt, cap, thinking, cool, expected=None, seed=None, check=None,
            reuse_expected=False, restored_of=None):
        """Последовательный запрос: строки журнала движка с прошлого запроса — его."""
        row, reply = ask_request(self.port, messages, cap, thinking)
        engine = self.engine()
        quality = (check(reply, row) if check
                   else bool(expected is not None and rm.parse_reply(reply) == expected and row['finish'] == 'stop'))
        return self.build(row, reply, engine, cool, case, rep, scenario, prompt, cap, thinking, quality, seed,
                          reuse_expected, restored_of), reply

    def batch(self, case, rep, tasks, cool):
        """tasks = [(номер варианта, промпт, expected, seed)] — все запросы стартуют одновременно.
        Возвращает (строки запросов, строка пакета). Ошибка запроса (OOM, отказ) — строка с error, недействительная."""
        results = [None] * len(tasks)
        gate = threading.Barrier(len(tasks))

        def one(i):
            gate.wait()
            try:
                results[i] = ask_request(self.port, [dict(role='user', content=tasks[i][1])], rm.OUT_CAP, True)
            except Exception as exc:                               # noqa: BLE001 - отказ запроса записывается, пакет идёт дальше
                results[i] = ({'error': repr(exc)[:300]}, '')
        threads = [threading.Thread(target=one, args=(i,)) for i in range(len(tasks))]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        engine = self.engine()
        rows = []
        for i, (v, prompt, expected, seed) in enumerate(tasks):
            row, reply = results[i]
            if 'error' in row:
                row.update(case=case, rep=rep, scenario='parallel', slot=i, variant=v, prompt_sha256=rm.sha(prompt),
                           valid=False, invalid_reasons=['error'], cooldown=cool)
                rm.record(self.measure, row)
            else:
                row.update(slot=i, variant=v)
                # журнал движка относится ко всему пакету — строкам запросов достаются только подозрительные строки
                self.build(row, reply, dict(engine, prompt=None, hit_rate=None, kv_stream=None), cool, case, rep, 'parallel',
                           prompt, rm.OUT_CAP, True,
                           quality=bool(rm.parse_reply(reply) == expected and row['finish'] == 'stop'), seed=seed)
            rows.append(row)
        ok = [r for r in rows if 'error' not in r]
        t0, t1 = min((r['t_start'] for r in ok), default=None), max((r['t_end'] for r in ok), default=None)
        tokens = sum(r['usage']['completion_tokens'] for r in ok)
        wall = round(t1 - t0, 3) if ok else None
        batch = {'case': case, 'rep': rep, 'parallel': len(tasks), 'variants': [t[0] for t in tasks], 'label': self.label,
                 't_start': t0, 't_end': t1, 'wall_s': wall, 'output_tokens': tokens,
                 'prompt_tokens': sum(r['usage'].get('prompt_tokens', 0) for r in ok),
                 'aggregate_output_tok_s': round(tokens / (t1 - t0), 2) if ok and t1 > t0 else None,
                 'requests': len(rows), 'valid': sum(1 for r in rows if r.get('valid')), 'errors': len(rows) - len(ok),
                 'cooldown': cool, 'engine': engine,
                 'whole': rm.window_stats(self.monitor, t0, t1, self.uuids, self.pool) if ok else {}}
        rm.record(self.batches, batch)
        print(f'BATCH {self.label} {case} r{rep} requests={len(rows)} valid={batch["valid"]} errors={batch["errors"]} '
              f'wall={wall} aggregate={batch["aggregate_output_tok_s"]} tok/s', flush=True)
        return rows, batch


def scenario_prefix(ctx, opts):
    """База (новая фикстура) → сразу повтор того же промпта → продолжение диалога; по prefix-reps раз на окно."""
    for case in opts['cases']:
        for rep in range(1, opts['prefix_reps'] + 1):
            if not rm.variant_exists(case, rep):
                break
            prompt, expected, seed = rm.load_task(case, rep)
            user = dict(role='user', content=prompt)
            cool = ctx.cooldown()
            base, text = ctx.one('base', case, rep, [user], prompt, rm.OUT_CAP, True, cool, expected, seed)
            again, _ = ctx.one('repeat', case, rep, [user], prompt, rm.OUT_CAP, True, cool, expected, seed,
                               reuse_expected=True, restored_of=base['answer_sha256'])
            messages = [user, dict(role='assistant', content=text), dict(role='user', content=FOLLOW_UP)]
            ctx.one('dialogue', case, rep, messages, FOLLOW_UP, DIALOGUE_CAP, True, cool, expected, seed,
                    reuse_expected=True, restored_of=base['answer_sha256'])
    return {}


def ru_prose_ok(reply, row):
    """Связный русский текст: не меньше 400 слов с кириллицей и вывод не оборван лимитом."""
    return len(re.findall(r'[А-Яа-яЁё]{2,}', reply)) >= 400 and row['finish'] == 'stop'


def scenario_matched(ctx, opts):
    """Вывод фиксированного содержания без рассуждения: decode без разброса длины рассуждения. Промпт во всех
    повторах один и тот же, поэтому переиспользование его (короткого) префикса ожидаемо и на decode не влияет.
    matched — числа (выше оценка decode), matched-ru — связный русский текст (decode на кириллице)."""
    messages = [dict(role='user', content=MATCHED_PROMPT)]
    shas = []
    for rep in range(1, opts['matched_reps'] + 1):
        row, _ = ctx.one('matched', 'matched', rep, messages, MATCHED_PROMPT, MATCHED_CAP, False, ctx.cooldown(),
                         check=lambda reply, r: reply.strip().startswith('1, 2, 3') and r['finish'] == 'stop',
                         reuse_expected=True)
        shas.append(row['answer_sha256'])
    messages = [dict(role='user', content=MATCHED_PROMPT_RU)]
    ru = []
    for rep in range(1, opts['matched_reps'] + 1):
        row, _ = ctx.one('matched-ru', 'matched-ru', rep, messages, MATCHED_PROMPT_RU, MATCHED_RU_CAP, False,
                         ctx.cooldown(), check=ru_prose_ok, reuse_expected=True)
        ru.append(row['answer_sha256'])
    return {'matched_answers': len(set(shas)), 'matched_reps': len(shas),
            'matched_ru_answers': len(set(ru)), 'matched_ru_reps': len(ru)}


def scenario_parallel(ctx, opts):
    """На каждое окно — по parallel-reps пакета из N разных фикстур, стартующих вместе."""
    for case in opts['cases']:
        for rep in range(1, opts['parallel_reps'] + 1):
            numbers = batch_variants(ctx.parallel, rep)
            if not all(rm.variant_exists(case, v) for v in numbers):
                print(f'SKIP {ctx.label} {case} r{rep}: no fixtures v{numbers}', flush=True)
                continue
            tasks = [(v,) + tuple(rm.load_task(case, v)) for v in numbers]
            ctx.batch(case, rep, tasks, ctx.cooldown())
    return {}


def extra_session(mode, opts, name, parallel, scenarios):
    """Сеанс части после матрицы: сервер профиля с parallel запросами одновременно, сценарии scenarios(ctx).
    Каталог — <каталог>/<режим>-<name>/<режим>; session.json — как у матрицы, плюс notes и фактическая командная строка."""
    present = set(rm.sample())
    missing = [s for s in rm.SLOTS[mode] if rm.UUID[s] not in present]
    if missing:
        return {'mode': mode, 'part': name, 'skipped': f'GPU not passed to CT128: slot(s) {missing}', 'complete': True}
    uuids = [rm.UUID[s] for s in rm.SLOTS[mode]]
    waited = rm.wait_free(uuids)
    if not waited['reached']:
        raise RuntimeError(f'{mode}: cards did not become free in {waited["timeout_s"]} s: {waited["final"]}')
    initial = rm.precondition(mode, present)
    rep_before = rm.replays()
    parent, rm.OUT = rm.OUT, rm.OUT / f'{mode}-{name}'
    rm.OUT.mkdir()
    try:
        make = rm.make_profile if parallel == 1 else profile_with_parallel(rm.make_profile, parallel)
        directory, config_path = make(mode, initial)
    finally:
        rm.OUT = parent
    cfg = json.loads(config_path.read_text())
    args = cfg['args']
    pool = [rm.cpus().index(int(c)) for c in args[args.index('--pool-cores') + 1].split(',')]
    stop_event = threading.Event()
    cache_before = page_cache_state()          # до старта движка: остался ли файл весов в страничном кэше
    rm.T0 = time.monotonic()
    if parallel == 1:
        rm.server_start(mode, directory, config_path)
    else:
        server_start_parallel(mode, directory, config_path, parallel)
    dmon_log = (directory / 'dmon.txt').open('w')
    dmon = subprocess.Popen(['taskset', '-c', '50', 'nvidia-smi', 'dmon', '-s', 'pucvmet', '-d', '1', '-o', 'DT'],
                            stdout=dmon_log, stderr=subprocess.STDOUT)
    monitor = rm.Monitor(directory, mode, present, stop_event)
    monitor.thread.start()
    label = f'{mode}-{name}'
    ctx = Session(label, directory, rm.PORT[mode], parallel, uuids, pool, monitor,
                  {initial[u]['index']: u for u in initial}, opts['cool_max_s'])
    session = {'mode': mode, 'part': name, 'parallel': parallel, 'slots': list(rm.SLOTS[mode]), 'uuids': uuids,
               'unit': rm.unit(mode), 'port': rm.PORT[mode],
               'started': datetime.now().astimezone().isoformat(), 'directory': str(directory), 'wait_free': waited,
               'power_limit_w': {str(rm.SLOT_OF[u]): float(initial[u]['limit_w']) for u in uuids},
               'visible_slots': sorted(rm.SLOT_OF[u] for u in present if u in rm.SLOT_OF),
               'sensors_unavailable': sorted(set(rm.SENSORS_UNAVAILABLE)),
               'kernel_log': 'NOT AVAILABLE (LXC: dmesg читается на HOST)',
               'kmd_version': rm.kmd_version(), 'engine_args': args, 'engine_env': cfg.get('env'),
               'limits': {'context_tokens': rm.CONTEXT, 'max_output_tokens': rm.OUT_CAP, 'thermal_stop_c': rm.STOP_C,
                          'cooldown_target_c': rm.COOL_C, 'cooldown_max_s': opts['cool_max_s'],
                          'coverage_min_pct': rm.COVERAGE_MIN},
               'replays_before': {u: rep_before.get(u) for u in uuids},
               'cold_start': {'page_cache_before': cache_before}, 'complete': False}
    try:
        for _ in range(240):
            try:
                rm.fetch(rm.PORT[mode], '/v1/models', 2)
                break
            except (OSError, ValueError):
                time.sleep(0.5)
        else:
            raise RuntimeError(f'{label}: no model API')
        session['cold_start']['api_up_s'] = round(time.monotonic() - rm.T0, 2)
        row, reply = ask_request(ctx.port, [dict(role='user', content='Reply exactly PONG.')], 32, False)
        row.update(case='warmup', rep=-1, scenario='warmup')
        rm.record(ctx.measure, row)
        if 'PONG' not in reply.upper():
            raise RuntimeError(f'{label}: warmup incorrect: {reply!r}')
        health = rm.fetch(ctx.port, '/health')
        (directory / 'health-after-load.json').write_text(json.dumps(health, ensure_ascii=False, indent=2))
        session['cold_start'].update(warmup_ttft_s=row['ttft'], warmup_total_s=row['total_s'],
                                     cold_start_s=round(row['t_end'], 2), health=health)
        load_lines, ctx.offset = rm.engine_delta(directory / 'engine.log', 0)
        session['engine_load_lines'] = [line for line in load_lines['lines'] if any(k in line for k in rm.LOAD_KEYS)]
        session['suspicious'] = load_lines['suspicious']
        print(f'{label} ready context={health.get("max_context")} cold_start={session["cold_start"]["cold_start_s"]} s', flush=True)
        if load_lines['suspicious']:
            raise RuntimeError('suspicious engine log: ' + load_lines['suspicious'][0])
        session['notes'] = scenarios(ctx)
        session['effective_argv'] = started_line(directory)
        session['engine_flag_changes'] = flag_changes(args, session['effective_argv'] or '')
        session['log_notes'] = session_notes(directory)
    except KeyboardInterrupt:
        session['error'] = session['interrupted'] = 'interrupted by signal'
        print(f'SESSION_INTERRUPTED {label}', flush=True)
    except Exception as exc:                                      # noqa: BLE001 - причина в session.json, как у матрицы
        session['error'] = repr(exc)
        print(f'SESSION_ERROR {label} {exc!r}', flush=True)
    finally:
        stop_event.set()
        monitor.thread.join(timeout=20)
        dmon.terminate()
        dmon.wait(timeout=10)
        dmon_log.close()
        session['engine_stop'] = rm.stop_unit(rm.unit(mode))
        if session['engine_stop'] == 'still_running':
            session['error'] = session.get('error') or f'engine unit {rm.unit(mode)} still running after SIGKILL'
        time.sleep(3)
        try:
            final = rm.sample()
            rep_after = rm.replays()
            session['after'] = {'gpu': {u: {'core_c': final[u]['core_c'], 'mem_used_mib': final[u]['mem_used_mib']}
                                        for u in uuids},
                                'replays': {u: rep_after.get(u) for u in uuids}, 'ram_avail_mib': rm.ram_mib()}
            session['replays_delta'] = rm.replay_delta(session['replays_before'], session['after']['replays'])
        except Exception as exc:                                  # noqa: BLE001
            session['after'] = {'error': repr(exc)}
        session['telemetry_errors'] = monitor.errors
        session['foreign_processes_other_gpus'] = monitor.foreign_other[:50]
        session['guard'] = monitor.guard
        session['finished'] = datetime.now().astimezone().isoformat()
        session['complete'] = 'error' not in session
    rm.write_json(directory / 'session.json', session)
    return session


@contextlib.contextmanager
def lab_lock():
    """Замок стенда и обработчики сигналов — как в run_matrix.main (матрица берёт замок сама)."""
    lock = open('/ct128-lab-20261203/gpu.lock', 'a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    legacy_lock = None
    if Path('/root/ab-20261124/autotune-ct128.lock').exists():
        legacy_lock = open('/root/ab-20261124/autotune-ct128.lock', 'a')
        for _ in range(60):
            try:
                fcntl.flock(legacy_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                time.sleep(1)
        else:
            raise SystemExit('legacy lab lock is held by another process')
    for name in ('SIGTERM', 'SIGHUP'):
        signal.signal(getattr(signal, name), lambda signum, frame: (_ for _ in ()).throw(KeyboardInterrupt(f'signal {signum}')))
    try:
        yield
    finally:
        lock.close()
        if legacy_lock is not None:
            legacy_lock.close()


def run_extra(mode, opts, name, parallel, scenarios):
    """Сеанс части после матрицы; сбой до его внутреннего try (предусловие, карты не освободились) — ошибка части."""
    try:
        return extra_session(mode, opts, name, parallel, scenarios)
    except Exception as exc:                                      # noqa: BLE001
        print(f'SESSION_ERROR {mode}-{name} {exc!r}', flush=True)
        return {'mode': mode, 'part': name, 'parallel': parallel, 'complete': False, 'error': repr(exc)}


def run_matrix_part(profile, out, mode, variants, opts):
    """Матрица — целиком через run_variant.py → run_matrix.py (замок, сигналы, телеметрия, защита — его)."""
    args = [profile, str(out), mode, str(variants), str(opts['reps']), f"--cases={','.join(opts['cases'])}",
            f"--cool-max-s={opts['cool_max_s']}", f"--top-up={opts['top_up']}"]
    if opts['pl']:
        args.append('--pl=' + ','.join(f'{s}:{w:g}' for s, w in opts['pl'].items()))
    rv.main(args)
    path = out / 'summary.json'
    if not path.exists():
        raise SystemExit('the matrix part left no summary.json')
    return json.loads(path.read_text(encoding='utf-8'))


# ---------- сводка

def read_rows(path):
    return [json.loads(x) for x in path.read_text(encoding='utf-8').splitlines() if x.strip()] if path.exists() else []


def valid(rows):
    return [r for r in rows if r.get('valid')]


def pick(rows, fn):
    return [v for v in (fn(r) for r in rows) if v is not None]


def peak(r, key):
    values = [g[key] for g in (r.get('whole') or {}).get('gpu', {}).values() if key in g]
    return max(values) if values else None


def energy(r):
    w = r.get('whole') or {}
    return sum(w['energy_j'].values()) if w.get('energy_j') else None


def per_1k(e, tokens):
    return [round(x / n * 1000, 1) for x, n in zip(e, tokens) if x is not None and n]


def request_stats(rows):
    """Распределения по действительным строкам запросов (матрица, base / repeat / dialogue, matched, parallel)."""
    if not rows:
        return {}
    t = lambda r: r['timings'] or {}                               # noqa: E731
    out = pick(rows, lambda r: r['usage']['completion_tokens'])
    e = [energy(r) for r in rows]
    return {'valid': len(rows),
            'prompt_tokens': dist(pick(rows, lambda r: r['usage']['prompt_tokens']), 0),
            'cached_tokens': dist(pick(rows, lambda r: (r.get('reuse') or {}).get('cached_tokens')), 0),
            'engine_reused': dist(pick(rows, lambda r: (r.get('reuse') or {}).get('engine_reused')), 0),
            'prefill_tok_s': dist(pick(rows, lambda r: t(r).get('prompt_per_second')), 1),
            'decode_tok_s': dist(pick(rows, lambda r: t(r).get('predicted_per_second')), 2),
            'ttft_s': dist(pick(rows, lambda r: r.get('ttft'))),
            'first_visible_s': dist(pick(rows, lambda r: r.get('visible_s'))),
            'total_s': dist(pick(rows, lambda r: r.get('total_s'))),
            'output_tokens': dist(out, 0),
            'reasoning_tokens': dist(pick(rows, lambda r: r.get('reasoning_tokens')), 0),
            'draft_acceptance_pct': round(100 * sum(t(r).get('draft_n_accepted') or 0 for r in rows)
                                          / max(1, sum(t(r).get('draft_n') or 0 for r in rows)), 1),
            'expert_hit_rate_pct': dist(pick(rows, lambda r: ((r.get('engine') or {}).get('hit_rate') or {}).get('pct')), 1),
            'core_max_c': max(pick(rows, lambda r: peak(r, 'core_max_c')), default=None),
            'power_max_w': max(pick(rows, lambda r: peak(r, 'power_max_w')), default=None),
            'vram_max_mib': max(pick(rows, lambda r: peak(r, 'vram_max_mib')), default=None),
            'ram_min_mib': min(pick(rows, lambda r: (r.get('whole') or {}).get('ram_min_mib')), default=None),
            'pool_cpu_mean_pct': dist(pick(rows, lambda r: ((r.get('whole') or {}).get('cpu_mean_pct') or {}).get('pool')), 1),
            'energy_j': dist(e, 0),
            'energy_j_per_1k_output_tokens': dist(per_1k(e, [r['usage']['completion_tokens'] for r in rows])),
            'telemetry_coverage_min_pct': min(pick(rows, lambda r: (r.get('whole') or {}).get('coverage_pct')), default=None)}


def per_request(r):
    """Первый после загрузки запрос — отдельно от тёплых повторов."""
    t = r['timings'] or {}
    return {'valid': r.get('valid'), 'invalid_reasons': r.get('invalid_reasons', []), 'prompt_tokens': r['usage'].get('prompt_tokens'),
            'prefill_tok_s': t.get('prompt_per_second'), 'decode_tok_s': t.get('predicted_per_second'),
            'ttft_s': r.get('ttft'), 'first_visible_s': r.get('visible_s'), 'total_s': r.get('total_s'),
            'output_tokens': r['usage'].get('completion_tokens'), 'cached_tokens': (r.get('reuse') or {}).get('cached_tokens')}


def matrix_cells(out, mode, opts):
    rows = read_rows(out / mode / 'measure.jsonl')
    cells = []
    for case in opts['cases']:
        allc = [r for r in rows if r.get('case') == case]
        if not allc:
            continue
        warm, good = [r for r in allc if r['rep'] >= 1], valid([r for r in allc if r['rep'] >= 1])
        cells.append(dict(case=case, window_tokens=WINDOW[case], reps_warm=len(warm), reps_valid=len(good),
                          status='validated' if len(good) >= opts['reps'] else ('exploratory' if good else 'failed'),
                          **request_stats(good),
                          first_request=per_request(allc[0]) if allc[0]['rep'] == 0 else None,
                          quality={'passed': sum(1 for r in allc if r.get('quality_pass')), 'total': len(allc)},
                          invalid_reasons=sorted({x for r in warm for x in r.get('invalid_reasons', [])})))
    return cells


def prefix_cells(out, mode, opts):
    rows = read_rows(out / f'{mode}-prefix' / mode / 'measure.jsonl')
    cells = []
    for case in opts['cases']:
        cell = {'case': case}
        for scenario in ('base', 'repeat', 'dialogue'):
            good = valid([r for r in rows if r.get('case') == case and r.get('scenario') == scenario])
            if good:
                cell[scenario] = dict(request_stats(good), answer_restored=sum(1 for r in good if r.get('answer_restored')))
        if len(cell) > 1:
            cells.append(cell)
    return cells


def matched_cell(out, mode, scenario='matched'):
    """Сценарий matched (числа) или matched-ru (русский текст) — из сеанса prefix (тот же сервер с одним запросом)."""
    good = valid([r for r in read_rows(out / f'{mode}-prefix' / mode / 'measure.jsonl') if r.get('scenario') == scenario])
    if not good:
        return None
    return dict(request_stats(good), distinct_answers=len({r['answer_sha256'] for r in good}),
                cyrillic_words=[len(re.findall(r'[А-Яа-яЁё]{2,}', r.get('reply') or '')) for r in good])


def parallel_cells(out, mode, opts):
    cells = []
    for n in opts['parallel']:
        directory = out / f'{mode}-parallel{n}' / mode
        rows, batches = read_rows(directory / 'measure.jsonl'), read_rows(directory / 'batches.jsonl')
        path = directory / 'session.json'
        session = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
        cases = []
        for case in opts['cases']:
            allb = [x for x in batches if x['case'] == case]
            if not allb:
                continue
            good = [x for x in allb if x['valid'] == n and x['requests'] == n]
            reqs = valid([r for r in rows if r.get('case') == case])
            cases.append({'case': case, 'batches': len(allb), 'batches_all_valid': len(good),
                          'aggregate_output_tok_s': dist([x['aggregate_output_tok_s'] for x in good], 2),
                          'batch_wall_s': dist([x['wall_s'] for x in good]),
                          'batch_output_tokens': dist([x['output_tokens'] for x in good], 0),
                          'batch_energy_j_per_1k_output_tokens': dist(per_1k(
                              [sum(x['whole']['energy_j'].values()) if (x.get('whole') or {}).get('energy_j') else None for x in good],
                              [x['output_tokens'] for x in good])),
                          'per_request': request_stats(reqs),
                          'wait_outside_prefill_s': dist([r['ttft'] - r['timings']['prompt_ms'] / 1000 for r in reqs
                                                          if r.get('ttft') is not None and (r['timings'] or {}).get('prompt_ms') is not None]),
                          'errors': sum(x['errors'] for x in allb),
                          'error_samples': [r['error'] for r in rows if r.get('case') == case and r.get('error')][:3]})
        cells.append({'parallel': n, 'cases': cases,
                      'session': {k: session.get(k) for k in ('error', 'guard', 'complete', 'interrupted', 'started', 'finished', 'cold_start')},
                      'engine_flag_changes': session.get('engine_flag_changes'), 'skipped': session.get('skipped'),
                      'log_notes': (session.get('log_notes') or {})})
    return cells


def environment(out, mode, cpuset):
    """Профиль так, как он выполнялся: движок, аргументы, окружение, карты, лимиты — из первого сеанса."""
    for directory in [out / mode] + sorted(out.glob(f'{mode}-*')):
        path = directory / 'session.json' if directory.name == mode else directory / mode / 'session.json'
        if not path.exists():
            continue
        s = json.loads(path.read_text(encoding='utf-8'))
        cfg = json.loads((path.parent / 'config.json').read_text(encoding='utf-8'))
        return {'mode': mode, 'slots': s.get('slots'), 'uuids': s.get('uuids'), 'power_limit_w': s.get('power_limit_w'),
                'cpuset': cpuset, 'kernel_module': s.get('kmd_version'), 'sensors_unavailable': s.get('sensors_unavailable'),
                'engine_exe': cfg.get('exe'), 'engine_args': cfg.get('args'), 'engine_env': cfg.get('env'),
                'control': cfg.get('cwd'), 'lib_dirs': cfg.get('lib_dirs'),
                'variant': {k: v for k, v in (s.get('variant') or {}).items()
                            if k in ('id', 'hypothesis', 'changes', 'effective', 'file', 'file_sha256', 'engine', 'args', 'env', 'config')}}
    return {'mode': mode, 'cpuset': cpuset}


def summarize(out, mode, opts, summary, cpuset):
    """Дополняет сводку прогона ячейками частей и печатает таблицы Markdown."""
    matrix_session = json.loads((out / 'summary.json').read_text(encoding='utf-8')) if (out / 'summary.json').exists() else {}
    summary.update(environment=environment(out, mode, cpuset),
                   matrix={'complete': matrix_session.get('complete'), 'interrupted': matrix_session.get('interrupted'),
                           'sessions': [{k: m.get(k) for k in ('mode', 'started', 'finished', 'complete', 'error', 'guard', 'engine_stop',
                                                                'telemetry_errors', 'replays_delta', 'cold_start')}
                                        for m in matrix_session.get('modes', [])],
                           'cells': matrix_cells(out, mode, opts)},
                   prefix=prefix_cells(out, mode, opts), matched=matched_cell(out, mode),
                   matched_ru=matched_cell(out, mode, 'matched-ru'), parallel=parallel_cells(out, mode, opts))
    rm.write_json(out / 'golden-summary.json', summary)
    fmt = lambda d, key: '—' if not d or d.get(key) is None else f"{d[key]['p50']} ({d[key]['min']}–{d[key]['max']})"   # noqa: E731
    q = lambda d, key: '—' if not d or not d.get(key) else f"{d[key]['p50']} / {d[key]['p95']}"                           # noqa: E731
    print(f"\n### GOLDEN {mode}: матрица окон (медиана, мин–макс по действительным тёплым повторам; TTFT и запрос — p50 / p95)\n")
    print('| Окно | n | Prefill, ток/с | Decode, ток/с | TTFT, с | Первый видимый ответ, с | Запрос, с | Рассуждение, ток. | Draft, % | Дж / 1000 ток. | Ядро max, °C | VRAM, MiB | Статус |')
    print('|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|')
    for c in summary['matrix']['cells']:
        print(f"| {c['window_tokens']} | {c['reps_valid']}/{c['reps_warm']} | {fmt(c, 'prefill_tok_s')} | {fmt(c, 'decode_tok_s')} | "
              f"{q(c, 'ttft_s')} | {q(c, 'first_visible_s')} | {q(c, 'total_s')} | {fmt(c, 'reasoning_tokens')} | "
              f"{c.get('draft_acceptance_pct')} | {fmt(c, 'energy_j_per_1k_output_tokens')} | {c.get('core_max_c')} | "
              f"{c.get('vram_max_mib')} | {c['status']} |")
    if summary['prefix']:
        print('\n### Повтор контекста и продолжение диалога (переиспользованные токены; TTFT p50 / p95)\n')
        print('| Окно | Сценарий | n | Переиспользовано (cached) | Prefill, ток/с | Decode, ток/с | TTFT, с | Запрос, с | Ответ восстановлен |')
        print('|---|---|---:|---:|---:|---:|---:|---:|---:|')
        for c in summary['prefix']:
            for scenario in ('base', 'repeat', 'dialogue'):
                if scenario in c:
                    s = c[scenario]
                    print(f"| {WINDOW[c['case']]} | {scenario} | {s['valid']} | {fmt(s, 'cached_tokens')} | {fmt(s, 'prefill_tok_s')} | "
                          f"{fmt(s, 'decode_tok_s')} | {q(s, 'ttft_s')} | {q(s, 'total_s')} | {s['answer_restored']} |")
    if summary['matched']:
        m = summary['matched']
        print(f"\n### Matched output (без рассуждения): n={m['valid']}, distinct answers={m['distinct_answers']}, "
              f"decode {fmt(m, 'decode_tok_s')} ток/с, TTFT {fmt(m, 'ttft_s')} с, вывод {fmt(m, 'output_tokens')} ток.\n")
    if summary.get('matched_ru'):
        m = summary['matched_ru']
        print(f"\n### Matched output, русский текст (без рассуждения): n={m['valid']}, distinct answers={m['distinct_answers']}, "
              f"decode {fmt(m, 'decode_tok_s')} ток/с, TTFT {fmt(m, 'ttft_s')} с, вывод {fmt(m, 'output_tokens')} ток., "
              f"слов с кириллицей {min(m['cyrillic_words'])}–{max(m['cyrillic_words'])}.\n")
    if summary['parallel']:
        print('\n### Параллельные запросы (суммарно по пакету; на запрос — p50 / p95)\n')
        print('| Запросов | Окно | Пакеты (все действительны) | Суммарно, ток/с | Пакет, с | TTFT, с | Запрос, с | Decode/запрос, ток/с | Вне prefill, с | Ошибки |')
        print('|---|---|---:|---:|---:|---:|---:|---:|---:|---:|')
        for level in summary['parallel']:
            for c in level['cases']:
                p = c['per_request']
                print(f"| {level['parallel']} | {WINDOW[c['case']]} | {c['batches']} ({c['batches_all_valid']}) | "
                      f"{fmt(c, 'aggregate_output_tok_s')} | {fmt(c, 'batch_wall_s')} | {q(p, 'ttft_s')} | {q(p, 'total_s')} | "
                      f"{fmt(p, 'decode_tok_s')} | {fmt(c, 'wait_outside_prefill_s')} | {c['errors']} |")
            if level['session'].get('error'):
                print(f"| {level['parallel']} | — | сеанс остановлен: {level['session']['error']} | | | | | | | |")


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    positional, opts = parse_args(argv)
    if subprocess.check_output(['hostname'], text=True).strip() != 'llm-test-128':
        raise SystemExit('Unexpected host')
    profile, out, mode, variants = positional[:4]
    out, variants = Path(out).resolve(), Path(variants).resolve()
    if mode not in rm.SLOTS:
        raise SystemExit(f'unknown mode {mode}')
    if not variants.is_dir():
        raise SystemExit(f'Missing variants folder {variants}')
    variant = rv.load_variant(profile)
    rm.CASES = CASES
    rm.load_task, rm.variant_exists = golden_tasks(rm.load_task, rm.variant_exists)
    rm.LIMIT.update(opts['pl'])
    summary = {'profile': str(profile), 'profile_sha256': sha_file(profile), 'run_dir': out.name, 'mode': mode,
               'started': datetime.now().astimezone().isoformat(),
               'harness_sha256': {'run_golden.py': sha_file(__file__), 'run_matrix.py': sha_file(rm.__file__),
                                  'run_variant.py': sha_file(rv.__file__)},
               'options': {k: (list(v) if isinstance(v, tuple) else v) for k, v in opts.items()},
               'parts': {}, 'complete': False}
    temp = None
    try:
        stop = None
        if 'matrix' in opts['parts']:
            matrix = run_matrix_part(profile, out, mode, variants, opts)
            summary['parts']['matrix'] = {k: matrix.get(k) for k in ('complete', 'interrupted')}
            failed = [m for m in matrix.get('modes', []) if m.get('error')]
            if matrix.get('interrupted') or failed or not matrix.get('complete'):
                stop = 'matrix part did not complete: ' + '; '.join(str(m.get('error')) for m in failed or [{'error': 'interrupted'}])
        else:
            out.mkdir(parents=True, exist_ok=False)
        rest = [p for p in opts['parts'] if p != 'matrix']
        if rest and stop is None:
            with lab_lock():
                rm.VARIANTS, rm.MODES, rm.OUT = variants, [mode], out
                if rm.FEATURE == rm.BASE_FEATURE:
                    rm.pick_feature()
                rm.CONFIG, rm.CONTROL, rm.HASH = BASE_ENGINE        # временный config матрицы уже удалён
                engine_diff, temp = rv.install_engine(variant)
                _, description = rv.apply_variant(json.loads(rm.CONFIG.read_text()), variant, engine_diff)
                description.update(file=Path(profile).name, file_sha256=sha_file(profile))
                rm.make_profile = rv.variant_make_profile(BASE_PROFILE, variant, engine_diff)
                rm.write_json = rv.tagged_write_json(BASE_WRITE, description)
                summary['variant'] = description
                if 'prefix' in rest or 'matched' in rest:
                    steps = [s for s, need in ((scenario_prefix, 'prefix'), (scenario_matched, 'matched')) if need in rest]
                    session = run_extra(mode, opts, 'prefix', 1, lambda ctx: dict_merge(s(ctx, opts) for s in steps))
                    summary['parts']['prefix'] = short(session)
                    stop = stop_reason(session)
                for n in opts['parallel'] if 'parallel' in rest and stop is None else ():
                    session = run_extra(mode, opts, f'parallel{n}', n, lambda ctx: scenario_parallel(ctx, opts))
                    summary['parts'][f'parallel{n}'] = short(session)
                    stop = stop_reason(session)
                    if stop:
                        break
        summary['stop'] = stop
        summary['complete'] = stop is None and all(not p.get('error') for p in summary['parts'].values())
    except KeyboardInterrupt:
        summary['interrupted'] = True
        summary['complete'] = False
        print('INTERRUPTED by signal', flush=True)
    except Exception as exc:                                      # noqa: BLE001 - причина в сводке
        summary['error'] = repr(exc)
        summary['complete'] = False
        print(f'RUN_ERROR {exc!r}', flush=True)
    finally:
        if temp is not None:
            Path(temp).unlink(missing_ok=True)
    summary['finished'] = datetime.now().astimezone().isoformat()
    rm.write_json = BASE_WRITE
    if out.is_dir():
        summarize(out, mode, opts, summary, rm.cpus())
    print(('COMPLETE' if summary['complete'] else 'STOP ' + str(summary.get('stop'))) + f" parts={','.join(summary['parts'])}", flush=True)
    return 0 if summary['complete'] else 1


def dict_merge(items):
    out = {}
    for item in items:
        if item:
            out.update(item)
    return out


def short(session):
    return {k: session.get(k) for k in ('part', 'parallel', 'started', 'finished', 'complete', 'error', 'guard', 'engine_stop',
                                        'telemetry_errors', 'interrupted', 'skipped', 'notes', 'engine_flag_changes')}


def stop_reason(session):
    """None — дальше; иначе причина останова (сбой сеанса или прерванный сеанс)."""
    if session.get('interrupted'):
        return f"{session.get('part')}: interrupted by signal"
    if session.get('error'):
        return f"{session.get('part')}: {session['error']}"
    return None


if __name__ == '__main__':
    raise SystemExit(main())
