#!/usr/bin/env python3
"""quality_tasks.py — независимые задания качества и их автопроверка (MASTER TASK, п. 7).

Поиск по длинному промпту (PLC, в baseline) — только один тип. Здесь девять других, по одному заданию на тип;
ответ проверяется программно, без исполнения кода модели:

  code-rules            функция по упорядоченным правилам — проверка АСТ-интерпретатором на таблице истинности
  arithmetic            многошаговая задача с точными числами (JSON)
  tool-call             вызов функции по описанию и ответ по результату инструмента (два запроса)
  extract               извлечение полей из текста в строгий JSON (типы, перечисления, форматы)
  format                составные ограничения формата ответа (правила, а не совпадение строки)
  logic-order           задача о порядке с единственным решением (JSON-список)
  table                 рассуждение по таблице: фильтр, максимум, среднее, список
  long-multihop         журнал ~128K: найти три named-строки и вычислить по ним (JSON)
  long-order            другой журнал: какой из двух якорей раньше и сколько строк между ними
  conversation-followup третий журнал, продолжение диалога (кэш префикса): все якори в порядке

Каждое длинное задание получает собственный синтетический журнал (свой seed: строки, коды и позиции якорей),
поэтому общий префикс между заданиями — только системный turn шаблона.
Ожидаемые ответы вычисляются из самих текстов (разбором журнала и таблицы), а не из переменных генератора.
Задания фиксированы; версии заданий — по SHA-256 промптов (quality_manifest()).

    task.run(request) -> (passed, detail), где request(messages, cap=..., thinking=True, tools=None, tool_choice=None)
                        возвращает dict(content, reasoning_chars, tool_calls, finish, usage, total_s)
"""
import ast
import hashlib
import itertools
import json
import re
import statistics
from functools import lru_cache

CAP = 4096                                   # бюджет вывода (рассуждение + ответ) — один для всех заданий и конфигураций
ALARM = ('LOW', 'MED', 'HIGH')
LONG_ROWS = 4660                             # строк T в длинном журнале → промпт 130 870–130 891 токена (окно 128K)
LONG_SEEDS = {'long-multihop': 4107, 'long-order': 4108, 'conversation-followup': 4109}   # свой журнал на задание
LONG_MARKS = 6
LONG_HEADER = (
    "Log TL-{seed}. Independent synthetic telemetry log for long-context validation.\n"
    "Ordinary rows begin with T: T<number>|S=<sensor>|V=<value>|A=<alarm>|C=<category>. "
    "Marker rows begin with MARK: MARK|id=<id>|code=<code>.\n"
    "LOG BEGIN\n"
)


def sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def user(text):
    return {'role': 'user', 'content': text}


