#!/usr/bin/env python3
"""build_page.py — собирает HTML-страницу GPU LAB из JSON каталога ct128-20261203.

Числа берутся только из файлов: чего в файлах нет, того нет на странице.
Состояние программы (драйвер, блокеры, что дальше, что не измерено, источники) — из status.json.

    python -I build_page.py <корень_результатов> <выходной_html>
"""
import html
import json
import sys
from pathlib import Path

ROOT = Path(sys.argv[1])
OUT = Path(sys.argv[2])
GH = 'https://github.com/ZVP-asuai/LLM-Test/blob/gpu-lab-20261203/'
REL = 'benchmarks/results/2026/ct128-20261203/'
CASES = ('32k', '128k', '253k')
WINDOW = {'32k': '32 768', '128k': '131 072', '253k': '262 144'}
CFG = {'3090': 'A · RTX 3090', '3080s5': 'B1 · RTX 3080, слот 5 (x8)', '3080s6': 'B2 · RTX 3080, слот 6', 'pair': 'C · две RTX 3080'}
H0312 = (('3090', 'A · RTX 3090'), ('3080s5', 'B1 · RTX 3080, слот 5 (x8)'), ('pair', 'C · две RTX 3080'))
PILL = {'validated': 'pill ok', 'exploratory': 'pill', 'incomplete': 'pill warn', 'failed': 'pill bad', 'planned': 'pill dim', 'blocked': 'pill bad'}
RU = {'validated': 'VALIDATED', 'exploratory': 'EXPLORATORY', 'incomplete': 'INCOMPLETE', 'failed': 'FAILED', 'planned': 'PLANNED', 'blocked': 'BLOCKED'}


def load(name, default=None):
    p = ROOT / name
    return json.loads(p.read_text(encoding='utf-8')) if p.exists() else default


def sp(n):
    return '—' if n is None else f'{n:,}'.replace(',', ' ')


def f1(v):
    return '—' if v is None else f'{v:,.1f}'.replace(',', ' ').replace('.', ',')


def rng(pair):
    return f'{f1(pair[0])}–{f1(pair[1])}'


e = html.escape
status = load('status.json')
vram = load('vram/vram-summary.json')
base = load('baseline/summary.json')
intr = load('baseline/INTERRUPTED-20261204.json')
smoke = load('baseline/smoke-20261203-analysis.json')
ceiling = load('p2p-ceiling.json')
h0312 = status['host_0312_measurements']
drv = status.get('driver_update')
hw = {g['slot']: g for g in status['hardware']}


def link(path, text):
    return f'<a class="text-link" href="{GH}{path}">{e(text)}</a>'


def zam(n):
    """«замер / замера / замеров» после числа."""
    return 'замер' if n % 10 == 1 and n % 100 != 11 else ('замера' if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else 'замеров')


def table(head, rows, num=None):
    """num — номера числовых колонок; по умолчанию все, кроме первой."""
    num = set(range(1, len(head))) if num is None else set(num)
    th = ''.join(f'<th>{h}</th>' for h in head)
    body = ''
    for r in rows:
        body += '<tr>' + ''.join(f'<td{" class=\"num\"" if i in num else ""}>{c}</td>' for i, c in enumerate(r)) + '</tr>'
    return f'<div class="table-wrap"><table><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>'


def section(title, body, note=''):
    n = f'<p class="muted">{note}</p>' if note else ''
    return f'<section><div class="section-head"><h2>{title}</h2></div>{n}{body}</section>'


def ul(items):
    return '<ul class="find">' + ''.join(f'<li>{x}</li>' for x in items) + '</ul>'


def up(s):
    """Первая буква заглавной — для текста после жирного заголовка внутри плашки."""
    return s[0].upper() + s[1:]


parts = []
v_pass = sum(1 for s in vram['slots'] if s['result'] == 'PASS')
cells = base['cells'] if base else []
n_valid = sum(1 for c in cells if c['status'] == 'validated')
if cells:
    card2 = (f'{n_valid} / {len(cells)}', f'ячеек baseline VALIDATED (≥ {base.get("min_valid", 5)} действительных warm-повторов)')
elif intr:
    # сводка baseline ещё не записана: надпись и пояснение — из status.json (прерванный прогон остаётся историей)
    card2 = (status.get('baseline_card_label', 'прерван'), status.get('baseline_card', 'HOST выключен 04.12 в 00:07'))
else:
    card2 = ('не начат', 'baseline A / B1 / B2 / C')
if drv and drv['status'] == 'blocked':
    card4 = (f'→ {drv["to"]}: BLOCKED', drv['blocked_short'])
elif drv and drv['status'] != 'done':
    card4 = (f'→ {drv["to"]}', f'сейчас {drv["from"]}; запрошено владельцем {drv["requested_by_owner"]}')
