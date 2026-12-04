#!/usr/bin/env python3
"""compare_variant.py — вариант против контроля по одному фактору (GPU LAB, этап оптимизации, MASTER TASK п. 9, 14).

Читает measure.jsonl прогонов (контрольный baseline и прогон варианта через run_variant.py), берёт
действительные warm-повторы (valid, rep >= 1) и для каждого режима и окна контекста сравнивает медианы:
prefill tok/s, decode tok/s, TTFT с, длительность запроса с. Порог решения — 3 % (п. 14): gain / loss / neutral;
«воспроизводимо» — все действительные повторы варианта по одну сторону от медианы контроля. Ответы на один
и тот же вариант промпта (case, rep) сверяются по SHA-256: для правок, которые по описанию движка не меняют
результат (потоки, черновики с точной проверкой), расхождение ответа — признак числового ухода.

Контролей может быть несколько (через запятую) — прогоны одной и той же конфигурации, например baseline и его
повтор (вариант control-repeat, effective=false). Повторы контроля объединяются, а наибольшее расхождение
медиан между прогонами контроля (noise_pct) становится порогом строгого итога: gain / loss засчитывается, только
если изменение больше и 3 %, и этого разброса. Повтор контроля 04.12 (A, без изменений): prefill между запусками
в пределах 0,6 %, decode — до 7,2 % на медиане 128K (на один промпт — разный по длине текст рассуждения).

    python3 compare_variant.py <контроль>[,<контроль2>…] <каталог_варианта> <выходной_json>
"""
import json
import statistics
import sys
from pathlib import Path

METRICS = ('prefill_tok_s', 'decode_tok_s', 'ttft_s', 'total_s')     # первые две — больше лучше, последние — меньше
THRESHOLD = 3.0                                                       # % по MASTER TASK п. 14


def request_metrics(row):
    """Метрики запроса из строки measure.jsonl; None — метрика не записана."""
    t = row.get('timings') or {}
    engine = row.get('engine') or {}
    prompt = engine.get('prompt') or {}
    gpu = (row.get('whole') or {}).get('gpu') or {}
    out = {'prefill_tok_s': t.get('prompt_per_second'), 'decode_tok_s': t.get('predicted_per_second'),
           'ttft_s': row.get('ttft'), 'total_s': row.get('total_s'),
           'expert_hit_pct': (engine.get('hit_rate') or {}).get('pct'),
           'draft_accept_pct': (100.0 * prompt['drafts_accepted'] / prompt['drafts']) if prompt.get('drafts') else None,
           'pcie_rx_mib': sum(v.get('rx_mib') or 0 for v in (row.get('pcie_traffic') or {}).values()),
           'energy_j': sum((row.get('whole') or {}).get('energy_j', {}).values()),
           'core_max_c': max((g.get('core_max_c') or 0 for g in gpu.values()), default=None),
           'completion_tokens': (row.get('usage') or {}).get('completion_tokens'),
           'prompt_tokens': (row.get('usage') or {}).get('prompt_tokens')}
    return out


def load_run(run):
    """{режим: {окно: [строки warm-повторов]}} и описание из summary.json."""
    run = Path(run)
    modes = {}
    for measure in sorted(run.glob('*/measure.jsonl')):
        for line in measure.read_text(encoding='utf-8').splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get('case') == 'warmup' or row.get('rep', -1) < 1:
                continue
            modes.setdefault(measure.parent.name, {}).setdefault(str(row.get('case')), []).append(row)
    summary = run / 'summary.json'
    return modes, (json.loads(summary.read_text(encoding='utf-8')) if summary.exists() else {})


def median(values):
    values = [v for v in values if v is not None]
    return round(statistics.median(values), 3) if values else None


def status(delta):
    if delta is None:
        return 'NOT AVAILABLE'
    return 'gain' if delta >= THRESHOLD else 'loss' if delta <= -THRESHOLD else 'neutral'


def verdict_of(cell, key='status'):
    """Итог ячейки по статусам скоростей и времени запроса: прирост — если он есть и нет ухудшений."""
    speeds = [cell['metrics'][m][key] for m in METRICS[:2]]
    total = cell['metrics']['total_s'][key]
    return ('gain' if 'gain' in speeds and 'loss' not in speeds and total != 'loss'
            else 'loss' if 'loss' in speeds or total == 'loss' else 'neutral')


