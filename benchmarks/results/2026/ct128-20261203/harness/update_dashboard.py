#!/usr/bin/env python3
"""update_dashboard.py — данные интерактивной панели GPU LAB (MASTER TASK п. 16): docs/data/dashboard.json и
docs/data/dashboard-data.js (та же структура в виде window.GPU_LAB_DASHBOARD — страница, открытая с диска, не может
читать локальный JSON через fetch, а подключить локальный скрипт может).

    python3 -I update_dashboard.py <dashboard.json> <status.json> <vram-summary.json>

Все показатели — из JSON результатов (panel_data.build); записи прежних запусков переносятся из существующего
dashboard.json без изменений (legacy_runs). Ссылка «Git diff» — последний коммит, касавшийся файла; для файла без
коммита поле commit остаётся null, и страница пишет «не закоммичено»."""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path


def load(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent / f'{name}.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def git(repo, *args):
    try:
        r = subprocess.run(['git', '-c', 'core.quotepath=off', *args], cwd=str(repo), capture_output=True, text=True,
                           encoding='utf-8', errors='replace')
    except OSError:
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def commit_map(repo):
    """путь → хеш последнего коммита, изменившего файл (один проход по журналу)."""
    log = git(repo, 'log', '--format=C %h', '--name-only')
    out, cur = {}, None
    for line in (log or '').splitlines():
        if line.startswith('C '):
            cur = line[2:].strip()
        elif line.strip() and cur and line.strip() not in out:
            out[line.strip()] = cur
    return out


def main(argv=None):
    a = argv or sys.argv[1:]
    dash_p, status_p = Path(a[0]), Path(a[1])
    root = status_p.resolve().parent
    repo = next((p for p in [dash_p.resolve(), *dash_p.resolve().parents] if (p / '.git').exists()), None)
    cm = commit_map(repo) if repo else {}
    old = json.loads(dash_p.read_text(encoding='utf-8')) if dash_p.exists() else {}
    data = load('panel_data').build(root, cm.get)
    data['lab'] = old.get('lab')
    data['legacy_runs'] = old.get('legacy_runs', old.get('benchmarks') or [])      # ноябрьские запуски — история, без изменений
    data['repo'] = ({'url': (git(repo, 'remote', 'get-url', 'origin') or '').removesuffix('.git'),
                     'branch': git(repo, 'rev-parse', '--abbrev-ref', 'HEAD')} if repo else None)
    data['summary']['legacy_runs'] = len(data['legacy_runs'])
    payload = json.dumps(data, ensure_ascii=False, indent=2) + '\n'
    dash_p.write_text(payload, encoding='utf-8', newline='\n')
    data_js = dash_p.with_name('dashboard-data.js')
    data_js.write_text('// сгенерировано update_dashboard.py из dashboard.json — не редактировать\nwindow.GPU_LAB_DASHBOARD = '
                       + json.dumps(data, ensure_ascii=False) + ';\n', encoding='utf-8', newline='\n')
    s = data['summary']
    print(f"dashboard: cells {s['baseline_cells']}, variants {s['variants']}, quality {s['quality']}, legacy {s['legacy_runs']}; "
          f"repo {data['repo'] and data['repo']['branch']}; commits for {sum(1 for x in data['sources'] if x['commit'])}/{len(data['sources'])} sources")


if __name__ == '__main__':
    main()