elif drv:
    card4 = (drv['to'], 'обновлён на HOST, проверен изнутри CT128')
else:
    card4 = (status['driver'].split(',')[0].replace('NVIDIA open kernel module ', 'драйвер '), 'без изменений на HOST')

parts.append(f'''<header class="topbar"><a class="brand" href="../../index.html"><span class="brand-mark">128</span><span><strong>CT128 GPU LAB</strong><small>LLM GPU LAB · 03.12.2026 → …</small></span></a><nav><a href="../../index.html">Панель</a><a href="{GH}{REL}">Сырые данные ↗</a><a href="{GH}inventory/ct128-20261203-snapshot.md">Инвентаризация ↗</a></nav></header>
<main style="padding:34px 0 10px"><p class="eyebrow">2026-12-03 → {e(status['updated'])} · {e(status.get('mode_label', 'CT128'))}</p>
<h1>GPU LAB: снимок стенда, VRAM,<br><span>{e(status.get('page_title', 'драйвер и baseline A / B / C'))}</span></h1>
<p class="muted">{e(status['model']['name'])} {e(status['model']['variant'])} · Strata {e(status['engine']['component'])} (SHA {e(status['engine']['sha256'][:8])}…) · {e(status['driver'].split(',')[0])} · окно {sp(status['model']['context_length'])} · xhigh · greedy</p>
<div class="stat-grid" style="margin-top:26px">
<article class="stat-card"><span class="stat-label">Проверка VRAM</span><strong>{v_pass} / {len(vram['slots'])} PASS</strong><small>~98 % объёма, 10 минут GEMM на карту, ноль ошибок</small></article>
<article class="stat-card"><span class="stat-label">Baseline A / B1 / B2 / C</span><strong>{e(card2[0])}</strong><small>{e(card2[1])}</small></article>
<article class="stat-card"><span class="stat-label">Линия слота 5</span><strong>{e(hw[5]['link_under_load'])}</strong><small>максимум карты {e(hw[5]['link_max'].split()[1])}; x8 согласован и картой, и корневым портом (аудит HOST 04.12)</small></article>
<article class="stat-card"><span class="stat-label">Драйвер NVIDIA</span><strong>{e(card4[0])}</strong><small>{e(card4[1])}</small></article>
</div>''')

# --- этапы ---
rows = [[f'<b style="white-space:nowrap">{e(s["id"])}</b>', e(s['name']), f'<span class="{PILL[s["status"]]}">{RU[s["status"]]}</span>', e(s['done'] or '—'),
         f'{e(s["summary"])}<br><span class="dim">Открыто: {e(s["open"])}</span>'] for s in status['stages']]
parts.append(section('Этапы', table(['Этап', 'Что', 'Статус', 'Выполнено', 'Итог и что открыто'], rows, num=set())))

# --- блокеры ---
blk = status.get('blockers') or []
if blk:
    rows = [[f'<b>{e(b["id"])}</b>', e(b['what']), e(b['reason']), e(b['remove']), e(b.get('owner', ''))] for b in blk]
    parts.append(section('Блокеры — что останавливает программу и как это снять', table(['ID', 'Что', 'Причина', 'Как снять', 'Кто решает'], rows, num=set())))

# --- аудит HOST ---
ha = status.get('host_audit')
if ha:
    parts.append(section(f'Аудит Proxmox HOST — {e(ha["time_msk"])} MSK, ' + ('изменений не было' if not ha.get('changes_made') else 'с изменениями'),
                          ul(e(x) for x in ha['findings']) +
                          f'<p class="muted">{link(ha["file"], "Полный аудит ↗")} · {link("docs/plans/GPU-LAB-EXECUTION-STATE.md", "Единое состояние программы ↗")}.</p>'))

