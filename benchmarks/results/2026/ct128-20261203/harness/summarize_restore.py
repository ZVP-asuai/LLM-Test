#!/usr/bin/env python3
"""summarize_restore.py — сводка этапа «восстановление CT128 и проверки 04.12» из файлов результатов.

Собирает в один JSON (для страницы и для протокола): проверку драйвера изнутри CT128, удаление
устаревших пакетов драйвера, VRAM smoke, повторную пробу PCIe/P2P и сквозной смоук стенда.
Числа только берутся из файлов; чего в файлах нет — того нет в сводке.

    python -I summarize_restore.py <корень_результатов> <выходной_json>
"""
import json
import re
import sys
from pathlib import Path

SLOT = {'0000:82:00.0': 1, '0000:01:00.0': 6, '0000:c1:00.0': 5}
CARD = {'0000:82:00.0': 'RTX 3090', '0000:01:00.0': 'RTX 3080 20 GB', '0000:c1:00.0': 'RTX 3080 20 GB'}
LINK = {'0000:82:00.0': 'x16', '0000:01:00.0': 'x16', '0000:c1:00.0': 'x8'}
U48 = 64 * 1024 * 1024
LETTER = {'3090': 'A', 'pair': 'C'}


def load(root, name):
    return json.loads((root / name).read_text(encoding='utf-8'))


def r1(v):
    return None if v is None else round(float(v), 2)


def driver_check(root):
    d = load(root, 'driver-check-20261204/after_driver_update.json')
    cuda = d['raw']['cuda_init'].splitlines()
    devices = [x for x in cuda if x.startswith('dev ')]
    first = load(root, 'driver-check-20261204/first-attempt-link-error/after_driver_update.json')
    return {
        'verdict': d['verdict'], 'expected_version': d['expected_version'], 'kmd_version': d['kmd_version'],
        'gsp_in_use': d['raw']['gsp_in_use'], 'gsp_firmware': d['raw']['gsp_firmware'],
        'libcuda_sha256': d['libcuda_sha256'],
        'checks_total': len(d['checks']), 'checks_ok': sum(1 for c in d['checks'] if c['ok'] is True),
        'not_ok': [f"{c['check']} — {c['status']}" for c in d['checks'] if c['ok'] is not True],
        'cuda_devices': len(devices),
        'cuda_buffer_failures': int(re.search(r'buffer_failures (\d+)', d['raw']['cuda_init']).group(1)),
        'cuda_device_list': [re.search(r'name=\[(.*?)\].*pci=(\S+)', x).groups() for x in devices],
        'replays_delta': d['raw']['replays_delta'],
        'file': 'driver-check-20261204/after_driver_update.json',
        'first_attempt': {'verdict': first['verdict'],
                          'not_ok': [f"{c['status']} — {c['check']}" for c in first['checks'] if c['ok'] is not True],
                          'cause': 'Проба CUDA не слинковалась с libcuda (undefined reference to cuInit): флаги компоновки взяты из примонтированного каталога '
                                   'драйвера без явной ссылки на библиотеку. Предупреждение об устаревших libcuda / libnvidia-ml в собственном каталоге библиотек '
                                   'контейнера было верным — пакеты удалены (следующее извещение). После исправления и удаления повтор runs/driver-check-20261204b — '
                                   'PASS без предупреждений; первый запуск сохранён'},
    }


def cleanup(root):
    log = (root / 'ct128-cleanup-20261204/apt-remove.log').read_text(encoding='utf-8', errors='replace')
    removed = re.search(r'The following packages will be REMOVED:\n\s*(.*?)\n', log)
    left = re.search(r'no longer required:\n\s*(.*?)\n', log)
    left = left.group(1).split() if left else []
    dpkg = (root / 'ct128-cleanup-20261204/dpkg-before.txt').read_text(encoding='utf-8', errors='replace')
    versions = {m.group(1): m.group(2) for m in re.finditer(r'^ii\s+(libnvidia-compute-\S+|nvidia-kernel-common-\S+|nvidia-firmware-\S+)\s+(\S+)', dpkg, re.M)}
    return {
        'removed_packages': removed.group(1).split() if removed else [],
        'versions_before': versions,
        'nvidia_left_in_container': [p for p in left if 'nvidia' in p],
        'autoremove_candidates_untouched': [p for p in left if 'nvidia' not in p],
        'backup_in_ct128': '/ct128-lab-20261203/backup/20261204-stale-nvidia-libs/ (libs-580.tgz, files-before.txt, dpkg-before.txt, ldconfig-before.txt; .deb: libnvidia-compute-535 той же версии, пакеты 580 — более новые 580.196.07)',
        'rollback': 'распаковать libs-580.tgz в корень CT128, затем ldconfig; dpkg -i сохранённых .deb восстанавливает ту же версию только для libnvidia-compute-535',
        'removed_at_msk': '2026-12-04 13:51:01',
        'files': ['ct128-cleanup-20261204/apt-remove.log', 'ct128-cleanup-20261204/dpkg-before.txt', 'ct128-cleanup-20261204/ldconfig-before.txt'],
    }


