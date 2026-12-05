#!/usr/bin/env python3
"""summarize_baseline.py — сводка baseline A / B / C и диагностики B2 (GPU LAB, этап 1).

Читает measure.jsonl и session.json стенда run_matrix.py, считает медиану и разброс
по действительным warm-повторам (rep >= 1), печатает таблицы Markdown и записывает
JSON-записи по схеме benchmarks/schema/benchmark.schema.json (одна на ячейку) и summary.json.
История не перезаписывается: повторная сводка получает следующий номер в ID и новое имя файла.

Официальная матрица владельца — A (RTX 3090, слот 1), B (RTX 3080, слот 5), C (две RTX 3080, слоты 5+6);
она пишется отдельно (summary-ABC-<прогон>.json). Одиночный режим слота 6 (B2) не тестируется отдельно и
в официальное сравнение не входит: если он выполнен тем же прогоном — сохраняется как диагностика
(summary-legacy-slot6-diagnostic-<дата>.json).

    python -I summarize_baseline.py <каталог_прогона> <каталог_результатов> <каталог_03.12> [дата] [действительных_для_VALIDATED=5]
"""
import json
import re
import statistics
import sys
from pathlib import Path

RUN = OUT = PREV = None
RUN_ID = None                                                   # Run ID из summary.json прогона (run_dir), а не из имени каталога-копии
EFFORT = None                                                   # содержимое <каталог_прогона>/effort-check.json (effort_check.py)
DATE = '2026-12-04'
MIN_VALID = 5                                                 # полный baseline: 5 действительных warm-повторов
CASES = ('32k', '128k', '253k')
WINDOW = {'32k': 32768, '128k': 131072, '253k': 262144}
# Состав слотов с 2026-12-04 17:42 MSK: владелец поменял местами карты слотов 5 и 7 и перезагрузил HOST
# (подтверждено по корневым портам). Фактические карты прогона берутся из его session.json (uuids), поэтому
# сводки прогонов до замены пересчитываются неизменно — история не переписывается под новый состав.
UUID = {1: 'GPU-c09aac19-fd84-407a-8c4c-064b2b6eb6f2',
        5: 'GPU-b7699725-1a85-e056-dfc3-74c6495187b6',
        6: 'GPU-367a0837-21e4-64b8-d522-5cc3cf7297b2'}
SLOT5_FORMER = 'GPU-aa42097d-2b47-ab10-22a4-dd204c234933'      # карта слота 5 до замены 04.12; теперь в слоте 7 (исключён)
SWAP_AT = '2026-12-04T17:42'                                     # MSK: загрузка HOST после замены карт
# ширина линии слота 5 и строка ограничений — по фактической карте прогона
SLOT5_CARD = {
    SLOT5_FORMER: ('x8', 'Slot 5 holds a Gen4 x8 link at LnkCap x16: confirmed by the HOST audit 2026-12-04 as a physical cause (card and root port both x8)'),
    UUID[5]: ('x16', 'Slot 5 card replaced by the owner on 2026-12-04 (HOST power-cycled 17:42 MSK): the former x8 card GPU-aa42097d moved '
                    'to slot 7 (excluded); results measured before the swap were measured with that other card')}
LIMIT_DEFAULT = {1: 300, 5: 320, 6: 320}                       # если в session.json нет фактического Power Limit
VRAM = {1: 24, 5: 20, 6: 20}
# 05.12 HOST перезагружен владельцем дважды, и оба раза менялась шина RTX 3090 (слот 1): 08:36 — карта слота 7 снята,
# 3090 получила 81:00.0; 12:18 — в слот 7 поставлена RTX 5060 Ti (81:00.0), 3090 вернулась на 82:00.0.
# Адрес прогона берётся из его телеметрии (run_buses), время запуска — запасной путь (bus_at).
RENUM = {'2026-12-05T08:36': '0000:81:00.0', '2026-12-05T12:18': '0000:82:00.0'}   # MSK: загрузка HOST → шина слота 1
BUS_BEFORE = {1: '0000:82:00.0', 5: '0000:C1:00.0', 6: '0000:01:00.0'}
BUS = {1: '0000:82:00.0', 5: '0000:C1:00.0', 6: '0000:01:00.0'}
MODE = {'3090': ('A', 'RTX 3090 · слот 1', (1,), 'measure-3090-single.jsonl'),
        '3080s5': ('B', 'RTX 3080 20 GB · слот 5', (5,), 'measure-3080-single.jsonl'),
        '3080s6': ('B2', 'RTX 3080 20 GB · слот 6 · диагностика', (6,), None),
        'pair': ('C', 'две RTX 3080 · слоты 5+6', (5, 6), 'measure-pair.jsonl')}