def json_object(text):
    """Первый объект JSON из ответа (в кодовых ограждениях или с текстом вокруг); не разобрался — None."""
    if not isinstance(text, str) or not text.strip():
        return None
    body = re.sub(r'^```(?:json)?\s*|\s*```$', '', text.strip(), flags=re.S)
    a = body.find('{')
    while a >= 0:
        depth, in_str, esc = 0, False, False
        for i in range(a, len(body)):
            ch = body[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == '\\':
                    esc = True
                elif ch == '"':
                    in_str = False
            elif ch == '"':
                in_str = True
            elif ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(body[a:i + 1])
                    except ValueError:
                        break
        a = body.find('{', a + 1)
    return None


def same(actual, expected, tol=1e-9):
    """Равенство JSON-значений: числа сравниваются численно с допуском, bool — строго, остальное — по типу."""
    if isinstance(expected, bool) or isinstance(actual, bool):
        return type(actual) is type(expected) and actual == expected
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        return abs(actual - expected) <= tol
    if isinstance(expected, dict) and isinstance(actual, dict):
        return set(actual) == set(expected) and all(same(actual[k], expected[k], tol) for k in expected)
    if isinstance(expected, list) and isinstance(actual, list):
        return len(actual) == len(expected) and all(same(x, y, tol) for x, y in zip(actual, expected))
    return type(actual) is type(expected) and actual == expected


def strip_fences(text):
    s = (text or '').strip()
    s = re.sub(r'^```(?:python|py)?\s*', '', s)
    return re.sub(r'\s*```$', '', s)


# ---------- безопасная проверка функции: интерпретатор разрешённого подмножества АСТ, код не исполняется ----------
def run_pure_function(source, name, arg_names, cases, max_nodes=300):
    try:
        mod = ast.parse(source)
        if len(mod.body) != 1 or not isinstance(mod.body[0], ast.FunctionDef):
            raise ValueError('expected exactly one function definition')
        f = mod.body[0]
        sig = f.args
        if (f.name != name or f.decorator_list or f.returns or sig.posonlyargs or sig.kwonlyargs or sig.vararg
                or sig.kwarg or sig.defaults or sig.kw_defaults or [x.arg for x in sig.args] != list(arg_names)):
            raise ValueError('signature must be ' + name + '(' + ', '.join(arg_names) + ') without extras')
        if sum(1 for _ in ast.walk(mod)) > max_nodes:
            raise ValueError('function is too large')

        def expr(n, env):
            if isinstance(n, ast.Constant) and type(n.value) in (str, int, bool, type(None)):
                return n.value
            if isinstance(n, ast.Name) and n.id in env:
                return env[n.id]
            if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
                return not expr(n.operand, env)
            if isinstance(n, ast.BoolOp):
                values = [expr(v, env) for v in n.values]
                return all(values) if isinstance(n.op, ast.And) else any(values)
            if isinstance(n, ast.Compare) and len(n.ops) == 1:
                a, b = expr(n.left, env), expr(n.comparators[0], env)
                if type(a) is bool or type(b) is bool or not isinstance(a, (int, str)) or not isinstance(b, (int, str)):
                    raise ValueError('comparison operands must be int or str')
                op = n.ops[0]
                return (a == b if isinstance(op, ast.Eq) else a != b if isinstance(op, ast.NotEq)
                        else a < b if isinstance(op, ast.Lt) else a <= b if isinstance(op, ast.LtE)
                        else a > b if isinstance(op, ast.Gt) else a >= b if isinstance(op, ast.GtE) else _unsupported(op))
            if isinstance(n, ast.IfExp):
                return expr(n.body if expr(n.test, env) else n.orelse, env)
            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == 'startswith'
                    and isinstance(n.func.value, ast.Name) and len(n.args) == 1 and not n.keywords):
                a, b = expr(n.func.value, env), expr(n.args[0], env)
                if not isinstance(a, str) or not isinstance(b, str):
                    raise ValueError('startswith expects str')
                return a.startswith(b)
            raise ValueError('unsupported expression ' + type(n).__name__)

        def block(stmts, env):
            for n in stmts:
                if isinstance(n, ast.Return):
                    return True, expr(n.value, env)
                if isinstance(n, ast.If):
                    done, value = block(n.body if expr(n.test, env) else n.orelse, env)
                    if done:
                        return done, value
                elif isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
                    env[n.targets[0].id] = expr(n.value, env)
                elif isinstance(n, ast.Pass) or (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)):
                    continue                                 # pass и строка-документация на результат не влияют
                else:
                    raise ValueError('unsupported statement ' + type(n).__name__)
            return False, None

        passed = 0
        for values, expected in cases:
            done, value = block(f.body, dict(zip(arg_names, values)))
            passed += bool(done and value == expected and type(value) is type(expected))
        return {'valid': True, 'passed': passed, 'total': len(cases)}
    except (ValueError, SyntaxError, RecursionError, TypeError) as exc:
        return {'valid': False, 'passed': 0, 'total': len(cases), 'error': str(exc)[:200]}


def _unsupported(op):
    raise ValueError('unsupported comparison ' + type(op).__name__)


# ---------- задания ----------
CODE_NAME, CODE_ARGS = 'route', ('zone', 'load', 'temp', 'state')
CODE_PROMPT = (
    'Напиши функцию Python route(zone, load, temp, state). Правила в строгом порядке:\n'
    '1. Если zone не начинается с "Z", вернуть "skip".\n'
    '2. Если state равно "OFF", вернуть "down".\n'
    '3. Если temp >= 85, вернуть "alarm".\n'
    '4. Если load > 70 и temp >= 70, вернуть "shed".\n'
    '5. Если load > 70 или temp >= 70, вернуть "warn".\n'
    '6. Иначе вернуть "ok".\n'
    'Без импортов, декораторов и аннотаций. Только определение функции, без Markdown и пояснений.'
)


