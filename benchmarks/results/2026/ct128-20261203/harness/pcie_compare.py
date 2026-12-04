"""pcie_compare.py — сравнение двух проб pcie_probe по PCI-адресу карты (GPU LAB, 2026-12-04).

Проба снимается по адресам шины, поэтому сравнение «до / после» механической замены карт честно только
по адресу: оно показывает, что изменилось в слоте, а не в карте.

    python -I pcie_compare.py <старый_pcie_probe.json> <новый_pcie_probe.json> <итог.json>

Итог: для каждого адреса — пропускная способность (медиана, ГБ/с) старая / новая / изменение в %,
число копий с расхождением; для каждой упорядоченной пары — доступность P2P и скорости.
"""
import json
import sys
from pathlib import Path


def devices(probe):
    return {d['bus']: d for d in probe['devices']}


def pairs(probe):
    return {(p['a'], p['b']): p for p in probe['pairs']}


def main():
    old, new = (json.loads(Path(p).read_text(encoding='utf-8')) for p in sys.argv[1:3])
    o, n = devices(old), devices(new)
    out = {'old_method': old.get('method'), 'new_method': new.get('method'), 'reps': [old.get('reps'), new.get('reps')],
           'scope': 'same PCI address before and after the owner swapped the slot 5 and slot 7 cards (2026-12-04 17:42 MSK)',
           'devices': [], 'pairs': []}
    for bus in sorted(n):
        if bus not in o:
            continue
        copies = {}
        for key, b in n[bus]['copies'].items():
            a = o[bus]['copies'].get(key)
            copies[key] = ({'old_gbps': a['med_gbps'], 'new_gbps': b['med_gbps'],
                            'change_pct': round(100 * (b['med_gbps'] / a['med_gbps'] - 1), 1),
                            'mismatches': [a['mismatches'], b['mismatches']]} if a and a['med_gbps'] else None)
        out['devices'].append({'bus': bus, 'name_old': o[bus]['name'], 'name_new': n[bus]['name'], 'copies': copies})
    op, np_ = pairs(old), pairs(new)
    for ab in sorted(np_):
        a, b = op.get(ab), np_[ab]
        out['pairs'].append({'a': ab[0], 'b': ab[1],
                             'can_access_peer': [a['can_access_peer'] if a else None, b['can_access_peer']],
                             'peer_copy_64m_gbps': [a['peer_copy_64m']['med_gbps'] if a else None, b['peer_copy_64m']['med_gbps']],
                             'via_host_64m_gbps': [a['via_host_64m']['med_gbps'] if a else None, b['via_host_64m']['med_gbps']],
                             'mismatches_new': [b['peer_copy_64m']['mismatches'], b['via_host_64m']['mismatches']]})
    mism = sum(c['mismatches'][1] for d in out['devices'] for c in d['copies'].values() if c) + \
        sum(sum(p['mismatches_new']) for p in out['pairs'])
    out['mismatches_total_new'] = mism
    out['p2p_available_directions_new'] = sum(1 for p in out['pairs'] if p['can_access_peer'][1])
    Path(sys.argv[3]).write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    for d in out['devices']:
        for key in ('64m_h2d', '64m_d2h', '1m_h2d', '1m_d2h', '64m_h2d_paged', '64m_d2h_paged'):
            c = d['copies'][key]
            print(f"{d['bus']} {key:16s} {c['old_gbps']:8.3f} -> {c['new_gbps']:8.3f} GB/s  {c['change_pct']:+6.1f}%")
    print('P2P directions available:', out['p2p_available_directions_new'], 'of', len(out['pairs']), '; mismatches:', mism)


if __name__ == '__main__':
    main()
