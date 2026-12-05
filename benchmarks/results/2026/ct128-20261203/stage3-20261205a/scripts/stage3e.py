# -*- coding: utf-8 -*-
"""stage3e.py <корень результатов> [--run=…] [--ctl=…] [--ids=…] [--write] — разбор записей пакета этапа 3.

Для каждой записи (сырьё <run>-raw/<режим>-<id>/, режим 3090 = A, 3080s5 = B, pair = C): сверка медиан против
контроля той же конфигурации и парные разности decode по одинаковым ответам (answer_sha256).
Контроль по умолчанию: A — прогон S3 (stage2-20261204e-raw/s3-four; для 64K ещё stage2-20261205f-raw/s3-four);
B и C — REF-0 baseline-raw-20261204b. --ctl=3090:a,b;3080s5:c — переопределить по режимам.
--write — JSON сверки в <run>/compare-<режим>-<id><-suffix>.json (compare_variant.compare). Пути контроля — от корня
результатов; однодневный контроль той же конфигурации задаётся через --ctl (например 3080s5:stage3-20261205b-raw/3080s5-s3-ctrl),
--suffix отличает сверки одной записи с разными контролями (например vs-ref0)."""
import argparse
import json
import statistics
import sys
from pathlib import Path

DEFAULT_CTL = {'3090': 'stage2-20261204e-raw/s3-four,stage2-20261205f-raw/s3-four',
               '3080s5': 'baseline-raw-20261204b', 'pair': 'baseline-raw-20261204b'}


def paired(vrows, crows):
    by = {}
    for r in crows:
        if r.get('valid'):
            by.setdefault(r['answer_sha256'], []).append(r)
    return [100.0 * (r['timings']['predicted_per_second'] - m['timings']['predicted_per_second']) / m['timings']['predicted_per_second']
            for r in vrows if r.get('valid') for m in by.get(r['answer_sha256'], [])]


def ptext(dec):
    return f'{statistics.mean(dec):+.1f} % [{len(dec)}, +{sum(x > 0 for x in dec)}]' if dec else '—'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('root')
    ap.add_argument('--run', default='stage3-20261205a')
    ap.add_argument('--ctl', default='')
    ap.add_argument('--ids', default='')
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--suffix', default='')
    a = ap.parse_args()
    R = Path(a.root)
    sys.path.insert(0, str(R / 'harness'))
    import compare_variant as cv

    ctl_spec = dict(DEFAULT_CTL)
    for part in filter(None, a.ctl.split(';')):
        mode, _, specs = part.partition(':')
        ctl_spec[mode] = specs
    raw = f'{a.run}-raw'
    rawdir = R / raw
    ids = a.ids.split(',') if a.ids else sorted(p.name for p in rawdir.iterdir() if (p / 'summary.json').is_file())
    cache = {}

    def ctl_of(mode):
        if mode not in cache:
            rows, runs = {}, []
            for x in filter(None, ctl_spec.get(mode, '').split(',')):
                modes, _ = cv.load_run(R / x)
                if mode in modes:
                    runs.append(x)
                    for case, rs in modes[mode].items():
                        rows.setdefault(case, []).extend(rs)
            cache[mode] = (rows, runs)
        return cache[mode]

    for tag in ids:
        d = rawdir / tag
        if not (d / 'summary.json').is_file():
            print(f'===== {tag}: нет summary.json — пропущено')
            continue
        mode = tag.split('-')[0]
        s = json.loads((d / 'summary.json').read_text(encoding='utf-8'))
        var = s.get('variant') or {}
        g = json.loads((d / 'golden-summary.json').read_text(encoding='utf-8')) if (d / 'golden-summary.json').is_file() else None
        cold = None
        for sess in ((g or {}).get('matrix') or {}).get('sessions') or []:
            if (sess.get('cold_start') or {}).get('cold_start_s') is not None:
                cold = sess['cold_start']['cold_start_s']
        flags = ' '.join(f'{c["flag"]} {c["old"]}→{c["new"]}' for c in var.get('args') or [])
        envs = ' '.join(f'{c.get("key", c.get("name"))}→{c.get("new")}' for c in var.get('env') or [])
        print(f'===== {tag} | движок {str(var.get("engine"))[:60]} | факторы {var.get("factors")} | аргументы: {flags or "—"} | '
              f'окружение: {envs or "—"} | холодный старт {cold} с | complete {g.get("complete") if g else s.get("complete")}'
              + (f' | стоп {g.get("stop")}' if g and g.get('stop') else ''))
        vmodes, _ = cv.load_run(d)
        vr = vmodes.get(mode, {})
        ctl, runs = ctl_of(mode)
    # пути контроля — от корня результатов (каталог запуска может быть любым)
        ctl_paths = ','.join(str(R / x) for x in filter(None, ctl_spec[mode].split(',')))
        out = cv.compare(ctl_paths, str(d))
        for case, cell in out['modes'].get(mode, {}).items():
            if not isinstance(cell, dict):
                continue
            m = cell['metrics']
            f = lambda n: ('%+.1f' % m[n]['delta_pct']) if m[n]['delta_pct'] is not None else 'н/д'      # noqa: E731
            print(f'  {mode} {case:5s} n={cell["control_valid"]}/{cell["variant_valid"]} | prefill {m["prefill_tok_s"]["control_median"]}→'
                  f'{m["prefill_tok_s"]["variant_median"]} ({f("prefill_tok_s")} %) | decode {m["decode_tok_s"]["control_median"]}→'
                  f'{m["decode_tok_s"]["variant_median"]} ({f("decode_tok_s")} %) | TTFT {f("ttft_s")} % | total {f("total_s")} % | '
                  f'ответы {cell["answers"]["identical"]}/{cell["answers"]["different"]} | hit {m["expert_hit_pct"]["variant_median"]} / '
                  f'draft {m["draft_accept_pct"]["variant_median"]} | строгий {cell["verdict_strict"]} | парный decode {ptext(paired(vr.get(case, []), ctl.get(case, [])))}')
        print(f'  контроль: {ctl_spec[mode]}')
        if a.write:
            (R / a.run).mkdir(exist_ok=True)
            (R / a.run / f'compare-{tag}{a.suffix}.json').write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
