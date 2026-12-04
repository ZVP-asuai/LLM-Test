#!/usr/bin/env python3
"""panel_data.py — данные интерактивной панели GPU LAB (MASTER TASK п. 16) из JSON результатов.

Правила: каждое число — копия поля исходного файла (путь к файлу — в поле source); отсутствующие измерения остаются
null и на странице показываются как «не измерялось». Модуль ничего не усредняет и не дополняет; единственный вывод по
правилу — категория варианта для фильтра «сравнение патчей» (по префиксу id).

    build(root, commit_of=None) -> dict        root — каталог кампании (…/ct128-20261203) с status.json
    commit_of(путь_в_репозитории) -> хеш|None   для ссылок «Git diff»
"""
import json
import re
from pathlib import Path

SCHEMA = 'gpu-lab-dashboard/2'
RESULTS = 'benchmarks/results/2026'                                            # root.name = кампания; пути — от корня репозитория
WINDOW = {'32k': 32768, '128k': 131072, '253k': 262144}                        # номинальное окно по имени случая
CATEGORIES = (('cpu-share', 'Доля CPU в prefill'), ('kv-', 'KV-кэш'), ('prefill-', 'Кусок prefill'),
              ('vram-', 'Резерв VRAM'), ('pool-', 'Пул CPU'), ('aux-', 'Вспомогательные потоки'),
              ('adapt-', 'Адаптивный ярус'), ('draft-', 'Черновик DFlash2'), ('control-', 'Повтор контроля'),
              ('pair-peer', 'Две карты'), ('peer-', 'Две карты'), ('helper-', 'Две карты'), ('engine-', 'Версия движка'))


def load(p):
    return json.loads(Path(p).read_text(encoding='utf-8'))


def engine_label(e):
    if not e or not isinstance(e, dict):
        return None
    s = ' '.join(x for x in (e.get('name'), e.get('package_version') or e.get('package')) if x)
    comp = e.get('component_version') or e.get('component')
    return (s + (f' ({comp})' if comp else '')).strip() or None


def driver_version(text):
    m = re.search(r'\d{3}\.\d{2}\.\d{2}', text or '')
    return m.group(0) if m else None


def category_of(vid):
    return next((name for pre, name in CATEGORIES if (vid or '').startswith(pre)), 'Прочее')


def cell_of(c, source):
    """Ячейка baseline из summary-ABC: метрики с их min…max, без вывода недостающего."""
    m, rt, hw, ses, q = (c.get(k) or {} for k in ('metrics', 'runtime', 'hardware', 'session', 'quality'))

    def triple(med, lo, hi):
        return {'median': m.get(med), 'min': m.get(lo), 'max': m.get(hi)}
    return {
        'id': c.get('id'), 'run': c.get('run_id'), 'date': c.get('date'), 'status': c.get('status'), 'history': False,
        'letter': c.get('letter'), 'label': c.get('label'), 'mode': c.get('configuration'),
        'gpus': [hw['gpu']] if hw.get('gpu') else [], 'slots': hw.get('slots') or [],
        'model': (c.get('model') or {}).get('name'), 'quant': (c.get('model') or {}).get('variant'),
        'draft': (c.get('model') or {}).get('draft'), 'engine': engine_label(c.get('engine')),
        'driver': driver_version(hw.get('driver')), 'variant': None,
        'window_tokens': c.get('window_tokens'), 'prompt_tokens': rt.get('actual_prompt_tokens'),
        'reps_valid': rt.get('reps_valid'), 'reps_warm': rt.get('reps_warm'),
        'metrics': {
            'prefill_tok_s': triple('prefill_tokens_per_second', 'prefill_min', 'prefill_max'),
            'decode_tok_s': triple('decode_tokens_per_second', 'decode_min', 'decode_max'),
            'ttft_s': {'median': m.get('ttft_first_token_s')}, 'ttft_visible_s': {'median': m.get('ttft_first_visible_text_s')},
            'total_s': triple('total_response_time_s', 'total_min_s', 'total_max_s'),
            'output_tokens': m.get('output_tokens'), 'draft_accept_pct': m.get('draft_acceptance_pct'),
            'expert_hit_pct': m.get('expert_hit_rate_pct'), 'core_temp_c': m.get('gpu_core_temperature_c'),
            'power_w': m.get('gpu_power_w'), 'vram_peak_mib': m.get('gpu_memory_peak_observed_mib'),
            'pool_cpu_pct': m.get('pool_cpu_busy_mean_pct'), 'ram_min_mib': m.get('ram_min_available_mib'),
            'energy_j_per_1k_output_tokens': m.get('energy_j_per_1k_output_tokens'),
            'prefill_energy_j_per_1k_prompt_tokens': m.get('prefill_energy_j_per_1k_prompt_tokens'),
            'pcie_rx_mib': m.get('pcie_rx_mib_median'), 'telemetry_coverage_min_pct': m.get('telemetry_coverage_min_pct'),
            'throttle_masks': m.get('throttle_masks'),
        },
        'quality': {'passed': q.get('passed'), 'total': q.get('total'), 'test': q.get('test')},
        'session': {'started': ses.get('started'), 'finished': ses.get('finished'), 'complete': ses.get('complete')},
        'limitations': c.get('limitations'), 'raw': c.get('raw_result'), 'report': c.get('report'), 'source': source,
    }


