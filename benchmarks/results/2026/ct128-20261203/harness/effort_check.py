#!/usr/bin/env python3
"""effort_check.py — подтверждает, какой reasoning effort реально попал в промпт (MASTER TASK, п. 5 и 7).

Сервер движка рендерит промпт шаблоном диалога (chat_template.jinja из каталога токенизатора) и кодирует
его тем же токенизатором; usage.prompt_tokens в ответе — длина этого списка ID. Для xhigh шаблон добавляет
системный turn с инструкцией «Reasoning effort is set to xhigh …», для medium — ничего, для low — другую
инструкцию. Скрипт тем же шаблоном и тем же токенизатором (классы Control 0.1.70; модель не запускается,
к серверу обращений нет) рендерит промпты завершённого прогона для трёх уровней и сравнивает число токенов
с записанным в measure.jsonl (baseline) или requests.jsonl (набор качества). Совпадение только с xhigh =
уровень xhigh подтверждён для каждого запроса; запрос без рассуждения должен совпасть только с none.

    <python из каталога Control> -I effort_check.py <каталог_прогона> <выходной_json> [--cases=32k,128k,253k]
        [--reps=0,1,2,3,4,5] [--variants=<каталог_вариантов_промптов>]

Каталог с */requests.jsonl — прогон набора качества: тела запросов берутся из файлов prompts/… каталога режима
и подготавливаются для шаблона той же функцией Control, что и на сервере (openai_to_messages: аргументы вызовов
инструментов — из JSON-строки в объект), thinking — из chat_template_kwargs запроса.
Запуск — на ядре вне пула движка (taskset) и с низким приоритетом: кодирование промпта в 260 000 токенов — секунды CPU.
"""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))      # -I: каталог harness не в пути — run_matrix импортируется отсюда
import run_matrix as rm                                          # noqa: E402

LEVELS = ('xhigh', 'medium', 'low')
INSTRUCTION_MARK = 'Reasoning effort is set to '


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def add_control_paths(control):
    """Каталог Control в sys.path (как у python -m serve.server оттуда): пакет serve и strata_tokenizer."""
    for extra in ('tools', ''):
        if str(control / extra) not in sys.path:
            sys.path.insert(0, str(control / extra))


def load_tokenizer(tpath):
    """Ровно как serve/server.py Control 0.1.70 (блок загрузки --tokenizer)."""
    import strata_tokenizer as ST
    vocab = json.loads((tpath / 'vocab.json').read_text(encoding='utf-8'))
    tokens = [None] * len(vocab)
    for t, i in vocab.items():
        tokens[i] = t
    merges = (tpath / 'merges.txt').read_text(encoding='utf-8').split('\n')
    types = json.loads((tpath / 'token_type.json').read_text())
    tcfg = json.loads((tpath / 'tokenizer.json').read_text(encoding='utf-8'))
    return ST.Tokenizer(tokens, merges, types, tcfg.get('pre') or 'qwen35', tcfg.get('special_ids') or None)


def message_counts(tok, template, messages, tools, thinking):
    """Число токенов промпта для каждого уровня рассуждения; запрос без рассуждения — один рендер уровня none."""
    if not thinking:
        rendered = template.render(messages, tools=tools, enable_thinking=False, reasoning_effort='none')
        return {'none': len(tok.encode(rendered, parse_special=True))}
    out = {}
    for level in LEVELS:
        rendered = template.render(messages, tools=tools, enable_thinking=True, reasoning_effort=level)
        out[level] = len(tok.encode(rendered, parse_special=True))
    return out


def level_counts(tok, template, prompt):
    """Число токенов промпта запроса harness baseline (одно пользовательское сообщение) для каждого уровня."""
    return message_counts(tok, template, [dict(role='user', content=prompt)], None, True)


def instruction_of(template, level):
    """Текст инструкции уровня в рендере (до <|im_end|>); None — шаблон инструкции не добавляет."""
    rendered = template.render([dict(role='user', content='x')], tools=None, enable_thinking=True, reasoning_effort=level)
    a = rendered.find(INSTRUCTION_MARK)
    if a < 0:
        return None
    b = rendered.find('<|im_end|>', a)
    return rendered[a:b if b > 0 else a + 400]


def verdict_of(requests):
    """CONFIRMED, если каждый запрос с рассуждением совпал только с xhigh, а без рассуждения — только с none."""
    if not requests:
        return 'NOT CONFIRMED'
    for r in requests:
        expected = ['xhigh'] if r.get('thinking', True) else ['none']
        if r['matches'] != expected:
            return 'NOT CONFIRMED'
    return 'CONFIRMED'


def matrix_requests(run, tok, template, cases, reps):
    """Запросы baseline: промпт восстанавливается из фикстур и вариантов (load_task) по case и rep.
    Возвращает (запросы, первый промпт) — по первому промпту в отчёт попадает начало рендера xhigh."""
    requests, cache, first = [], {}, None
    for mode_file in sorted(run.glob('*/measure.jsonl')):
        mode = mode_file.parent.name
        for line in mode_file.read_text(encoding='utf-8').splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            case, rep = str(row.get('case')), str(row.get('rep'))
            if case not in cases or rep not in reps:
                continue
            prompt, _, _ = rm.load_task(case, int(rep))
            first = first or prompt
            key = (case, rep)
            if key not in cache:                               # варианты не зависят от режима — рендерим один раз
                cache[key] = level_counts(tok, template, prompt)
            live = int(row['usage']['prompt_tokens'])
            counts = cache[key]
            requests.append({'mode': mode, 'case': case, 'rep': int(rep), 'thinking': True, 'live_prompt_tokens': live,
                             'reconstructed_tokens': counts, 'matches': [l for l, n in counts.items() if n == live]})
    return requests, first


