#!/usr/bin/env python3
"""after_driver_update.py — проверка согласованности драйвера NVIDIA в CT128.

Запускается после обновления драйвера на HOST и как проверка стенда перед измерениями
(тогда ожидаемая версия — версия загруженного модуля ядра). Только чтение: единственные записи —
сборка мини-пробы cuda_init в каталоге сборки и файлы результата.

Правила (MASTER TASK, п. 4):
- GSP: если GSP используется (а открытый модуль ядра работает только через GSP), расхождение версии
  с ожидаемой — критический отказ, а не предупреждение;
- «Replays Since Reset» проверяется по изменению за пробу, а не по абсолютному значению;
  счётчик не отдаётся — NOT AVAILABLE;
- карта, не переданная контейнеру (нет /dev/nvidiaN), помечается SKIP и не влияет на вердикт.

    python3 after_driver_update.py <outdir> <build_dir> <harness_dir> [ожидаемая_версия]
"""
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

OUT = BUILD = HARNESS = None
EXPECT = None                           # нет — берём версию модуля ядра

# Состав слотов с 2026-12-04 17:42 MSK: владелец поменял местами карты слотов 5 и 7 и перезагрузил HOST.
# Подтверждено по корневым портам: c0:03.1 → x16 с картой b7699725, 80:01.1 → x8 с картой aa42097d.
# До этого в слоте 5 стояла GPU-aa42097d (линия x8) — прогоны того времени описаны её UUID в session.json.
# 05.12 HOST перезагружался владельцем дважды. 08:36 — карта слота 7 исчезла из HOST вместе с портом 80:01.1,
# RTX 3090 получила освободившуюся шину 81:00.0 (прогоны 08:36–12:18); 12:18 — в слот 7 установлена RTX 5060 Ti
# (81:00.0, выделена контейнеру CT127), RTX 3090 вернулась на 82:00.0. Minor /dev/nvidiaN смещаются после каждой
# загрузки HOST (сейчас 3090 → nvidia0, слот 5 → nvidia1, слот 6 → nvidia3).
LAB = {
    'GPU-c09aac19-fd84-407a-8c4c-064b2b6eb6f2': ('слот 1', 'RTX 3090', 0x82),
    'GPU-b7699725-1a85-e056-dfc3-74c6495187b6': ('слот 5', 'RTX 3080', 0xC1),
    'GPU-367a0837-21e4-64b8-d522-5cc3cf7297b2': ('слот 6', 'RTX 3080', 0x01),
}
EXCLUDED = {'GPU-ffc92dbe-93ef-514a-7efe-f0330334c81f': ('слот 7, исключён', 'RTX 5060 Ti', 0x81)}
ENGINE = Path('/var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/build/strata')
ENGINE_SHA = 'b8f63e4dabc4b7e9266cbfb09d9f744da10722f636c03b4fdde8cbd8f059d2f2'
MOUNT = '/opt/nvidia-host'
NVIDIA_LIB = re.compile(r'libcuda|libnvidia|libnv(cuvid|optix|JitLink|vm)|libnvcuvid')
NA = {'', 'n/a', '[n/a]', 'not supported', '[not supported]', 'none', 'null'}


