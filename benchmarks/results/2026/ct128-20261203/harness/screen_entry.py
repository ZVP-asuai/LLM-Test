#!/usr/bin/env python3
"""screen_entry.py — публикация одного готового пункта скрининга: README, status.json, файл состояния, журнал.

    python3 -I screen_entry.py <spec.json>

spec.json (UTF-8) описывает пункт и уже готовые формулировки; числа в них берутся из compare-<id>.json. Файлы пишутся,
только если каждый якорь найден ровно один раз — иначе ничего не записано (половинчатых правок не бывает).

Ключи spec: repo, results_rel, id, n, title, start, end, time_msk, summary_short, state_row, next_n, next_start,
pub_range, tests, journal_file, journal_row, status_line, processed_short, dashboard; необязательные: readme (текст
подраздела; null — подраздел уже в файле), table_order (id пунктов для сводной таблицы README), prev_commit, eta,
extra_state ([[старый текст, новый текст], …]), extra_status ([[поле, старый текст, новый текст], …]),
extra_journal ([[старый текст, новый текст], …]), screen_done (время SCREEN_DONE — последний пункт: в шапке и §12
скрининг назван завершённым; формулировки «пункты N–18» в status.json и журнале правятся после него отдельно).

Все замены сначала вычисляются в памяти; при любой ошибке ни один файл не записан.
"""
import importlib.util
import json
import re
import sys
from pathlib import Path


def once(text, pattern, repl, flags=0, what=''):
    hits = re.findall(pattern, text, flags)
    if len(hits) != 1:
        raise SystemExit(f'{what or pattern[:70]}: найдено {len(hits)}, нужно ровно 1')
    return re.sub(pattern, lambda m: repl(m) if callable(repl) else repl, text, count=1, flags=flags)