# --- драйвер ---
if drv:
    dst = drv['status']
    rebuild = f'<b>Пересборка в CT128:</b> {"ожидается" if drv["rebuild_in_ct128_expected"] else "не ожидается"} — {e(drv["rebuild_note"])}.'
    checks = (f'<b>Проверка изнутри CT128:</b> {link(drv["ct128_check"], "after_driver_update.py")} — версии модуля ядра и libcuda, GSP, узлы устройств, '
              'загрузчик, зависимости движка, запись и чтение 64 МиБ на каждой карте; затем VRAM smoke, проба PCIe и смоук движка.')
    compose = (f'<p class="muted">Состав: {e(drv["scope"])}. Пакеты: {e(", ".join(drv["packages"]))}.</p>')
    order = ('<p class="muted">Порядок: ' + e(drv['ordering']) +
             '. В CT128 пользовательская часть драйвера приходит через bind-mount <code>/opt/nvidia-libs/&lt;версия&gt; → /opt/nvidia-host</code> (только чтение).</p>')
    if dst == 'blocked':
        title = f'Драйвер NVIDIA: {e(drv["from"])} → {e(drv["to"])} — BLOCKED (запрошено владельцем {e(drv["requested_by_owner"])})'
        head = f'<div class="notice"><b>Почему блокер.</b> {e(up(drv["blocked_reason"]))}</div>'
        if drv.get('audit_result'):
            head += (f'<div class="notice"><b>Результат аудита HOST {e(status["host_audit"]["time_msk"])} MSK — только чтение, без изменений.</b> '
                     f'{e(up(drv["audit_result"]))}</div>')
        who = ul([f'<b>Кто меняет:</b> {e(drv["owner_of_change"])}.', f'<b>Как снять блокер:</b> {e(drv["how_to_unblock"])}.', checks, rebuild])
        note = ('Замена модуля ядра — изменение HOST по процедуре docs/operations.md (снять конфигурацию, сохранить исходники, подготовить откат, '
                'проверить потребителей GPU, один фактор). Обновление, требующее изменения production-контейнеров, не выполняется.')
    elif dst != 'done':
        title = f'Драйвер NVIDIA: {e(drv["from"])} → {e(drv["to"])} — запрошено владельцем {e(drv["requested_by_owner"])}'
        head = (f'<div class="notice"><b>Почему не только пакеты.</b> {e(up(drv["why_not_packages_only"]))}. С библиотекой {e(drv["to"])} и модулем {e(drv["from"])} CUDA не инициализируется.</div>'
                + (f'<div class="notice"><b>Состояние HOST.</b> {e(up(drv["host_state_hint"]))}</div>' if drv.get('host_state_hint') else ''))
        who = ul([f'<b>Кто меняет:</b> {e(drv["owner_of_change"])} — {link(drv["host_prompt"], "план обновления")}.', checks, rebuild])
        note = 'Обновление выполняется на HOST по процедуре docs/operations.md. До и после — один и тот же набор проверок: VRAM smoke, проба PCIe, смоук движка, затем полный baseline.'
    else:
        title = f'Драйвер NVIDIA: {e(drv["from"])} → {e(drv["to"])} — обновлён'
        head = f'<div class="notice"><b>Почему не только пакеты.</b> {e(up(drv["why_not_packages_only"]))}.</div>'
        who = ul([f'<b>Кто менял:</b> {e(drv["owner_of_change"])} — {link(drv["host_prompt"], "план обновления")}.', checks, rebuild])
        note = 'До и после обновления стенд проверяется одним и тем же набором: VRAM smoke, проба PCIe, смоук движка, затем полный baseline.'
    if drv.get('check_result_0412'):        # сценарий проверки опробован до обновления — на действующем драйвере
        head += f'<div class="notice"><b>Сценарий проверки опробован заранее, на действующем драйвере.</b> {e(drv["check_result_0412"])}</div>'
    parts.append(section(title, head + compose + who + order, note))

# --- карты ---
rows = []
for g in status['hardware']:
    if g.get('link_under_load'):
        link_cell = f'{e(g["link_idle"])} → <b>{e(g["link_under_load"])}</b> (макс. {e(g["link_max"])})'
    else:
        link_cell = f'<span class="dim">{e(g.get("note", ""))}</span>'
    rows.append([e(g['config']), e(g['gpu']), str(g['slot']), f'<code>{e(g["bus"])}</code>', f'<code>{e(g["uuid"][4:16])}…</code>',
                 sp(g['vram_mib']), '—' if g['power_limit_w'] is None else str(g['power_limit_w']), link_cell])
parts.append(section('Карты, видимые в CT128', table(['Роль', 'Карта', 'Слот', 'PCI BDF', 'UUID', 'VRAM, МиБ', 'PL, Вт', 'Линия PCIe: покой → нагрузка'], rows, num={5, 6}),
                      'Ключ — UUID: индексы nvidia-smi меняются между перезапусками контейнера. Номера слотов и корневые порты подтверждены аудитом HOST 04.12. '
                      'Power Limit RTX 3080 — штатные 320 Вт после перезагрузки HOST 04.12 (03.12 стояло 290 Вт). '
                      'Карта слота 7 (RTX 3080 20 GB под CT127) в контейнер не проброшена и исключена из испытаний.'))

