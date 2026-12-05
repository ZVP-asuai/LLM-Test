#!/usr/bin/env python3
"""p2p_ceiling.py — потолок выигрыша P2P для конфигурации C по измеренному baseline (MASTER TASK п. 10).

Разбиение слоёв 0–23 / 24–47: журнал движка сообщает «one hand-off per window» — за окно проверки (decode)
и за кусок промпта (prefill) остаточный поток переходит с карты на карту один раз. Без P2P посылка идёт через
память хоста. Верхняя граница выигрыша от P2P — всё время этих переходов, отнесённое ко времени запроса: поток
экспертов из RAM и работа CPU-пула от P2P не зависят. Считается по медианам действительных warm-повторов
режима pair (шагов decode = сгенерировано − принято черновиков; один шаг = принятые + 1 токен).

    python3 p2p_ceiling.py <каталог_baseline> <pcie_probe.json> <выходной_json> [--chunk=8192]

Полоса текущего пути — из pcie_probe.json для пары слот 5 ↔ слот 6 (0000:c1:00.0 ↔ 0000:01:00.0):
via_host_64m — копия двумя шагами через закреплённый буфер, peer_copy_64m — та же копия силами драйвера.
Задержка на посылку — допущение 20–50 мкс (строки latency_assumed_us в результате).
"""
import json
import math
import statistics
import sys
from pathlib import Path

# pci bus → слот (ct128-20261203). Шина слота 1: 82:00.0, кроме проб 05.12 08:36–12:18 MSK (HOST перезагружен, карта
# слота 7 снята — RTX 3090 получила 81:00.0; см. run_matrix.BUS и summarize_baseline.RENUM). Сейчас 81:00.0 — исключённая
# RTX 5060 Ti слота 7. На пару слот 5 ↔ слот 6 это не влияет.
BUS = {'0000:82:00.0': 1, '0000:c1:00.0': 5, '0000:01:00.0': 6}
PAIR_BUSES = ('0000:c1:00.0', '0000:01:00.0')
MODEL = {'embedding_length': 2560, 'hyper_connection_count': 4, 'bytes_per_value': 2}     # gguf_meta.py, bf16
LATENCY_US = (20, 50)
THRESHOLD_PCT = 3.0
KIB_PER_TOKEN = MODEL['embedding_length'] * MODEL['hyper_connection_count'] * MODEL['bytes_per_value'] / 1024   # 20 КиБ


def median(values):
    return statistics.median(values)


def pair_bandwidths(probe):
    """{слот→слот: {via_host_gbps, driver_staged_gbps}} для пары слот 5 ↔ слот 6."""
    out = {}
    for p in probe.get('pairs', []):
        if {p.get('a'), p.get('b')} != set(PAIR_BUSES):
            continue
        a, b = BUS.get(p['a']), BUS.get(p['b'])
        out[f'{a}->{b}'] = {'via_host_gbps': (p.get('via_host_64m') or {}).get('med_gbps'),
                            'driver_staged_gbps': (p.get('peer_copy_64m') or {}).get('med_gbps'),
                            'can_access_peer': p.get('can_access_peer')}
    return out


