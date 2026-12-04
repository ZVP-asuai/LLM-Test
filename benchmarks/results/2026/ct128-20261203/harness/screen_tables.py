#!/usr/bin/env python3
"""screen_tables.py — сводная таблица Markdown по файлам сверок каталога скрининга (для README; числа только из JSON).

Строки — в порядке пунктов скрининга (второй аргумент), внутри пункта — режим и окно в порядке матрицы.
Пометки к отклонению: * — все повторы варианта по одну сторону от медианы контроля; † — все повторы за пределами
min…max контроля. Повтор контроля (variant.effective == false) помечен в первом столбце.

    python3 -I screen_tables.py <каталог_скрининга> <порядок_пунктов_через_запятую>
    python3 -I screen_tables.py <каталог_скрининга> <порядок_пунктов_через_запятую> --readme <README.md>
        (переписать блок между маркерами `<!-- screen-tables:begin -->` … `<!-- screen-tables:end -->`)
"""
import json
import sys
from pathlib import Path

LABEL = {'3090': 'A', '3080s5': 'B', 'pair': 'C'}
ORDER = list(LABEL)
WINDOW = {'32k': '32K', '128k': '128K', '253k': '256K'}
RU = {'gain': 'прирост', 'loss': 'ухудшение', 'neutral': 'в пределах 3 %'}


def num(v, digits=1):
    return '—' if v is None else f'{v:.{digits}f}'.replace('.', ',')


def cell_text(m, name):
    """«−23,8 %* 2541,8»: отклонение медианы, пометка, медиана варианта."""
    x = m[name]
    if x.get('delta_pct') is None:
        return '—'
    mark = '†' if x.get('separated') else '*' if x.get('reproducible') else ''
    return f"{x['delta_pct']:+.1f}".replace('.', ',').replace('-', '−') + ' %' + mark + ' ' + num(x['variant_median'])


def rows(sdir, order):
    files = {p.stem[len('compare-'):]: p for p in Path(sdir).glob('compare-*.json')}
    out = []
    for vid in order:
        p = files.get(vid)
        if p is None:
            continue
        c = json.loads(p.read_text(encoding='utf-8'))
        cells = [(mode, case, cell) for mode, modes in (c.get('modes') or {}).items() for case, cell in modes.items()
                 if isinstance(cell, dict) and 'metrics' in cell]
        for mode, case, cell in sorted(cells, key=lambda x: (ORDER.index(x[0]) if x[0] in ORDER else 99,
                                                             list(WINDOW).index(x[1]) if x[1] in WINDOW else 99)):
            m = cell['metrics']
            repeat = (c.get('variant') or {}).get('effective') is False
            strict = cell.get('verdict_strict', cell['verdict'])
            name = f'`{vid}` (повтор контроля)' if repeat else f'`{vid}`'
            verdict = RU.get(cell['verdict'], cell['verdict']) + ('' if strict == cell['verdict'] else f' ({RU.get(strict, strict)})')
            out.append([name, LABEL.get(mode, mode), WINDOW.get(case, case), f"{cell['variant_valid']} / {cell['control_valid']}",
                        cell_text(m, 'prefill_tok_s'), cell_text(m, 'decode_tok_s'), cell_text(m, 'ttft_s') + ' с',
                        cell_text(m, 'total_s') + ' с', verdict])
    return out


def table(sdir, order):
    out = ['| Пункт | Режим | Окно | Действит. (вариант / контроль) | Prefill, ток/с | Decode, ток/с | TTFT, с | Запрос, с | Итог (строгий) |',
           '|---|---|---|---|---|---|---|---|---|']
    out += ['| ' + ' | '.join(r) + ' |' for r in rows(sdir, order)]
    return chr(10).join(out)


BEGIN, END = '<!-- screen-tables:begin -->', '<!-- screen-tables:end -->'


def in_readme(text, block):
    """Текст README с заменённым блоком таблицы; вне блока — ни байта не меняется."""
    if text.count(BEGIN) != 1 or text.count(END) != 1:
        raise ValueError(f'нужен ровно один блок {BEGIN} … {END}')
    a, rest = text.split(BEGIN)
    _, b = rest.split(END)
    return a + BEGIN + '\n' + block + '\n' + END + b


def in_place(readme, sdir, order):
    text = readme.read_text(encoding='utf-8')
    new = in_readme(text, table(sdir, order))
    if new != text:
        readme.write_text(new, encoding='utf-8', newline='\n')
    return new != text


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    readme = None
    if len(argv) == 4 and argv[2] == '--readme':
        readme, argv = Path(argv[3]), argv[:2]
    if len(argv) != 2:
        raise SystemExit(__doc__)
    order = [x for x in argv[1].split(',') if x]
    if readme is None:
        print(table(argv[0], order))
    else:
        print('README updated' if in_place(readme, argv[0], order) else 'README unchanged')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