OFFICIAL = ('3090', '3080s5', 'pair')                            # официальная матрица владельца; остальное — диагностика
REPORT = 'reports/2026/2026-12-03-gpu-lab-stock.html'
ROOT = 'benchmarks/results/2026/ct128-20261203'                     # корень результатов программы в репозитории
ENGINE = {'name': 'Strata', 'package_version': '0.2.23', 'component_version': '0.1.70', 'control': '0.1.70',
          'sha256': 'b8f63e4dabc4b7e9266cbfb09d9f744da10722f636c03b4fdde8cbd8f059d2f2'}
MODEL = {'name': 'Qwen3.8 Flash Next', 'variant': 'UD-Q4_K_XL', 'draft': 'dflash2 q4_0-selq4'}


def med(v):
    return round(statistics.median(v), 1) if v else None


def med3(v):
    return round(statistics.median(v), 3) if v else None


def spread(v, digits=1):
    return f'{statistics.median(v):.{digits}f} ({min(v):.{digits}f}–{max(v):.{digits}f})'


def tail(d):
    return {k[-12:]: v for k, v in d.items()}


def vals(rows, fn):
    """Значения метрики по строкам без пропусков (None — датчик или окно недоступны)."""
    return [v for v in (fn(r) for r in rows) if v is not None]


def peak(r, part, key):
    """Максимум метрики по картам в окне (whole / prefill_phase); None — телеметрии в окне нет."""
    values = [g[key] for g in (r.get(part) or {}).get('gpu', {}).values() if key in g]
    return max(values) if values else None


def arg(args, flag):
    return args[args.index(flag) + 1] if args and flag in args and args.index(flag) + 1 < len(args) else None


def num(args, flag):
    try:
        return float(arg(args, flag))
    except (TypeError, ValueError):
        return None