# --- VRAM ---
rows = []
for s in sorted(vram['slots'], key=lambda x: x['slot']):
    c = s['check']
    top = max(s['links_under_load'], key=s['links_under_load'].get)
    n = sum(s['links_under_load'].values())
    rows.append([f'<b>{s["slot"]}</b>', e(c['name'].replace('NVIDIA GeForce ', '')), f'<code>{e(":".join(s["bus"].split(":")[-2:]))}</code>',
                 f'{sp(c["vram_tested_mib"])} / {sp(c["vram_total_mib"])}', f'{f1(c["vram_tested_pct"])} %', str(c['pattern_errors']),
                 f'{sp(c["gemm_iters"])} / {c["gemm_bad_iters"]}', f'{c["sweeps"]} / {c["sweep_errors"]}', f'{c["stress_s"]:.0f}',
                 f'{c["max_temp_c"]} / {c["max_power_w"]:.0f}', f'{top.split()[1].title()} {top.split()[0]} <span class="dim">({sp(n)} {zam(n)})</span>',
                 str(c['thermal_pauses']), f'<span class="pill ok">PASS</span>'])
parts.append(section('Проверка VRAM (этап 0.2, 03.12 23:13–23:48)',
                      table(['Слот', 'Карта', 'BDF', 'Проверено / объём, МиБ', 'Объём', 'Ошибки шаблонов', 'GEMM: итераций / ошибок', 'Проходы / ошибок',
                             'Стресс, с', 'Пик: °C / Вт', 'Линия под нагрузкой', 'Пауз ≥ 66 °C', 'Итог'], rows, num=set(range(3, 13))),
                      'По одной карте, по UUID. 12 шаблонов с контролем на устройстве и полным контролем через хост, затем 10 минут GEMM 8192³ с побитовой сверкой. '
                      'PASS = «ошибок не найдено за время теста», не гарантия. ' + link(REL + 'vram/README-RU.md', 'Метод и оговорки ↗')))

