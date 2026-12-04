#!/usr/bin/env python3
"""summarize_quality.py — сводка прогона набора качества (run_quality.py) в один компактный JSON.

Читает <прогон>/summary.json, manifest.json и по каждому режиму requests.jsonl, results.jsonl, session.json.
Пишет <результаты>/quality-<имя_прогона>.json (сводка этого прогона) и <результаты>/quality.json (последняя
сводка — её читает страница) и печатает таблицу Markdown. Сырые ответы и рассуждения остаются в requests.jsonl
прогона; в сводку попадают вердикты, фактические токены, переиспользование кэша и телеметрия.

    python3 -I summarize_quality.py <каталог_прогона> <каталог_результатов>
"""
import json
import sys
from pathlib import Path

MODE = {'3090': ('A', 'RTX 3090 · слот 1'), '3080s5': ('B', 'RTX 3080 20 GB · слот 5'),
        '3080s6': ('B2', 'RTX 3080 20 GB · слот 6 — диагностика'), 'pair': ('C', 'две RTX 3080 · слоты 5+6')}   # B2 в официальную матрицу не входит
ENGINE = {'name': 'Strata', 'package_version': '0.2.23', 'component_version': '0.1.70', 'control': '0.1.70',
          'sha256': 'b8f63e4dabc4b7e9266cbfb09d9f744da10722f636c03b4fdde8cbd8f059d2f2'}
MODEL = {'name': 'Qwen3.8 Flash Next', 'variant': 'UD-Q4_K_XL', 'draft': 'dflash2 q4_0-selq4'}
CONTEXT_WORD = {'short': 'короткий', 'long': '~128K'}


