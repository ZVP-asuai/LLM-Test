#!/usr/bin/env python3
"""run_facts.py — ресурсы запроса из measure.jsonl прогона (MASTER TASK, п. 7).

Дополняет summarize_baseline.py (скорость) показателями ресурсов по действительным warm-повторам (rep >= 1,
valid): покрытие телеметрии, энергия на запрос и на тысячу токенов, трафик PCIe, минимум RAM, загрузка CPU,
охлаждение, кэш экспертов и KV, загрузка CPU по фазам запроса (хост-поток / пул / вспомогательное ядро).
Медианы по ячейке «режим × окно»; минимумы — по всем повторам ячейки.
Только чтение; работает для baseline (run_matrix.py) и прогонов вариантов (run_variant.py).

    python3 -I run_facts.py <каталог_прогона> [--json=<выходной.json>]
"""
import json
import statistics
import sys
from pathlib import Path

CASES = ('32k', '128k', '253k')


def load(run):
    """{режим: {окно: [действительные строки warm-повторов]}}."""
    out = {}
    for measure in sorted(Path(run).glob('*/measure.jsonl')):
        for line in measure.read_text(encoding='utf-8').splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get('case') == 'warmup' or row.get('rep', -1) < 1 or not row.get('valid'):
                continue
            out.setdefault(measure.parent.name, {}).setdefault(str(row['case']), []).append(row)
    return out


def med(values):
    values = [v for v in values if v is not None]
    return statistics.median(values) if values else None


def rnd(value, digits=1):
    return None if value is None else round(value, digits)


def traffic(row, direction):
    return sum((g or {}).get(direction) or 0 for g in (row.get('pcie_traffic') or {}).values())


def phases(rows):
    """Загрузка CPU по фазам запроса (prefill: t_start..t_first, decode: t_first..t_end) из window_stats прогона:
    хост-поток (CPU 0), 18 воркеров пула, вспомогательное ядро (--aux-cpus, CPU 63). None — данных нет."""
    out = {}
    for phase, lo, hi in (('prefill', 't_start', 't_first'), ('decode', 't_first', 't_end')):
        cpu = [((r.get(phase + '_phase') or {}).get('cpu_mean_pct') or {}) for r in rows]
        out[phase] = {'host_pct': rnd(med(c.get('cpu0') for c in cpu)), 'pool_pct': rnd(med(c.get('pool') for c in cpu)),
                      'aux_pct': rnd(med(c.get('cpu63') for c in cpu)),
                      'seconds': rnd(med(r[hi] - r[lo] for r in rows if r.get(lo) is not None and r.get(hi) is not None))}
    return out


def cell(rows):
    """Показатели одной ячейки; энергия и PCIe суммируются по картам режима."""
    whole = [r['whole'] for r in rows]
    tokens = [(r.get('usage') or {}).get('prompt_tokens', 0) + (r.get('usage') or {}).get('completion_tokens', 0) for r in rows]
    energy = [sum((w.get('energy_j') or {}).values()) for w in whole]
    rx = [traffic(r, 'rx_mib') for r in rows]
    tx = [traffic(r, 'tx_mib') for r in rows]
    waits = [(r.get('cooldown') or {}).get('wait_s') for r in rows]
    engines = [r.get('engine') or {} for r in rows]
    prompts = [e.get('prompt') or {} for e in engines]
    return {'n': len(rows), 'tokens': med(tokens),
            'coverage_pct': rnd(med([w.get('coverage_pct') for w in whole])),
            'coverage_min_pct': rnd(min((w.get('coverage_pct') or 0) for w in whole)),
            'energy_kj': rnd(med(energy) / 1000 if energy else None, 2),
            'energy_kj_min': rnd(min(energy) / 1000, 2) if energy else None,
            'energy_kj_max': rnd(max(energy) / 1000, 2) if energy else None,
            'energy_j_per_ktok': rnd(med([e / t * 1000 for e, t in zip(energy, tokens) if t])),
            'pcie_rx_gib': rnd(med(rx) / 1024 if rx else None, 2), 'pcie_tx_gib': rnd(med(tx) / 1024, 2),
            'ram_min_gib': rnd(min((w.get('ram_min_mib') or 0) for w in whole) / 1024, 1),
            'cpu_pool_mean_pct': rnd(med([(w.get('cpu_mean_pct') or {}).get('pool') for w in whole])),
            'cpu_host_mean_pct': rnd(med([(w.get('cpu_mean_pct') or {}).get('cpu0') for w in whole])),
            'cooldown_wait_s': rnd(med(waits)), 'cooldown_wait_max_s': rnd(max(v or 0 for v in waits)),
            'cooldown_reached': all((r.get('cooldown') or {}).get('reached') for r in rows),
            'expert_hit_pct': rnd(med([(e.get('hit_rate') or {}).get('pct') for e in engines])),
            'kv_hit_vram_pct': rnd(med([(e.get('kv_stream') or {}).get('hit_vram_pct') for e in engines])),
            'draft_accept_pct': rnd(med([100.0 * p['drafts_accepted'] / p['drafts'] for p in prompts if p.get('drafts')])),
            'phases': phases(rows)}