def cell(rows, chunk_tokens, bandwidth_gbps, latency_us):
    prompt_ms = median([r['timings']['prompt_ms'] for r in rows])
    gen_ms = median([r['timings']['predicted_ms'] for r in rows])
    prompt_n = median([r['timings']['prompt_n'] for r in rows])
    generated = median([r['timings']['predicted_n'] for r in rows])
    accepted = median([r['engine']['prompt']['drafts_accepted'] for r in rows])
    steps = generated - accepted                          # один шаг: принятые черновики + проверенный токен
    tokens_per_step = generated / steps
    chunks = math.ceil(prompt_n / chunk_tokens)
    kib_per_s = bandwidth_gbps * 1e9 / 1024                 # ГБ/с (10^9 байт) → КиБ/с
    handoff_prefill_us = chunk_tokens * KIB_PER_TOKEN / kib_per_s * 1e6 + latency_us
    handoff_decode_us = tokens_per_step * KIB_PER_TOKEN / kib_per_s * 1e6 + latency_us
    prefill_ms = chunks * handoff_prefill_us / 1000
    decode_ms = steps * handoff_decode_us / 1000
    total_ms = prompt_ms + gen_ms
    share = (prefill_ms + decode_ms) / total_ms
    return {'prompt_tokens': prompt_n, 'prompt_ms': round(prompt_ms, 1), 'decode_ms': round(gen_ms, 1),
            'generated_tokens': generated, 'drafts_accepted': accepted, 'decode_steps': round(steps, 1),
            'tokens_per_step': round(tokens_per_step, 2), 'step_ms': round(gen_ms / steps, 2),
            'chunks': chunks, 'kib_per_handoff_chunk': chunk_tokens * KIB_PER_TOKEN,
            'kib_per_handoff_window': round(tokens_per_step * KIB_PER_TOKEN, 1),
            'handoff_prefill_us': round(handoff_prefill_us, 1), 'handoff_decode_us': round(handoff_decode_us, 1),
            'handoff_time_ms': {'prefill': round(prefill_ms, 2), 'decode': round(decode_ms, 2)},
            'share_prefill_pct': round(100 * prefill_ms / prompt_ms, 3), 'share_decode_pct': round(100 * decode_ms / gen_ms, 3),
            'share_request_pct': round(100 * share, 3), 'ceiling_gain_pct': round(100 * share / (1 - share), 3)}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    opts = {a.split('=')[0]: a.split('=')[1] for a in argv if a.startswith('--')}
    positional = [a for a in argv if not a.startswith('--')]
    if len(positional) < 2:
        raise SystemExit(__doc__)
    run, probe_path = Path(positional[0]), Path(positional[1])
    chunk_tokens = int(opts.get('chunk', 8192))
    probe = json.loads(probe_path.read_text(encoding='utf-8'))
    bandwidths = pair_bandwidths(probe)
    rows = [json.loads(line) for line in (run / 'pair' / 'measure.jsonl').read_text(encoding='utf-8').splitlines() if line.strip()]
    session = json.loads((run / 'pair' / 'session.json').read_text(encoding='utf-8'))
    handoff_lines = [line for line in session.get('engine_load_lines', []) if 'hand-off' in line or 'prompt chunk' in line]
    speeds = sorted({round(v, 2) for b in bandwidths.values() for k, v in b.items() if k.endswith('gbps') and v})
    cases = {}
    for case in ('32k', '128k', '253k'):
        valid = [r for r in rows if r.get('case') == case and r.get('valid') and r.get('rep', -1) >= 1]
        if not valid:
            cases[case] = {'valid_reps': 0, 'status': 'NOT AVAILABLE'}
            continue
        scenarios = {}
        for bw in speeds:                                  # медленный путь (больше времени на переходы) — верхняя граница
            for lat in LATENCY_US:
                scenarios[f'{bw} GB/s, latency {lat} us'] = cell(valid, chunk_tokens, bw, lat)   # имя = полоса пути через хост, ГБ/с
        top = max(s['ceiling_gain_pct'] for s in scenarios.values())
        cases[case] = {'valid_reps': len(valid), 'scenarios': scenarios, 'ceiling_gain_pct_max': top,
                       'below_threshold': top < THRESHOLD_PCT}
    worst = max(c['ceiling_gain_pct_max'] for c in cases.values() if c.get('valid_reps')) if any(c.get('valid_reps') for c in cases.values()) else None
    measured = ', '.join(f'{c}: до {v["ceiling_gain_pct_max"]:.2f} %' for c, v in cases.items() if v.get('valid_reps'))
    if worst is None:
        conclusion = 'NOT AVAILABLE: в прогоне нет действительных warm-повторов режима pair'
    else:
        conclusion = (f'Потолок выигрыша P2P для C по измеренному baseline — не более {worst:.2f} % ({measured}): порог '
                      f'{THRESHOLD_PCT:.0f} % ' + ('не достигается.' if worst < THRESHOLD_PCT else 'достигается — нужна оценка точнее.'))
    out = {'question': 'Может ли P2P (прямой обмен GPU↔GPU без трансфера через хост) дать конфигурации C прирост не ниже порога 3 %?',
           'status': 'measured', 'threshold_pct': THRESHOLD_PCT, 'run': run.name, 'mode': 'pair',
           'configuration': 'C: одна модель на двух RTX 3080, разбиение слоёв 0–23 / 24–47',
           'method': 'медианы действительных warm-повторов; время переходов = (объём / полоса + задержка) × число переходов; '
                     'потолок = доля времени переходов, переведённая в выигрыш при их полном устранении',
           'inputs': {'model_shape': dict(MODEL, source='метаданные GGUF, harness/gguf_meta.py', kib_per_token=KIB_PER_TOKEN,
                                          note='остаточный поток за один переход: embedding × hyper-connections в bf16'),
                      'handoff': {'source': 'журнал движка (session.json, engine_load_lines)', 'lines': handoff_lines,
                                  'per_chunk': 1, 'per_decode_window': 1},
                      'prompt_chunk_tokens': chunk_tokens,
                      'host_staged_gbps': {'source': probe_path.name, **bandwidths},
                      'latency_assumed_us': list(LATENCY_US)},
           'cases': cases, 'ceiling_gain_pct_max': worst,
           'conclusion': conclusion,
           'what_p2p_requires_on_this_host': [
               'cudaDeviceCanAccessPeer = 0 для всех пар на штатном драйвере (pcie_probe); на GeForce — только неофициально патченные модули ядра',
               'изменение режима IOMMU HOST и перезагрузка — при потолке ниже 1 % не оправдано'],
           'caveats': ['задержка посылки — допущение; фактическое число переходов взято из журнала движка (один на окно и на кусок)',
                       'время переходов в реальном движке может быть частично скрыто перекрытием — тогда выигрыш ещё меньше']}
    text = json.dumps(out, ensure_ascii=False, indent=1) + chr(10)
    if len(positional) > 2:
        Path(positional[2]).write_text(text, encoding='utf-8')
    print(out['conclusion'])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