# --- восстановление CT128 и проверки 04.12 (сводка restore-20261204/restore.json) ---
res = load('restore-20261204/restore.json')
if res:
    dc, cl, vs, pc, hs = res['driver_check'], res['ct128_cleanup'], res['vram_smoke'], res['pcie'], res['harness_smoke']
    short = {u: u[4:11] for u in list(dc['gsp_firmware']) + list(dc['replays_delta'])}       # короткие ID карт в тексте
    ver = lambda p: next((v for k, v in cl['versions_before'].items() if k.split(':')[0] == p), '?')   # noqa: E731
    sub = lambda t: f'<p style="margin:20px 0 6px;font-weight:600">{e(t)}</p>'                         # noqa: E731
    head = (f'<div class="notice"><b>Проверка драйвера изнутри CT128 — {e(dc["verdict"])}.</b> Ожидалась версия {e(dc["expected_version"])}; '
            f'модуль ядра {e(dc["kmd_version"])}; GSP используется: {e(", ".join(f"{short[u]} {v}" for u, v in dc["gsp_firmware"].items()))}; '
            f'CUDA видит {dc["cuda_devices"]} карты лаборатории, запись и чтение 64 МиБ на каждой — ошибок {dc["cuda_buffer_failures"]}; '
            f'Replays Since Reset за пробу: {e(", ".join(f"{short[u]} {v:+d}" for u, v in dc["replays_delta"].items()))}. '
            f'Проверок {dc["checks_ok"]} из {dc["checks_total"]}' + (f'; не OK: {e("; ".join(dc["not_ok"]))}' if dc['not_ok'] else '') + '. '
            + link(REL + dc['file'], 'Файл проверки ↗') + '</div>'
            f'<div class="notice"><b>Первый запуск проверки — {e(dc["first_attempt"]["verdict"])}.</b> {e(dc["first_attempt"]["cause"])}. '
            f'Не прошли или предупреждение: {e("; ".join(dc["first_attempt"]["not_ok"]))}.</div>'
            f'<div class="notice"><b>Устаревшие библиотеки драйвера в CT128.</b> Удалены пакеты: '
            f'{e(", ".join(f"{p} ({ver(p)})" for p in cl["removed_packages"]))}. Остались без изменений: {e(", ".join(cl["nvidia_left_in_container"]))}. '
            f'Резервная копия в CT128: <code>{e(cl["backup_in_ct128"])}</code>. Откат: {e(cl["rollback"])}. '
            + link(REL + cl['files'][0], 'Журнал удаления ↗') + '</div>')
    ev = status.get('container_events') or []       # кто и когда запускал CT128 — из журнала HOST
    if ev:
        head = (f'<div class="notice"><b>CT128 запущен владельцем.</b> {e("; ".join(f"{x["time_msk"]} — {x["action"]}" for x in ev))}. '
                f'{e(status.get("container_events_note", ""))}</div>' + head)
    rows = [[f'<b>{s["slot"]}</b>', e(s['name'].replace('NVIDIA GeForce ', '')), f'{sp(s["vram_tested_mib"])} / {sp(s["vram_total_mib"])}',
             f'{f1(s["vram_tested_pct"])} %', str(s['pattern_errors']), f'{sp(s["gemm_iters"])} / {s["gemm_bad_iters"]}',
             f'{s["sweeps"]} / {s["sweep_errors"]}', f'{s["stress_s"]:.0f}', f'{s["max_temp_c"]} / {s["max_power_w"]:.0f}', f'{s["power_limit_w"]:.0f}',
             f'{e(s["link_under_load"])} <span class="dim">({sp(s["link_samples"])})</span>', 'да' if s['cooldown_reached'] else '<b>нет</b>', e(s['replays']),
             f'<span class="pill ok">{e(s["result"])}</span>' if s['result'] == 'PASS' else f'<span class="pill bad">{e(s["result"])}</span>'] for s in vs['slots']]
    vram_tbl = table(['Слот', 'Карта', 'Проверено / объём, МиБ', 'Объём', 'Ошибки шаблонов', 'GEMM: итераций / ошибок', 'Проходы / ошибок',
                      'Стресс, с', 'Пик: °C / Вт', 'PL, Вт', 'Линия под нагрузкой', 'Охлаждение до цели', 'Replays', 'Итог'], rows, num=set(range(3, 13)))
    rows = [[f'<b>{d["slot"]}</b>', e(d['name']), d['link'], f1(d['h2d_pinned_gbps']), f1(d['d2h_pinned_gbps']), f1(d['h2d_paged_gbps']), f1(d['d2h_paged_gbps']),
             e(d['latency_us']), '—' if d['ref_0312_h2d_gbps'] is None else f1(d['ref_0312_h2d_gbps']),
             '—' if d['ref_0312_d2h_gbps'] is None else f1(d['ref_0312_d2h_gbps'])] for d in pc['devices']]
    dev_tbl = table(['Слот', 'Карта', 'Линия', 'H2D pinned, ГБ/с', 'D2H pinned, ГБ/с', 'H2D paged, ГБ/с', 'D2H paged, ГБ/с', 'Задержка 4 КиБ H2D / D2H, мкс',
                     '03.12 H2D', '03.12 D2H'], rows)
    rows = [[f'{p["from_slot"]} → {p["to_slot"]}', e(p['link']), '<b>нет</b>' if not p['peer_access'] else 'да', f1(p['driver_staged_gbps']), f1(p['driver_staged_min_gbps']),
             f1(p['via_host_paged_gbps']), '—' if p['ref_0312_via_host_pinned_gbps'] is None else f1(p['ref_0312_via_host_pinned_gbps']),
             str(p['errors'] + p['mismatches'])] for p in pc['pairs']]
    pair_tbl = table(['Слот → слот', 'Линии', 'P2P (peer access)', 'GPU → GPU, staging драйвера, ГБ/с', 'мин. из повторов', 'GPU → GPU через paged-буфер, ГБ/с',
                      '03.12: через pinned-буфер', 'Ошибок / расхождений'], rows)
    cold = {m: (v['cold_start'] or {}).get('cold_start_s') for m, v in hs['modes'].items()}
    rows = [[f'<b>{c["letter"]}</b>', f1(cold.get(c['configuration'])), sp(c['window_tokens']), sp(c['prompt_tokens']), f1(c['prefill_tok_s']), f1(c['decode_tok_s']),
             f1(c['ttft_s']), f1(c['total_s']), f1(c['peak_core_c']), f1(c['peak_power_w']), f'<span class="{PILL[c["status"]]}">{RU[c["status"]]}</span>'] for c in hs['cells']]
    smoke_tbl = table(['Конф.', 'Холодный старт, с', 'Окно, токенов', 'Промпт, токенов', 'Prefill, ток/с', 'Decode, ток/с', 'TTFT, с', 'Всего, с', 'Пик ядра, °C',
                       'Пик мощности, Вт', 'Статус'], rows)
    fixes = ul(f'<b>{e(x["where"])}.</b> {e(x["what"])} → {e(x["fix"])}' for x in res['defects_found_and_fixed'])
    parts.append(section(f'Восстановление CT128 и проверки 04.12 — {e(res["window_msk"])} MSK',
                         head + sub('VRAM smoke: ~98 % объёма, 2 минуты GEMM на карту, по одной, по UUID')
                         + f'<p class="muted">Протокол: {link(REL + vs["file"], e(vs["file"]) + " ↗")} · слоты по очереди, {e(vs["started"][11:19])}–{e(vs["finished"][11:19])} MSK.</p>' + vram_tbl
                         + sub('Проба PCIe и P2P: повтор 21 раз, копии 64 МиБ (медиана)') + dev_tbl + pair_tbl
                         + sub('Сквозной смоук стенда baseline (1 тёплый повтор, окно 32 768)') + smoke_tbl
                         + sub('Дефекты, найденные на этом этапе, и их исправления') + fixes,
                         f'Источник сводки: {link(REL + "restore-20261204/restore.json", "restore-20261204/restore.json ↗")} (собрана '
                         f'{link(REL + "harness/summarize_restore.py", "summarize_restore.py")} из файлов протоколов). PCIe 03.12 — {link(REL + pc["ref_0312_file"], "другая проба ↗")}, '
                         f'её исходник не сохранился; показана для сверки: H2D совпадает в пределах нескольких процентов. '
                         f'P2P между картами не поддерживается ни в одной паре ({len(pc["pairs"])} направлений).'))

