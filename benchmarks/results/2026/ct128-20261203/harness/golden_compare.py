#!/usr/bin/env python3
"""golden_compare.py — сверка двух прогонов GOLDEN по их golden-summary.json: части вне матрицы одиночных запросов.

Матрицу (prefill / decode / ttft / время запроса по окнам, парно по ответам, с оценкой шума) сверяет
compare_variant.py — формальный вердикт остаётся за ним. Здесь — то, что есть только в GOLDEN:

- prefix (сеанс с одним запросом): повтор того же промпта и продолжение диалога — время до первого токена,
  время и скорость decode, переиспользование кэша (cached_tokens), совпадение ответа с базой (answer_restored);
- matched (числа) и matched-ru (русский текст): decode без разброса длины рассуждения;
- parallel (2 / 3 / 4 одновременных запроса): суммарная производительность пакета, время пакета, энергия,
  decode и ttft на запрос, ожидание вне prefill, ошибки.

    python3 golden_compare.py <контроль.json> <вариант.json> [--json=<выход>] [--markdown=<выход>]

Разница — медианы повтора (p50), % к контролю; положительная — вариант быстрее. Порог — THRESHOLD из
compare_variant; статус gain / loss / neutral ставится при ≥ 2 повторах с обеих сторон, иначе «n<2»
(ориентировочно). Части, окна и уровни, которых нет хотя бы в одном прогоне, пропускаются и перечисляются
в notes. Итог части: gain — есть выигрыш и нет проигрышей; loss — есть проигрыш; иначе neutral; сценарий base
в итог prefix не входит (новая фикстура — то же, что матрица).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare_variant import THRESHOLD, status   # noqa: E402

PARTS = ('prefix', 'matched', 'parallel')
# (сценарий, показатель, «больше — лучше»; None — только значения, без разницы)
PREFIX = [('repeat', 'ttft_s', False), ('repeat', 'total_s', False), ('repeat', 'decode_tok_s', True),
          ('repeat', 'cached_tokens', None), ('repeat', 'prompt_tokens', None),
          ('dialogue', 'ttft_s', False), ('dialogue', 'total_s', False), ('dialogue', 'decode_tok_s', True),
          ('dialogue', 'cached_tokens', None), ('dialogue', 'prompt_tokens', None),
          ('base', 'ttft_s', False), ('base', 'total_s', False), ('base', 'decode_tok_s', True),
          ('base', 'prefill_tok_s', True)]
TITLE = {'matched': 'matched', 'matched_ru': 'matched-ru'}          # ключ golden-summary → название
# (показатель, «больше — лучше»; None — только значения, без разницы)
MATCHED = [('decode_tok_s', True), ('total_s', False), ('ttft_s', False), ('output_tokens', None)]
BATCH = [('aggregate_output_tok_s', True), ('batch_wall_s', False),
         ('batch_energy_j_per_1k_output_tokens', False), ('batch_output_tokens', None),
         ('wait_outside_prefill_s', False)]
REQUEST = [('decode_tok_s', True), ('ttft_s', False), ('total_s', False), ('output_tokens', None)]


def n_of(d):
    """Число повторов в распределении (словарь p50 / min / max…); у пустого или числа — 0."""
    return d.get('n', 0) if isinstance(d, dict) else 0


def p50(d):
    return d.get('p50') if isinstance(d, dict) and d.get('n') else None


def gain(control, variant, higher):
    """Изменение медианы, % к контролю: положительное — вариант лучше (для времени — меньше)."""
    if not control or variant is None:
        return None
    return round(100.0 * ((variant - control) if higher else (control - variant)) / control, 2)


def row(part, label, metric, control, variant, higher, scenario=None):
    c, v = p50(control), p50(variant)
    nc, nv = n_of(control), n_of(variant)
    delta = gain(c, v, higher) if higher is not None else None
    st = '—' if delta is None else (status(delta) if min(nc, nv) >= 2 else 'n<2')
    return dict(part=part, label=label, metric=metric, control=c, variant=v, delta_pct=delta, n=[nc, nv],
                status=st, scenario=scenario)


def info(part, label, metric, control, variant, scenario=None):
    """Значения без разницы: счётчики, температура, списки; пустое с обеих сторон — не строка."""
    if control is None and variant is None:
        return None
    return dict(part=part, label=label, metric=metric, control=control, variant=variant, delta_pct=None,
                n=None, status='—', scenario=scenario)


def both_ways(mine, other, what, unit):
    """Примечания об окнах (уровнях), которые есть только в одном из прогонов; my — имена контроля, other — варианта."""
    return ([f"{what}: {unit} {x} нет в варианте" for x in sorted(set(mine) - set(other))]
            + [f"{what}: {unit} {x} нет в контроле" for x in sorted(set(other) - set(mine), key=str)])


def compare_prefix(control, variant):
    rows, notes = [], []
    mine = {c['case']: c for c in control.get('prefix') or []}
    other = {c['case']: c for c in variant.get('prefix') or []}
    notes += both_ways(mine, other, 'prefix', 'окно')
    for case, cell in mine.items():
        v = other.get(case)
        if not v:
            continue
        for scenario, metric, higher in PREFIX:
            if scenario in cell and scenario in v:
                rows.append(row('prefix', f"{case} {scenario}", metric, cell[scenario].get(metric),
                                v[scenario].get(metric), higher, scenario))
        for scenario in ('repeat', 'dialogue'):
            a, b = cell.get(scenario), v.get(scenario)
            if a and b:
                label = f"{case} {scenario}"
                rows.append(info('prefix', label, 'answer_restored / valid',
                                 f"{a.get('answer_restored')} / {a.get('valid')}",
                                 f"{b.get('answer_restored')} / {b.get('valid')}", scenario))
                rows.append(info('prefix', label, 'core_max_c', a.get('core_max_c'), b.get('core_max_c'), scenario))
    return rows, notes


def compare_matched(control, variant):
    rows, notes = [], []
    for key, title in TITLE.items():
        c, v = control.get(key), variant.get(key)
        if not c or not v:
            if c or v:
                notes.append(f"{title}: часть есть только в {'варианте' if v else 'контроле'}")
            continue
        for metric, higher in MATCHED:
            rows.append(row('matched', title, metric, c.get(metric), v.get(metric), higher, title))
        for metric in ('distinct_answers', 'cyrillic_words', 'core_max_c'):
            rows.append(info('matched', title, metric, c.get(metric), v.get(metric), title))
    return rows, notes


def counts(cell):
    """Окно parallel с добавленной строкой «пакетов без ошибок / всего»."""
    return dict(cell, **{'batches_all_valid / batches': f"{cell.get('batches_all_valid')} / {cell.get('batches')}"})


def compare_parallel(control, variant):
    rows, notes = [], []
    mine = {c['parallel']: c for c in control.get('parallel') or []}
    levels = {c['parallel']: c for c in variant.get('parallel') or []}
    notes += both_ways(mine, levels, 'parallel', 'уровень')
    for level, cell in mine.items():
        v = levels.get(level)
        if not v:
            continue
        own = {c['case']: c for c in cell['cases']}
        cases = {c['case']: c for c in v['cases']}
        notes += both_ways(own, cases, f'parallel {level}', 'окно')
        for k in ('guard', 'error'):                       # состояние сеанса уровня — один раз, до окон
            rows.append(info('parallel', f"сеанс × {level}", f'session.{k}',
                             (cell.get('session') or {}).get(k), (v.get('session') or {}).get(k), str(level)))
        for case, c in own.items():
            w = cases.get(case)
            if not w:
                continue
            label = f"{case} × {level}"
            for metric, higher in BATCH:
                rows.append(row('parallel', label, metric, c.get(metric), w.get(metric), higher, str(level)))
            for metric, higher in REQUEST:
                rows.append(row('parallel', label + ' / запрос', metric, (c.get('per_request') or {}).get(metric),
                                (w.get('per_request') or {}).get(metric), higher, str(level)))
            for metric in ('batches_all_valid / batches', 'errors'):
                rows.append(info('parallel', label, metric, counts(c).get(metric), counts(w).get(metric), str(level)))
    return rows, notes


def part_verdict(rows):
    """Итог части по строкам со статусом: gain — есть выигрыш и нет проигрышей; loss — есть проигрыш; иначе neutral."""
    sts = [r['status'] for r in rows if r['status'] in ('gain', 'loss', 'neutral')]
    if not rows:
        return '—'
    if not sts:
        return 'n<2'
    return 'gain' if 'gain' in sts and 'loss' not in sts else 'loss' if 'loss' in sts else 'neutral'


def compare(control, variant):
    """Сводка двух golden-summary.json: строки, примечания, итог частей (base в итог prefix не входит)."""
    rows, notes = [], []
    for fn in (compare_prefix, compare_matched, compare_parallel):
        r, n = fn(control, variant)
        rows += [x for x in r if x is not None]
        notes += n
    return {'threshold_pct': THRESHOLD, 'rows': rows, 'notes': notes,
            'verdict': {p: part_verdict([r for r in rows if r['part'] == p and r['scenario'] != 'base'])
                        for p in PARTS}}


def fmt(x):
    if x is None:
        return '—'
    return f'{x:.3f}'.rstrip('0').rstrip('.') if isinstance(x, float) else str(x)


def markdown(result):
    """Таблица Markdown: часть | ряд | показатель | контроль | вариант | % | n (к/в) | статус."""
    out = ['| Часть | Ряд | Показатель | Контроль | Вариант | % | n (к/в) | Статус |',
           '|---|---|---|---|---|---|---|---|']
    for r in result['rows']:
        n = '—' if r['n'] is None else f'{r["n"][0]}/{r["n"][1]}'
        out.append(f"| {r['part']} | {r['label']} | {r['metric']} | {fmt(r['control'])} | {fmt(r['variant'])} | "
                   f"{fmt(r['delta_pct'])} | {n} | {r['status']} |")
    text = '\n'.join(out) + '\n'
    return text + ''.join(f'\nПримечание: {x}.\n' for x in result['notes'])


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    args = [x for x in argv if not x.startswith('--')]
    out = {}
    for x in argv:
        for key in ('json', 'markdown'):
            if x.startswith(f'--{key}='):
                out[key] = x.split('=', 1)[1]
    if len(args) != 2 or len(argv) != len(args) + len(out):
        raise SystemExit(__doc__)
    load = lambda p: json.loads(Path(p).read_text(encoding='utf-8'))   # noqa: E731
    control, variant = load(args[0]), load(args[1])
    result = dict(compare(control, variant), control=args[0], variant=args[1],
                  control_profile=(control.get('variant') or {}).get('id'),
                  variant_profile=(variant.get('variant') or {}).get('id'))
    text = markdown(result)
    print(text, end='')
    for key, data in (('json', json.dumps(result, ensure_ascii=False, indent=1) + '\n'),
                      ('markdown', text)):
        if out.get(key):
            Path(out[key]).parent.mkdir(parents=True, exist_ok=True)
            Path(out[key]).write_text(data, encoding='utf-8', newline='\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
