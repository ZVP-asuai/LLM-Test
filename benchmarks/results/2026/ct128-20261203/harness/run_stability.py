#!/usr/bin/env python3
"""run_stability.py — длительный прогон (soak test) профиля на одной конфигурации (GPU LAB, этап 5).

Непрерывная последовательная нагрузка одним профилем: циклы по окнам 32k / 64k / 128k / 253k; в каждом окне цикла —
своя фикстура (по кругу, v1–v8), после первой фикстуры цикла — её повтор (кэш разговора: переиспользование и тот же
ответ). По умолчанию пауз на охлаждение до 50 °C нет (--cool=none): карта работает в режиме «заявки идут подряд»,
как в эксплуатации; в строке запроса cooldown.policy = continuous, правило охлаждения не применяется. Защитная
остановка 68 °C, предел 70 °C, Power Limit, чужой процесс и телеметрия — те же (run_matrix.Monitor): сработала —
сеанс остановлен, вердикт GUARD_STOP. --cool=50 — те же паузы, что в матрице.

    taskset -c 52 python3 -I run_stability.py <профиль.json> <каталог_результатов> <режим> <каталог_вариантов>
        [--minutes=30] [--cases=32k,64k,128k,253k] [--cool=none|50] [--cool-max-s=900] [--pl=1:300,5:320,6:320]
        [--cold-cache=natural|warm]

Профиль — файл варианта run_variant.py (args / env / config / engine; "factors": "auto"). Сеанс, телеметрия, защита
и останов движка — блоки run_golden.py (extra_session). Результат — <каталог>/<режим>-stability/<режим>/
(measure.jsonl — строки запросов, plan.jsonl — какая фикстура в каком запросе, soak-notes.json — телеметрия по
циклам, session.json), сводка — <каталог>/stability-summary.json. Вердикт: PASS — сеанс завершён, ошибок и остановок
нет, все ответы совпадают с эталонами, переиспользования кэша на новых фикстурах нет, повторы восстановлены,
счётчики replay и журнал движка чистые, decode во второй половине прогона ниже первой не более чем на NOISE_PCT."""
import json
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))      # -I: каталог harness не в пути
import run_golden as rg                                          # noqa: E402
import run_matrix as rm                                          # noqa: E402
import run_variant as rv                                         # noqa: E402

MINUTES = 30                          # по умолчанию: на A это ≈7 циклов по четыре окна
MINUTES_MAX = 240
NOISE_PCT = 5.0                       # разброс decode одной конфигурации между запусками (GOLDEN-A, раздел 8: 4,3–5,2 %)
STALL_S = 5.0                         # простой вне prefill дольше — «остановка перед первым токеном»
FIXTURES_MAX = 64                     # старший номер фикстуры, который ищется в каталоге вариантов
CYCLE_KEYS = ('core_max_c', 'power_mean_w', 'power_max_w', 'util_mean_pct', 'sm_clock_min_mhz', 'sm_clock_max_mhz',
              'throttle')
SPEED = ('decode_tok_s', 'prefill_tok_s')      # во второй половине ниже, чем в первой, — хуже; TTFT и запрос — наоборот
SESSION_KEYS = ('part', 'started', 'finished', 'complete', 'error', 'guard', 'interrupted', 'engine_stop', 'telemetry_errors',
                'replays_delta', 'cold_start', 'suspicious', 'engine_flag_changes', 'after')