def route_ref(zone, load, temp, state):
    if not zone.startswith('Z'):
        return 'skip'
    if state == 'OFF':
        return 'down'
    if temp >= 85:
        return 'alarm'
    if load > 70 and temp >= 70:
        return 'shed'
    if load > 70 or temp >= 70:
        return 'warn'
    return 'ok'


def code_cases():
    zones = ('Z1', 'A2', 'ZZ9', 'Q4')
    return [(x, route_ref(*x)) for x in itertools.product(zones, (50, 70, 71, 95), (60, 69, 70, 84, 85, 90), ('ON', 'OFF', 'HOLD'))]


MATH_PROMPT = (
    'Резервуар A содержит 320 л, насос подаёт в него 14 л/мин. Резервуар B содержит 480 л, насос откачивает из него 9 л/мин. '
    'Первые 12 минут работают оба насоса, затем насос A останавливают на 7 минут (насос B в это время продолжает работать), '
    'затем оба насоса снова работают 5 минут. В конце из B переливают в A 40 л. Никаких других потерь и притоков нет.\n'
    'Верни строго JSON: {"a_before_transfer":число,"b_before_transfer":число,"a_final":число,"b_final":число}. '
    'Значения — целые числа литров, без пояснений.'
)
MATH_MIN_A, MATH_MIN_B = 12 + 5, 12 + 7 + 5       # насос A работает 17 минут (стоит 7), насос B — все 24 минуты
MATH_EXPECTED = {'a_before_transfer': 320 + 14 * MATH_MIN_A, 'b_before_transfer': 480 - 9 * MATH_MIN_B,
                 'a_final': 320 + 14 * MATH_MIN_A + 40, 'b_final': 480 - 9 * MATH_MIN_B - 40}

TOOLS = [{'type': 'function', 'function': {
    'name': 'get_metric', 'description': 'Read one stored metric value. This test tool has no side effects.',
    'parameters': {'type': 'object', 'properties': {'site': {'type': 'string'}, 'hour': {'type': 'integer'}},
                   'required': ['site', 'hour'], 'additionalProperties': False}}}]
TOOLS_ASK = 'Запроси get_metric для площадки NORTH-2, час 17. Не придумывай значение метрики.'
TOOLS_RESULT = {'site': 'NORTH-2', 'hour': 17, 'value': 63, 'unit': 'kW'}
TOOLS_FOLLOWUP = 'Верни только JSON {"value":число,"unit":"..."} по результату функции.'

EXTRACT_TEXT = (
    'Заявка № 5817 от 12.03.2026: цех №4, станок CNC-11, смена ночная. Исполнитель Ковалёв А. В. '
    'Описание: перегрев подшипника, остановка 25 минут. Приоритет высокий. Плановое завершение — 14.03.2026 18:00.'
)
EXTRACT_PROMPT = (
    EXTRACT_TEXT + '\n\nВерни только JSON строго с ключами: ticket — целое число; date — ГГГГ-ММ-ДД; workshop — целое; '
    'machine — строка; shift — одно из day | evening | night; priority — одно из low | medium | high; '
    'downtime_min — целое; due — ISO 8601 "ГГГГ-ММ-ДДЧЧ:ММ" без зоны. Без пояснений.'
)
EXTRACT_EXPECTED = {'ticket': 5817, 'date': '2026-03-12', 'workshop': 4, 'machine': 'CNC-11', 'shift': 'night',
                    'priority': 'high', 'downtime_min': 25, 'due': '2026-03-14T18:00'}

FORMAT_VALUES = ['12.4', '7.9', '15.6', '3.2', '21.8']
FORMAT_PROMPT = (
    'Значения расхода, л/мин, в порядке измерения: 12.4, 7.9, 15.6, 3.2, 21.8.\n'
    'Верни ровно шесть строк без Markdown, заголовков и пояснений. Строки 1–5 — нумерованный список вида "1. 12.4 л/мин" '
    '(номер, точка, пробел, значение с одной десятичной цифрой, пробел, "л/мин"), значения в исходном порядке. '
    'Строка 6 — "TOTAL: <сумма> л/мин", сумма с одной десятичной цифрой. Слово «итог» не использовать.'
)


