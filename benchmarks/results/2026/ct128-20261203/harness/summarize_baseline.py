#!/usr/bin/env python3
"""summarize_baseline.py — сводка baseline A / B1 / B2 / C (GPU LAB, этап 1).

Читает measure.jsonl и session.json стенда run_matrix.py, считает медиану и разброс
по действительным warm-повторам (rep >= 1), печатает таблицы Markdown и записывает
JSON-записи по схеме benchmarks/schema/benchmark.schema.json (одна на ячейку) и summary.json.

    python -I summarize_baseline.py <каталог_прогона> <каталог_результатов> <каталог_03.12> [дата]
"""
import json
import statistics
import sys
from pathlib import Path

RUN = Path(sys.argv[1])
OUT = Path(sys.argv[2])
PREV = Path(sys.argv[3])
DATE = sys.argv[4] if len(sys.argv) > 4 else '2026-12-03'
CASES = ('32k', '128k', '253k')
WINDOW = {'32k': 32768, '128k': 131072, '253k': 262144}
UUID = {1: 'GPU-c09aac19-fd84-407a-8c4c-064b2b6eb6f2',
        5: 'GPU-aa42097d-2b47-ab10-22a4-dd204c234933',
        6: 'GPU-367a0837-21e4-64b8-d522-5cc3cf7297b2'}
LIMIT = {1: 300, 5: 290, 6: 290}
VRAM = {1: 24, 5: 20, 6: 20}
BUS = {1: '0000:82:00.0', 5: '0000:C1:00.0', 6: '0000:01:00.0'}
MODE = {'3090': ('A', 'RTX 3090 · слот 1', (1,), 'measure-3090-single.jsonl'),
        '3080s5': ('B1', 'RTX 3080 20 GB · слот 5', (5,), 'measure-3080-single.jsonl'),
        '3080s6': ('B2', 'RTX 3080 20 GB · слот 6', (6,), None),
        'pair': ('C', 'две RTX 3080 · слоты 5+6', (5, 6), 'measure-pair.jsonl')}
REPORT = 'reports/2026/2026-12-03-gpu-lab-stock.html'
ENGINE = {'name': 'Strata', 'package_version': '0.2.23', 'component_version': '0.1.70', 'control': '0.1.70',
          'sha256': 'b8f63e4dabc4b7e9266cbfb09d9f744da10722f636c03b4fdde8cbd8f059d2f2'}
MODEL = {'name': 'Qwen3.8 Flash Next', 'variant': 'UD-Q4_K_XL', 'draft': 'dflash2 q4_0-selq4'}


def med(v):
    return round(statistics.median(v), 1)


def spread(v, digits=1):
    return f'{statistics.median(v):.{digits}f} ({min(v):.{digits}f}–{max(v):.{digits}f})'


def per_rep(r):
    t = r['timings']
    return {'rep': r['rep'], 'seed': r.get('variant_seed'), 'valid': r['valid'], 'prompt_tokens': r['usage']['prompt_tokens'],
            'completion_tokens': r['usage']['completion_tokens'],
            'prefill_tok_s': t['prompt_per_second'], 'decode_tok_s': t['predicted_per_second'],
            'ttft_s': r['ttft'], 'visible_s': r['visible_s'], 'total_s': r['total_s'],
            'draft_accepted': t['draft_n_accepted'], 'draft_offered': t['draft_n'],
            'engine_reused': r['reuse'].get('engine_reused'), 'cached_tokens': r['reuse'].get('cached_tokens'),
            'cache_n': r['reuse'].get('cache_n'), 'quality_pass': r['quality_pass'],
            'start_core_c': {k[-12:]: v for k, v in r['cooldown']['start_core_c'].items()},
            'peak_core_c': max(g['core_max_c'] for g in r['whole']['gpu'].values()),
            'peak_power_w': max(g['power_max_w'] for g in r['whole']['gpu'].values()),
            'vram_max_mib': max(g['vram_max_mib'] for g in r['whole']['gpu'].values()),
            'pool_cpu_mean_pct': r['whole'].get('cpu_mean_pct', {}).get('pool'),
            'hit_rate_pct': (r['engine'].get('hit_rate') or {}).get('pct'),
            'pcie_rx_mib': {k[-12:]: v['rx_mib'] for k, v in r['pcie_traffic'].items()},
            'pcie_tx_mib': {k[-12:]: v['tx_mib'] for k, v in r['pcie_traffic'].items()}}