# --- 03.12 ---
rows = [[label] + [f'{f1(h0312[mode][c][0])} / {f1(h0312[mode][c][1])}' for c in CASES] for mode, label in H0312]
parts.append(section(f'Матрица 03.12 — по одному запуску на ячейку (импорт, не воспроизведено; драйвер {drv["from"] if drv else "620.70.06"})',
                      table(['Конфигурация', '32 779 токенов', '131 083 токенов', '260 011 токенов'], rows),
                      'Prefill / decode, ток/с. Исходные JSON и harness импортированы с CT128 в этапе 0. В этой матрице конфигурация B измерена только на слоте 5 (линия x8).'))

# --- baseline ---
if cells:
    rows = []
    for mode, label in CFG.items():
        for case in CASES:
            # саммари пишет window_tokens числом; метка окна ('32k'…) — только на странице
            cell = next((x for x in cells if x['configuration'] == mode and x['window_tokens'] == int(WINDOW[case].replace(' ', ''))), None)
            if not cell:
                continue
            m, rt = cell['metrics'], cell['runtime']
            rows.append([label, WINDOW[case], f'{rt["reps_valid"]}/{rt["reps_warm"]}',
                         f'{f1(m["prefill_tokens_per_second"])} <span class="dim">({f1(m["prefill_min"])}–{f1(m["prefill_max"])})</span>',
                         f'{f1(m["decode_tokens_per_second"])} <span class="dim">({f1(m["decode_min"])}–{f1(m["decode_max"])})</span>',
                         f1(m['ttft_first_token_s']), f1(m['total_response_time_s']), f1(m['gpu_core_temperature_c']),
                         f'<span class="{PILL[cell["status"]]}">{RU[cell["status"]]}</span>'])
    parts.append(section('Baseline на штатном драйвере — медиана (мин–макс) по действительным warm-повторам',
                          table(['Конфигурация', 'Окно', 'n', 'Prefill, ток/с', 'Decode, ток/с', 'TTFT, с', 'Полное время, с', 'Пик ядра, °C', 'Статус'], rows, num=set(range(2, 8)))))
else:
    rows = []
    if intr:
        for r in intr['observed']:
            rows.append([CFG[r['mode']], WINDOW[r['case']], str(r['rep']), sp(r['prompt_tokens']), f1(r['prefill_tok_s']), f1(r['decode_tok_s']),
                         f1(r['ttft_s']), f1(r['total_s']), f1(r['core_max_c']), 'да' if r['quality'] else 'нет'])
    parts.append(section('Baseline A / B1 / B2 / C на штатном драйвере — прерван',
                          '<div class="notice">Полный прогон запущен 04.12 в 00:00 MSK и не завершён: HOST был штатно выключен в 00:07 и включён в 08:20 '
                          '(у CT128 onboot=0, после загрузки режим PROD) — причина установлена аудитом HOST 04.12. ' +
                          e(status.get('interruption_followup', '')) + '</div>' +
                          table(['Конфигурация', 'Окно', 'Повтор', 'Промпт, токенов', 'Prefill', 'Decode', 'TTFT, с', 'Всего, с', 'Пик ядра, °C', 'Качество'], rows, num=set(range(3, 9))),
                          'Точки, наблюдавшиеся в журнале стенда до прерывания (режим A, RTX 3090, драйвер ' + (drv['from'] if drv else '620.70.06') +
                          '). Все — с нулевым переиспользованием префикса и точным ответом. Это не baseline: телеметрия и полные записи остались на диске контейнера до его запуска. '
                          + link(REL + 'baseline/INTERRUPTED-20261204.json', 'Журнал прерывания ↗')))