def per_rep(r):
    t = r['timings']
    c = r.get('cooldown') or {}
    w = r.get('whole') or {}
    pre = r.get('prefill_phase') or {}
    out_tok = r['usage']['completion_tokens']
    prompt_tok = r['usage']['prompt_tokens']
    e_whole = sum(w['energy_j'].values()) if w.get('energy_j') else None
    e_pre = sum(pre['energy_j'].values()) if pre.get('energy_j') else None
    return {'rep': r['rep'], 'seed': r.get('variant_seed'), 'valid': r['valid'], 'invalid_reasons': r.get('invalid_reasons', []),
            'prompt_tokens': prompt_tok, 'completion_tokens': out_tok,
            'prefill_tok_s': t.get('prompt_per_second'), 'decode_tok_s': t.get('predicted_per_second'),
            'ttft_s': r.get('ttft'), 'visible_s': r.get('visible_s'), 'total_s': r.get('total_s'),
            'ttft_engine_s': round(t['prompt_ms'] / 1000, 3) if t.get('prompt_ms') is not None else None,
            'draft_accepted': t.get('draft_n_accepted'), 'draft_offered': t.get('draft_n'),
            'engine_reused': (r.get('reuse') or {}).get('engine_reused'), 'cached_tokens': (r.get('reuse') or {}).get('cached_tokens'),
            'cache_n': (r.get('reuse') or {}).get('cache_n'), 'quality_pass': r.get('quality_pass'),
            'start_core_c': tail(c.get('start_core_c') or {}), 'cooldown_reached': c.get('reached'),
            'cooldown_wait_s': c.get('wait_s'), 'cooldown_final_core_c': tail(c.get('final_core_c') or {}),
            'peak_core_c': peak(r, 'whole', 'core_max_c'), 'peak_power_w': peak(r, 'whole', 'power_max_w'),
            'vram_max_mib': peak(r, 'whole', 'vram_max_mib'),
            'pool_cpu_mean_pct': (w.get('cpu_mean_pct') or {}).get('pool'),
            'telemetry_coverage_pct': w.get('coverage_pct'), 'energy_j': e_whole,
            'energy_j_per_1k_output_tokens': round(e_whole / out_tok * 1000, 1) if e_whole and out_tok else None,
            'prefill_energy_j_per_1k_prompt_tokens': round(e_pre / prompt_tok * 1000, 1) if e_pre and prompt_tok else None,
            'hit_rate_pct': (r.get('engine') or {}).get('hit_rate', {}).get('pct') if (r.get('engine') or {}).get('hit_rate') else None,
            'pcie_rx_mib': {k[-12:]: v['rx_mib'] for k, v in (r.get('pcie_traffic') or {}).items()},
            'pcie_tx_mib': {k[-12:]: v['tx_mib'] for k, v in (r.get('pcie_traffic') or {}).items()},
            # средняя скорость за окно запроса: объём / число секунд dmon в окне
            'pcie_rx_mean_mb_s': {k[-12:]: round(v['rx_mib'] / v['seconds'], 1) if v.get('seconds') else None
                                  for k, v in (r.get('pcie_traffic') or {}).items()},
            'pcie_tx_mean_mb_s': {k[-12:]: round(v['tx_mib'] / v['seconds'], 1) if v.get('seconds') else None
                                  for k, v in (r.get('pcie_traffic') or {}).items()}}


def next_seq(mode_dir, stem):
    """Следующий свободный номер для <stem>-NNN.json — история не перезаписывается."""
    used = [int(m.group(1)) for p in mode_dir.glob(f'{stem}-*.json')
            for m in [re.fullmatch(rf'{stem}-(\d{{3}})\.json', p.name)] if m]
    return (max(used) + 1) if used else 1


def effort_confirmed(session):
    """runtime.reasoning_effort_confirmed: из <каталог_прогона>/effort-check.json (effort_check.py), иначе — как записал сеанс."""
    if EFFORT:
        n = EFFORT.get('requests_checked')
        if EFFORT.get('verdict') == 'CONFIRMED':
            return f'CONFIRMED: {n} запросов, промпт восстановлен токен-в-токен с инструкцией xhigh (effort-check.json)'
        return f'NOT CONFIRMED: {n} запросов проверено (effort-check.json)'
    return session.get('reasoning_effort_confirmed', 'NOT AVAILABLE')


def slot5_card(session):
    """Фактическая карта слота 5 на момент запуска сеанса: по session.json (uuids), иначе — по времени запуска
    относительно замены карт 04.12."""
    uuids = session.get('uuids') or []
    if SLOT5_FORMER in uuids:
        return SLOT5_FORMER
    if UUID[5] in uuids:
        return UUID[5]
    return SLOT5_FORMER if str(session.get('started') or '') < SWAP_AT else UUID[5]


def run_uuids(session, slots):
    """UUID карт, фактически измеренных в прогоне (session.json → uuids); иначе — текущая таблица слотов."""
    uuids = session.get('uuids')
    if isinstance(uuids, list) and len(uuids) == len(slots) and all(isinstance(u, str) and u for u in uuids):
        return list(uuids)
    return [UUID[s] for s in slots]