def jsonl(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def steps_of(requests, task, rep):
    return [r for r in requests if r.get('task') == task and r.get('rep') == rep]


def why_failed(result, steps):
    """Короткая причина незачёта: сбой запроса, обрезанный ответ, нет рассуждения, неверный ответ."""
    if 'error' in (result.get('detail') or {}):
        return 'request failed: ' + str(result['detail']['error'])[:200]
    if any(r.get('finish') == 'length' for r in steps):
        return 'output budget exhausted (finish=length)'
    if any(r.get('thinking', True) and not r.get('reasoning_chars') for r in steps):
        return 'no reasoning'
    if any(r.get('finish') not in ('stop', 'tool_calls') for r in steps):
        return 'abnormal finish: ' + ', '.join(sorted({str(r.get('finish')) for r in steps}))
    return 'wrong answer'


def task_row(result, requests, uuids):
    steps = steps_of(requests, result['task'], result['rep'])
    gpu = [s['whole']['gpu'][u] for s in steps for u in uuids if u in s.get('whole', {}).get('gpu', {})]
    prompt = [(s.get('engine') or {}).get('prompt') or {} for s in steps]

    def col(fn):
        return [v for v in (fn(s) for s in steps) if v is not None]
    row = {'task': result['task'], 'context': result['context'], 'rep': result['rep'], 'passed': result['passed'],
           'why': None if result['passed'] else why_failed(result, steps),
           'requests': len(steps), 'total_s': result.get('total_s'), 'finished': result.get('finished'),
           'prompt_tokens': col(lambda s: s['usage'].get('prompt_tokens')),
           'completion_tokens': col(lambda s: s['usage'].get('completion_tokens')),
           'reused_tokens': [p.get('reused') for p in prompt],
           'reasoning_chars': col(lambda s: s.get('reasoning_chars')),
           'finish': col(lambda s: s.get('finish')),
           'prefill_tok_s': [p.get('prompt_tps') for p in prompt],
           'decode_tok_s': [p.get('gen_tps') for p in prompt],
           'request_s': col(lambda s: s.get('total_s')),
           'cooldown_reached': col(lambda s: (s.get('cooldown') or {}).get('reached')),
           'core_max_c': max((g['core_max_c'] for g in gpu), default=None),
           'power_max_w': max((g['power_max_w'] for g in gpu), default=None),
           'energy_j': round(sum(s['whole'].get('energy_j', {}).get(u, 0) for s in steps
                                 for u in uuids if u in s.get('whole', {}).get('energy_j', {})), 0),
           'detail': result.get('detail')}
    return row


def mode_summary(mode, run, manifest_tasks):
    """Сводка одного режима: сдано/всего, по каждому заданию — факт запросов, телеметрия, причина незачёта."""
    d = run / mode
    if not (d / 'results.jsonl').exists() and not (d / 'session.json').exists():
        return None
    session = json.loads((d / 'session.json').read_text(encoding='utf-8')) if (d / 'session.json').exists() else {}
    requests, results = jsonl(d / 'requests.jsonl'), jsonl(d / 'results.jsonl')
    uuids = session.get('uuids') or []
    letter, label = MODE.get(mode, (mode.upper(), mode))
    rows = [task_row(r, requests, uuids) for r in results]
    warm = [r for r in requests if r.get('task') == 'warmup']
    all_steps = [r for r in requests if r.get('task') != 'warmup']
    expected = [(t['id'], rep) for rep in range(session.get('reps', 1)) for t in manifest_tasks]
    done = {(r['task'], r['rep']) for r in results}
    missing = [f'{t}/r{rep}' for t, rep in expected if (t, rep) not in done]
    gpu = [s['whole']['gpu'][u] for s in all_steps for u in uuids if u in s.get('whole', {}).get('gpu', {})]
    drafted = [p for s in all_steps for p in [(s.get('engine') or {}).get('prompt') or {}] if p.get('drafts')]
    return {'mode': mode, 'letter': letter, 'label': label, 'slots': session.get('slots'), 'uuids': uuids,
            'passed': sum(1 for r in results if r['passed']), 'total': len(results),
            'requests_planned': sum(t['requests'] for t in manifest_tasks) * session.get('reps', 1),
            'requests_done': len(all_steps), 'missing': missing,
            'request_seconds': round(sum(x for r in rows for x in r['request_s']), 1),      # сумма времени запросов без ожидания охлаждения
            'draft_accept_pct': (round(100.0 * sum(p['drafts_accepted'] for p in drafted) / sum(p['drafts'] for p in drafted), 1)
                                 if drafted else None),
            'complete': session.get('complete'), 'error': session.get('error'), 'skipped': session.get('skipped'),
            'started': session.get('started'), 'finished': session.get('finished'),
            'cold_start': {k: v for k, v in (session.get('cold_start') or {}).items() if k != 'health'},
            'max_context': ((session.get('cold_start') or {}).get('health') or {}).get('max_context'),
            'warmup_ok': bool(warm) and 'PONG' in (warm[0].get('content') or '').upper(),
            'kmd_version': session.get('kmd_version'), 'power_limit_w': session.get('power_limit_w'),
            'engine_stop': session.get('engine_stop'), 'guard': session.get('guard'),
            'telemetry_errors': session.get('telemetry_errors'),
            'foreign_processes_other_gpus': len(session.get('foreign_processes_other_gpus') or []),
            'replays_before': session.get('replays_before'), 'replays_delta': session.get('replays_delta'),
            'limits': session.get('limits'),
            'core_max_c': max((g['core_max_c'] for g in gpu), default=None),
            'power_max_w': max((g['power_max_w'] for g in gpu), default=None),
            'vram_max_mib': max((g['vram_max_mib'] for g in gpu), default=None),
            'energy_j': round(sum(r['energy_j'] for r in rows), 0),
            'cooldown_not_reached': sum(1 for s in all_steps if not (s.get('cooldown') or {}).get('reached')),
            'tasks': rows}


def effort_summary(run):
    """Вердикт независимой проверки уровня рассуждения (effort_check.py → <прогон>/effort-check.json); None — проверки нет."""
    path = run / 'effort-check.json'
    if not path.exists():
        return None
    effort = json.loads(path.read_text(encoding='utf-8'))
    return {k: effort.get(k) for k in ('verdict', 'requests_checked', 'requests_mismatched', 'run_kind', 'template_sha256',
                                       'instruction_xhigh')}


def summarize(run):
    """Сводка прогона целиком (без записи на диск)."""
    run = Path(run)
    summary = json.loads((run / 'summary.json').read_text(encoding='utf-8')) if (run / 'summary.json').exists() else {}
    manifest = json.loads((run / 'manifest.json').read_text(encoding='utf-8')) if (run / 'manifest.json').exists() else {}
    tasks = manifest.get('tasks') or []
    modes = [m for m in (mode_summary(mode, run, tasks) for mode in MODE if (run / mode).is_dir()) if m]
    out = {'run_id': summary.get('run_dir') or run.name,      # Run ID из summary.json прогона, а не из имени каталога-копии
           'engine': ENGINE, 'model': MODEL, 'started': summary.get('started'),
           'finished': summary.get('finished'), 'complete': summary.get('complete'),
           'interrupted': summary.get('interrupted'), 'harness_sha256': summary.get('harness_sha256'),
           'effort_check': effort_summary(run),
           'options': summary.get('options'), 'power_limit_expected': summary.get('power_limit_expected'),
           'manifest': ({k: v for k, v in manifest.items() if k != 'prompt_tokens'} if manifest else None),
           'modes': modes,
           'score': {m['letter']: f'{m["passed"]}/{m["total"]}' for m in modes},
           'matrix': {t['id']: {m['letter']: next((r['passed'] for r in m['tasks'] if r['task'] == t['id'] and r['rep'] == 0),
                                                 None) for m in modes} for t in tasks}}
    return out


def markdown(out):
    lines = ['### Набор качества: сдано заданий (верный ответ + рассуждение + ответ не обрезан)\n',
             '| Конф. | Сдано | Запросов | Холодный старт, с | Пик ядра, °C | Пик мощности, Вт | Энергия, кДж |',
             '|---|---:|---:|---:|---:|---:|---:|']
    for m in out['modes']:
        cs = m['cold_start'].get('cold_start_s')
        energy = f'{m["energy_j"] / 1000:.0f}' if m['energy_j'] else '—'
        lines.append(f'| {m["letter"]} | {m["passed"]}/{m["total"]} | {m["requests_done"]}/{m["requests_planned"]} | {cs} | '
                     f'{m["core_max_c"]} | {m["power_max_w"]} | {energy} |')
    effort = out.get('effort_check')
    if effort:
        lines += ['', f'Уровень рассуждения (effort_check.py): {effort["verdict"]} — '
                         f'{effort["requests_checked"] - (effort["requests_mismatched"] or 0)} из {effort["requests_checked"]} запросов '
                         'совпали только с ожидаемым уровнем (xhigh; разогрев — без рассуждения).']
    lines += ['', '| Задание | ' + ' | '.join(m['letter'] for m in out['modes']) + ' | Токены промпта | Причина незачёта |',
              '|---|' + '---|' * len(out['modes']) + '---:|---|']
    for task in (out['manifest'] or {}).get('tasks', []):
        cells, why = [], set()
        for m in out['modes']:
            row = next((r for r in m['tasks'] if r['task'] == task['id'] and r['rep'] == 0), None)
            cells.append('—' if row is None else ('да' if row['passed'] else 'нет'))
            if row and not row['passed']:
                why.add(row['why'])
        tokens = next((r['prompt_tokens'] for m in out['modes'] for r in m['tasks']
                       if r['task'] == task['id'] and r.get('prompt_tokens')), None)
        token_text = '—' if not tokens else (str(tokens[0]) if len(tokens) == 1 else ' → '.join(map(str, tokens)))
        lines.append(f'| {task["id"]} ({CONTEXT_WORD.get(task["context"], task["context"])}) | ' + ' | '.join(cells)
                     + f' | {token_text} | {", ".join(sorted(why)) or "—"} |')
    # время запросов по заданию: сумма шагов без ожидания охлаждения, в скобках — токены вывода (длина рассуждения
    # у конфигураций различается, поэтому время задания между конфигурациями сравнивать нельзя)
    lines += ['', 'Время запросов по заданию, с (в скобках — токены вывода)', '| Задание | ' + ' | '.join(m['letter'] for m in out['modes']) + ' |',
              '|---|' + '---:|' * len(out['modes'])]
    for task in (out['manifest'] or {}).get('tasks', []):
        cells = []
        for m in out['modes']:
            r = next((r for r in m['tasks'] if r['task'] == task['id'] and r['rep'] == 0), None)
            cells.append('—' if r is None or not r['request_s'] else f'{sum(r["request_s"]):.1f} ({sum(r["completion_tokens"])})')
        lines.append(f'| {task["id"]} ({CONTEXT_WORD.get(task["context"], task["context"])}) | ' + ' | '.join(cells) + ' |')
    lines.append('| Сумма запросов | ' + ' | '.join(str(m['request_seconds']) for m in out['modes']) + ' |')
    return '\n'.join(lines)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        raise SystemExit(__doc__)
    run, out = Path(argv[0]), Path(argv[1])
    result = summarize(run)
    out.mkdir(parents=True, exist_ok=True)
    text = json.dumps(result, ensure_ascii=False, indent=1) + '\n'
    (out / f'quality-{result["run_id"]}.json').write_text(text, encoding='utf-8')
    (out / 'quality.json').write_text(text, encoding='utf-8')
    print(markdown(result))


if __name__ == '__main__':
    main()