def parse_args(argv):
    """Позиционные: профиль, каталог, режим, каталог_вариантов; именованные — см. docstring."""
    positional, opts = [], {'minutes': MINUTES, 'cases': rg.CASES, 'cool': 'none', 'cool_max_s': rm.COOL_MAX_S,
                            'pl': {}, 'cold_cache': 'warm'}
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
        elif key == 'cases':
            opts[key] = tuple(value.split(','))
        elif key in ('cool', 'cold_cache'):
            allowed = ('none', '50') if key == 'cool' else ('natural', 'warm')
            if value not in allowed:
                raise SystemExit(f'--{key.replace("_", "-")} must be {" or ".join(allowed)}')
            opts[key] = value
        elif key in ('cool_max_s', 'minutes'):
            opts[key] = float(value)
        else:
            raise SystemExit(f'unknown option {a}')
    if len(positional) != 4:
        raise SystemExit(__doc__)
    bad = [c for c in opts['cases'] if c not in rg.CASES]
    if bad or not opts['cases']:
        raise SystemExit(f'unknown cases {bad}')
    if not 1 <= opts['minutes'] <= MINUTES_MAX or opts['cool_max_s'] <= 0:
        raise SystemExit(f'minutes must be 1..{MINUTES_MAX}; cool-max-s > 0')
    return positional, opts


def tkey(r, name):
    return (r.get('timings') or {}).get(name)


def continuous(monitor, uuids):
    """Правило охлаждения не применяется: в строке запроса policy=continuous и температура карт на входе."""
    return {'policy': 'continuous', 'target_c': None, 'reached': True,
            'core_c': {u: float(monitor.latest[u]['core_c']) for u in uuids if u in monitor.latest}}


def rotation(numbers, cycle):
    """Фикстура каждого окна в цикле: по кругу, у каждого окна свой список номеров."""
    return {case: ns[cycle % len(ns)] for case, ns in numbers.items()}


def cycle_gpu(window):
    """Из window_stats цикла — только карты: температура, мощность, частоты, throttle."""
    return {u: {k: g[k] for k in CYCLE_KEYS if k in g} for u, g in (window or {}).get('gpu', {}).items()}


def cycle_rows(notes):
    """Строка таблицы по каждому циклу: длительность, число запросов, ядро max и средняя мощность по картам."""
    rows = []
    for c in (notes or {}).get('cycles', []):
        rows.append({'cycle': c['cycle'], 'seconds': round(c['t_end'] - c['t_start'], 1) if 't_end' in c else None,
                     'requests': c['requests'],
                     'core_max_c': {u[-12:]: g['core_max_c'] for u, g in c['gpu'].items() if 'core_max_c' in g},
                     'power_mean_w': {u[-12:]: g['power_mean_w'] for u, g in c['gpu'].items() if 'power_mean_w' in g}})
    return rows


def scenario_soak(ctx, opts, now=time.monotonic):
    """Циклы по окнам до исчерпания бюджета времени (текущий запрос всегда завершается); телеметрия по циклам
    пишется в soak-notes.json после каждого цикла и при любой ошибке — прогресс переживает останов сеанса."""
    numbers = {case: [n for n in range(1, FIXTURES_MAX + 1) if rm.variant_exists(case, n)] for case in opts['cases']}
    missing = [case for case, ns in numbers.items() if not ns]
    if missing:
        raise RuntimeError(f'no fixture variants for cases {missing}')
    budget, started, rep, cycle = opts['minutes'] * 60, now(), 1, 0
    standard, plan, first, done = opts['cool'] == '50', ctx.directory / 'plan.jsonl', None, False
    notes = {'budget_s': budget, 'cooldown_policy': 'standard' if standard else 'continuous', 'fixtures': numbers,
             'cycles': []}
    try:
        while now() - started < budget:
            mark = {'cycle': cycle, 't_start': round(now() - rm.T0, 3), 'requests': 0, 'order': []}
            for i, case in enumerate(opts['cases']):
                if now() - started >= budget:
                    break
                v = numbers[case][cycle % len(numbers[case])]
                prompt, expected, seed = rm.load_task(case, v)
                user = dict(role='user', content=prompt)
                cool = ctx.cooldown() if standard else continuous(ctx.monitor, ctx.uuids)
                rm.record(plan, {'cycle': cycle, 'case': case, 'variant': v, 'rep': rep, 'scenario': 'soak'})
                base, _ = ctx.one('soak', case, rep, [user], prompt, rm.OUT_CAP, True, cool, expected, seed)
                mark['order'].append([case, v, rep])
                mark['requests'] += 1
                rep += 1
                if i == 0:            # повтор первой фикстуры цикла: кэш разговора должен переиспользоваться, ответ — восстановиться
                    rm.record(plan, {'cycle': cycle, 'case': case, 'variant': v, 'rep': rep, 'scenario': 'repeat'})
                    ctx.one('repeat', case, rep, [user], prompt, rm.OUT_CAP, True, cool, expected, seed,
                            reuse_expected=True, restored_of=base['answer_sha256'])
                    mark['requests'] += 1
                    rep += 1
            mark['t_end'] = round(now() - rm.T0, 3)
            mark['gpu'] = cycle_gpu(rm.window_stats(ctx.monitor, mark['t_start'], mark['t_end'], ctx.uuids, ctx.pool))
            notes['cycles'].append(mark)
            first = mark['t_start'] if first is None else first
            whole = rm.window_stats(ctx.monitor, first, mark['t_end'], ctx.uuids, ctx.pool)
            notes['whole'] = {k: v for k, v in whole.items() if k != 'cpu_mean_per_core_pct'}
            cycle += 1
        done = True
    finally:
        notes['requests'], notes['stopped'] = rep - 1, 'budget' if done else 'error'
        rm.write_json(ctx.directory / 'soak-notes.json', notes)
    return notes