def request_view(payload, to_messages=None):
    """(сообщения, инструменты, thinking) запроса набора качества — как их видит сервер.
    to_messages = serve.frontend.openai_to_messages (Control): та же подготовка сообщений для шаблона, что у сервера,
    в том числе аргументы вызовов инструментов из JSON-строки в объект (шаблон строку отвергает). Без него (тесты
    без Control) сообщения берутся как записаны. thinking — chat_template_kwargs.enable_thinking, иначе поле thinking,
    иначе включено (как у шаблона по умолчанию)."""
    if to_messages is not None:
        messages, tools, _ = to_messages(payload)
    else:
        messages, tools = payload['messages'], payload.get('tools')
    ctk = payload.get('chat_template_kwargs') or {}
    thinking = ctk['enable_thinking'] if 'enable_thinking' in ctk else payload.get('thinking', True)
    return messages, tools, bool(thinking)


def quality_requests(run, tok, template, to_messages=None):
    """Запросы набора качества: тело каждого — в файле prompts/… каталога режима (run_quality.py)."""
    requests, cache = [], {}
    for req_file in sorted(run.glob('*/requests.jsonl')):
        for line in req_file.read_text(encoding='utf-8').splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            payload = json.loads((req_file.parent / row['request_file']).read_text(encoding='utf-8'))
            messages, tools, thinking = request_view(payload, to_messages)
            key = (row['request_sha256'], thinking)
            if key not in cache:                               # одинаковые промпты (другой режим, повтор) — один рендер
                cache[key] = message_counts(tok, template, messages, tools, thinking)
            live = int(row['usage']['prompt_tokens'])
            counts = cache[key]
            requests.append({'mode': req_file.parent.name, 'task': row['task'], 'rep': row['rep'], 'step': row['step'],
                             'thinking': thinking, 'live_prompt_tokens': live,
                             'reconstructed_tokens': counts, 'matches': [l for l, n in counts.items() if n == live]})
    return requests


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    opts = {a.split('=')[0]: a.split('=')[1] for a in argv if a.startswith('--')}
    positional = [a for a in argv if not a.startswith('--')]
    if len(positional) < 2:
        raise SystemExit(__doc__)
    run, out = Path(positional[0]), Path(positional[1])
    cases = opts.get('cases', ','.join(rm.CASES)).split(',')
    reps = opts.get('reps', '0,1,2,3,4,5').split(',')
    rm.VARIANTS = Path(opts.get('variants', '/ct128-lab-20261203/runs/variants-20261204'))   # глобал run_matrix, иначе задаётся аргументом

    tpath, control = Path(rm.TOKENIZER), Path(rm.CONTROL)
    add_control_paths(control)
    from serve.frontend import ChatTemplate, openai_to_messages
    tok = load_tokenizer(tpath)
    template = ChatTemplate(tpath / 'chat_template.jinja')

    kind = 'quality' if list(run.glob('*/requests.jsonl')) else 'baseline'
    first = None
    if kind == 'quality':
        requests = quality_requests(run, tok, template, openai_to_messages)
    else:
        requests, first = matrix_requests(run, tok, template, cases, reps)
    verdict = verdict_of(requests)
    prefix = None
    if first is not None:                                      # начало рендера xhigh первого промпта — для отчёта
        prefix = template.render([dict(role='user', content=first)], tools=None, enable_thinking=True,
                                 reasoning_effort='xhigh')[:80]
    res = {
        'method': 'промпт каждого запроса заново рендерится шаблоном диалога и кодируется токенизатором пака '
                  '(классы Control, как в serve/server.py); число токенов сравнивается с usage.prompt_tokens '
                  'записи; совпадение только с уровнем xhigh подтверждает, что инструкция xhigh была в промпте',
        'run_kind': kind, 'levels_compared': list(LEVELS) + ['none'],
        'control_dir': str(control), 'tokenizer_dir': str(tpath),
        'template_sha256': sha(tpath / 'chat_template.jinja'),
        'tokenizer_files_sha256': {n: sha(tpath / n)[:16] for n in ('vocab.json', 'merges.txt', 'token_type.json')},
        'instruction_xhigh': instruction_of(template, 'xhigh'),
        'instruction_low': instruction_of(template, 'low'),
        'rendered_prefix_xhigh': prefix,
        'requests_checked': len(requests),
        'requests_mismatched': sum(1 for r in requests if r['matches'] != (['xhigh'] if r.get('thinking', True) else ['none'])),
        'verdict': verdict,
        'requests': requests,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print(f'verdict {verdict} | requests {len(requests)} | mismatched {res["requests_mismatched"]} | '
          f'instruction: {res["instruction_xhigh"]}')
    for r in requests[:6]:
        print(r['mode'], r.get('case', r.get('task')), r.get('rep'), r.get('step'), 'live', r['live_prompt_tokens'],
              r['reconstructed_tokens'], r['matches'])
    return 0 if verdict == 'CONFIRMED' else 1


if __name__ == '__main__':
    raise SystemExit(main())