def variant_of(c, source, raw_summary=None):
    """Вариант скрининга из compare-*.json: по каждому окну — контроль, вариант, отклонение, итог (обычный и строгий)."""
    v = c.get('variant') or {}
    vid = v.get('id') or Path(source).name[len('compare-'):-len('.json')]

    def d(e):
        e = e or {}
        return {k: e.get(k) for k in ('control_median', 'variant_median', 'delta_pct', 'status', 'status_strict',
                                      'control_min', 'control_max', 'separated', 'noise_pct')}
    modes = c.get('modes') or {}
    first_mode = next(iter(modes), '')
    meta = {}
    if raw_summary:                                                           # движок / модель / драйвер варианта — из его summary.json
        blocks = raw_summary.get('modes') or {}
        if isinstance(blocks, list):
            blocks = {b.get('mode'): b for b in blocks if isinstance(b, dict)}
        mode_block = blocks.get(first_mode) or {}
        first = (mode_block.get('cells') or [{}])[0] if isinstance(mode_block, dict) else {}
        meta = {'driver': driver_version(mode_block.get('kmd_version') or (first.get('hardware') or {}).get('driver')),
                'engine': engine_label(raw_summary.get('engine') or first.get('engine')),
                'model': (raw_summary.get('model') or first.get('model') or {}).get('name'),
                'quant': (raw_summary.get('model') or first.get('model') or {}).get('variant'),
                'started': mode_block.get('started') or raw_summary.get('started'),
                'finished': mode_block.get('finished') or raw_summary.get('finished')}
    cells = []
    for mode, cases in modes.items():
        for case, cell in cases.items():
            if not isinstance(cell, dict):                                     # 'not_compared' — список окон без сверки (не измерялось)
                continue
            met = cell.get('metrics') or {}
            cells.append({
                'mode': mode, 'case': case, 'window_tokens': WINDOW.get(case),
                'control_valid': cell.get('control_valid'), 'variant_valid': cell.get('variant_valid'),
                'variant_invalid_reasons': cell.get('variant_invalid_reasons'),
                'prefill_tok_s': d(met.get('prefill_tok_s')), 'decode_tok_s': d(met.get('decode_tok_s')),
                'ttft_s': d(met.get('ttft_s')), 'total_s': d(met.get('total_s')),
                'expert_hit_pct': d(met.get('expert_hit_pct')), 'draft_accept_pct': d(met.get('draft_accept_pct')),
                'pcie_rx_mib': d(met.get('pcie_rx_mib')), 'energy_j': d(met.get('energy_j')), 'core_max_c': d(met.get('core_max_c')),
                'answers': cell.get('answers'), 'verdict': cell.get('verdict'), 'verdict_strict': cell.get('verdict_strict'),
            })
    return {
        'id': vid, 'run': c.get('variant_run'), 'modes': list(modes), 'category': category_of(vid), 'hypothesis': v.get('hypothesis'),
        'changes': {'args': v.get('args'), 'env': v.get('env'), 'config': v.get('config'), 'engine': v.get('engine')},
        'effective': v.get('effective'), 'control_run': c.get('control_run'), 'control_runs': c.get('control_runs'),
        'complete': c.get('complete'), 'modes_not_compared': c.get('modes_not_compared'),
        'verdict': c.get('verdict'), 'verdict_strict': c.get('verdict_strict'), 'cells': cells, 'source': source, **meta,
    }


def quality_of(q, source):
    return {
        'run': q.get('run_id'), 'started': q.get('started'), 'finished': q.get('finished'), 'complete': q.get('complete'),
        'engine': engine_label(q.get('engine')), 'model': (q.get('model') or {}).get('name'), 'quant': (q.get('model') or {}).get('variant'),
        'effort_check': {k: (q.get('effort_check') or {}).get(k) for k in ('verdict', 'requests_checked', 'requests_mismatched')},
        'score': q.get('score'), 'matrix': q.get('matrix'),
        'tasks': [{'id': t.get('id'), 'context': t.get('context')} for t in (q.get('manifest') or {}).get('tasks') or []],
        'modes': [{k: m.get(k) for k in ('mode', 'letter', 'label', 'passed', 'total', 'requests_planned', 'requests_done', 'missing',
                                         'draft_accept_pct', 'core_max_c', 'power_max_w', 'energy_j', 'complete', 'error', 'started', 'finished')}
                  | {'tasks': [{k: t.get(k) for k in ('task', 'context', 'rep', 'passed', 'why', 'requests', 'total_s', 'prompt_tokens',
                                                      'completion_tokens', 'prefill_tok_s', 'decode_tok_s', 'detail')}
                               for t in m.get('tasks') or []]}
                  for m in q.get('modes') or []],
        'source': source,
    }