def sh(cmd, timeout=180, env=None):
    """(rc, вывод) — команда без оболочки."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
        return r.returncode, r.stdout + r.stderr
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, f'{type(exc).__name__}: {exc}'


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def bus_num(bdf):
    """Номер шины из BDF вида 0000:C1:00.0 или 00000000:C1:00.0."""
    try:
        return int(bdf.split(':')[1], 16)
    except (IndexError, ValueError):
        return -1


def proc_gpus():
    """UUID → (bus location, minor) из /proc/driver/nvidia/gpus/*/information."""
    res = {}
    root = Path('/proc/driver/nvidia/gpus')
    if root.is_dir():
        for d in sorted(root.iterdir()):
            info = (d / 'information').read_text()
            uuid = re.search(r'GPU UUID\s*:\s*(\S+)', info)
            bus = re.search(r'Bus Location\s*:\s*(\S+)', info)
            minor = re.search(r'Device Minor\s*:\s*(\d+)', info)
            if uuid and bus and minor:
                res[uuid.group(1)] = (bus.group(1).lower(), int(minor.group(1)))
    return res


def dev_nodes():
    return {f'/dev/{n}' for n in sorted(os.listdir('/dev')) if re.fullmatch(r'nvidia\d+', n)}


def excluded_check(uuid, rows, proc, nodes):
    """Проверки исключённой карты: (ok_nvidia_smi, ok_node, пояснение, пояснение).

    Контейнеру карта передана быть не должна — это решает узел /dev/nvidiaN. В nvidia-smi внутри контейнера видны
    только переданные карты, поэтому «не видна» — норма. В /proc/driver/nvidia/gpus карта слота 7 есть (это /proc
    HOST; 08:36–12:18 05.12 её там не было), узла /dev/nvidiaN с её minor в контейнере быть не должно.
    Отказ — карта попала в контейнер либо видна с другой моделью или адресом."""
    _, name, bus = EXCLUDED[uuid]
    r, g = rows.get(uuid), proc.get(uuid)
    node = f"/dev/nvidia{g[1]}" if g else None
    ok_smi = r is None or (r['name'].endswith(name) and bus_num(r['bus']) == bus)
    t_smi = 'не видна в nvidia-smi' if r is None else f"{r['bus']} {r['name']}"
    t_node = ('нет в /proc/driver/nvidia/gpus' if g is None
              else f"{g[0]}, minor {g[1]} → {node}, {'есть' if node in nodes else 'нет'} в контейнере")
    return ok_smi, g is None or node not in nodes, t_smi, t_node


def passed_lab(proc=None, nodes=None):
    """UUID карт лаборатории → передана ли контейнеру (есть узел /dev/nvidiaN)."""
    proc, nodes = proc_gpus() if proc is None else proc, dev_nodes() if nodes is None else nodes
    out = {}
    for uuid in LAB:
        g = proc.get(uuid)
        out[uuid] = bool(g) and f'/dev/nvidia{g[1]}' in nodes
    return out


def smi_rows():
    rc, out = sh(['nvidia-smi', '--query-gpu=index,uuid,pci.bus_id,name,driver_version,pcie.link.gen.current,'
                  'pcie.link.width.current,memory.used,temperature.gpu', '--format=csv,noheader,nounits'])
    rows = {}
    if rc == 0:
        for line in out.strip().splitlines():
            c = [x.strip() for x in line.split(',')]
            if len(c) == 9:
                rows[c[1]] = dict(index=c[0], bus=c[2], name=c[3], driver=c[4], gen=c[5], width=c[6],
                                  mem_mib=int(c[7]), core_c=float(c[8]))
    return out.strip(), rows


def parse_smi_q(text):
    """(firmware по UUID, replays по UUID)."""
    gsp, replays, cur = {}, {}, None
    for line in text.splitlines():
        m = re.search(r'GPU UUID\s*:\s*(\S+)', line)
        if m:
            cur = m.group(1)
        m = re.search(r'GSP Firmware Version\s*:\s*(.*)$', line)
        if m and cur:
            gsp[cur] = m.group(1).strip()
        m = re.search(r'Replays Since Reset\s*:\s*(\d+)', line)
        if m and cur:
            replays[cur] = int(m.group(1))
    return gsp, replays


def smi_q():
    rc, out = sh(['nvidia-smi', '-q'], timeout=120)
    rc2, table = sh(['nvidia-smi'], timeout=60)
    gsp, replays = parse_smi_q(out)
    # серийные номера в результат не попадают
    text = '\n'.join('Serial Number : <скрыт>' if 'Serial Number' in ln else ln for ln in out.splitlines())
    return text + '\n' + '\n'.join(table.splitlines()[:4]), gsp, replays


def gsp_verdict(kmd_text, gsp, expect):
    """(используется ли GSP, ok, critical, пояснение).

    GSP используется, если nvidia-smi отдаёт его версию. Открытый модуль ядра без GSP не работает,
    поэтому при открытом модуле отсутствие данных — тоже отказ проверки."""
    open_module = 'Open Kernel Module' in kmd_text
    values = [str(v).strip() for v in gsp.values()]
    known = [v for v in values if v.lower() not in NA]
    if known:
        ok = all(v == expect for v in known)
        return True, ok, True, ('; '.join(f'{k[4:12]}: {v}' for k, v in gsp.items()))
    if open_module:
        return None, False, True, 'данных о GSP нет, а открытый модуль ядра работает только через GSP'
    return False, True, False, 'GSP не используется (проприетарный модуль без GSP)'


def replay_delta(before, after):
    """Изменение счётчика относительно исходного значения; None — счётчик недоступен."""
    return {u: (after[u] - before[u]) if u in before and before[u] is not None and after[u] is not None else None
            for u in after}


def replay_verdict(before, after, uuids):
    """(ok, critical, пояснение): любой рост счётчика за пробу — отказ; нет данных — NOT AVAILABLE."""
    delta = {u: d for u, d in replay_delta(before, after).items() if u in uuids}
    known = {u: d for u, d in delta.items() if d is not None}
    if not known:
        return True, False, 'NOT AVAILABLE: счётчик не отдаётся'
    detail = '; '.join(f'{u[4:12]}: {before[u]} → {after[u]}' for u in known)
    return all(d == 0 for d in known.values()), True, detail


def loader():
    """Первая (действующая) запись кэша ldconfig для каждой библиотеки."""
    rc, out = sh(['ldconfig', '-p'])
    first = {}
    for line in out.splitlines():
        m = re.match(r'\s*(\S+) \([^)]*\) => (\S+)', line)
        if m and m.group(1) not in first:
            first[m.group(1)] = m.group(2)
    return {k: v for k, v in first.items() if NVIDIA_LIB.search(k)}


def ldd(path):
    rc, out = sh(['ldd', str(path)])
    lines = out.splitlines()
    return out, [ln.strip() for ln in lines if 'not found' in ln], [ln.strip() for ln in lines if NVIDIA_LIB.search(ln)]


def link_libcuda():
    """Флаги компоновки с драйверным API (cuInit): действующая libcuda из примонтированного каталога
    драйвера, иначе стаб toolkit. Библиотеки 580.178.04 из /usr/lib/x86_64-linux-gnu не используются."""
    current = sorted(p for p in Path(MOUNT).glob('libcuda.so.1') if p.is_file())
    if current:
        return ['-L' + MOUNT, '-l:' + current[0].name]
    stubs = sorted(Path('/usr/local').glob('cuda/lib64/stubs/libcuda.so'))
    return ['-L' + str(stubs[0].parent), '-lcuda'] if stubs else []


def probe():
    """Сборка (если нужно) и запуск cuda_init без CUDA_VISIBLE_DEVICES."""
    src = HARNESS / 'cuda_init.cu'
    exe = BUILD / 'cuda_init'
    if not exe.exists() or exe.stat().st_mtime < src.stat().st_mtime:
        nvcc = shutil.which('nvcc') or '/usr/local/cuda/bin/nvcc'
        rc, out = sh([nvcc, '-O2', '-gencode', 'arch=compute_86,code=[sm_86,compute_86]', '-o', str(exe), str(src)]
                     + link_libcuda(), timeout=600)
        if rc != 0:
            return False, f'сборка rc={rc}\n{out.strip()[-800:]}'
    env = {k: v for k, v in os.environ.items() if k != 'CUDA_VISIBLE_DEVICES'}
    rc, out = sh([str(exe)], timeout=300, env=env)
    return rc == 0, out


def verdict(checks):
    """PASS, когда все критичные проверки, которые действительно выполнялись, прошли.
    SKIP (карта не передана) и N.A. (датчик или счётчик не отдаётся) вердикт не определяют."""
    judged = [c for c in checks if c['critical'] and not c['skip'] and c['status'] != 'N.A.']
    return 'PASS' if judged and all(c['ok'] for c in judged) else 'FAIL'


def main(argv=None):
    global OUT, BUILD, HARNESS, EXPECT
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) < 3:
        raise SystemExit(__doc__)
    OUT, BUILD, HARNESS = Path(argv[0]), Path(argv[1]), Path(argv[2])
    EXPECT = argv[3] if len(argv) > 3 else None
    if socket.gethostname() != 'llm-test-128':
        print(f"REFUSE hostname={socket.gethostname()}, ожидался llm-test-128")
        return 2
    OUT.mkdir(parents=True, exist_ok=True)
    BUILD.mkdir(parents=True, exist_ok=True)
    raw, checks = {}, []

    def check(name, ok, detail='', critical=True, skip=False, na=False):
        """ok=None — NOT AVAILABLE (некритично, но явно); skip — карта не передана, вне проверки."""
        status = 'SKIP' if skip else ('N.A.' if na or ok is None else ('OK' if ok else ('FAIL' if critical else 'WARN')))
        checks.append({'check': name, 'status': status, 'ok': None if (skip or ok is None or na) else bool(ok),
                       'critical': bool(critical) and not skip, 'skip': bool(skip), 'detail': detail})
        print(f'{status:<4}  {name}' + (f' — {detail}' if detail else ''))
        return bool(ok)

    kmd_text = Path('/proc/driver/nvidia/version').read_text()
    m = re.search(r'(\d+\.\d+\.\d+)', kmd_text)
    kmd = m.group(1) if m else None
    expect = EXPECT or kmd
    raw['kmd'] = kmd_text.strip()
    print(f"# after_driver_update {datetime.now(timezone(timedelta(hours=3))):%Y-%m-%d %H:%M:%S} MSK — модуль ядра {kmd}, ожидалось {expect}")
    check('модуль ядра', kmd == expect, f"{kmd_text.strip()[:110]}; ожидалось {expect}")

    src, ro = '', False
    for line in Path('/proc/self/mountinfo').read_text().splitlines():
        f = line.split()
        if len(f) > 5 and f[4] == MOUNT:
            src, ro = f[3], 'ro' in f[5].split(',')
    raw['mount'] = {'source': src, 'ro': ro}
    check('bind-mount', bool(src) and expect in src and ro, f"источник {src or 'НЕ НАЙДЕН'}, ro={ro}; ожидалась версия {expect} в пути")
    rc, ls = sh(['ls', '-la', MOUNT])
    raw['mount_dir'] = ls.strip()

    link = Path('/usr/local/lib/libcuda.so.1')
    target = os.path.realpath(link) if link.exists() else ''
    raw['libcuda_target'] = target
    raw['libcuda_sha256'] = sha(target) if target and os.path.isfile(target) else None
    check('libcuda.so.1', target.startswith(MOUNT + '/') and expect in os.path.basename(target),
          f"/usr/local/lib/libcuda.so.1 → {target or 'ОТСУТСТВУЕТ'}; в имени файла ожидалась версия {expect}")

    csv, rows = smi_rows()
    raw['nvidia_smi_csv'] = csv
    check('nvidia-smi: версия драйвера', bool(rows) and all(r['driver'] == expect for r in rows.values()),
          ', '.join(sorted({r['driver'] for r in rows.values()})) or 'nvidia-smi не вернул строк')

    nodes, proc = dev_nodes(), proc_gpus()
    passed = passed_lab(proc, nodes)
    raw['dev_nodes'], raw['proc_gpus'], raw['passed'] = sorted(nodes), {k: list(v) for k, v in proc.items()}, passed
    for uuid, (slot, name, bus) in LAB.items():
        r = rows.get(uuid)
        g = proc.get(uuid)
        node = f"/dev/nvidia{g[1]}" if g else None
        if not passed[uuid]:
            check(f"GPU {slot}", True, f"карта не передана контейнеру: {node or 'нет в /proc/driver/nvidia/gpus'} отсутствует в /dev", skip=True)
            check(f"узел устройства, {slot}", True, 'не передана — вне проверки', skip=True)
            continue
        ok = r is not None and r['name'].endswith(name) and bus_num(r['bus']) == bus
        check(f"GPU {slot}", ok, (f"{r['bus']} {r['name']}, Gen{r['gen']} x{r['width']}, {r['mem_mib']} МиБ занято, {r['core_c']} °C" if r else 'не видна в nvidia-smi'))
        node_ok = g is not None and bus_num(g[0]) == bus and node in nodes
        check(f"узел устройства, {slot}", node_ok,
              f"{g[0]}, minor {g[1]} → {node}, {'есть' if node in nodes else 'нет'} в контейнере" if g else 'нет в /proc/driver/nvidia/gpus')
    for uuid, (slot, name, bus) in EXCLUDED.items():
        ok_smi, ok_node, t_smi, t_node = excluded_check(uuid, rows, proc, nodes)
        raw['excluded_' + uuid[4:12]] = {'nvidia_smi': t_smi, 'kernel': t_node}
        check(f"GPU {slot}", ok_smi, t_smi)
        check(f"узел устройства, {slot}", ok_node, t_node)

    q, gsp, replays_before = smi_q()
    raw['nvidia_smi_q'] = q.strip()
    raw['gsp_firmware'], raw['replays_before'] = gsp, replays_before
    in_use, ok, critical, detail = gsp_verdict(kmd_text, gsp, expect)
    raw['gsp_in_use'] = in_use
    check('GSP firmware', ok, f'{"используется" if in_use else ("неизвестно" if in_use is None else "не используется")}: {detail}',
          critical=critical, na=in_use is False)

    first = loader()
    raw['ldconfig'] = first
    check('загрузчик: libcuda.so.1', first.get('libcuda.so.1') == '/usr/local/lib/libcuda.so.1', first.get('libcuda.so.1') or 'нет в кэше ldconfig')
    for f in ('nvidia-smi', 'libcuda.so.1'):
        out, missing, nvidia = ldd(f'{MOUNT}/{f}')
        raw[f'ldd_{f}'] = [ln for ln in out.splitlines() if NVIDIA_LIB.search(ln) or 'not found' in ln]
        check(f'ldd {f}', not missing, '; '.join(missing))

    if ENGINE.exists():
        out, missing, nvidia = ldd(ENGINE)
        raw['engine_ldd_nvidia'] = nvidia
        check('движок: зависимости NVIDIA разрешаются', not [x for x in missing if NVIDIA_LIB.search(x)],
              '; '.join(nvidia) or 'libcuda не найдена среди зависимостей')
        check('движок: другие зависимости', not missing, '; '.join(missing), critical=False)
        digest = sha(ENGINE)
        check('движок: SHA-256 замороженного бинарника', digest == ENGINE_SHA, digest)
    else:
        check('движок: бинарник на месте', False, str(ENGINE))

    stale = sorted(str(p) for pat in ('libcuda.so*', 'libnvidia-ml.so*') for p in Path('/usr/lib/x86_64-linux-gnu').glob(pat))
    raw['stale_libs'] = stale
    check('устаревшие libcuda / libnvidia-ml в /usr/lib/x86_64-linux-gnu', not stale, ', '.join(stale), critical=False)

    ok, out = probe()
    raw['cuda_init'] = out.strip()
    uuids, bad, last = set(), 0, ''
    for line in out.splitlines():
        m = re.match(r'dev \d+ name=\[([^\]]+)\] uuid=([0-9a-f]{32}) grouped=(\S+) pci=(\S+) cc=(\d+\.\d+) vram_mib=(\d+) buffer_error=(\d+) (\S.*)$', line)
        if m:
            uuids.add(m.group(2))
            bad += m.group(7) != '0'
        if line.startswith('buffer_failures'):
            last = line
    want = {k[4:].replace('-', '') for k, p in passed.items() if p}
    order = 'прямой'
    if uuids and not want & uuids:
        uuids = {''.join(u[i:i + 2] for i in range(30, -1, -2)) for u in uuids}
        order = 'обратный'
    check('CUDA: cuInit и выход пробы', ok and 'cuInit 0' in out, (out.strip().splitlines()[-1] if out.strip() else 'нет вывода'))
    check(f'CUDA: видны ровно переданные карты лаборатории ({len(want)})', bool(want) and uuids == want, f'порядок байт UUID: {order}; найдено {len(uuids)}')
    check('CUDA: запись и чтение 64 МиБ на каждой карте', 'buffer_failures 0' in out and bad == 0, last)

    _, replays_after = parse_smi_q(sh(['nvidia-smi', '-q'], timeout=120)[1])
    raw['replays_after'] = replays_after
    raw['replays_delta'] = replay_delta(replays_before, replays_after)
    ok, critical, detail = replay_verdict(replays_before, replays_after, [k for k, p in passed.items() if p])
    check('Replays Since Reset: изменение за пробу', ok, detail, critical=critical, na=not critical)

    res = {'check': 'after_driver_update', 'expected_version': EXPECT, 'kmd_version': kmd, 'libcuda_sha256': raw['libcuda_sha256'],
           'cuda_driver_version_line': next((ln for ln in out.splitlines() if ln.startswith('cuda_driver_version')), ''),
           'gsp_in_use': raw['gsp_in_use'],
           'verdict': verdict(checks), 'checks': checks, 'raw': raw}
    (OUT / 'after_driver_update.json').write_text(json.dumps(res, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    (OUT / 'after_driver_update.txt').write_text('\n'.join(
        f"{c['status']:<4}  {c['check']}" + (f" — {c['detail']}" if c['detail'] else '') for c in checks)
        + f"\nVERDICT {res['verdict']}\n", encoding='utf-8')
    print('VERDICT', res['verdict'])
    return 0 if res['verdict'] == 'PASS' else 1


if __name__ == '__main__':
    sys.exit(main())