def apply(spec, write=True):
    repo = Path(spec['repo'])
    rel = spec['results_rel']
    scr = f'../../{rel}/screen-20261204a'
    vid, n = spec['id'], spec['n']
    out = {}
    pending = r'скрининг screen-20261204a \(пункты \d+–18'              # «пункты N–18» — какое число стоит следующим
    nxt = spec.get('next_n')
    pending_new = f'скрининг screen-20261204a (пункты {nxt}–18' if nxt else None     # последний пункт: формулировка вручную

    # --- README скрининга: подраздел с разбором пункта и сводная таблица из JSON
    p = repo / rel / 'screen-20261204a' / 'README-RU.md'
    t = p.read_text(encoding='utf-8')
    head = f"### {n}. `{vid}` — "
    if spec.get('readme') is not None:
        if head in t:
            raise SystemExit('README: подраздел уже есть')
        anchor = '\n## Файлы\n'
        if t.count(anchor) != 1:
            raise SystemExit(f'README: якорь «## Файлы» найден {t.count(anchor)} раз')
        t = t.replace(anchor, f"\n{head}{spec['title']} ({spec['start']}–{spec['end']})\n\n"
                              f"{spec['readme'].strip(chr(10))}\n{anchor}")
    if spec.get('table_order'):
        loader = importlib.util.spec_from_file_location('screen_tables', Path(__file__).resolve().parent / 'screen_tables.py')
        st = importlib.util.module_from_spec(loader)
        loader.loader.exec_module(st)
        block = st.table(str(repo / rel / 'screen-20261204a'), spec['table_order'])
        t = st.in_readme(t, block)
    out[p] = t

    # --- файл состояния
    p = repo / spec['state_file']
    t = p.read_text(encoding='utf-8')
    # сводка может содержать вложенные скобки — «(decode +6,1 %)»; до 04.12 23:00 якорь обрывался на первой из них,
    # и остаток старой сводки оставался в строке (в шапке и §12 накопились повторы)
    inner = r'(?:[^()]|\([^()]*\))*'
    done = spec.get('screen_done')                                   # время SCREEN_DONE — скрининг завершён
    t = once(t, r'Последняя проверка: 2026-12-04 \d\d:\d\d MSK\*\*', f"Последняя проверка: 2026-12-04 {spec['time_msk']} MSK**", what='время в шапке')
    if done:
        t = once(t, r'С 19:47:12 выполняется скрининг 18 вариантов по одному фактору \(`screen-20261204a`, обработаны пункты 1–\d+:' + inner + r'\)',
                 f"Скрининг 18 вариантов по одному фактору завершён {done} (`screen-20261204a`, обработаны пункты 1–{n}: {spec['summary_short']})",
                 what='шапка, скрининг завершён')
    else:
        t = once(t, r'\(`screen-20261204a`, обработаны пункты 1–\d+:' + inner + r'\)',
                 f"(`screen-20261204a`, обработаны пункты 1–{n}: {spec['summary_short']})", what='скобка в шапке')
    row = (f"| 04.12 {spec['start']}–{spec['end']} | Скрининг вариантов, пункт {n}: {spec['state_row']} — "
           f"[compare-{vid}.json]({scr}/compare-{vid}.json) |")
    if spec.get('next_n'):
        row += (f"\n| 04.12 с {spec['next_start']} | Скрининг вариантов, пункты {spec['next_n']}–18 — на A (run `screen-20261204a`) | "
                f"выполняется; конец ориентировочно {spec.get('eta', '23:00')} |")
        t = once(t, r'\| 04\.12 с \d\d:\d\d:\d\d \| Скрининг вариантов, пункты \d+–18 — на A \(run `screen-20261204a`\) \| '
                    r'выполняется; конец ориентировочно \d\d:\d\d \|', lambda m: row, what='строка выполняющихся пунктов')
    else:
        t = once(t, r'\| 04\.12 с \d\d:\d\d:\d\d \| Скрининг вариантов, пункты \d+–18 — на A \(run `screen-20261204a`\) \| '
                    r'выполняется; конец ориентировочно \d\d:\d\d \|\n', lambda m: row + '\n', what='строка выполняющихся пунктов (конец)')
    t = once(t, r'скрининг вариантов `screen-20261204a` — с 19:47:12, обработаны пункты 1–\d+ \(' + inner + r'\)',
             f"скрининг вариантов `screen-20261204a` — {'завершён ' + done if done else 'с 19:47:12'}, обработаны пункты 1–{n} "
             f"({spec['summary_short']})", what='§12, результаты')
    if spec.get('prev_commit'):
        i = t.rfind('коммит этого этапа')
        if i < 0:
            raise SystemExit('файл состояния: нет строки «коммит этого этапа»')
        t = t[:i] + f"коммит `{spec['prev_commit']}`" + t[i + len('коммит этого этапа'):]
    for old, new in spec.get('extra_state', []):
        if t.count(old) != 1:
            raise SystemExit(f'файл состояния, доп. замена: найдено {t.count(old)}: {old[:70]}')
        t = t.replace(old, new)
    pub = [m for m in re.finditer(r'^\| 04\.12 [\d:–]+ \| Публикация[^\n]*\n', t, re.M)]
    if not pub and not spec.get('no_pub_row'):
        raise SystemExit('файл состояния: не найдена строка публикации')
    if not spec.get('no_pub_row'):                             # несколько пунктов в одном коммите — строка у последнего
        i = pub[-1].end()
        word = 'пункты' if '–' in spec['pub_range'] else 'пункт'                 # «пункты 6–8» / «пункт 9»
        t = t[:i] + (f"| 04.12 {spec['time_msk']} | Публикация: {word} скрининга {spec['pub_range']} — сырьё с манифестами SHA-256, сверки, "
                     f"README скрининга, `status.json`, страница, панель; {spec['tests']} тестов | "
                     f"[журнал](../../{spec['journal_file']}), коммит этого этапа |\n") + t[i:]
    out[p] = t

    # --- status.json
    p = repo / rel / 'status.json'
    d = json.loads(p.read_text(encoding='utf-8'))
    d['updated_time_msk'] = spec['time_msk']
    d['updated'] = spec.get('date', '2026-12-04')
    s = next(x for x in d['stages'] if x['id'] == '3–10')
    if spec['status_line'] not in s['summary']:
        s['summary'] += ' ' + spec['status_line']
    untemplate = lambda x: x.replace('[Сс]крининг', 'скрининг')        # в ранних записях остался сам шаблон поиска
    fix = lambda x: untemplate(x) if pending_new is None else re.sub(pending, pending_new, untemplate(x))
    s['open'] = fix(s['open'])
    for i, x in enumerate(d['next_actions']):
        if 'крининг screen-20261204a (пункты' in x:
            d['next_actions'][i] = fix(x)
    hit = False
    for i, x in enumerate(d['not_measured']):
        if x.startswith('Эффект вариантов оптимизации'):
            d['not_measured'][i] = once(x, r'обработаны пункты 1–\d+ \([^)]*\)',
                                        f"обработаны пункты 1–{n} ({spec['processed_short']})", what='not_measured')
            hit = True
    if not hit:
        raise SystemExit('status.json: нет пункта not_measured об эффекте вариантов')
    src = d['sources']
    name = f'{rel}/screen-20261204a/compare-{vid}.json'
    if not any(q == name for q, _ in src):
        k = next(i for i, (q, _) in enumerate(src) if q == spec['journal_file'])
        src.insert(k, [name, f'Скрининг: {vid} против контроля'])
    d['dashboard_note'] = spec['dashboard']
    for key, old, new in spec.get('extra_status', []):              # замена внутри строкового поля status.json
        if not isinstance(d.get(key), str):
            raise SystemExit(f'status.json: поле {key} — не строка')
        d[key] = once(d[key], re.escape(old), lambda m: new, what=f'status.json {key}')
    out[p] = json.dumps(d, ensure_ascii=False, indent=2) + '\n'

    # --- журнал: таблица результатов по пунктам
    p = repo / spec['journal_file']
    t = p.read_text(encoding='utf-8')
    sec = '## Скрининг вариантов: результаты по пунктам'
    if sec not in t:
        raise SystemExit('журнал: нет раздела результатов скрининга')
    i = t.index(sec)
    j = t.index('\n## ', i + len(sec))
    block = t[i:j]
    if spec['journal_row'] in block:
        raise SystemExit('журнал: строка пункта уже есть')
    block = block.rstrip('\n') + '\n' + spec['journal_row'] + '\n\n'
    t = t[:i] + block + t[j:]
    t = once(t, r'Скрининг `screen-20261204a` \(пункты \d+–18, на A\)',
             f"Скрининг `screen-20261204a` (пункты {nxt or 18}–18, на A)", what='журнал, «Что дальше»')
    for old, new in spec.get('extra_journal', []):
        if t.count(old) != 1:
            raise SystemExit(f'журнал, доп. замена: найдено {t.count(old)}: {old[:70]}')
        t = t.replace(old, new)
    out[p] = t

    if write:
        for path, text in out.items():
            path.write_text(text, encoding='utf-8', newline='\n')
            print('ok', path.relative_to(repo).as_posix())
    return out


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    apply(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8')))