def compare_cell(control_rows, variant_rows, runs=None):
    """Ячейка «режим × окно». runs — строки контроля по прогонам {имя: [строки]}: при двух и более прогонах
    разброс медиан между ними даёт noise_pct и строгий итог (status_strict, verdict_strict)."""
    c = [r for r in control_rows if r.get('valid')]
    v = [r for r in variant_rows if r.get('valid')]
    cm, vm = [request_metrics(r) for r in c], [request_metrics(r) for r in v]
    cell = {'control_valid': len(c), 'variant_valid': len(v), 'control_invalid': len(control_rows) - len(c),
            'variant_invalid': len(variant_rows) - len(v),
            'variant_invalid_reasons': sorted({x for r in variant_rows if not r.get('valid') for x in r.get('invalid_reasons', [])}),
            'metrics': {}}
    for name in METRICS + ('expert_hit_pct', 'draft_accept_pct', 'pcie_rx_mib', 'energy_j', 'core_max_c', 'completion_tokens'):
        cmed, vmed = median([m[name] for m in cm]), median([m[name] for m in vm])
        delta = round(100.0 * (vmed - cmed) / cmed, 2) if cmed and vmed is not None else None
        entry = {'control_median': cmed, 'variant_median': vmed, 'delta_pct': delta,
                 'control_values': [m[name] for m in cm], 'variant_values': [m[name] for m in vm]}
        if name in METRICS:
            higher_better = name in ('prefill_tok_s', 'decode_tok_s')
            signed = delta if higher_better else (-delta if delta is not None else None)      # в сторону «лучше» — положительно
            entry['status'] = status(signed)
            vals = [m[name] for m in vm if m[name] is not None]                                # все повторы по одну сторону медианы контроля
            entry['reproducible'] = bool(vals and cmed and signed) and (
                min(vals) > cmed if signed > 0 else max(vals) < cmed)
            cvals = [m[name] for m in cm if m[name] is not None]
            entry['control_min'] = min(cvals) if cvals else None
            entry['control_max'] = max(cvals) if cvals else None
            # все повторы варианта за пределами разброса контроля (min…max объединённых прогонов)
            entry['separated'] = bool(vals and cvals and signed) and (min(vals) > max(cvals) if signed > 0 else max(vals) < min(cvals))
            noise = None
            per_run = [median([request_metrics(r)[name] for r in rows if r.get('valid')]) for rows in (runs or {}).values()]
            per_run = [x for x in per_run if x is not None]
            if len(per_run) > 1:                                                            # наибольшее расхождение медиан двух прогонов контроля, % от меньшей
                noise = round(max(abs(a - b) / min(a, b) * 100.0 for a in per_run for b in per_run), 2)
            entry['noise_pct'] = noise
            entry['status_strict'] = (status(signed) if noise is None or signed is None else
                                      'gain' if signed > max(THRESHOLD, noise) else 'loss' if signed < -max(THRESHOLD, noise) else 'neutral')
        cell['metrics'][name] = entry
    # ответы на одинаковые промпты (у нескольких прогонов контроля — набор хешей по (case, rep))
    c_hash = {}
    for r in c:
        c_hash.setdefault((str(r['case']), r['rep']), set()).add(r.get('answer_sha256'))
    same = differ = 0
    for r in v:
        hs = c_hash.get((str(r['case']), r['rep']))
        if not hs:
            continue
        if hs == {r.get('answer_sha256')}:
            same += 1
        else:
            differ += 1
    cell['answers'] = {'identical': same, 'different': differ}
    cell['verdict'] = verdict_of(cell)
    cell['verdict_strict'] = verdict_of(cell, 'status_strict')
    return cell


