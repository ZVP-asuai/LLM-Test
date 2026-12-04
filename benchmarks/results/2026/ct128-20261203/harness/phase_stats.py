# -*- coding: utf-8 -*-
"""phase_stats.py — разбор мощности, частоты и пауз по фазам запроса из сырого прогона (measure.jsonl + telemetry.jsonl).

Находка 05.12 (этап 2): на A и prefill, и decode идут под потолком Power Limit 300 Вт, а «отставание prefill»
в окне 64K — пауза перед первым токеном, а не медленный prompt. Эти два разбора нужны и в GOLDEN (этап 3), поэтому
они в harness, а не в одноразовых сценариях.

  phase_view(row, key)            мощность / загрузка / частота / доля проб под потолком из сводки фазы стенда
  windows(row)                    границы фаз запроса в секундах от его старта
  buses_of(rows, tel)             шины карт режима (по UUID карт из сводки фазы)
  telemetry_phase(...)            средняя частота SM и мощность из проб телеметрии внутри окна
  gap_split(row, tel, buses)      «голова» и «хвост» prefill: время до первой и после последней пробы с занятой картой
  run(spec_dir)                   всё вместе по прогону (для таблицы и тестов)

Командная строка: phase_stats.py <корень результатов> <каталог прогона>[,<каталог>...] — таблица по фазам и паузам.
"""
import json
import statistics
import sys
from pathlib import Path

SW_POWER_CAP = 0x4          # NVML clocksThrottleReasons: SwPowerCap
BUSY_UTIL = 90.0            # карта считается занятой при util >= 90 %


def phase_view(row, key):
    """Сводка фазы стенда (prefill_phase / decode_phase): первая карта режима."""
    g = next(iter(((row.get(key) or {}).get('gpu') or {}).values()), {})
    th = g.get('throttle') or {}
    tot = sum(th.values())
    cap = sum(v for k, v in th.items() if int(k, 16) & SW_POWER_CAP)
    return {'power_mean_w': g.get('power_mean_w'), 'power_max_w': g.get('power_max_w'),
            'util_mean_pct': g.get('util_mean_pct'), 'sm_min_mhz': g.get('sm_clock_min_mhz'),
            'sm_max_mhz': g.get('sm_clock_max_mhz'), 'cap_share': (cap / tot) if tot else None, 'samples': tot}


def windows(row):
    """(prefill: 0 → первый токен; decode: первый токен → конец), секунды от старта запроса."""
    first = row['t_first'] - row['t_start']
    return (('prefill', 0.0, first), ('decode', first, row['t_end'] - row['t_start']))


def buses_of(rows, tel):
    """Шины карт режима: UUID карт из сводки фазы → шины в записи телеметрии."""
    uuids = set()
    for r in rows:
        for key in ('prefill_phase', 'decode_phase'):
            uuids.update(((r.get(key) or {}).get('gpu') or {}).keys())
    return {v['bus'] for v in tel[0]['gpu'].values() if v.get('uuid') in uuids}


def telemetry_phase(tel, buses, wall0, a, b, min_util=50.0):
    """Пробы телеметрии внутри окна [wall0 + a, wall0 + b] с загрузкой >= min_util: (частоты SM, мощности)."""
    sm, pw = [], []
    for x in tel:
        if wall0 + a <= x['wall'] <= wall0 + b:
            for v in x['gpu'].values():
                if v.get('bus') in buses and float(v['util_pct']) >= min_util:
                    sm.append(float(v['sm_mhz']))
                    pw.append(float(v['power_w']))
    return sm, pw