# ---------- сводка

def soak_cells(rows, plan):
    """По окнам — запросы цикла (scenario=soak): число, фикстуры, распределения действительных, недействительные с причинами."""
    variant = {(p['case'], p['rep'], p['scenario']): p['variant'] for p in plan}
    cells = []
    for case in rg.CASES:
        allc = [r for r in rows if r.get('scenario') == 'soak' and r.get('case') == case]
        if not allc:
            continue
        cells.append({'case': case, 'window_tokens': rg.WINDOW[case], 'requests': len(allc),
                      'fixtures': sorted({variant[(r['case'], r['rep'], 'soak')] for r in allc
                                          if (r['case'], r['rep'], 'soak') in variant}),
                      'invalid': [{'rep': r['rep'], 'reasons': r.get('invalid_reasons', [])} for r in allc if not r.get('valid')],
                      **rg.request_stats(rg.valid(allc))})
    return cells


def repeat_cell(rows):
    """Повторы первой фикстуры цикла (scenario=repeat): переиспользование, скорость и число восстановленных ответов."""
    allr = [r for r in rows if r.get('scenario') == 'repeat']
    if not allr:
        return None
    good = rg.valid(allr)
    return {'requests': len(allr), 'answer_restored': sum(1 for r in good if r.get('answer_restored')),
            'cache_misses': sum(1 for r in allr if not (r.get('reuse') or {}).get('cached_tokens')
                                and not (r.get('reuse') or {}).get('engine_reused')),
            'invalid': [{'rep': r['rep'], 'reasons': r.get('invalid_reasons', [])} for r in allr if not r.get('valid')],
            **rg.request_stats(good)}