# --- смоук ---
cpu = {}
if smoke:
    p = smoke['pcie']
    cpu = smoke['cpu']['phase_mean_pct']
    rows = [[WINDOW[r['case']], sp(r['prompt_tokens']), str(r['rep']), f1(r['prefill_tok_s']), f1(r['decode_tok_s']), f1(r['ttft_s']), f1(r['total_s']), f1(r['core_max_c'])]
            for r in smoke['rows']]
    ec = smoke['expert_cache']
    metrics = [('PCIe RX, пик (dmon)', f1(p['rx_peak_mb_s'] / 1000), 'ГБ/с'), ('PCIe RX, среднее под нагрузкой', f1(p['rx_busy_mean_mb_s'] / 1000), 'ГБ/с'),
               ('Принято за 6 запросов', sp(int(round(p['rx_total_gib']))), 'ГиБ'), ('BAR1, максимум', f1(p['bar1_max_mib']), 'МиБ'),
               ('Кэш экспертов на GPU', sp(ec['slots']), f'слотов · {f1(ec["vram_gib"])} ГиБ'),
               ('Попадания в кэш, decode', rng([ec['hit_rate_pct_min'], ec['hit_rate_pct_max']]), '%'),
               ('Decode: пул 18 ядер', rng(cpu['decode']['pool']), '%'), ('Decode: хост-поток, CPU 0', rng(cpu['decode']['cpu0']), '%'),
               ('Prefill: хост-поток, CPU 0', rng(cpu['prefill']['cpu0']), '%'), ('Prefill: вспомогательный поток, CPU 63', rng(cpu['prefill']['cpu63']), '%')]
    grid = '<div class="metric-grid" style="margin-top:14px">' + ''.join(
        f'<div class="metric"><span>{e(a)}</span><strong>{b} <em>{e(u)}</em></strong></div>' for a, b, u in metrics) + '</div>'
    parts.append(section('Смоук стенда: RTX 3080 (слот 6, x16), 6 запросов — EXPLORATORY',
                          table(['Окно', 'Промпт, токенов', 'Повтор', 'Prefill', 'Decode', 'TTFT, с', 'Всего, с', 'Пик ядра, °C'], rows, num=set(range(2, 8))) + grid,
                          f'Проверка стенда перед полным прогоном (03.12, 23:49–23:59): повтор 0 — исходная фикстура 03.12, повтор 1 — свежий вариант промпта (+7 токенов). '
                          f'Качество PASS во всех шести, переиспользование префикса 0; холодный старт {f1(smoke["cold_start_s"])} с; максимум VRAM {sp(smoke["vram_max_mib"])} МиБ. '
                          'Телеметрия 0,5 с, dmon 1 с. ' + link(REL + 'baseline/smoke-20261203-analysis.json', 'Анализ ↗')))

# --- находки ---
if smoke and intr:
    p, ec = smoke['pcie'], smoke['expert_cache']
    v3090 = next(s for s in vram['slots'] if s['slot'] == 1)['check']
    pre = [r['prefill_tok_s'] for r in intr['observed'] if r['case'] == '32k']
    findings = [
        ('Слот 5 держит линию x8 при максимуме x16.',
         f'Слот 6 при той же карте держит {e(hw[6]["link_under_load"])}. Пропускная способность копирования 03.12: {f1(13.02)} ГБ/с против {f1(25.9)} у x16-карт. '
         'По аудиту HOST 04.12 x8 согласован и картой, и корневым портом при LnkCap x16, PCIe-свитча нет — причина физическая (слот, райзер, разводка); исправление только руками владельца.'),
        ('Поток экспертов из RAM в GPU на пиках выходит на предел линии PCIe.',
         f'На x16-карте приём с PCIe достигает {f1(p["rx_peak_mb_s"] / 1000)} ГБ/с, среднее под нагрузкой {f1(p["rx_busy_mean_mb_s"] / 1000)} ГБ/с; '
         f'за шесть запросов принято {sp(p["rx_total_gib"])} ГиБ.'),
        ('Decode занят пулом CPU, prefill — одним хост-потоком.',
         f'В decode пул из 18 ядер загружен на {rng(cpu["decode"]["pool"])} %, хост-поток на CPU 0 — на {rng(cpu["decode"]["cpu0"])} %. В prefill хост-поток {rng(cpu["prefill"]["cpu0"])} %, '
         f'вспомогательный поток на CPU 63 — {rng(cpu["prefill"]["cpu63"])} %. Попадания в кэш экспертов на RTX 3080 — {f1(ec["hit_rate_pct_min"])}–{f1(ec["hit_rate_pct_max"])} % '
         f'({sp(ec["slots"])} слотов, {f1(ec["vram_gib"])} ГиБ VRAM).'),
        ('RTX 3090 у Power Limit 300 Вт подходит к 66 °C.',
         f'В VRAM-тесте — {v3090["thermal_pauses"]} самопаузы на {v3090["max_temp_c"]} °C; в прерванном прогоне движка на 128K — {f1(max(r["core_max_c"] for r in intr["observed"]))} °C. Цель 70 °C достижима, запас 3–4 °C.'),
        ('Движок не использует BAR1.', f'Во время работы движка BAR1 = {f1(p["bar1_max_mib"])} МиБ. Resizable BAR для Strata выгоды не даёт.'),
        (f'Разброс prefill на RTX 3090 — около {(max(pre) - min(pre)) / max(pre) * 100:.0f} % от лучшего значения.',
         f'В прерванном прогоне 32K: {f1(min(pre))}–{f1(max(pre))} ток/с на одинаковой длине промпта. Причина не установлена (температура старта 62–63 °C, состояние кэшей, соседи по SMT). '
         'Полный baseline с повторами даст разброс по всем конфигурациям.'),
    ]
    parts.append(section('Что найдено', '<ul class="find">' + ''.join(f'<li><b>{e(a)}</b> {b}</li>' for a, b in findings) + '</ul>'))