def check_format(text):
    lines = [x.strip() for x in (text or '').strip().splitlines() if x.strip()]
    problems = []
    if len(lines) != 6:
        problems.append(f'lines={len(lines)} (expected 6)')
    for i, value in enumerate(FORMAT_VALUES, 1):
        if i > len(lines):
            break
        if lines[i - 1] != f'{i}. {value} л/мин':
            problems.append(f'line {i}: {lines[i - 1]!r}')
    if len(lines) == 6:
        total = f'{sum(float(x) for x in FORMAT_VALUES):.1f}'
        if lines[5] != f'TOTAL: {total} л/мин':
            problems.append(f'line 6: {lines[5]!r}')
    if re.search(r'итог', text or '', re.I):
        problems.append('forbidden word found')
    return {'ok': not problems, 'problems': problems}


LOGIC_PEOPLE = ['Вера', 'Глеб', 'Аня', 'Боря', 'Даша']
LOGIC_SOLUTION = ['Вера', 'Глеб', 'Боря', 'Аня', 'Даша']
LOGIC_CLUES = (
    '1. Глеб стоит сразу справа от Веры.',
    '2. Аня не стоит с краю.',
    '3. Боря стоит левее Даши.',
    '4. Вера стоит левее Ани.',
    '5. Боря стоит рядом с Аней.',
    '6. Глеб стоит левее Бори.',
    '7. Аня стоит правее Бори.',
)


def logic_solutions():
    """Все перестановки, удовлетворяющие условиям, — проверка единственности решения."""
    ok = []
    for p in itertools.permutations(LOGIC_PEOPLE):
        at = {name: i for i, name in enumerate(p)}
        if at['Глеб'] != at['Вера'] + 1 or at['Аня'] in (0, 4) or not at['Боря'] < at['Даша'] or not at['Вера'] < at['Аня'] \
                or abs(at['Боря'] - at['Аня']) != 1 or not at['Глеб'] < at['Боря'] or not at['Боря'] < at['Аня']:
            continue
        ok.append(list(p))
    return ok


LOGIC_PROMPT = (
    'Пять человек — Аня, Боря, Вера, Глеб и Даша — стоят в шеренге слева направо, каждое место занято одним человеком.\n'
    + '\n'.join(LOGIC_CLUES) + '\n'
    'Верни только JSON: {"order":["...","...","...","...","..."]} — имена слева направо. Без пояснений.'
)

TABLE = [  # станция, район, расход м³/ч, давление бар, статус
    ('К-1', 'Север', 48.2, 6.1, 'ACTIVE'), ('К-2', 'Север', 52.7, 6.4, 'MAINT'), ('К-3', 'Восток', 61.3, 5.9, 'ACTIVE'),
    ('К-4', 'Восток', 44.9, 6.0, 'ACTIVE'), ('К-5', 'Юг', 57.5, 6.6, 'ACTIVE'), ('К-6', 'Юг', 39.4, 5.8, 'OFF'),
    ('К-7', 'Запад', 66.8, 6.2, 'ACTIVE'), ('К-8', 'Запад', 50.0, 6.3, 'ACTIVE')]
TABLE_PROMPT = (
    '| Станция | Район | Расход, м³/ч | Давление, бар | Статус |\n|---|---|---|---|---|\n'
    + ''.join(f'| {s} | {r} | {f:.1f} | {p:.1f} | {st} |\n' for s, r, f, p, st in TABLE)
    + '\nВерни только JSON: {"max_station":"...","max_value":число,"avg_active":число,"above_50":["..."]} — '
    'станция с наибольшим расходом и её расход; средний расход станций со статусом ACTIVE, округлённый до двух знаков; '
    'список станций со статусом ACTIVE и расходом строго больше 50, в порядке таблицы. Без пояснений.'
)