def cell(mode, letter, label, slots, case, rows, reps):
    warm = [r for r in rows if r['rep'] >= 1]
    good = [r for r in warm if r['valid']]
    uuids = [UUID[s] for s in slots]
    first = rows[0]
    cfg_runtime = {'configured_context_tokens': 262144, 'actual_prompt_tokens': med([r['usage']['prompt_tokens'] for r in good]),
                   'cache_reused_tokens': max((r['reuse'].get('cached_tokens') or 0) for r in good) if good else None,
                   'concurrency': 1, 'thinking_enabled': True, 'reasoning_effort': 'xhigh', 'temperature': 0,
                   'max_output_tokens': 2048, 'kv_dtype': 'int8', 'kv_resident': 32768, 'draft': 'dflash2', 'spec': 8,
                   'draft_cap': 16, 'draft_conf': 0.85, 'vram_reserve_mib': 2048, 'thermal_guard_c': 68,
                   'reps_warm': len(warm), 'reps_valid': len(good), 'rep0_original_fixture': per_rep(rows[0]) if rows[0]['rep'] == 0 else None,
                   'cooldown_target_c': 50, 'layer_split': 'auto' if len(slots) > 1 else None}
    if good:
        m = {'prefill_tokens_per_second': med([r['timings']['prompt_per_second'] for r in good]),
             'prefill_min': min(r['timings']['prompt_per_second'] for r in good),
             'prefill_max': max(r['timings']['prompt_per_second'] for r in good),
             'decode_tokens_per_second': med([r['timings']['predicted_per_second'] for r in good]),
             'decode_min': min(r['timings']['predicted_per_second'] for r in good),
             'decode_max': max(r['timings']['predicted_per_second'] for r in good),
             'ttft_first_visible_text_s': med([r['visible_s'] for r in good]),
             'ttft_first_token_s': med([r['ttft'] for r in good]),
             'total_response_time_s': med([r['total_s'] for r in good]),
             'total_min_s': min(r['total_s'] for r in good), 'total_max_s': max(r['total_s'] for r in good),
             'prompt_ms': med([r['timings']['prompt_ms'] for r in good]),
             'decode_ms': med([r['timings']['predicted_ms'] for r in good]),
             'output_tokens': med([r['usage']['completion_tokens'] for r in good]),
             'draft_acceptance_pct': round(100 * sum(r['timings']['draft_n_accepted'] for r in good) /
                                           max(1, sum(r['timings']['draft_n'] for r in good)), 1),
             'expert_hit_rate_pct': med([(r['engine'].get('hit_rate') or {}).get('pct', 0) for r in good]),
             'gpu_core_temperature_c': max(g['core_max_c'] for r in good for g in r['whole']['gpu'].values()),
             'gpu_power_w': max(g['power_max_w'] for r in good for g in r['whole']['gpu'].values()),
             'start_core_c_max': max(max(r['cooldown']['start_core_c'].values()) for r in good),
             'gpu_memory_peak_observed_mib': max(g['vram_max_mib'] for r in good for g in r['whole']['gpu'].values()),
             'pool_cpu_busy_mean_pct': med([r['whole']['cpu_mean_pct']['pool'] for r in good]),
             'ram_min_available_mib': min(r['whole']['ram_min_mib'] for r in good),
             'links_under_load': sorted({k for r in good for g in r['whole']['gpu'].values() for k in g['links']}),
             'throttle_masks': sorted({k for r in good for g in r['whole']['gpu'].values() for k in g['throttle']}),
             'pcie_rx_mib_median': {u[-12:]: med([r['pcie_traffic'][u]['rx_mib'] for r in good]) for u in uuids},
             'pcie_tx_mib_median': {u[-12:]: med([r['pcie_traffic'][u]['tx_mib'] for r in good]) for u in uuids},
             'thermal_scope': 'whole request window of every valid rep', 'telemetry_samples': sum(r['whole']['samples'] for r in good)}
    else:
        m = {}
    passed = sum(1 for r in rows if r['quality_pass'])
    status = 'validated' if len(good) >= 3 and len(good) == len(warm) == reps else ('exploratory' if good else 'failed')
    record = {'id': f'{DATE}-qwen38-udq4-gpulab-{mode}-{case}-001', 'date': DATE, 'status': status,
              'test_type': 'single_request_repeated', 'configuration': letter, 'label': label,
              'model': MODEL, 'engine': ENGINE,
              'hardware': {'gpu': label.split(' · ')[0], 'slots': list(slots), 'uuid': [u for u in uuids],
                           'pci_bus_id': [BUS[s] for s in slots], 'nominal_vram_gib': [VRAM[s] for s in slots],
                           'power_limit_w': [LIMIT[s] for s in slots], 'cpu': 'AMD EPYC 7452 (24 logical CPUs in cpuset)',
                           'driver': 'NVIDIA open kernel module 620.70.06, CUDA 13.5 UMD'},
              'runtime': cfg_runtime, 'metrics': m,
              'quality': {'test': 'heldout PLC archive: 8 anchors + digest, exact JSON match', 'passed': passed,
                          'total': len(rows), 'finish_reason': 'stop', 'reasoning_present_all': all(r['reasoning_present'] for r in rows),
                          'reuse_zero_all': all(r['reuse_zero'] for r in rows)},
              'window_tokens': WINDOW[case], 'reps': [per_rep(r) for r in rows],
              'report': REPORT, 'raw_result': f'benchmarks/results/2026/{DATE[:7]}/ct128-{DATE.replace("-", "")}/baseline/raw/{mode}/measure.jsonl',
              'limitations': [
                  'Synthetic single-request task; throughput and TTFT only, no concurrency',
                  'Memory junction and hotspot temperatures are not exposed by these GPUs',
                  'Slot 5 holds a Gen4 x8 link (max x16); cause not visible from the container',
                  'Rep 0 is the original 03.12 fixture after cold start and is reported separately from warm reps']}
    return record, good, warm


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    summary = {'date': DATE, 'engine': ENGINE, 'model': MODEL, 'cells': [], 'sessions': {}}
    lines = []
    for mode, (letter, label, slots, prev_file) in MODE.items():
        d = RUN / mode
        if not (d / 'measure.jsonl').exists():
            continue
        rows_all = [json.loads(x) for x in (d / 'measure.jsonl').read_text(encoding='utf-8').splitlines()]
        session = json.loads((d / 'session.json').read_text(encoding='utf-8'))
        reps = max(r['rep'] for r in rows_all)
        summary['sessions'][mode] = {'letter': letter, 'label': label, 'cold_start': session.get('cold_start', {}),
                                     'error': session.get('error'), 'guard': session.get('guard'),
                                     'replays_before': session.get('replays_before'), 'after': session.get('after'),
                                     'started': session.get('started'), 'finished': session.get('finished')}
        prev = {}
        if prev_file:
            for r in [json.loads(x) for x in (PREV / prev_file).read_text(encoding='utf-8').splitlines()]:
                if r.get('case') in CASES:
                    prev[r['case']] = r['timings']
        mode_dir = OUT / mode
        mode_dir.mkdir(exist_ok=True)
        for case in CASES:
            rows = [r for r in rows_all if r['case'] == case]
            if not rows:
                continue
            record, good, warm = cell(mode, letter, label, slots, case, rows, reps)
            record['reference_0312_single_run'] = ({'prefill_tok_s': prev[case]['prompt_per_second'],
                                                    'decode_tok_s': prev[case]['predicted_per_second']}
                                                   if case in prev else None)
            (mode_dir / f'{case}.json').write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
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
    (OUT / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    # ---- Markdown ----
    print('### Скорость: медиана (мин–макс) по действительным warm-повторам\n')
    print('| Конф. | Контекст | n | Prefill, ток/с | Decode, ток/с | 03.12 prefill / decode | Статус |')
    print('|---|---|---:|---:|---:|---:|---|')
    for (letter, label, case, n, nw, pre, dec, ttft, total, tmax, pmax, t0, vram, cpu, acc, status, ref) in lines:
        print(f'| {letter} | {WINDOW[case]:,} | {n}/{nw} | {pre} | {dec} | '
              f'{ref["prefill_tok_s"]} / {ref["decode_tok_s"] if ref else "—"} | {status} |'.replace(',', ' '))
    print('\n### Время и телеметрия\n')
    print('| Конф. | Контекст | TTFT, с | Полное время, с | Пик ядра, °C | Старт, °C | Пик мощности, Вт | VRAM, MiB | CPU pool, % | Draft accept, % |')
    print('|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|')
    for (letter, label, case, n, nw, pre, dec, ttft, total, tmax, pmax, t0, vram, cpu, acc, status, ref) in lines:
        print(f'| {letter} | {WINDOW[case]:,} | {ttft} | {total} | {tmax} | {t0} | {pmax} | {vram:.0f} | {cpu} | {acc} |'.replace(',', ' '))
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