def run_buses(session, slots, uuids, tel0=None):
    """PCI-адрес карт прогона (hardware.pci_bus_id) — список по слотам.

    Адрес — из первых строк телеметрии сеанса (bus по UUID). Без телеметрии — по времени запуска сеанса (bus_at);
    неизвестное время — как сейчас."""
    seen = {}
    for line in tel0 or []:
        try:
            gpus = json.loads(line).get('gpu') or {}
        except (ValueError, AttributeError):
            continue
        for u, g in gpus.items():
            if isinstance(g, dict) and g.get('bus'):
                seen[u] = f'0000:{str(g["bus"])[-7:].upper()}'
    table = bus_at(str(session.get('started') or ''))
    return [seen.get(u) or table[s] for s, u in zip(slots, uuids)]


def bus_at(started):
    """Таблица слот → PCI-адрес на момент запуска сеанса (MSK): BUS_BEFORE и перенумерации RENUM по времени.
    Без времени запуска — таблица «сейчас»."""
    table = dict(BUS_BEFORE)
    for at, bus in sorted(RENUM.items()):
        if started and started < at:
            break
        table[1] = bus
    return table if started else BUS


def mode_label(label, slots, session):
    """Подпись режима: для одиночного слота 5 — с шириной линии фактической карты прогона."""
    if slots != (5,):
        return label
    return f'{label} (PCIe {SLOT5_CARD[slot5_card(session)][0]})'