def table_expected():
    rows = [line.strip().strip('|').split('|') for line in TABLE_PROMPT.splitlines()[2:10]]
    data = [(c[0].strip(), float(c[2]), c[4].strip()) for c in rows]
    station, flow, _ = max(data, key=lambda x: x[1])
    active = [x for x in data if x[2] == 'ACTIVE']
    return {'max_station': station, 'max_value': flow, 'avg_active': round(statistics.mean(x[1] for x in active), 2),
            'above_50': [x[0] for x in active if x[1] > 50]}


# ---------- длинный журнал ----------
def mark_positions(rows, seed):
    """Шесть разных позиций якорей — свои у каждого журнала (по seed)."""
    pos, j = [], 1
    while len(pos) < LONG_MARKS:
        p = int(round((rows - 1) * ((seed * 37 + j * 211) % 997) / 997))
        if p not in pos:
            pos.append(p)
        j += 1
    return sorted(pos)


def long_ids(seed, rows):
    """Три разных номера T-строк для long-multihop — свои у каждого журнала (по seed)."""
    ids, j = [], 1
    while len(ids) < 3:
        tid = f'T{(seed * 91 + j * 7919) % rows + 1:06d}'
        if tid not in ids:
            ids.append(tid)
        j += 1
    return tuple(sorted(ids))


def telemetry_archive(seed, rows=None):
    """Синтетический журнал телеметрии: T-строки по формулам, шесть строк MARK в позициях mark_positions()."""
    rows = rows or LONG_ROWS                             # читается при вызове: --rows в run_quality.py --count-tokens
    anchors = [{'id': f'QLONG-{j:02d}', 'code': f'{(seed * 7919 + j * 104729) % 100000000:08d}-M{j}'} for j in range(1, LONG_MARKS + 1)]
    at = mark_positions(rows, seed)
    lines = []
    for i in range(rows):
        a = anchors[at.index(i)] if i in at else None
        if a:
            lines.append(f"MARK|id={a['id']}|code={a['code']}\n")
        sensor = (i * 7 + seed) % 120 + 1
        value = (i * 37 + seed * 11) % 10000
        alarm = 'HIGH' if (i * 5 + seed) % 7 == 0 else 'MED' if (i * 5 + seed) % 3 == 0 else 'LOW'
        lines.append(f"T{i + 1:06d}|S={sensor:03d}|V={value:04d}|A={alarm}|C={'ABCD'[(i * 3 + seed) % 4]}\n")
    return LONG_HEADER.format(seed=seed) + ''.join(lines) + 'LOG END\n\n', anchors


ROW_RE = re.compile(r'^T(\d{6})\|S=(\d{3})\|V=(\d{4})\|A=(LOW|MED|HIGH)\|C=([ABCD])$', re.M)
MARK_RE = re.compile(r'^MARK\|id=(\S+)\|code=(\S+)$', re.M)


def archive_index(text):
    """Разбор готового текста: поля T-строк по номеру и якоря с номером первой T-строки после каждого."""
    rows = {f'T{m.group(1)}': {'sensor': int(m.group(2)), 'value': int(m.group(3)), 'alarm': m.group(4), 'cat': m.group(5)}
            for m in ROW_RE.finditer(text)}
    marks = []
    for m in MARK_RE.finditer(text):
        nxt = ROW_RE.search(text, m.end())
        marks.append({'id': m.group(1), 'code': m.group(2), 'after_row': f'T{nxt.group(1)}', 'pos': m.start()})
    return rows, marks


@lru_cache(maxsize=8)
def long_fixture(seed, rows=None):
    """Журнал для одного задания и ожидаемые ответы, вычисленные из его же текста."""
    text, _ = telemetry_archive(seed, rows)
    rows, marks = archive_index(text)
    ids = long_ids(seed, len(rows))
    picked = [{'id': i, 'sensor': rows[i]['sensor'], 'value': rows[i]['value']} for i in ids]
    x, y = sorted((marks[1], marks[4]), key=lambda m: m['pos'])   # якоря №2 и №5: x встречается раньше y
    n1, n2 = int(x['after_row'][1:]), int(y['after_row'][1:])
    return text, {
        'ids': list(ids),
        'multihop': {'prompt_sha256': sha(text), 'rows': len(rows), 'marks': len(marks)},
        'multihop_expected': {'rows': picked, 'sum_values': sum(r['value'] for r in picked),
                              'alarm_high': sum(1 for i in ids if rows[i]['alarm'] == 'HIGH')},
        'order_pair': [y['id'], x['id']],                 # в вопросе более поздний якорь назван первым
        'order_expected': {'first_id': x['id'], 'first_after_row': x['after_row'], 'between': n2 - n1},
        'followup_expected': {'anchors': [{'id': m['id'], 'code': m['code']} for m in marks]},
    }


