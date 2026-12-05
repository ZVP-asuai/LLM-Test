# -*- coding: utf-8 -*-
"""stage3_readme.py <корень результатов> <выход README> <каталог прогона>… [--only=<tag>,…] [--notes=<json>]
— таблицы README этапа 3 по файлам compare-*.json (сравнение варианта с контролем; compare_variant.compare).
Числа берутся только из JSON; пояснения к вариантам — словарь NOTE (или файл --notes: {tag: {"note": …, "status": …}}).
Каталоги прогона — например stage3-20261205a (файлы compare-<tag>.json внутри); --only — только перечисленные записи
(одноимённые сверки с другим контролем — compare-<tag>-<suffix>.json — в таблицу не попадают)."""
import argparse
import json
import sys
from pathlib import Path

W = {'32k': '32K', '64k': '64K', '128k': '128K', '253k': '256K'}
MODE = {'3090': 'A', '3080s5': 'B', 'pair': 'C'}
# пояснение (вердикт по замеру) — по тегу варианта
NOTE = {
    '3090-s3-dv-lab': '**REJECTED** (нет выигрыша): decode ниже контроля во всех окнах, ответы совпали',
    '3090-s3-l3pf': '**REJECTED** (проигрыш): подгрузка экспертов CPU-пулом отнимает ядра у промпта и decode',
    '3090-s3-dotx4-def': '**REJECTED** (проигрыш): общие ядра dot на CPU замедляют; в профиле остаётся `STRATA_DOT_X4=0`',
    '3080s5-s3-dv-lab': '**REJECTED** (нейтрален): разброс контроля больше эффекта',
    'pair-s3-peer-r4096': '**PENDING**: decode +9–15 %, но prefill на одной карте — запрос конец-к-концу дольше; '
                          'решение после проверки параллельностью 2–4',
}
STATUS = {'3090-s3-dv-lab': 'REJECTED', '3090-s3-l3pf': 'REJECTED', '3090-s3-dotx4-def': 'REJECTED',
          '3080s5-s3-dv-lab': 'REJECTED', 'pair-s3-peer-r4096': 'PENDING'}


def changes(v):
    parts = []
    for d in v.get('args') or []:
        parts.append(f"`{d['flag']} {d['new']}`" + (f" (было {d['old']})" if d.get('old') not in (None, '') else ''))
    for d in v.get('env') or []:
        parts.append(f"`{d['name']}={d['new']}`" if d.get('new') is not None else f"`{d['name']}` убрана")
    return '; '.join(parts) or 'без правок (контроль)'


def pct(x):
    return '—' if x is None else f'{x:+.1f}'


def short(m, key):
    x = m.get(key)
    if not x or x.get('delta_pct') is None:
        return '—'
    return f"{pct(x['delta_pct'])}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('root')
    ap.add_argument('out')
    ap.add_argument('runs', nargs='+')
    ap.add_argument('--only', default='')
    ap.add_argument('--notes', default='')
    a = ap.parse_args()
    R, OUT = Path(a.root), Path(a.out)
    only = set(filter(None, a.only.split(',')))
    note, status = dict(NOTE), dict(STATUS)
    if a.notes:
        for tag, d in json.loads(Path(a.notes).read_text(encoding='utf-8')).items():
            note[tag], status[tag] = d['note'], d['status']

    rows, head = [], []
    for run in a.runs:
        for f in sorted((R / run).glob('compare-*.json')):
            tag = f.stem[len('compare-'):]
            if only and tag not in only:
                continue
            d = json.loads(f.read_text(encoding='utf-8'))
            mode = next(iter(d['modes']))
            cells = d['modes'][mode]
            v = d.get('variant') or {}
            for case in ('32k', '64k', '128k', '253k'):
                c = cells.get(case)
                if not c or not c.get('metrics'):
                    continue
                m = c['metrics']
                dec = m.get('decode_tok_s') or {}
                rows.append(f"| {MODE[mode]} | `{tag.split('-', 1)[1]}` | {W[case]} | {c['control_valid']}/{c['variant_valid']} | "
                            f"{short(m, 'prefill_tok_s')} | {pct(dec.get('delta_pct'))} ({(dec.get('status_strict') or '').replace('gain', 'выигрыш').replace('loss', 'проигрыш').replace('neutral', 'нейтрально')}) | "
                            f"{short(m, 'ttft_s')} | {short(m, 'total_s')} | "
                            f"{(c.get('answers') or {}).get('identical', '—')}/{(c.get('answers') or {}).get('different', '—')} |")
            ctl = ', '.join(f"`{Path(x['run']).name}`" for x in d.get('control_runs') or [])
            head.append((MODE[mode], tag, changes(v), ctl, d.get('variant', {}).get('file_sha256', '')[:16],
                         d.get('variant_harness_sha256', '')[:16], note.get(tag, ''), status.get(tag, 'PENDING')))

    text = ['| Конфигурация | Вариант | Окно | Действительных повторов (контроль/вариант) | Prefill, % | Decode, % (строгий статус) | TTFT, % | Запрос, % | Ответы совпали/различаются |',
            '|---|---|---:|---:|---:|---:|---:|---:|---:|'] + rows
    text2 = ['| Конфигурация | Запись | Правка | Контроль | Файл варианта, SHA-256 | Harness, SHA-256 | Итог | Статус |',
             '|---|---|---|---|---|---|---|---|']
    for mode, tag, ch, ctl, fsha, hsha, n, st in head:
        text2.append(f"| {mode} | `{tag}` | {ch} | {ctl} | `{fsha}…` | `{hsha}…` | {n} | **{st}** |")
    OUT.write_text('<!-- TABLES -->\n' + '\n'.join(text) + '\n\n' + '\n'.join(text2) + '\n', encoding='utf-8')
    print(f'{len(rows)} строк таблиц по {len(head)} записям → {OUT}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