def cell(mode, letter, label, slots, case, rows, reps, session, tel0=None):
    warm = [r for r in rows if r['rep'] >= 1]
    good = [r for r in warm if r['valid']]
    uuids = run_uuids(session, slots)
    limits = [session.get('power_limit_w', {}).get(str(s), LIMIT_DEFAULT[s]) for s in slots]
    replays_bad = session.get('replays_delta') and any(v for v in session['replays_delta'].values())
    args, run_limits = session.get('engine_args') or [], session.get('limits') or {}
    prompt_tokens = vals(good, lambda r: r['usage']['prompt_tokens'])
    cfg_runtime = {'configured_context_tokens': num(args, '--max-context'), 'actual_prompt_tokens': statistics.median(prompt_tokens) if prompt_tokens else None,
                   'actual_prompt_tokens_min': min(prompt_tokens) if prompt_tokens else None,
                   'actual_prompt_tokens_max': max(prompt_tokens) if prompt_tokens else None,
                   'cache_reused_tokens': max((r['reuse'].get('cached_tokens') or 0) for r in good) if good else None,
                   'concurrency': 1, 'thinking_enabled': True, 'reasoning_effort': 'xhigh',
                   'reasoning_effort_confirmed': effort_confirmed(session),
                   'temperature': 0, 'max_output_tokens': run_limits.get('max_output_tokens'),
                   'kv_dtype': arg(args, '--kv'), 'kv_resident': num(args, '--kv-resident'), 'draft': arg(args, '--draft'),
                   'spec': num(args, '--spec'), 'draft_cap': num(args, '--draft-cap'), 'draft_conf': num(args, '--draft-conf'),
                   'vram_reserve_mib': num(args, '--vram-reserve-mib'), 'thermal_guard_c': run_limits.get('thermal_stop_c'),
                   'cooldown_target_c': rows[0].get('cooldown', {}).get('target_c'),
                   'cooldown_max_s': run_limits.get('cooldown_max_s'),
                   'reps_warm': len(warm), 'reps_valid': len(good), 'min_valid_for_validated': MIN_VALID,
                   'reps_invalid_reasons': sorted({x for r in warm for x in r.get('invalid_reasons', [])}),
                   'rep0_original_fixture': per_rep(rows[0]) if rows[0]['rep'] == 0 else None,
                   'layer_split': 'auto' if len(slots) > 1 else None,
                   'power_limit_w': limits,
                   'sensors_unavailable': session.get('sensors_unavailable'),
                   'pcie_replays_delta': session.get('replays_delta'),
                   'telemetry_errors_in_session': session.get('telemetry_errors'),
                   'harness_sha256': session.get('harness_sha256')}
    if good:
        stats = [per_rep(r) for r in good]                       # показатели каждого действительного повтора
        pick = lambda key: vals(stats, lambda s: s[key])
        tps = lambda key: vals(good, lambda r: r['timings'].get(key))
        m = {'prefill_tokens_per_second': med(pick('prefill_tok_s')),
             'prefill_min': min(pick('prefill_tok_s'), default=None),
             'prefill_max': max(pick('prefill_tok_s'), default=None),
             'decode_tokens_per_second': med(pick('decode_tok_s')),
             'decode_min': min(pick('decode_tok_s'), default=None),
             'decode_max': max(pick('decode_tok_s'), default=None),
             'ttft_first_visible_text_s': med(pick('visible_s')),
             'ttft_first_token_s': med(pick('ttft_s')),
             'ttft_engine_prefill_s': med3(pick('ttft_engine_s')),
             'total_response_time_s': med(pick('total_s')),
             'total_min_s': min(pick('total_s'), default=None),
             'total_max_s': max(pick('total_s'), default=None),
             'prompt_ms': med(tps('prompt_ms')), 'decode_ms': med(tps('predicted_ms')),
             'output_tokens': med(pick('completion_tokens')),
             'draft_acceptance_pct': round(100 * sum(s['draft_accepted'] or 0 for s in stats) /
                                           max(1, sum(s['draft_offered'] or 0 for s in stats)), 1),
             'expert_hit_rate_pct': med(pick('hit_rate_pct')),
             'gpu_core_temperature_c': max(pick('peak_core_c'), default=None),
             'gpu_power_w': max(pick('peak_power_w'), default=None),
             'start_core_c_max': max(vals(stats, lambda s: max(s['start_core_c'].values()) if s['start_core_c'] else None), default=None),
             'cooldown_wait_s_max': max(pick('cooldown_wait_s'), default=None),
             'cooldown_reached_all': all(s['cooldown_reached'] for s in stats),
             'gpu_memory_peak_observed_mib': max(pick('vram_max_mib'), default=None),
             'pool_cpu_busy_mean_pct': med(pick('pool_cpu_mean_pct')),
             'ram_min_available_mib': min(vals(good, lambda r: r['whole'].get('ram_min_mib')), default=None),
             'energy_j_per_1k_output_tokens': med(pick('energy_j_per_1k_output_tokens')),
             'prefill_energy_j_per_1k_prompt_tokens': med(pick('prefill_energy_j_per_1k_prompt_tokens')),
             'links_under_load': sorted({k for r in good for g in r['whole'].get('gpu', {}).values() for k in g.get('links', {})}),
             'throttle_masks': sorted({k for r in good for g in r['whole'].get('gpu', {}).values() for k in g.get('throttle', {})}),
             'pcie_rx_mib_median': {u[-12:]: med(vals(stats, lambda s: s['pcie_rx_mib'].get(u[-12:]))) for u in uuids},
             'pcie_tx_mib_median': {u[-12:]: med(vals(stats, lambda s: s['pcie_tx_mib'].get(u[-12:]))) for u in uuids},
             'pcie_rx_mean_mb_s_median': {u[-12:]: med(vals(stats, lambda s: s['pcie_rx_mean_mb_s'].get(u[-12:]))) for u in uuids},
             'pcie_tx_mean_mb_s_median': {u[-12:]: med(vals(stats, lambda s: s['pcie_tx_mean_mb_s'].get(u[-12:]))) for u in uuids},
             'pcie_scope': 'pcie_*_mib — объём за окно запроса (±1 с); *_mean_mb_s — объём / секунды окна; столбцы rxpci/txpci nvidia-smi dmon',
             'telemetry_coverage_min_pct': min(pick('telemetry_coverage_pct'), default=None),
             'thermal_scope': 'whole request window of every valid rep',
             'telemetry_samples': sum(r['whole'].get('samples', 0) for r in good)}
    else:
        m = {}
    passed = sum(1 for r in rows if r.get('quality_pass'))
    status = 'validated' if len(good) >= MIN_VALID else ('exploratory' if good else 'failed')
    mode_dir = OUT / mode
    mode_dir.mkdir(exist_ok=True)
    seq = next_seq(mode_dir, case)
    record = {'id': f'{DATE}-qwen38-udq4-gpulab-{mode}-{case}-{seq:03d}', 'date': DATE, 'status': status,
              'test_type': 'single_request_repeated', 'configuration': mode, 'letter': letter, 'label': label,
              'model': MODEL, 'engine': ENGINE,
              'hardware': {'gpu': label.split(' · ')[0], 'slots': list(slots), 'uuid': [u for u in uuids],
                           'pci_bus_id': run_buses(session, slots, uuids, tel0), 'nominal_vram_gib': [VRAM[s] for s in slots],
                           'power_limit_w': cfg_runtime['power_limit_w'], 'cpu': 'AMD EPYC 7452 (24 logical CPUs in cpuset)',
                           'driver': f"NVIDIA kernel module {session.get('kmd_version') or 'NOT AVAILABLE'}"},
              'runtime': cfg_runtime, 'metrics': m,
              'quality': {'test': 'heldout PLC archive: 8 anchors + digest, exact JSON match', 'passed': passed,
                          'total': len(rows), 'finish_reason': 'stop', 'reasoning_present_all': all(r['reasoning_present'] for r in rows),
                          'reuse_zero_all': all(r['reuse_zero'] for r in rows)},
              'window_tokens': WINDOW[case], 'reps': [per_rep(r) for r in rows],
              'report': REPORT,
              'run_id': RUN_ID,
              'raw_result': f'{ROOT}/baseline-raw-{RUN_ID.split("-", 1)[-1]}/{mode}/measure.jsonl',   # сырые данные лежат рядом с baseline/
              'session': {k: session.get(k) for k in ('started', 'finished', 'complete', 'error', 'guard', 'engine_stop',
                                                       'telemetry_errors', 'visible_slots', 'wait_free')},
              'limitations': [
                  'Synthetic single-request task; throughput and TTFT only, no concurrency',
                  'Memory junction and hotspot temperatures are not exposed by these GPUs',
                  SLOT5_CARD[slot5_card(session)][1],
                  'Rep 0 is the original 03.12 fixture after cold start and is reported separately from warm reps',
                  'Kernel log (Xid/AER) is not readable inside LXC; it is checked on the HOST separately']
              + (['PCIe replay counter changed during the session — results are questionable'] if replays_bad else [])
              + ([f"session error: {session['error']}"] if session.get('error') else [])}
    return record, good, warm