MULTIHOP_ASK = (
    'Найди в журнале строки {i0}, {i1} и {i2}. Верни только JSON: '
    '{{"rows":[{{"id":"{i0}","sensor":число,"value":число}},{{"id":"{i1}","sensor":число,"value":число}},'
    '{{"id":"{i2}","sensor":число,"value":число}}],"sum_values":число,"alarm_high":число}}, где rows — в указанном порядке '
    'с полями S и V каждой строки, sum_values — сумма их V, alarm_high — сколько из трёх строк имеют A=HIGH. Без пояснений.'
)
ORDER_ASK = (
    'В журнале есть строки MARK (якоря) и T-строки. Возьми якоря {a} и {b}. Верни только JSON: '
    '{{"first_id":"...","first_after_row":"...","between":число}}, где first_id — тот из двух якорей, что встречается в журнале раньше; '
    'first_after_row — номер (вида T000000) первой T-строки после этого якоря; between — сколько T-строк стоит между этими двумя якорями. '
    'Не дочитывай значения у других якорей. Без пояснений.'
)
FOLLOWUP_ASK = ('Из этого же журнала верни только JSON {"anchors":[{"id":"...","code":"..."}]} — все записи MARK '
                'в порядке появления в журнале, с их id и code. Без пояснений.')


def multihop_prompt(seed):
    text, fx = long_fixture(seed)
    return text + MULTIHOP_ASK.format(i0=fx['ids'][0], i1=fx['ids'][1], i2=fx['ids'][2])


def order_prompt(seed):
    text, fx = long_fixture(seed)
    return text + ORDER_ASK.format(a=fx['order_pair'][0], b=fx['order_pair'][1])


class Task:
    def __init__(self, id, context, run, asks=1):
        self.id, self.context, self.run, self.asks = id, context, run, asks     # asks — число запросов задания


def _clean(r):
    return r['finish'] == 'stop' and r['reasoning_chars'] > 0


def task_code(request):
    r = request([user(CODE_PROMPT)])
    check = run_pure_function(strip_fences(r['content']), CODE_NAME, CODE_ARGS, code_cases())
    return _clean(r) and check['valid'] and check['passed'] == check['total'], dict(check=check, finish=r['finish'])


def task_math(request):
    r = request([user(MATH_PROMPT)])
    actual = json_object(r['content'])
    return _clean(r) and same(actual, MATH_EXPECTED), dict(actual=actual, expected=MATH_EXPECTED)


def task_tools(request):
    r = request([user(TOOLS_ASK)], tools=TOOLS, tool_choice='auto')
    calls = r['tool_calls'] or []
    first = {'finish': r['finish'], 'calls': calls}
    ok = r['finish'] == 'tool_calls' and len(calls) == 1
    if ok:
        call = calls[0]
        try:
            args = json.loads(call.get('function', {}).get('arguments') or '')
        except ValueError:
            args = None
        ok = (call.get('function', {}).get('name') == 'get_metric'
              and same(args, {'site': 'NORTH-2', 'hour': 17}))
        first['arguments'] = args
    if not ok:
        return False, dict(first=first)
    messages = [user(TOOLS_ASK), {'role': 'assistant', 'content': r['content'] or '', 'tool_calls': calls},
                {'role': 'tool', 'tool_call_id': calls[0].get('id', ''), 'content': json.dumps(TOOLS_RESULT)}, user(TOOLS_FOLLOWUP)]
    r2 = request(messages)
    actual = json_object(r2['content'])
    ok = _clean(r2) and same(actual, {'value': TOOLS_RESULT['value'], 'unit': TOOLS_RESULT['unit']})
    return ok, dict(first=first, followup=actual)