def compare(control_run, variant_run):
    """control_run — один или несколько каталогов контроля через запятую (повторы одной конфигурации)."""
    names = [x for x in str(control_run).split(',') if x]
    loaded = [(Path(n).name, *load_run(n)) for n in names]
    control = {}
    for _, modes, _ in loaded:
        for mode, cases in modes.items():
            for case, rows in cases.items():
                control.setdefault(mode, {}).setdefault(case, []).extend(rows)
    variant, variant_summary = load_run(variant_run)
    out = {'control_run': ','.join(Path(n).name for n in names), 'variant_run': Path(variant_run).name,
           'control_runs': [{'run': name, 'harness_sha256': summary.get('harness_sha256'), 'variant': summary.get('variant')}
                            for name, _, summary in loaded],
           'control_harness_sha256': loaded[0][2].get('harness_sha256'),
           'variant_harness_sha256': variant_summary.get('harness_sha256'),
           'variant': variant_summary.get('variant'), 'threshold_pct': THRESHOLD, 'modes': {}, 'complete': variant_summary.get('complete')}
    for mode in sorted(set(control) & set(variant)):
        out['modes'][mode] = {}
        for case in sorted(set(control[mode]) & set(variant[mode])):
            runs = {n: modes.get(mode, {}).get(case, []) for n, (_, modes, _) in zip(names, loaded)}   # ключ — путь: имена каталогов повторов совпадают
            out['modes'][mode][case] = compare_cell(control[mode][case], variant[mode][case], runs)
        missing = sorted(set(control[mode]) ^ set(variant[mode]))
        if missing:
            out['modes'][mode]['not_compared'] = missing
    out['modes_not_compared'] = sorted(set(control) ^ set(variant))
    cells = [cell for cells in out['modes'].values() for cell in cells.values() if isinstance(cell, dict)]
    for key in ('verdict', 'verdict_strict'):
        verdicts = [cell[key] for cell in cells]
        out[key] = ('gain' if verdicts and all(x == 'gain' for x in verdicts) else
                    'loss' if 'loss' in verdicts else 'gain' if 'gain' in verdicts else 'neutral')
    return out


def markdown(out):
    names = {'prefill_tok_s': 'prefill tok/s', 'decode_tok_s': 'decode tok/s', 'ttft_s': 'TTFT с', 'total_s': 'запрос с'}
    vid = out["variant"]["id"] if out.get("variant") else "?"
    lines = [f'## Вариант {vid} против контроля — порог {out["threshold_pct"]:.0f} %',
             '', f'Контроль: {out["control_run"]}.', '',
             '| Режим | Окно | Действит. (к/в) | ' + ' | '.join(names.values())
             + ' | Разброс контроля, % (decode) | Кэш % | Черновик % | Ответы (same/diff) | Итог | Строгий итог |',
             '|---|---|---|---|---|---|---|---|---|---|---|---|']
    for mode, cells in out['modes'].items():
        for case, cell in cells.items():
            if not isinstance(cell, dict):
                continue
            m = cell['metrics']
            fmt = lambda n: ('%+.1f %%' % m[n]['delta_pct']) if m[n]['delta_pct'] is not None else 'н/д'   # noqa: E731
            num = lambda x: 'н/д' if x is None else (f'{x:.1f}' if isinstance(x, float) else str(x))   # noqa: E731
            noise = m['decode_tok_s'].get('noise_pct')
            lines.append(f'| {mode} | {case} | {cell["control_valid"]}/{cell["variant_valid"]} | '
                         + ' | '.join(fmt(n) for n in METRICS)
                         + f' | {num(noise)} | {num(m["expert_hit_pct"]["variant_median"])} | {num(m["draft_accept_pct"]["variant_median"])} | '
                         f'{cell["answers"]["identical"]}/{cell["answers"]["different"]} | {cell["verdict"]} | {cell["verdict_strict"]} |')
    lines += ['', f'Итог: {out["verdict"]}; строгий итог (изменение больше разброса между прогонами контроля): {out["verdict_strict"]}.']
    return chr(10).join(lines)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) < 2:
        raise SystemExit(__doc__)
    for name in [x for x in argv[0].split(',') if x]:
        described = (load_run(name)[1] or {}).get('variant') or {}
        if described.get('effective'):
            raise SystemExit(f'{name}: прогон с изменённой конфигурацией ({described.get("id")}) не может быть контролем')
    out = compare(argv[0], argv[1])
    text = markdown(out)
    print(text)
    if len(argv) > 2:
        Path(argv[2]).parent.mkdir(parents=True, exist_ok=True)
        Path(argv[2]).write_text(json.dumps(out, ensure_ascii=False, indent=1) + chr(10), encoding='utf-8')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
