#!/usr/bin/env python3
"""update_dashboard.py — переносит карты и сводку кампании GPU LAB из status.json в docs/data/dashboard.json.

Запуски в панели не трогает: записи baseline добавляются после снятия baseline.

    python -I update_dashboard.py <dashboard.json> <status.json> <vram-summary.json>
"""
import json
import sys
from pathlib import Path

dash_p, status_p, vram_p = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
d = json.loads(dash_p.read_text(encoding='utf-8'))
s = json.loads(status_p.read_text(encoding='utf-8'))
slots = json.loads(vram_p.read_text(encoding='utf-8'))['slots']
v_pass = sum(1 for x in slots if x['result'] == 'PASS')
# в панель — только карты с ролью dashboard_role в status.json; слот 7 (под CT127) исключён из испытаний
d['hardware'] = [{'name': g['gpu'], 'vram_gib': g['vram_mib'] // 1024, 'role': g['dashboard_role'], 'status': g['dashboard_status'],
                  'details': f"VBIOS {g['vbios']} · {g['bus']} · UUID {g['uuid']} · Power Limit {g['power_limit_w']} W"}
                 for g in s['hardware'] if g['vram_mib'] and g.get('dashboard_role')]
d['generated_on'] = s['updated']
d['summary']['note'] = s['dashboard_note'].format(vram=f'{v_pass}/{len(slots)}')
dash_p.write_text(json.dumps(d, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
print('hardware:', len(d['hardware']), '| note:', d['summary']['note'])