def task_extract(request):
    r = request([user(EXTRACT_PROMPT)])
    actual = json_object(r['content'])
    return _clean(r) and same(actual, EXTRACT_EXPECTED), dict(actual=actual, expected=EXTRACT_EXPECTED)


def task_format(request):
    r = request([user(FORMAT_PROMPT)])
    check = check_format(r['content'])
    return _clean(r) and check['ok'], check


def task_logic(request):
    r = request([user(LOGIC_PROMPT)])
    actual = json_object(r['content'])
    expected = {'order': LOGIC_SOLUTION}
    return _clean(r) and same(actual, expected), dict(actual=actual, expected=expected)


def task_table(request):
    r = request([user(TABLE_PROMPT)])
    actual = json_object(r['content'])
    expected = table_expected()
    return _clean(r) and same(actual, expected, tol=1e-6), dict(actual=actual, expected=expected)


def task_multihop(request):
    _, fx = long_fixture(LONG_SEEDS['long-multihop'])
    r = request([user(multihop_prompt(LONG_SEEDS['long-multihop']))])
    actual = json_object(r['content'])
    return _clean(r) and same(actual, fx['multihop_expected']), dict(actual=actual, expected=fx['multihop_expected'],
                                                                      rows=fx['multihop']['rows'])


def task_order(request):
    _, fx = long_fixture(LONG_SEEDS['long-order'])
    a, b = fx['order_pair']
    r = request([user(order_prompt(LONG_SEEDS['long-order']))])
    actual = json_object(r['content'])
    return _clean(r) and same(actual, fx['order_expected']), dict(actual=actual, expected=fx['order_expected'], pair=[a, b])


def task_followup(request):
    text, fx = long_fixture(LONG_SEEDS['conversation-followup'])
    seed = LONG_SEEDS['conversation-followup']
    first_prompt = multihop_prompt(seed)
    first = request([user(first_prompt)])
    ok_first = same(json_object(first['content']), fx['multihop_expected'])
    messages = [user(first_prompt), {'role': 'assistant', 'content': first['content'] or ''}, user(FOLLOWUP_ASK)]
    r = request(messages)
    actual = json_object(r['content'])
    return _clean(r) and same(actual, fx['followup_expected']), dict(actual=actual, expected=fx['followup_expected'],
                                                                     first_answer_correct=ok_first)


def build_tasks():
    return [Task('code-rules', 'short', task_code), Task('arithmetic', 'short', task_math),
            Task('tool-call', 'short', task_tools, asks=2), Task('extract', 'short', task_extract),
            Task('format', 'short', task_format), Task('logic-order', 'short', task_logic),
            Task('table', 'short', task_table), Task('long-multihop', 'long', task_multihop),
            Task('long-order', 'long', task_order), Task('conversation-followup', 'long', task_followup, asks=2)]


def quality_manifest():
    """Что именно предъявляется модели: типы, SHA-256 промптов, параметры длинных журналов."""
    fx = {name: long_fixture(seed) for name, seed in LONG_SEEDS.items()}
    return {
        'tasks': [{'id': t.id, 'context': t.context, 'requests': t.asks} for t in build_tasks()],
        'output_cap_tokens': CAP, 'thinking': True, 'reasoning_effort': 'xhigh', 'temperature': 0,
        'prompt_sha256': {'code-rules': sha(CODE_PROMPT), 'arithmetic': sha(MATH_PROMPT), 'tool-call': sha(TOOLS_ASK),
                          'extract': sha(EXTRACT_PROMPT), 'format': sha(FORMAT_PROMPT), 'logic-order': sha(LOGIC_PROMPT),
                          'table': sha(TABLE_PROMPT),
                          'long-multihop': sha(multihop_prompt(LONG_SEEDS['long-multihop'])),
                          'long-order': sha(order_prompt(LONG_SEEDS['long-order'])),
                          'conversation-followup': sha(multihop_prompt(LONG_SEEDS['conversation-followup']))},
        'long_archives': {name: {'seed': seed, 'rows': fx[name][1]['multihop']['rows'], 'marks': fx[name][1]['multihop']['marks'],
                                 'body_sha256': fx[name][1]['multihop']['prompt_sha256'], 'body_chars': len(fx[name][0])}
                          for name, seed in LONG_SEEDS.items()},
    }