def split_summary(summary):
    """Полная сводка прогона → (официальная матрица A / B / C, диагностика остальных режимов).
    Слот 6 отдельно не тестируется (уточнение владельца 04.12): его одиночный режим — только диагностика."""
    base = {k: v for k, v in summary.items() if k not in ('cells', 'sessions')}
    is_official = lambda mode: mode in OFFICIAL                           # noqa: E731
    abc = dict(base, cells=[c for c in summary['cells'] if is_official(c['configuration'])],
               sessions={m: s for m, s in summary['sessions'].items() if is_official(m)})
    abc.update(configuration_count=len(abc['sessions']),
               official_configurations=[{'id': MODE[m][0], 'mode': m, 'slots': list(MODE[m][2])} for m in OFFICIAL if m in abc['sessions']],
               excluded_legacy_mode='3080s6',
               complete=all(c['status'] == 'validated' for c in abc['cells']) and len(abc['cells']) == len(OFFICIAL) * len(CASES),
               reasoning_effort_confirmed=(summary.get('reasoning_effort_check') or {}).get('verdict') == 'CONFIRMED')
    legacy = dict(base, cells=[c for c in summary['cells'] if not is_official(c['configuration'])],
                  sessions={m: s for m, s in summary['sessions'].items() if not is_official(m)})
    legacy.update(configuration_count=len(legacy['sessions']), classification='auxiliary_legacy_diagnostic_only',
                  official_configuration=False,
                  note='Одиночный режим слота 6 (B2) выполнен тем же прогоном, но в официальную матрицу A / B / C не входит '
                       'и повторяться не будет: сохранён только как диагностика (см. status.json, container_events_note).')
    return abc, legacy


