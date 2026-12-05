#!/usr/bin/env python3
"""golden_report.py — таблицы Markdown одного прогона GOLDEN по его golden-summary.json.

    python3 golden_report.py <golden-summary.json> [--out=<файл>]

Разделы: матрица одиночных запросов (действительные тёплые повторы: prefill, decode, время до первого токена,
время запроса, попадания кэша экспертов, приёмка черновиков, температура, энергия), первый запрос после
загрузки, prefix (база → повтор того же промпта → продолжение диалога), matched / matched-ru, параллельность
(2 / 3 / 4 одновременных запроса), сеансы. Числа — медианы повтора, « (n)» — число повторов. Сверка двух
прогонов — golden_compare.py (части вне матрицы) и compare_variant.py (матрица); набор качества —
summarize_quality.py.
"""
import json
import sys
from pathlib import Path

WINDOW = {'32k': '32K', '64k': '64K', '128k': '128K', '253k': '253K'}
SCENARIO = {'base': 'база (новая фикстура)', 'repeat': 'повтор того же промпта', 'dialogue': 'продолжение диалога'}
TITLES = {'matched': 'matched (числа)', 'matched_ru': 'matched-ru (русский текст)'}


def f(x, digits=3):
    """Число без хвостовых нулей дробной части; None — прочерк."""
    if x is None:
        return '—'
    if not isinstance(x, float):
        return str(x)
    text = f'{x:.{digits}f}'
    return text.rstrip('0').rstrip('.') if '.' in text else text


def d(dist):
    """Медиана распределения с числом повторов: «p50 (n)»."""
    return f"{f(dist['p50'])} ({dist['n']})" if (dist or {}).get('n') else '—'


def table(head, rows):
    """Markdown-таблица: заголовок, разделитель, строки; без строк — одна строка с прочерками."""
    out = ['| ' + ' | '.join(head) + ' |', '|' + '---|' * len(head)]
    out += ['| ' + ' | '.join(str(x) for x in r) + ' |' for r in (rows or [['—'] * len(head)])]
    return '\n'.join(out) + '\n'


def stamp(t):
    return t[:19].replace('T', ' ') if t else '—'


def header(s):
    v = s.get('variant') or {}
    return (f"- профиль `{s.get('profile')}` (sha256 `{str(s.get('profile_sha256'))[:16]}…`), режим `{s.get('mode')}`, "
            f"вариант `{v.get('id')}`, effective = {v.get('effective')}\n"
            f"- начало {s.get('started')} — конец {s.get('finished')}; complete = {s.get('complete')}, "
            f"stop = {s.get('stop')}\n")


def matrix(s):
    rows = []
    for c in (s.get('matrix') or {}).get('cells') or []:
        rows.append([WINDOW.get(c['case'], c['case'].upper()), f(c.get('window_tokens')),
                     f"{f(c.get('valid'))} / {f(c.get('reps_warm'))}", d(c.get('prefill_tok_s')), d(c.get('decode_tok_s')),
                     d(c.get('ttft_s')), d(c.get('total_s')), d(c.get('expert_hit_rate_pct')),
                     f(c.get('draft_acceptance_pct'), 1), f(c.get('core_max_c'), 1), f(c.get('power_max_w'), 0),
                     d(c.get('energy_j_per_1k_output_tokens')), f(c.get('status'))])
    return table(['Окно', 'Контекст, ток.', 'Действительно / повторов', 'Prefill, ток/с', 'Decode, ток/с',
                  'До первого токена, с', 'Запрос, с', 'Кэш экспертов, %', 'Черновики, %', 'Ядро max, °C',
                  'Потребление max, Вт', 'Энергия, Дж / 1к ток. ответа', 'Статус'], rows)


def first(s):
    rows = []
    for c in (s.get('matrix') or {}).get('cells') or []:
        x = c.get('first_request')
        if x:
            rows.append([WINDOW.get(c['case'], c['case'].upper()), f(x.get('prefill_tok_s')), f(x.get('decode_tok_s')),
                         f(x.get('ttft_s')), f(x.get('first_visible_s')), f(x.get('total_s')), f(x.get('output_tokens')),
                         f(x.get('cached_tokens')), 'да' if x.get('valid') else 'нет'])
    return table(['Окно', 'Prefill, ток/с', 'Decode, ток/с', 'До первого токена, с', 'До видимого текста, с',
                  'Запрос, с', 'Ответ, ток.', 'Из кэша, ток.', 'Действителен'], rows)