def gap_split(row, tel, buses, busy_util=BUSY_UTIL):
    """Голова: от старта запроса до первой пробы с занятой картой. Хвост: от последней такой пробы до первого токена
    (GPU почти простаивает — движок готовит первый токен). clean_tok_s — скорость обработки промпта без головы и хвоста."""
    w0 = row['wall_start']
    first = row['t_first'] - row['t_start']
    busy, n = [], 0
    for x in tel:
        if w0 <= x['wall'] <= w0 + first:
            n += 1
            if any(v.get('bus') in buses and float(v['util_pct']) >= busy_util for v in x['gpu'].values()):
                busy.append(x['wall'] - w0)
    out = {'head_s': None, 'tail_s': None, 'clean_tok_s': None, 'samples': n}
    if not busy:
        return out
    head, tail = busy[0], first - busy[-1]
    t = row['timings']
    clean = t['prompt_n'] / (t['prompt_ms'] / 1000.0 - head - tail)
    return {'head_s': head, 'tail_s': tail, 'clean_tok_s': clean if clean > 0 else None, 'samples': n}


def load(mode_dir):
    """Строки measure.jsonl (без warmup) и телеметрия прогона."""
    rows = [json.loads(l) for l in (mode_dir / 'measure.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
    tel = [json.loads(l) for l in (mode_dir / 'telemetry.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
    return [r for r in rows if r.get('case') != 'warmup'], tel


def run(spec_dir):
    """По каждому запросу (без r0): скорость, сводка фаз, средняя частота/мощность из телеметрии, паузы prefill."""
    mode_dir = Path(spec_dir)
    rows, tel = load(mode_dir)
    buses = buses_of(rows, tel)
    out = []
    for r in rows:
        if r.get('rep', 0) < 1 or 't_first' not in r:
            continue
        item = {'case': r['case'], 'rep': r['rep'], 'timings': r['timings'], 'gaps': gap_split(r, tel, buses)}
        for name, a, b in windows(r):
            sm, pw = telemetry_phase(tel, buses, r['wall_start'], a, b)
            item[name] = phase_view(r, name + '_phase')
            item[name]['sm_mean_telemetry_mhz'] = statistics.mean(sm) if sm else None
            item[name]['power_mean_telemetry_w'] = statistics.mean(pw) if pw else None
        out.append(item)
    return out


def _f(v, nd=1, w=6):
    return '-' * (w + 1) if v is None else f'{v:{w}.{nd}f}'


def main(argv):
    if hasattr(sys.stdout, 'reconfigure'):        # в тестах поток подменён (StringIO)
        sys.stdout.reconfigure(encoding='utf-8')
    root = Path(argv[1])
    for spec in ','.join(argv[2:]).split(','):      # каталоги — через запятую или отдельными аргументами
        d = root / spec
        for mode in sorted(p for p in d.iterdir() if p.is_dir() and (p / 'measure.jsonl').exists() and (p / 'telemetry.jsonl').exists()):
            print(f'== {spec}/{mode.name}')
            print('   case   rep | prefill ток/с | ср. SM МГц | мощность ср/макс | под потолком | decode ток/с | ср. SM МГц | мощность ср/макс | под потолком | голова с | хвост с | чистый prefill ток/с')
            for it in run(mode):
                t, p, q, g = it['timings'], it['prefill'], it['decode'], it['gaps']
                pc = '-' if p['cap_share'] is None else f"{100 * p['cap_share']:.0f} %"
                qc = '-' if q['cap_share'] is None else f"{100 * q['cap_share']:.0f} %"
                print(f"   {it['case']:>5} r{it['rep']} | {t['prompt_per_second']:8.1f} | {_f(p['sm_mean_telemetry_mhz'], 0)} | "
                      f"{_f(p['power_mean_w'])} / {_f(p['power_max_w'])} | {pc:>11} | {t['predicted_per_second']:6.1f} | "
                      f"{_f(q['sm_mean_telemetry_mhz'], 0)} | {_f(q['power_mean_w'])} / {_f(q['power_max_w'])} | {qc:>12} | "
                      f"{_f(g['head_s'], 2, 5)} | {_f(g['tail_s'], 2, 5)} | {_f(g['clean_tok_s'])}")


if __name__ == '__main__':
    main(sys.argv)