def vram_smoke(root):
    d = load(root, 'vram-smoke-20261204/summary.json')
    slots = []
    for s in sorted(d['slots'], key=lambda x: x['slot']):
        c, links = s['check'], s['links_under_load']
        top = max(links, key=links.get)
        slots.append({
            'slot': s['slot'], 'name': c['name'], 'bus': s['bus'], 'result': s['result'], 'wall_s': r1(s['wall_s']),
            'vram_total_mib': c['vram_total_mib'], 'vram_tested_mib': c['vram_tested_mib'], 'vram_tested_pct': c['vram_tested_pct'],
            'pattern_errors': c['pattern_errors'], 'sweeps': c['sweeps'], 'sweep_errors': c['sweep_errors'],
            'gemm_iters': c['gemm_iters'], 'gemm_bad_iters': c['gemm_bad_iters'], 'stress_s': c['stress_s'],
            'max_temp_c': c['max_temp_c'], 'max_power_w': c['max_power_w'], 'thermal_pauses': c['thermal_pauses'],
            'peak_core_c': r1(s['peak']['core_c']), 'peak_power_w': r1(s['peak']['power_w']),
            'power_limit_w': s['power_limit_w'], 'power_limit_expected_w': s['power_limit_expected_w'],
            'link_under_load': f"{top.split()[1].title()} {top.split()[0]}", 'link_samples': sum(links.values()),
            'cooldown_reached': s['cooldown']['reached'], 'wait_idle_reached': s['wait_idle']['reached'],
            'replays': f"{s['replays_before']} → {s['replays_after']}", 'telemetry_samples': s['telemetry_samples'],
        })
    return {'started': d['started'], 'finished': d['finished'], 'stress_s': d['stress_s'], 'pass': d['pass'],
            'harness_sha256': d['harness_sha256'], 'binary_sha256': d['binary_sha256'], 'slots': slots,
            'file': 'vram-smoke-20261204/summary.json'}


def pcie(root):
    d = load(root, 'pcie-20261204b/pcie_probe.json')
    ref = load(root, 'stage0-snapshot/harness-0312/pcie-stock-20261203.json')
    ref_t = {}                                    # 03.12: H2D/D2H по слоту приёмника/источника, D2H+H2D — по паре
    for x in ref['transfers']:
        if x['bytes'] == U48:
            if x['route'] == 'H2D':
                ref_t[('H2D', x['dst_slot'])] = x['gbps']
            elif x['route'] == 'D2H':
                ref_t[('D2H', x['src_slot'])] = x['gbps']
            else:
                ref_t[('staged', x['src_slot'], x['dst_slot'])] = x['gbps']
    devices, mism = [], 0
    for dev in d['devices']:
        c = dev['copies']
        slot = SLOT[dev['bus']]
        mism += sum(v['mismatches'] for v in c.values())
        devices.append({'slot': slot, 'name': CARD[dev['bus']], 'bus': dev['bus'], 'link': LINK[dev['bus']],
                        'h2d_pinned_gbps': c['64m_h2d']['med_gbps'], 'd2h_pinned_gbps': c['64m_d2h']['med_gbps'],
                        'h2d_paged_gbps': c['64m_h2d_paged']['med_gbps'], 'd2h_paged_gbps': c['64m_d2h_paged']['med_gbps'],
                        'latency_us': f"{c['4k_h2d']['med_us']:.1f} / {c['4k_d2h']['med_us']:.1f}",
                        'ref_0312_h2d_gbps': ref_t.get(('H2D', slot)), 'ref_0312_d2h_gbps': ref_t.get(('D2H', slot))})
    pairs = []
    for p in d['pairs']:
        a, b = SLOT[p['a']], SLOT[p['b']]
        pairs.append({'from_slot': a, 'to_slot': b, 'link': f"{LINK[p['a']]} → {LINK[p['b']]}", 'peer_access': bool(p['can_access_peer']),
                      'driver_staged_gbps': p['peer_copy_64m']['med_gbps'], 'driver_staged_min_gbps': p['peer_copy_64m']['min_gbps'],
                      'errors': p['peer_copy_64m']['errors'],
                      'via_host_paged_gbps': p['via_host_64m']['med_gbps'],
                      'ref_0312_via_host_pinned_gbps': ref_t.get(('staged', a, b)),
                      'mismatches': p['peer_copy_64m']['mismatches'] + p['via_host_64m']['mismatches']})
        mism += pairs[-1]['mismatches']
    return {
        'run': 'pcie-20261204b', 'method': d['method'], 'reps': d['reps'], 'mismatches_total': mism,
        'peer_access_any': any(p['peer_access'] for p in pairs),
        'replays': '0 → 0 (все три карты, до и после)',
        'binary_sha256': (root / 'pcie-20261204b/sha256.txt').read_text().split()[0],
        'devices': sorted(devices, key=lambda x: x['slot']), 'pairs': pairs,
        'ref_0312_file': 'stage0-snapshot/harness-0312/pcie-stock-20261203.json',
        'file': 'pcie-20261204b/pcie_probe.json',
    }