def prefix(s):
    rows = []
    for c in s.get('prefix') or []:
        for key in ('base', 'repeat', 'dialogue'):
            x = c.get(key)
            if x:
                rows.append([WINDOW.get(c['case'], c['case'].upper()), SCENARIO[key], f(x.get('valid')),
                             d(x.get('cached_tokens')), d(x.get('ttft_s')), d(x.get('first_visible_s')),
                             d(x.get('decode_tok_s')), d(x.get('total_s')),
                             '—' if key == 'base' else f"{x.get('answer_restored')} / {x.get('valid')}",
                             f(x.get('core_max_c'), 1)])
    return table(['Окно', 'Сценарий', 'Действительно', 'Из кэша, ток.', 'До первого токена, с', 'До видимого текста, с',
                  'Decode, ток/с', 'Запрос, с', 'Ответ как в базе', 'Ядро max, °C'], rows)


def matched(s):
    rows = []
    for key, title in TITLES.items():
        x = s.get(key)
        if x:
            words = x.get('cyrillic_words') or []
            rows.append([title, f(x.get('valid')), d(x.get('decode_tok_s')), d(x.get('ttft_s')), d(x.get('total_s')),
                         d(x.get('output_tokens')), f(x.get('distinct_answers')), f(min(words)) if words else '—',
                         f(x.get('core_max_c'), 1)])
    return table(['Ряд', 'Действительно', 'Decode, ток/с', 'До первого токена, с', 'Запрос, с', 'Ответ, ток.',
                  'Разных ответов', 'Слов с кириллицей, min', 'Ядро max, °C'], rows)


def parallel(s):
    rows = []
    for level in s.get('parallel') or []:
        for c in level.get('cases') or []:
            r = c.get('per_request') or {}
            rows.append([f(level.get('parallel')), WINDOW.get(c['case'], c['case'].upper()),
                         f"{f(c.get('batches_all_valid'))} / {f(c.get('batches'))}", d(c.get('aggregate_output_tok_s')),
                         d(c.get('batch_wall_s')), d(c.get('batch_output_tokens')), d(r.get('decode_tok_s')),
                         d(r.get('ttft_s')), d(c.get('wait_outside_prefill_s')), d(r.get('output_tokens')),
                         d(c.get('batch_energy_j_per_1k_output_tokens')), f(c.get('errors'))])
    return table(['Запросов', 'Окно', 'Пакетов без ошибок / всего', 'Суммарно, ток/с', 'Пакет, с', 'Ответ, ток.',
                  'На запрос decode, ток/с', 'На запрос до первого токена, с', 'Ожидание вне prefill, с',
                  'На запрос ответ, ток.', 'Энергия, Дж / 1к ток. ответа', 'Ошибок'], rows)


def sessions(s):
    items = [('матрица', x) for x in (s.get('matrix') or {}).get('sessions') or []]
    items += [(f"параллельность {x.get('parallel')}", x.get('session') or {}) for x in s.get('parallel') or []]
    if (s.get('parts') or {}).get('prefix'):
        items.append(('prefix + matched', s['parts']['prefix']))
    rows = []
    for name, x in items:
        replays = x.get('replays_delta')
        rows.append([name, stamp(x.get('started')), stamp(x.get('finished')), 'да' if x.get('complete') else 'нет',
                     x.get('engine_stop') or '—', x.get('guard') or 'нет', x.get('error') or '—',
                     f((x.get('cold_start') or {}).get('cold_start_s'), 1), f(x.get('telemetry_errors')),
                     f(sum(replays.values())) if replays else '—'])
    return table(['Сеанс', 'Начат (MSK)', 'Закончен (MSK)', 'Полный', 'Движок остановлен', 'Защитная остановка',
                  'Ошибка', 'Холодный старт, с', 'Ошибок телеметрии', 'Перезагрузки драйвера'], rows)


def report(s):
    """Все разделы одного прогона; пустой раздел (нет данных) пропускается, кроме матрицы и сеансов."""
    out = header(s) + '\n### Матрица одиночных запросов\n\n' + matrix(s)
    out += '\nПервый запрос после загрузки (до тёплых повторов):\n\n' + first(s)
    out += '\n### Prefix: кэш промпта и продолжение диалога\n\n' + prefix(s)
    out += '\n### Matched: вывод без рассуждения\n\n' + matched(s)
    out += '\n### Параллельность: N одновременных запросов\n\n' + parallel(s)
    return out + '\n### Сеансы\n\n' + sessions(s)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    args = [x for x in argv if not x.startswith('--')]
    out = [x.split('=', 1)[1] for x in argv if x.startswith('--out=')]
    if len(args) != 1 or len(argv) != len(args) + len(out):
        raise SystemExit(__doc__)
    text = report(json.loads(Path(args[0]).read_text(encoding='utf-8')))
    print(text, end='')
    if out:
        Path(out[0]).parent.mkdir(parents=True, exist_ok=True)
        Path(out[0]).write_text(text, encoding='utf-8', newline='\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