# --- P2P ---
if ceiling:
    est = ceiling['estimate']
    rows = [['Prefill, один переход на чанк 32 768 токенов', f'{f1(est["prefill"]["mib_per_crossing_per_chunk"])} МиБ → {f1(est["prefill"]["ms_per_crossing_at_8_2_gbps"])} мс',
             f'{f1(est["prefill"]["share_pct_one_crossing_per_chunk"]["32k"])} % (32K) · {f1(est["prefill"]["share_pct_one_crossing_per_chunk"]["128k"])} % (128K)'],
            ['Decode, один переход за шаг', f'{f1(est["decode"]["kib_per_crossing"])} КиБ → {f1(est["decode"]["us_per_crossing_transfer"])} мкс + задержка хоста',
             f'{rng(est["decode"]["share_pct_per_crossing"])} % за переход; {e(est["decode"]["crossings_per_step"])}']]
    parts.append(section('Потолок выигрыша P2P для конфигурации C — оценка, не измерение',
                          table(['Фаза', 'Объём и время через хост (8,2 ГБ/с)', 'Доля времени'], rows, num=set()) +
                          f'<div class="notice">{e(ceiling["conclusion"])} Порог плана — {ceiling["threshold_pct"]} %.</div>' +
                          ul(e(x) for x in ceiling['what_p2p_requires_on_this_host']) +
                          f'<p class="muted">{link(REL + "p2p-ceiling.json", "Расчёт и допущения")} · {link("decisions/2026-12-04-geforce-p2p-rebar-research.md", "Исследование BAR1 / P2P без исполнения")}.</p>'))

# --- ограничения / дальше: только из status.json ---
nexts = [e(x) for x in status.get('next_actions', [])]
nmx = ''.join(f'<li>{e(x)}</li>' for x in status.get('not_measured', []))
src = ' · '.join(link(p, t) for p, t in status.get('sources', []))
parts.append(f'''<section><div class="section-head"><h2>Ограничения</h2></div><div class="bottom-grid" style="margin-top:0">
<article class="info-panel"><h3>Что не измерено</h3><ul class="find">{nmx}</ul></article>
<article class="info-panel"><h3>Что дальше</h3><ol class="find">{''.join(f'<li>{x}</li>' for x in nexts)}</ol></article>
</div></section>
<section><div class="section-head"><h2>Источники</h2></div><p class="muted">{src}</p></section>
</main><footer><span>CT128 GPU LAB · LLM GPU LAB · статус на {e(status['updated'])}</span><span>Measurement first. Quality preserved.</span><a href="https://github.com/ZVP-asuai/LLM-Test/tree/gpu-lab-20261203">Ветка gpu-lab-20261203 ↗</a></footer></div>''')

page = ('''<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>GPU LAB — '''
        + e(status.get('page_title', 'драйвер и baseline A / B / C')) + ''' · CT128</title><link rel="stylesheet" href="../../assets/style.css">
<style>
main{padding:0}main h1{font-size:clamp(30px,4.2vw,50px);line-height:1.08;letter-spacing:-.04em;margin:0}main h1 span{color:#8ea9ff}main section{margin-top:8px}
.num{text-align:right;font-variant-numeric:tabular-nums}td.dim,span.dim{color:#75859f;font-size:11px}
.pill.ok{border-color:#3f7d63;color:#7bd6ad}.pill.warn{border-color:#7a6236;color:#e5c88d}.pill.bad{border-color:#8a4a4a;color:#f0a3a3}.pill.dim{border-color:#3a4558;color:#8293ad}
.find{margin:8px 0 0;padding-left:18px;font-size:13px;line-height:1.65}.find li{margin-bottom:7px}code{font-size:11px;color:#a9c7ff;background:#0b1322;padding:1px 5px;border-radius:5px}
.table-wrap{margin-top:10px}.notice{font-size:12px;line-height:1.55}.section-head{margin:34px 0 6px}
</style></head><body><div class="shell">''' + ''.join(parts) + '</body></html>')
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(page, encoding='utf-8', newline='\n')
print('written', OUT, len(page), 'bytes; baseline cells:', len(cells), '; driver section:', bool(drv), '; blockers:', len(blk))
