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
roles = {1: ('Конфигурация A — BLOCKED', 'Занята production-службами CT132 · линия Gen4 x16'),
         5: ('Конфигурация B1; в C — слои 0–23', 'В CT128 · линия Gen4 x8 при максимуме x16 (физическая причина)'),
         6: ('Конфигурация B2; в C — слои 24–47', 'В CT128 · линия Gen4 x16')}
# в панель — только карты, переданные CT128; слот 7 (под CT127) исключён из испытаний
d['hardware'] = [{'name': g['gpu'], 'vram_gib': g['vram_mib'] // 1024, 'role': roles[g['slot']][0], 'status': roles[g['slot']][1],
                  'details': f"VBIOS {g['vbios']} · {g['bus']} · UUID {g['uuid']} · Power Limit {g['power_limit_w']} W"}
                 for g in s['hardware'] if g['vram_mib'] and g['slot'] in roles]
d['generated_on'] = s['updated']
stages = {x['id']: x for x in s['stages']}
drv = s.get('driver_update')
tail = f" Драйвер {drv['from']} → {drv['to']}: {drv['status'].upper()}." if drv else ''
d['summary']['note'] = (f"GPU LAB 03–04.12.2026: VRAM {v_pass}/{len(slots)} PASS; baseline A/B/C — "
                        f"{stages['1']['status'].upper()} (HOST выключен 04.12 в 00:07, прогон прерван; B1/B2/C повторятся на согласованном драйвере).{tail} "
                        "Аудит HOST 04.12 — только чтение, изменений не было. Запуски в таблице — от 24.11 (одна RTX 3090, exploratory). "
                        "Карта слота 7 (RTX 3080 20 GB под CT127) в CT128 не проброшена и исключена из испытаний.")
dash_p.write_text(json.dumps(d, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
print('hardware:', len(d['hardware']), '| note:', d['summary']['note'])