def totals(run):
    """Суммы по режиму за все действительные запросы повтора 0–5 (без warmup и недействительных):
    энергия, токены, время запросов и суммарная скорость «вход + выход / время запросов»."""
    out = {}
    for measure in sorted(Path(run).glob('*/measure.jsonl')):
        rows = [json.loads(x) for x in measure.read_text(encoding='utf-8').splitlines() if x.strip()]
        rows = [r for r in rows if r.get('case') != 'warmup' and r.get('rep', -1) >= 0 and r.get('valid')]
        if rows:
            energy = sum(sum((r['whole'].get('energy_j') or {}).values()) for r in rows)
            tokens = sum((r.get('usage') or {}).get('prompt_tokens', 0) + (r.get('usage') or {}).get('completion_tokens', 0) for r in rows)
            seconds = sum(r['t_end'] - r['t_start'] for r in rows)
            out[measure.parent.name] = {'requests': len(rows), 'energy_mj': rnd(energy / 1e6, 3), 'tokens': tokens, 'seconds': rnd(seconds, 1),
                                        'tok_s': rnd(tokens / seconds)}
    return out


def facts(run):
    modes = load(run)
    return {'run': Path(run).name, 'modes': {mode: {case: cell(modes[mode][case]) for case in CASES if case in modes[mode]}
                                             for mode in modes}, 'totals': totals(run)}


def markdown(out):
    lines = ['| Режим | Окно | n | Покрытие телеметрии, % (мин) | Энергия, кДж/запрос (мин–макс) | Дж / 1000 токенов | '
             'PCIe rx / tx, ГиБ | RAM мин, ГиБ | CPU pool / host, % | Охлаждение, с (макс) | Кэш экспертов, % | KV из VRAM, % |',
             '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for mode, cells in out['modes'].items():
        for case, c in cells.items():
            num = lambda v, d=1: 'н/д' if v is None else f'{v:.{d}f}'   # noqa: E731
            lines.append(f'| {mode} | {case} | {c["n"]} | {num(c["coverage_pct"])} ({num(c["coverage_min_pct"])}) | '
                         f'{num(c["energy_kj"], 2)} ({num(c["energy_kj_min"], 2)}–{num(c["energy_kj_max"], 2)}) | '
                         f'{num(c["energy_j_per_ktok"])} | {num(c["pcie_rx_gib"], 2)} / {num(c["pcie_tx_gib"], 2)} | '
                         f'{num(c["ram_min_gib"])} | {num(c["cpu_pool_mean_pct"])} / {num(c["cpu_host_mean_pct"])} | '
                         f'{num(c["cooldown_wait_s"])} ({num(c["cooldown_wait_max_s"])}) | {num(c["expert_hit_pct"])} | '
                         f'{num(c["kv_hit_vram_pct"])} |')
    lines += ['', '| Режим | Окно | Prefill: хост-поток / вспом. ядро / пул, % | Prefill, с | '
                    'Decode: хост-поток / вспом. ядро / пул, % | Decode, с |', '|---|---|---:|---:|---:|---:|']
    for mode, cells in out['modes'].items():
        for case, c in cells.items():
            pre, dec = c['phases']['prefill'], c['phases']['decode']
            trio = lambda p: ' / '.join(num(p[k]) for k in ('host_pct', 'aux_pct', 'pool_pct'))   # noqa: E731
            lines.append(f'| {mode} | {case} | {trio(pre)} | {num(pre["seconds"], 2)} | {trio(dec)} | {num(dec["seconds"], 2)} |')
    if out.get('totals'):
        lines += ['', '| Режим | Запросов | Энергия, МДж | Вход + выход, токенов | Время запросов, с | Суммарно, ток/с |', '|---|---:|---:|---:|---:|---:|']
        for mode, t in out['totals'].items():
            lines.append(f'| {mode} | {t["requests"]} | {num(t["energy_mj"], 3)} | {t["tokens"]} | {num(t["seconds"])} | {t["tok_s"]} |')
    return chr(10).join(lines)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    positional = [a for a in argv if not a.startswith('--')]
    if len(positional) != 1:
        raise SystemExit(__doc__)
    out = facts(positional[0])
    print(markdown(out))
    for a in argv:
        if a.startswith('--json='):
            Path(a[7:]).write_text(json.dumps(out, ensure_ascii=False, indent=1) + chr(10), encoding='utf-8')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