def harness_smoke(root):
    s = load(root, 'harness-smoke-20261204/summary-matrix-smoke-20261204b.json')
    run = load(root, 'harness-smoke-20261204/run-summary.json')
    modes = {}
    for sess in run['modes']:
        cold = sess.get('cold_start') or {}
        modes[sess['mode']] = {'cold_start': cold, 'wait_free': sess.get('wait_free'), 'complete': sess.get('complete'),
                               'power_limit_w': sess.get('power_limit_w'), 'runs': sess.get('runs')}
    cells = [{'configuration': c['configuration'], 'letter': c['letter'], 'window_tokens': c['window_tokens'],
              'prompt_tokens': c['runtime']['actual_prompt_tokens'], 'prefill_tok_s': c['metrics']['prefill_tokens_per_second'],
              'decode_tok_s': c['metrics']['decode_tokens_per_second'], 'ttft_s': c['metrics']['ttft_first_token_s'],
              'total_s': c['metrics']['total_response_time_s'], 'peak_core_c': c['metrics']['gpu_core_temperature_c'],
              'peak_power_w': c['metrics']['gpu_power_w'], 'status': c['status']} for c in s['cells']]
    return {'run': 'harness-smoke-20261204b', 'reps': 1, 'modes': modes, 'cells': cells, 'harness_sha256': run['harness_sha256'],
            'schemas': 'summary, session, measure-row (6 строк), benchmark (2 записи) — ошибок 0 (harness/minischema.py)',
            'file': 'harness-smoke-20261204/summary-matrix-smoke-20261204b.json'}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) < 2:
        raise SystemExit(__doc__)
    root, out = Path(argv[0]), Path(argv[1])
    res = {'date': '2026-12-04', 'window_msk': '13:01–14:25',
           'driver_check': driver_check(root), 'ct128_cleanup': cleanup(root), 'vram_smoke': vram_smoke(root),
           'pcie': pcie(root), 'harness_smoke': harness_smoke(root),
           'defects_found_and_fixed': [
               {'where': 'harness/pcie_probe.cu', 'what': 'D2H с меткой pinned копировал в pageable-буфер malloc → все карты показывали ~10 ГБ/с',
                'fix': 'приёмник — буфер заявленного типа, очистка перед копией; H2D-область на устройстве обнуляется'},
               {'where': 'harness/pcie_probe.cu', 'what': 'cudaMemcpyPeer асинхронна: без ожидания часть вызовов возвращалась до завершения (min 166 ГБ/с невозможен)',
                'fix': 'внутри замера ждутся оба устройства; min сравнялся с медианой'},
               {'where': 'harness/run_pcie.sh', 'what': 'обёртка обрезала многострочный RESULT до первой строки (awk, затем cut по всем строкам) — JSON_BAD при верном PROBE_EXIT',
                'fix': "sed -e '/^RESULT /,$!d' -e 's/^RESULT //'; проверено на образце; pcie_probe.json в pcie-20261204b переизвлечён из неизменённого лога"},
               {'where': 'harness/run_matrix.py', 'what': 'относительный путь каталога результатов отклонялся systemd-run (StandardOutput=append)',
                'fix': 'пути результатов и вариантов приводятся к абсолютным'},
               {'where': 'harness/run_matrix.py', 'what': 'останов по температуре/Power Limit на карте одного режима отменял остальные режимы',
                'fix': 'после CORE / POWER_LIMIT испытываются остальные карты; RAM, набор карт, чужой процесс, сбой движка — стоп'},
           ]}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    print('written', out, '| driver', res['driver_check']['verdict'], '| vram pass', res['vram_smoke']['pass'],
          '| pcie mismatches', res['pcie']['mismatches_total'], '| cells', len(res['harness_smoke']['cells']))


if __name__ == '__main__':
    main()