def build(root, commit_of=lambda path: None):
    root = Path(root)
    status = load(root / 'status.json')
    camp = f'{RESULTS}/{root.name}'

    def rel(p):
        return f'{camp}/{p}' if p else None

    def in_root(p):
        """Путь из status.json может быть задан от корня репозитория — привести к пути внутри корня результатов."""
        pre = f'{RESULTS}/{root.name}/'
        return p[len(pre):] if p and p.startswith(pre) else p
    eng = status.get('engine') or {}
    out = {
        'schema': SCHEMA, 'campaign': status.get('campaign'), 'generated_on': status.get('updated'),
        'updated_time_msk': status.get('updated_time_msk'), 'mode_label': status.get('mode_label'),
        'container': status.get('container'), 'note': status.get('dashboard_note'),
        'env': {'model': status.get('model'), 'engine': engine_label(eng), 'engine_sha256': eng.get('sha256'),
                'driver': driver_version(status.get('driver')), 'driver_text': status.get('driver')},
        'hardware': [{'name': g['gpu'], 'vram_gib': g['vram_mib'] // 1024, 'role': g['dashboard_role'], 'status': g['dashboard_status'],
                      'details': f"VBIOS {g['vbios']} · {g['bus']} · UUID {g['uuid']} · Power Limit {g['power_limit_w']} W",
                      'config': g.get('config'), 'slot': g.get('slot'), 'link_max': g.get('link_max'), 'power_limit_w': g.get('power_limit_w')}
                     for g in status.get('hardware') or [] if g.get('vram_mib') and g.get('dashboard_role')],
        'blockers': status.get('blockers'), 'not_measured': status.get('not_measured'),
        'stages': [{k: s.get(k) for k in ('id', 'name', 'status', 'done', 'summary', 'link', 'open')} for s in status.get('stages') or []],
        'aggregate': None,                      # совместная работа нескольких конфигураций не измерялась — см. not_measured
        'reference_0312': status.get('host_0312_measurements'),
    }
    cells = []
    p = status.get('baseline_official_summary')
    if p and (root / in_root(p)).exists():
        s = load(root / in_root(p))
        for c in s.get('cells') or []:
            cell = cell_of(c, rel(p))
            cell['cold_start_s'] = ((s.get('sessions') or {}).get(c.get('configuration')) or {}).get('cold_start', {}).get('cold_start_s')
            cell['commit'] = commit_of(cell['source'])
            cells.append(cell)
    out['cells'] = cells
    variants = []
    for sdir in status.get('screening_dirs') or []:
        for f in sorted((root / sdir).glob('compare-*.json')):
            c = load(f)
            raw = root / f'{sdir}-raw' / c.get('variant_run') / 'summary.json'
            v = variant_of(c, f'{camp}/{sdir}/{f.name}', load(raw) if raw.exists() else None)
            if not v['engine']:                                                    # движок и модель варианта — контрольные, если они не правились
                v['engine'] = out['env']['engine']
            if not v['changes']['engine'] and not v['changes']['config']:
                v['model'], v['quant'] = (out['env']['model'] or {}).get('name'), (out['env']['model'] or {}).get('variant')
            v['readme'] = rel(status.get('screening_readme')) if status.get('screening_readme') else None
            v['commit'] = commit_of(v['source'])
            variants.append(v)
    out['variants'] = variants
    p = status.get('quality_summary')
    q = quality_of(load(root / in_root(p)), rel(p)) if p and (root / in_root(p)).exists() else None
    if q:
        q['readme'] = rel(status.get('quality_readme')) if status.get('quality_readme') else None
        q['commit'] = commit_of(q['source'])
    out['quality'] = q
    checks = {}
    vram = root / 'vram' / 'vram-summary.json'
    if vram.exists():
        checks['vram'] = [{k: x.get(k) for k in ('part', 'slot', 'uuid', 'result', 'exit_code', 'wall_s')} for x in load(vram).get('slots') or []]
        checks['vram_source'] = rel('vram/vram-summary.json')
    p = status.get('p2p_ceiling_measured')
    if p and (root / in_root(p)).exists():
        s = load(root / in_root(p))
        checks['p2p'] = ({k: s.get(k) for k in ('status', 'threshold_pct', 'run', 'configuration', 'ceiling_gain_pct_max', 'conclusion')}
                        | {'cases': {k: {'ceiling_gain_pct_max': v.get('ceiling_gain_pct_max'), 'below_threshold': v.get('below_threshold'),
                                        'valid_reps': v.get('valid_reps')} for k, v in (s.get('cases') or {}).items()},
                           'source': rel(p)})
    out['checks'] = checks
    out['sources'] = [{'path': p, 'title': t, 'commit': commit_of(p)} for p, t in status.get('sources') or []]
    out['summary'] = {
        'baseline_cells': sum(1 for x in cells if x['status'] == 'validated'),
        'baseline_cells_history': sum(1 for x in cells if x['status'] != 'validated'),
        'variants': len(variants),
        'variants_gain': sum(1 for x in variants if x.get('verdict_strict', x.get('verdict')) == 'gain'),
        'quality': f"{q['modes'] and sum(m.get('passed') or 0 for m in q['modes'])}/{q['modes'] and sum(m.get('total') or 0 for m in q['modes'])}" if q else None,
    }
    return out