def main(argv=None):
    global RUN, OUT, PREV, RUN_ID, DATE, MIN_VALID, EFFORT
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) < 3:
        raise SystemExit(__doc__)
    RUN, OUT, PREV = Path(argv[0]), Path(argv[1]), Path(argv[2])
    run_summary = RUN / 'summary.json'
    RUN_ID = (json.loads(run_summary.read_text(encoding='utf-8')).get('run_dir') if run_summary.exists() else None) or RUN.name
    DATE = argv[3] if len(argv) > 3 else DATE
    MIN_VALID = int(argv[4]) if len(argv) > 4 else MIN_VALID
    EFFORT = None
    if (RUN / 'effort-check.json').exists():              # подтверждение фактического reasoning effort (effort_check.py)
        EFFORT = json.loads((RUN / 'effort-check.json').read_text(encoding='utf-8'))
    OUT.mkdir(parents=True, exist_ok=True)
    summary = {'date': DATE, 'run_id': RUN_ID, 'engine': ENGINE, 'model': MODEL, 'min_valid': MIN_VALID, 'cells': [], 'sessions': {},
               'reasoning_effort_check': ({k: EFFORT.get(k) for k in ('verdict', 'requests_checked', 'instruction_xhigh', 'template_sha256')}
                                          if EFFORT else None)}
    lines = []
    for mode, (letter, label, slots, prev_file) in MODE.items():
        d = RUN / mode
        if not (d / 'measure.jsonl').exists():
            continue
        rows_all = [json.loads(x) for x in (d / 'measure.jsonl').read_text(encoding='utf-8').splitlines()]
        session = {}
        if (d / 'session.json').exists():
            session = json.loads((d / 'session.json').read_text(encoding='utf-8'))
        session.setdefault('mode', mode)
        tel0 = []
        if (d / 'telemetry.jsonl').exists():                    # PCI-адрес карт — из первых строк телеметрии сеанса
            with open(d / 'telemetry.jsonl', encoding='utf-8') as f:
                tel0 = [f.readline() for _ in range(3)]
        label = mode_label(label, slots, session)             # линия слота 5 — по фактической карте прогона
        if run_summary.exists() and not session.get('harness_sha256'):
            session['harness_sha256'] = json.loads(run_summary.read_text(encoding='utf-8')).get('harness_sha256')
        reps = max(r['rep'] for r in rows_all)
        summary['sessions'][mode] = {'letter': letter, 'label': label, 'cold_start': session.get('cold_start', {}),
                                     'error': session.get('error'), 'guard': session.get('guard'),
                                     'engine_stop': session.get('engine_stop'),
                                     'replays_before': session.get('replays_before'), 'after': session.get('after'),
                                     'replays_delta': session.get('replays_delta'), 'skipped': session.get('skipped'),
                                     'telemetry_errors': session.get('telemetry_errors'),
                                     'started': session.get('started'), 'finished': session.get('finished')}
        prev = {}
        if prev_file and (PREV / prev_file).exists():
            for r in [json.loads(x) for x in (PREV / prev_file).read_text(encoding='utf-8').splitlines()]:
                if r.get('case') in CASES:
                    prev[r['case']] = r['timings']
        mode_dir = OUT / mode
        mode_dir.mkdir(exist_ok=True)
        for case in CASES:
            rows = [r for r in rows_all if r['case'] == case]
            if not rows:
                continue
            record, good, warm = cell(mode, letter, label, slots, case, rows, reps, session, tel0)
            record['reference_0312_single_run'] = ({'prefill_tok_s': prev[case]['prompt_per_second'],
                                                    'decode_tok_s': prev[case]['predicted_per_second']}
                                                   if case in prev else None)
            name = f"{case}-{int(record['id'].rsplit('-', 1)[1]):03d}.json"
            (mode_dir / name).write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            summary['cells'].append(record)
            m = record['metrics']
            if good:
                lines.append((letter, label, case, len(good), len(warm),
                              spread([r['timings']['prompt_per_second'] for r in good]),
                              spread([r['timings']['predicted_per_second'] for r in good]),
                              spread([r['ttft'] for r in good], 2), spread([r['total_s'] for r in good], 2),
                              m['gpu_core_temperature_c'], m['gpu_power_w'], m['start_core_c_max'], m['gpu_memory_peak_observed_mib'],
                              m['pool_cpu_busy_mean_pct'], m['draft_acceptance_pct'], record['status'],
                              record['reference_0312_single_run']))
    # summary.json — последняя сводка (полная, со всеми режимами прогона); сводка запуска хранится отдельно и не перезаписывается
    text = json.dumps(summary, ensure_ascii=False, indent=1) + '\n'
    (OUT / f'summary-{RUN_ID}.json').write_text(text, encoding='utf-8')
    (OUT / 'summary.json').write_text(text, encoding='utf-8')
    # официальная матрица A / B / C — отдельно; неофициальные режимы — только как диагностика
    abc, legacy = split_summary(summary)
    (OUT / f'summary-ABC-{RUN_ID}.json').write_text(json.dumps(abc, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    if legacy['cells']:
        (OUT / f'summary-legacy-slot6-diagnostic-{DATE}.json').write_text(json.dumps(legacy, ensure_ascii=False, indent=1) + '\n',
                                                                           encoding='utf-8')
    # ---- Markdown ----
    print('### Скорость: медиана (мин–макс) по действительным warm-повторам\n')
    print('| Конф. | Контекст | n | Prefill, ток/с | Decode, ток/с | 03.12 prefill / decode | Статус |')
    print('|---|---|---:|---:|---:|---:|---|')
    for (letter, label, case, n, nw, pre, dec, ttft, total, tmax, pmax, t0, vram, cpu, acc, status, ref) in lines:
        reference = f'{ref["prefill_tok_s"]} / {ref["decode_tok_s"]}' if ref else '—'
        print(f'| {letter} | {WINDOW[case]:,} | {n}/{nw} | {pre} | {dec} | {reference} | {status} |'.replace(',', ' '))
    print('\n### Время и телеметрия\n')
    print('| Конф. | Контекст | TTFT, с | Полное время, с | Пик ядра, °C | Старт, °C | Пик мощности, Вт | VRAM, MiB | CPU pool, % | Draft accept, % |')
    print('|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|')
    for (letter, label, case, n, nw, pre, dec, ttft, total, tmax, pmax, t0, vram, cpu, acc, status, ref) in lines:
        vram_text = f'{vram:.0f}' if vram is not None else '—'
        print(f'| {letter} | {WINDOW[case]:,} | {ttft} | {total} | {tmax} | {t0} | {pmax} | {vram_text} | {cpu} | {acc} |'.replace(',', ' '))
    print('\n### Повтор 0 (исходная фикстура 03.12, после холодного старта)\n')
    print('| Конф. | Контекст | Prefill | Decode | TTFT, с | Всего, с | Действителен |')
    print('|---|---:|---:|---:|---:|---:|---|')
    for c in summary['cells']:
        r0 = c['runtime']['rep0_original_fixture']
        if r0:
            print(f'| {c["configuration"]} | {c["window_tokens"]:,} | {r0["prefill_tok_s"]} | {r0["decode_tok_s"]} | {r0["ttft_s"]} | {r0["total_s"]} | {r0["valid"]} |'.replace(',', ' '))
    print('\n### Холодный старт\n')
    print('| Конф. | API, с | Warmup TTFT, с | Готовность, с |')
    print('|---|---:|---:|---:|')
    for mode, s in summary['sessions'].items():
        cs = s['cold_start']
        print(f'| {s["letter"]} | {cs.get("api_up_s")} | {cs.get("warmup_ttft_s")} | {cs.get("cold_start_s")} |')


if __name__ == '__main__':
    main()