def halves(rows):
    """Первая и вторая половина прогона (действительные запросы цикла, по порядку): медианы и уступка второй половины, %."""
    keys = (('decode_tok_s', lambda r: tkey(r, 'predicted_per_second')),
            ('prefill_tok_s', lambda r: tkey(r, 'prompt_per_second')),
            ('ttft_s', lambda r: r.get('ttft')), ('total_s', lambda r: r.get('total_s')))
    out = []
    for case in rg.CASES:
        good = sorted((r for r in rows if r.get('scenario') == 'soak' and r.get('case') == case and r.get('valid')),
                      key=lambda r: r['rep'])
        if len(good) < 2:
            continue
        a, b = good[:len(good) // 2], good[len(good) // 2:]
        row = {'case': case, 'first_n': len(a), 'second_n': len(b)}
        for key, fn in keys:
            x, y = [fn(r) for r in a if fn(r) is not None], [fn(r) for r in b if fn(r) is not None]
            first, second = (statistics.median(x) if x else None), (statistics.median(y) if y else None)
            row[key] = {'first': round(first, 3) if first is not None else None,
                        'second': round(second, 3) if second is not None else None}
            row[key + '_change_pct'] = (round(100 * (second - first) / first, 2)
                                        if first and second is not None else None)
        out.append(row)
    return out


def verdict(session, cells, trend=(), repeat=None):
    """PASS / GUARD_STOP / FAIL и причины FAIL — по сеансу, строкам запросов, повторам из кэша и динамике за прогон."""
    if session.get('guard'):
        return 'GUARD_STOP', [f"guard: {session['guard']}"]
    reasons = []
    for key, name in (('error', 'session error'), ('interrupted', 'interrupted')):
        if session.get(key):
            reasons.append(f'{name}: {session[key]}')
    if session.get('telemetry_errors'):
        reasons.append(f"telemetry errors: {session['telemetry_errors']}")
    delta = session.get('replays_delta') or {}
    if any(delta.values()):
        reasons.append('GPU replay counters changed: ' + ', '.join(f'{u}: {v}' for u, v in delta.items() if v))
    if session.get('suspicious'):
        reasons.append('suspicious engine log: ' + str(session['suspicious'][0])[:200])
    for c in cells:
        reasons += [f"{c['case']} r{bad['rep']}: {', '.join(bad['reasons']) or 'invalid'}" for bad in c['invalid']]
    if repeat and (repeat['answer_restored'] < repeat['requests'] or repeat['cache_misses'] or repeat['invalid']):
        reasons.append(f"repeat from the conversation cache: restored {repeat['answer_restored']} of {repeat['requests']}, "
                       f"cache misses {repeat['cache_misses']}, invalid {len(repeat['invalid'])}")
    for row in trend:
        for key in SPEED:
            change = row.get(key + '_change_pct')
            if change is not None and change < -NOISE_PCT:
                reasons.append(f"{row['case']}: {key} second half {change:+.1f} %")
    return ('FAIL' if reasons else 'PASS'), reasons


def summarize(out, mode, opts, summary):
    """Сводка длительного прогона по строкам сеанса; печатает таблицы Markdown."""
    directory = out / f'{mode}-stability' / mode
    rows, plan = rg.read_rows(directory / 'measure.jsonl'), rg.read_rows(directory / 'plan.jsonl')
    path = directory / 'session.json'
    session = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    notes_path = directory / 'soak-notes.json'
    notes = session.get('notes') or (json.loads(notes_path.read_text(encoding='utf-8')) if notes_path.exists() else {})
    cells, repeat, trend = soak_cells(rows, plan), repeat_cell(rows), halves(rows)
    ok = rg.valid([r for r in rows if r.get('scenario') in ('soak', 'repeat')])
    waits = [(r, r['ttft'] - r['timings']['prompt_ms'] / 1000) for r in ok
             if r.get('ttft') is not None and tkey(r, 'prompt_ms') is not None]
    tokens, busy = sum(r['usage']['completion_tokens'] for r in ok), sum(r['total_s'] for r in ok)
    energy = [rg.energy(r) for r in ok]
    state, reasons = verdict(session, cells, trend, repeat)
    cycles = cycle_rows(notes)
    summary.update(session={k: session.get(k) for k in SESSION_KEYS}, cells=cells, repeat=repeat, halves=trend,
                   cycles=cycles, whole=notes.get('whole'), stopped=notes.get('stopped'),
                   wait_outside_prefill_s=rg.dist([w for _, w in waits]),
                   stalls_over_s=[{'rep': r['rep'], 'case': r['case'], 'scenario': r['scenario'], 'wait_s': round(w, 3)}
                                  for r, w in waits if w > STALL_S],
                   output_tokens=tokens, busy_s=round(busy, 1), useful_tok_s=round(tokens / busy, 2) if busy else None,
                   energy_j=round(sum(energy), 0) if energy else None,
                   energy_j_per_1k_output_tokens=rg.dist(rg.per_1k(energy, [r['usage']['completion_tokens'] for r in ok])))
    summary['verdict'] = {'state': state, 'reasons': reasons}
    rm.write_json(out / 'stability-summary.json', summary)
    fmt = lambda d, key: '—' if not d or d.get(key) is None else f"{d[key]['p50']} ({d[key]['min']}–{d[key]['max']})"   # noqa: E731
    q = lambda d, key: '—' if not d or not d.get(key) else f"{d[key]['p50']} / {d[key]['p95']}"                           # noqa: E731
    names = sorted({u for c in cycles for u in c['core_max_c']})
    print(f"\n### STABILITY {mode}: длительный прогон ({opts['minutes']:g} мин, {'паузы на охлаждение' if opts['cool'] == '50' else 'непрерывная нагрузка'})\n")
    print('| Окно | Запросов (действительны) | Prefill, ток/с | Decode, ток/с | TTFT, с | Запрос, с | Ядро max, °C | Мощность max, Вт | Дж / 1000 ток. |')
    print('|---|---:|---:|---:|---:|---:|---:|---:|---:|')
    for c in cells:
        print(f"| {c['window_tokens']} | {c['requests']} ({c['valid']}) | {fmt(c, 'prefill_tok_s')} | {fmt(c, 'decode_tok_s')} | "
              f"{q(c, 'ttft_s')} | {q(c, 'total_s')} | {c.get('core_max_c')} | {c.get('power_max_w')} | "
              f"{fmt(c, 'energy_j_per_1k_output_tokens')} |")
    if repeat:
        print(f"\nПовтор из кэша разговора: {repeat['requests']} запросов, ответ восстановлен в {repeat['answer_restored']}, "
              f"промахов кэша {repeat['cache_misses']}; переиспользовано {fmt(repeat, 'cached_tokens')} ток., "
              f"TTFT {q(repeat, 'ttft_s')} с, decode {fmt(repeat, 'decode_tok_s')} ток/с.")
    print('\nПервая и вторая половина прогона (медианы действительных запросов; изменение, %):\n')
    print('| Окно | n (первая / вторая) | Decode, ток/с | Prefill, ток/с | TTFT, с | Запрос, с |')
    print('|---|---:|---:|---:|---:|---:|')
    for h in trend:
        def cell(key, h=h):
            first, second, change = h[key]['first'], h[key]['second'], h[key + '_change_pct']
            return '—' if change is None else f"{first} → {second} ({change:+.1f} %)"
        print(f"| {rg.WINDOW[h['case']]} | {h['first_n']} / {h['second_n']} | {cell('decode_tok_s')} | {cell('prefill_tok_s')} | "
              f"{cell('ttft_s')} | {cell('total_s')} |")
    if cycles:
        print('\nПо циклам (ядро max, °C и средняя мощность, Вт — по картам):\n')
        print('| Цикл | С | Запросов | ' + ' | '.join(f'Ядро max, {u}' for u in names) + ' | ' + ' | '.join(f'Мощность, {u}' for u in names) + ' |')
        print('|---|---:|---:|' + '---:|' * (2 * len(names)))
        for c in cycles:
            print(f"| {c['cycle']} | {c['seconds']} | {c['requests']} | " + ' | '.join(str(c['core_max_c'].get(u)) for u in names)
                  + ' | ' + ' | '.join(str(c['power_mean_w'].get(u)) for u in names) + ' |')
    whole = notes.get('whole') or {}
    for u, g in whole.get('gpu', {}).items():
        print(f"Весь прогон, карта {u[-12:]}: ядро max {g.get('core_max_c')} °C, мощность средняя {g.get('power_mean_w')} / max "
              f"{g.get('power_max_w')} Вт, VRAM max {g.get('vram_max_mib')} MiB, SM {g.get('sm_clock_min_mhz')}–"
              f"{g.get('sm_clock_max_mhz')} МГц, throttle {g.get('throttle')}, mem max {g.get('mem_max_c')} °C, вентилятор max "
              f"{g.get('fan_max_pct')} %.")
    print(f"Простой вне prefill (TTFT минус prefill движка): {q(summary, 'wait_outside_prefill_s')} с, max "
          f"{(summary['wait_outside_prefill_s'] or {}).get('max')} с; дольше {STALL_S:g} с — {len(summary['stalls_over_s'])} запросов.")
    print(f"Всего {summary['output_tokens']} ток. вывода за {summary['busy_s']} с занятости ({summary['useful_tok_s']} ток/с), "
          f"энергия {summary['energy_j']} Дж ({fmt(summary, 'energy_j_per_1k_output_tokens')} Дж / 1000 ток.).")
    print(f"Вердикт: {state}" + ('' if state == 'PASS' else ' — ' + '; '.join(reasons)))


sha_file = rg.sha_file


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    positional, opts = parse_args(argv)
    if subprocess.check_output(['hostname'], text=True).strip() != 'llm-test-128':
        raise SystemExit('Unexpected host')
    profile, out, mode, variants = positional
    out, variants = Path(out).resolve(), Path(variants).resolve()
    if mode not in rm.SLOTS:
        raise SystemExit(f'unknown mode {mode}')
    if not variants.is_dir():
        raise SystemExit(f'Missing variants folder {variants}')
    variant = rv.load_variant(profile)
    rm.CASES = rg.CASES
    rm.load_task, rm.variant_exists = rg.golden_tasks(rm.load_task, rm.variant_exists)
    rm.LIMIT.update(opts['pl'])
    rm.COLD_CACHE = opts['cold_cache']
    summary = {'profile': str(profile), 'profile_sha256': sha_file(profile), 'run_dir': out.name, 'mode': mode,
               'started': datetime.now().astimezone().isoformat(),
               'harness_sha256': {'run_stability.py': sha_file(__file__), 'run_golden.py': sha_file(rg.__file__),
                                  'run_matrix.py': sha_file(rm.__file__), 'run_variant.py': sha_file(rv.__file__)},
               'options': {k: (list(v) if isinstance(v, tuple) else v) for k, v in opts.items()},
               'parts': {}, 'complete': False}
    temp = None
    try:
        with rg.lab_lock():
            out.mkdir(parents=True, exist_ok=False)
            rm.VARIANTS, rm.MODES, rm.OUT = variants, [mode], out
            if rm.FEATURE == rm.BASE_FEATURE:
                rm.pick_feature()
            engine_diff, temp = rv.install_engine(variant)
            _, description = rv.apply_variant(json.loads(rm.CONFIG.read_text()), variant, engine_diff)
            description.update(file=Path(profile).name, file_sha256=sha_file(profile))
            rm.make_profile = rv.variant_make_profile(rg.BASE_PROFILE, variant, engine_diff)
            rm.write_json = rv.tagged_write_json(rg.BASE_WRITE, description)
            summary['variant'] = description
            session = rg.run_extra(mode, opts, 'stability', 1, lambda ctx: scenario_soak(ctx, opts))
            summary['parts']['stability'] = rg.short(session)
            summary['stop'] = rg.stop_reason(session)
    except KeyboardInterrupt:
        summary['interrupted'] = True
        summary['stop'] = 'interrupted by signal'
        print('INTERRUPTED by signal', flush=True)
    except Exception as exc:                                      # noqa: BLE001 - причина в сводке
        summary['error'] = repr(exc)
        summary['stop'] = repr(exc)
        print(f'RUN_ERROR {exc!r}', flush=True)
    finally:
        if temp is not None:
            Path(temp).unlink(missing_ok=True)
    summary['finished'] = datetime.now().astimezone().isoformat()
    rm.write_json = rg.BASE_WRITE
    if (out / f'{mode}-stability' / mode / 'measure.jsonl').exists():
        summarize(out, mode, opts, summary)                         # сводка с вердиктом уже записана
        if summary['verdict']['state'] != 'PASS' and summary['stop'] is None:
            summary['stop'] = 'verdict ' + summary['verdict']['state']
    summary['complete'] = summary['stop'] is None
    if out.is_dir():
        rm.write_json(out / 'stability-summary.json', summary)
    print(('COMPLETE' if summary['complete'] else 'STOP ' + str(summary.get('stop'))) + ' parts=stability', flush=True)
    return 0 if summary['complete'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
