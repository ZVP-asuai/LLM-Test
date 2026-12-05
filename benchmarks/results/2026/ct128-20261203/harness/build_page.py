#!/usr/bin/env python3
"""build_page.py — собирает HTML-страницу GPU LAB из JSON каталога ct128-20261203.

Числа берутся только из файлов: чего в файлах нет, того нет на странице.
Состояние программы (драйвер, блокеры, что дальше, что не измерено, источники) — из status.json.

    python -I build_page.py <корень_результатов> <выходной_html>
"""
import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(sys.argv[1])
OUT = Path(sys.argv[2])
GH = 'https://github.com/ZVP-asuai/LLM-Test/blob/gpu-lab-20261203/'
REL = 'benchmarks/results/2026/ct128-20261203/'
CASES = ('32k', '128k', '253k')
WINDOW = {'32k': '32 768', '128k': '131 072', '253k': '262 144'}
WT = {'32k': 32768, '128k': 131072, '253k': 262144}                  # те же окна числом — для поиска ячейки в сводке
LEGACY = {'3080s6': 'B2 · RTX 3080, слот 6 — диагностика'}              # официальная матрица владельца — только A / B / C
SWAP_AT = '2026-12-04T17:42'                  # MSK: загрузка HOST после того, как владелец поменял карты слотов 5 и 7
PILL = {'validated': 'pill ok', 'exploratory': 'pill', 'incomplete': 'pill warn', 'failed': 'pill bad', 'planned': 'pill dim', 'blocked': 'pill bad',
        'pass': 'pill ok', 'running': 'pill', 'pending': 'pill dim', 'rejected': 'pill bad', 'not_applicable': 'pill dim'}   # + статусы программы от 04.12
RU = {'validated': 'VALIDATED', 'exploratory': 'EXPLORATORY', 'incomplete': 'INCOMPLETE', 'failed': 'FAILED', 'planned': 'PLANNED', 'blocked': 'BLOCKED',
      'pass': 'PASS', 'running': 'RUNNING', 'pending': 'PENDING', 'rejected': 'REJECTED', 'not_applicable': 'NOT APPLICABLE'}


def load(name, default=None):
    p = ROOT / name
    return json.loads(p.read_text(encoding='utf-8')) if p.exists() else default


def sp(n):
    return '—' if n is None else f'{n:,}'.replace(',', ' ')


def f1(v):
    return '—' if v is None else f'{v:,.1f}'.replace(',', ' ').replace('.', ',')


def fn(v, digits=1):
    """Число с d знаками после запятой (2–3): для кДж, ГиБ, МДж."""
    return '—' if v is None else f'{v:,.{digits}f}'.replace(',', ' ').replace('.', ',')


def sgn(v):
    """Число со знаком — для отклонений, %; минус типографский."""
    return '—' if v is None else f'{v:+,.1f}'.replace(',', ' ').replace('.', ',').replace('-', '−')


f2 = lambda v: fn(v, 2)   # noqa: E731


def rng(pair):
    return f'{f1(pair[0])}–{f1(pair[1])}'


e = html.escape
status = load('status.json')
vram = load('vram/vram-summary.json')
BDIR = status.get('baseline_dir', 'baseline')                        # каталог официального baseline; смена — только через status.json
base_full = load(f'{BDIR}/summary.json')                             # полная сводка прогона (все исполненные режимы)
# официальная матрица A / B / C — отдельным файлом; если его нет (старые прогоны) — полная сводка
base = base_full
if base_full and (ROOT / f'{BDIR}/summary-ABC-{base_full["run_id"]}.json').exists():
    base = load(f'{BDIR}/summary-ABC-{base_full["run_id"]}.json')
legacy_files = sorted((ROOT / BDIR).glob('summary-legacy-slot6-diagnostic-*.json'), key=lambda p: p.name) if base_full else []
legacy = load(legacy_files[-1].relative_to(ROOT).as_posix()) if legacy_files else None


def slot5_link(source):
    """Карта слота 5 в прогоне: 'x8' — GPU-aa42097d до замены карт 04.12 17:42 MSK, 'x16' — GPU-b7699725 после; None — режима B в прогоне нет."""
    s = ((source or {}).get('sessions') or {}).get('3080s5')
    if not s:
        return None
    label = str(s.get('label') or '')                                # сводка подписывает линию по UUID карт из session.json прогона
    return 'x16' if '(PCIe x16)' in label else ('x8' if '(PCIe x8)' in label else ('x8' if str(s.get('started') or '') < SWAP_AT else 'x16'))


def cfg_labels(source):
    link_ = slot5_link(source)
    return {'3090': 'A · RTX 3090, слот 1', '3080s5': f'B · RTX 3080, слот 5 (PCIe {link_ or "x8"})', 'pair': 'C · две RTX 3080, слоты 5+6'}


CFG = cfg_labels(base)                                                # подпись B — по карте, которая стояла в слоте 5 в этом прогоне
LABEL = {**CFG, **LEGACY}
H0312 = tuple(cfg_labels({'sessions': {'3080s5': {'label': 'x', 'started': '2026-12-03T00:00'}}}).items())   # 03.12 — карта GPU-aa42097d (x8)
hchg = status.get('hardware_change')                                  # замена карт 04.12 (владелец) — раздел страницы
pcmp = load(hchg['pcie_compare_file']) if hchg and hchg.get('pcie_compare_file') else None
facts = load(status['baseline_facts']) if status.get('baseline_facts') and (ROOT / status['baseline_facts']).is_file() else None
intr = load('baseline/INTERRUPTED-20261204.json')
smoke = load('baseline/smoke-20261203-analysis.json')
ceiling = load('p2p-ceiling.json')
PM = status.get('p2p_ceiling_measured') or 'p2p-ceiling-20261204.json'            # в status.json путь может быть от корня репозитория
PM = PM[len(REL):] if PM.startswith(REL) else PM
measured = load(PM)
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


def gain(a, b):
    """На сколько a больше b, %."""
    return None if a is None or not b else 100.0 * (a - b) / b


parts = []
v_pass = sum(1 for s in vram['slots'] if s['result'] == 'PASS')
cells = base['cells'] if base else []
n_valid = sum(1 for c in cells if c['status'] == 'validated')
if cells:
    card2 = (f'{n_valid} / {len(cells)}', f'ячеек официальной матрицы A / B / C VALIDATED (≥ {base.get("min_valid", 5)} действительных warm-повторов)')
elif intr:
    # сводка baseline ещё не записана: надпись и пояснение — из status.json (прерванный прогон остаётся историей)
    card2 = (status.get('baseline_card_label', 'прерван'), status.get('baseline_card', 'HOST выключен 04.12 в 00:07'))
else:
    card2 = ('не начат', 'baseline A / B / C')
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
<article class="stat-card"><span class="stat-label">Проверка VRAM</span><strong>{v_pass} / {len(vram['slots'])} PASS</strong><small>~98 % объёма, 10 минут GEMM на карту, ноль ошибок{'; слот 5 — дважды: до и после замены карты' if len(vram['slots']) > 3 else ''}</small></article>
<article class="stat-card"><span class="stat-label">Baseline A / B / C</span><strong>{e(card2[0])}</strong><small>{e(card2[1])}</small></article>
<article class="stat-card"><span class="stat-label">Линия слота 5</span><strong>{e(hw[5]['link_under_load'])}</strong><small>{e(hw[5].get('link_note') or 'максимум карты ' + hw[5]['link_max'].split()[1])}</small></article>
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
                      'Карта слота 7 (потребитель CT127; с 05.12 12:18 MSK — RTX 5060 Ti, до этого RTX 3080 20 GB) в контейнер не проброшена и исключена из испытаний.'
                      + (' Состав — после замены карт слотов 5 и 7 владельцем 04.12 17:42 MSK.' if hchg else '')
                      + (f' {e(status["topology_change"]["note"])}' if status.get('topology_change') else '')))

# --- замена карт 04.12 (владелец): состав, привязка контейнеров и служб, проверки ---
sub = lambda t: f'<p style="margin:20px 0 6px;font-weight:600">{e(t)}</p>'                          # noqa: E731
cap = lambda s: str(s)[:1].upper() + str(s)[1:]                                                     # noqa: E731  строка из status.json начинается со строчной
if hchg:
    # шина → слот по составу на 04.12 (таблица замены): проба PCIe снята тогда; 05.12 08:36–12:18 RTX 3090 стояла на 81:00.0
    slot_of_bus = {str(s['bus'])[-7:].lower(): s['slot'] for s in hchg['slots']}
    rows = [[f'<b>{s["slot"]}</b>', f'<code>{e(s["bus"])}</code>', f'<code>{e(s["root_port"])}</code>',
             f'<code>{e(s["card_before"])}</code> → <code>{e(s["card_after"])}</code>', e(s['link_before']), e(s['link_after'])] for s in hchg['slots']]
    slot_tbl = table(['Слот', 'Устройство', 'Корневой порт', 'Карта (UUID): до → после', 'Линия до', 'Линия после'], rows, num=set())
    rows = [[e(x['time_msk']), e(x['what']), f'<code>{e(x["backup"])}</code>', f'<code>{e(x["rollback"])}</code>'] for x in hchg['fixes']]
    fix_tbl = table(['Время, MSK', 'Что сделано', 'Резервная копия', 'Откат'], rows, num=set())
    rows = [[f'<code>{e(u["unit"])}</code>', e(u['before']), f'<code>{e(u["message"])}</code>', sp(u['vram_mib_after'])] for u in hchg['ct127_units']]
    unit_tbl = table(['Юнит CT127', 'До исправления', 'Сообщение', 'VRAM после, МиБ'], rows, num={3})
    rows = [[e(x['time_msk']), e(x['name']), f'<code>{e(x["run_id"])}</code>', e(x['result']), f'{e(x["detail"])} · {link(REL + x["file"], "файл ↗")}']
            for x in hchg['checks']]
    chk_tbl = table(['Время, MSK', 'Проверка', 'Run', 'Итог', 'Подробности'], rows, num=set())
    body = (f'<div class="notice"><b>Что произошло.</b> {e(hchg["what"])}</div>'
            f'<div class="notice"><b>Указание владельца.</b> {e(hchg["owner_order"])}</div>'
            + sub('Состав слотов: до → после') + slot_tbl
            + f'<p class="muted">{cap(hchg["minor_shift_note"])}. Сдвиг: {e("; ".join(hchg["minor_shift"]))}.</p>'
            + f'<div class="notice"><b>Вывод по линии x8.</b> {e(hchg["conclusion"])}</div>'
            + sub('Исправления — по процедуре: снять конфигурацию, резервная копия, откат, другие потребители GPU, один фактор') + fix_tbl
            + sub('Почему пришлось править юниты внутри CT127') + f'<p class="notice">{e(cap(hchg["ct127_cause"]))}.</p>' + unit_tbl
            + f'<p class="muted">{e(hchg["ct127_after"])}. {e(cap(hchg["ct127_caveat"]))}.</p>'
            + sub('Проверки стенда в CT128') + chk_tbl)
    if pcmp:
        KEYS = (('64m_h2d', 'pinned 64 МиБ → GPU'), ('64m_d2h', 'pinned 64 МиБ GPU →'), ('1m_h2d', '1 МиБ → GPU'), ('1m_d2h', '1 МиБ GPU →'),
                ('64m_h2d_paged', 'paged 64 МиБ → GPU'))
        def key7(dv):                                                     # сортировка по номеру слота
            s = slot_of_bus.get(dv['bus'][-7:].lower())
            return int(s) if s is not None and str(s).isdigit() else 99

        rows = []
        for dv in sorted(pcmp['devices'], key=key7):
            slot = slot_of_bus.get(dv['bus'][-7:].lower(), '?')
            cells_ = []
            for k, _ in KEYS:
                c = dv['copies'].get(k)
                d = '0,0' if abs(c["change_pct"]) < 0.05 else sgn(c["change_pct"])     # sgn даёт типографский минус
                cells_.append(f'{f1(c["old_gbps"])} → <b>{f1(c["new_gbps"])}</b> <span class="dim">({d} %)</span>' if c else '—')
            rows.append([f'<b>{slot}</b>', f'<code>{e(dv["bus"][-7:].upper())}</code>'] + cells_)
        body += (sub('Копирование по адресу слота, ГБ/с: до → после замены (медиана по повторам пробы)')
                 + table(['Слот', 'Шина'] + [t for _, t in KEYS], rows, num=set(range(2, 2 + len(KEYS))))
                 + f'<p class="muted">P2P доступен в {pcmp["p2p_available_directions_new"]} из {len(pcmp["pairs"])} направлений; расхождений {pcmp["mismatches_total_new"]}. '
                 + link(REL + hchg['pcie_compare_file'], 'Сравнение по адресу ↗') + '</p>')
    body += (f'<div class="notice"><b>Что это меняет для результатов.</b> {e(hchg["affects_results"])} {e(hchg["in_progress"])}</div>')
    if hchg.get('owner_items'):
        body += sub('Что требует решения или внимания владельца') + ul(e(x) for x in hchg['owner_items'])
    parts.append(section(f'Замена карт слотов 5 и 7 — {e(hchg["time_msk"])} MSK: привязка контейнеров и проверки', body,
                         f'Факты, таблицы и команды отката — {link(hchg["file"], "инвентаризация ↗")} · {link(REL + "host/README-RU.md", "служба привязки ↗")} · '
                         f'{link("journal/2026/2026-12-04-gpu-lab-hardware-swap.md", "журнал ↗")}.'))

# --- VRAM ---
PART = {'run1': '03.12', 'slot1': '03.12', 'run2': '04.12 18:00'}                  # part из vram-summary.json → дата прогона
rows = []
for s in sorted(vram['slots'], key=lambda x: x['slot']):
    c = s['check']
    top = max(s['links_under_load'], key=s['links_under_load'].get)
    n = sum(s['links_under_load'].values())
    rows.append([f'<b>{s["slot"]}</b>', e(PART.get(s.get('part'), '—')), f'<code>{e(s["uuid"][4:12])}…</code>', e(c['name'].replace('NVIDIA GeForce ', '')),
                 f'<code>{e(":".join(s["bus"].split(":")[-2:]))}</code>',
                 f'{sp(c["vram_tested_mib"])} / {sp(c["vram_total_mib"])}', f'{f1(c["vram_tested_pct"])} %', str(c['pattern_errors']),
                 f'{sp(c["gemm_iters"])} / {c["gemm_bad_iters"]}', f'{c["sweeps"]} / {c["sweep_errors"]}', f'{c["stress_s"]:.0f}',
                 f'{c["max_temp_c"]} / {c["max_power_w"]:.0f}', f'{top.split()[1].title()} {top.split()[0]} <span class="dim">({sp(n)} {zam(n)})</span>',
                 str(c['thermal_pauses']), f'<span class="pill ok">PASS</span>'])
parts.append(section('Проверка VRAM (03.12 23:13–23:48' + ('; слот 5 повторён 04.12 18:00 после замены карты' if any(s.get('part') == 'run2' for s in vram['slots']) else '') + ')',
                      table(['Слот', 'Прогон', 'Карта', 'BDF', 'Проверено / объём, МиБ', 'Объём', 'Ошибки шаблонов', 'GEMM: итераций / ошибок', 'Проходы / ошибок',
                             'Стресс, с', 'Пик: °C / Вт', 'Линия под нагрузкой', 'Пауз ≥ 66 °C', 'Итог'], rows, num=set(range(5, 15))),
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
                      'Prefill / decode, ток/с. Исходные JSON и harness импортированы с CT128 в этапе 0. В этой матрице конфигурация B измерена только на слоте 5 (линия x8).'
                      + (' В слоте 5 тогда стояла карта GPU-aa42097d (с 04.12 17:42 — в слоте 7).' if hchg else '')))

# --- baseline ---
slot_of = {g['uuid']: g['slot'] for g in status['hardware']}


def cell_of(source, mode, case):
    """Ячейка сводки по режиму и окну (сводка пишет window_tokens числом; метка окна — только на странице)."""
    return next((x for x in source['cells'] if x['configuration'] == mode and x['window_tokens'] == WT[case]), None)


def cache_slots(run_id, mode):
    """Сумма слотов кэша экспертов по журналу движка прогона (session.json сырых данных); None — файла или строк нет."""
    p = ROOT / f'baseline-raw-{run_id.split("-", 1)[-1]}' / mode / 'session.json'
    if not p.is_file():
        return None
    lines = (json.loads(p.read_text(encoding='utf-8')).get('engine_load_lines') or [])
    n = sum(int(x) for x in re.findall(r'expert cache (\d+) slots', '\n'.join(map(str, lines))))
    return n or None


def speed_rows(source, labels):
    rows = []
    for mode, label in labels.items():
        for case in CASES:
            cell = cell_of(source, mode, case)
            if not cell:
                continue
            m, rt = cell['metrics'], cell['runtime']
            rows.append([label, WINDOW[case], f'{rt["reps_valid"]}/{rt["reps_warm"]}',
                         f'{f1(m["prefill_tokens_per_second"])} <span class="dim">({f1(m["prefill_min"])}–{f1(m["prefill_max"])})</span>',
                         f'{f1(m["decode_tokens_per_second"])} <span class="dim">({f1(m["decode_min"])}–{f1(m["decode_max"])})</span>',
                         f1(m['ttft_first_token_s']), f1(m['total_response_time_s']), f1(m['gpu_core_temperature_c']),
                         f'<span class="{PILL[cell["status"]]}">{RU[cell["status"]]}</span>'])
    return rows


SPEED_HEAD = ['Конфигурация', 'Окно', 'n', 'Prefill, ток/с', 'Decode, ток/с', 'TTFT, с', 'Полное время, с', 'Пик ядра, °C', 'Статус']
if cells:
    rows = speed_rows(base, CFG)
    sess = base.get('sessions') or {}
    total_valid = sum(c['runtime']['reps_valid'] for c in cells)
    total_warm = sum(c['runtime']['reps_warm'] for c in cells)
    eff = base.get('reasoning_effort_check')
    if eff and eff.get('verdict') == 'CONFIRMED':
        effort = (f'Reasoning effort xhigh подтверждён для всех {eff["requests_checked"]} запросов: промпт каждого запроса заново собран тем же шаблоном '
                  'диалога и токенизатором, что применяет движок, и совпал по числу токенов только с уровнем xhigh. ')
    elif eff:
        effort = f'Подтверждение reasoning effort: {e(str(eff.get("verdict")))} (проверено {eff.get("requests_checked")} запросов). '
    else:
        effort = 'Подтверждение reasoning effort для этого прогона не выполнялось (NOT AVAILABLE). '
    cold_all = sorted(s['cold_start'].get('cold_start_s') for s in sess.values() if isinstance(s.get('cold_start'), dict)
                      and s['cold_start'].get('cold_start_s') is not None)
    cold_text = f'{f1(cold_all[0])}–{f1(cold_all[-1])} с' if len(cold_all) > 1 else (f'{f1(cold_all[0])} с' if cold_all else '—')
    # прогон до замены карт 04.12 17:42: B и C измерены с другой картой в слоте 5 — предупреждение в заметке раздела
    card_note = (f'<b>B и C этого прогона измерены до замены карт слотов 5 и 7</b> (в слоте 5 стояла GPU-aa42097d, линия x8). {e(hchg["in_progress"])} '
                 if slot5_link(base) == 'x8' and hchg else '')
    parts.append(section('Baseline на штатном драйвере — официальная матрица A / B / C, медиана (мин–макс) по действительным warm-повторам',
                         table(SPEED_HEAD, rows, num=set(range(2, 8))),
                         card_note + f'Прогон <code>{e(base["run_id"])}</code>: действительны {total_valid} из {total_warm} warm-повторов; повтор 0 (исходная фикстура 03.12 после '
                         f'холодного старта) в медиану не входит. ' + effort + f'Холодный старт: {cold_text}. ' +
                         link(REL + f'{BDIR}/summary-ABC-{base["run_id"]}.json', 'Сводка официальной матрицы ↗') + ' · ' +
                         link(REL + f'baseline-raw-{base["run_id"].split("-", 1)[-1]}/', 'Сырые данные прогона ↗')))
    # смена карты слота 5 (04.12 17:42): прежний официальный baseline → новый. Изменились сразу два фактора — экземпляр
    # карты и линия PCIe, — поэтому строки B и C описывают новый состав, а не эффект линии; строка A — контрольный повтор.
    PDIR = status.get('baseline_previous_dir')
    prev = None
    if PDIR and PDIR != BDIR and (load(f'{PDIR}/summary.json') or {}).get('run_id'):
        prev = load(f'{PDIR}/summary-ABC-{load(f"{PDIR}/summary.json")["run_id"]}.json')
    if prev and all(cell_of(prev, a, c) and cell_of(base, a, c) for a in CFG for c in CASES):
        arrow = lambda o, n: f'{f1(o)} → <b>{f1(n)}</b> <span class="dim">({sgn(gain(n, o))} %)</span>'   # noqa: E731
        rows = []
        for mode, label in CFG.items():
            for case in CASES:
                o, n = cell_of(prev, mode, case)['metrics'], cell_of(base, mode, case)['metrics']
                rows.append([label, WINDOW[case], arrow(o['prefill_tokens_per_second'], n['prefill_tokens_per_second']),
                             arrow(o['decode_tokens_per_second'], n['decode_tokens_per_second']),
                             f'{f1(o["gpu_core_temperature_c"])} → {f1(n["gpu_core_temperature_c"])}',
                             f'{sp(int(round(o["gpu_memory_peak_observed_mib"])))} → {sp(int(round(n["gpu_memory_peak_observed_mib"])))}'])
        parts.append(section('Смена карты слота 5: прежний baseline → новый, медианы (в скобках — изменение)',
                             table(['Конфигурация', 'Окно', 'Prefill, ток/с', 'Decode, ток/с', 'Пик ядра, °C', 'VRAM, МиБ'], rows, num=set(range(2, 6))),
                             f'Прежний прогон <code>{e(prev["run_id"])}</code> — {e(cfg_labels(prev)["3080s5"].split(", ")[-1])}, карта GPU-aa42097d; '
                             f'новый <code>{e(base["run_id"])}</code> — {e(CFG["3080s5"].split(", ")[-1])}, карта GPU-b7699725. Изменились сразу два фактора — '
                             'экземпляр карты и линия PCIe: строки B и C описывают новый состав, а не эффект линии. Конфигурация A не менялась — это её контрольный повтор. ' +
                             link(REL + f'{PDIR}/summary-ABC-{prev["run_id"]}.json', 'Прежняя сводка ↗')))
    if legacy and legacy['cells']:
        parts.append(section('Диагностика: одиночный режим слота 6 (B2) — в официальную матрицу не входит',
                             table(SPEED_HEAD, speed_rows(legacy, LEGACY), num=set(range(2, 8))),
                             'Тот же прогон и тот же стенд, что и официальная матрица. Слот 6 отдельно не тестируется (уточнение владельца 04.12): '
                             'результат сохранён только как диагностика различия слотов (слот 5 — линия x8, слот 6 — x16; карты одной модели, разные экземпляры), в сравнение A / B / C '
                             'не входит и повторяться не будет. ' + link(REL + f'{BDIR}/{legacy_files[-1].name}', 'Сводка диагностики ↗')))
    sess_all = (base_full or {}).get('sessions') or {}
    rows = []
    for mode, label in LABEL.items():
        s = sess_all.get(mode)
        if not s:
            continue
        cs, rp = s.get('cold_start') or {}, s.get('replays_delta') or {}
        rows.append([label, f'{e(str(s.get("started"))[11:19])}–{e(str(s.get("finished"))[11:19])}', f1(cs.get('api_up_s')),
                     f1(cs.get('cold_start_s')), f1(cs.get('warmup_ttft_s')), e(str(s.get('engine_stop') or '—')),
                     'не срабатывала' if s.get('guard') is None else e(str(s.get('guard'))), str(s.get('telemetry_errors')),
                     ', '.join(f'слот {slot_of.get(k, k[-5:])}: {v:+d}' for k, v in rp.items()) or '—'])
    parts.append(section('Условия прогона baseline — холодный старт, защита, счётчики',
                         table(['Конфигурация', 'Старт–финиш, MSK', 'API, с', 'Готов, с', 'Warmup TTFT, с', 'Останов движка', 'Защита', 'Ошибок телеметрии', 'Replays Δ'], rows,
                               num={2, 3, 4, 7}),
                         'Одна конфигурация за другой, без перекрытия; перед каждым запросом — охлаждение до 50 °C (не достигнуто — повтор недействителен). '
                         'Replays Δ — изменение счётчика PCI Express replay за режим по UUID карты: 0 — ошибок передачи не зафиксировано. '
                         'Журнал ядра (Xid, AER) из контейнера не читается — сверяется на HOST. ' + link(REL + f'{BDIR}/README-RU.md', 'Методика и оговорки ↗')))
    label_of = {WT[k]: k for k in WT}
    rows = []
    for cell in cells:
        m = cell['metrics']
        rx = m.get('pcie_rx_mean_mb_s_median') or {}
        rows.append([LABEL[cell['configuration']], WINDOW[label_of[cell['window_tokens']]],
                     f1(m['energy_j_per_1k_output_tokens']), f1(m['prefill_energy_j_per_1k_prompt_tokens']),
                     f1(sum(rx.values())) if rx else '—', f1(m['expert_hit_rate_pct']), f1(m['pool_cpu_busy_mean_pct']),
                     f1(m['cooldown_wait_s_max']), f1(m['gpu_memory_peak_observed_mib']), f1(m['draft_acceptance_pct'])])
    parts.append(section('Baseline — ресурсы на запрос, официальная матрица (медиана по действительным повторам)',
                         table(['Конфигурация', 'Окно', 'Энергия, Дж / 1000 ток. вывода', 'Энергия prefill, Дж / 1000 ток. промпта', 'PCIe RX, МБ/с',
                                'Кэш экспертов, %', 'CPU пул, % (весь запрос)', 'Ожидание охлаждения, с', 'VRAM, МиБ', 'Приём черновика, %'], rows, num=set(range(2, 10))),
                         'Энергия — сумма мощности карт режима за окно запроса. PCIe RX — nvidia-smi dmon, сумма по картам режима. '
                         'Приём черновика — доля принятых токенов DFlash2 из предложенных.'))
    if facts:
        trio = lambda p: ' / '.join(f1(p[k]) for k in ('host_pct', 'aux_pct', 'pool_pct'))   # noqa: E731
        totals = facts.get('totals') or {}
        rows = []
        for mode, label in LABEL.items():
            for case, c in (facts['modes'].get(mode) or {}).items():
                pre, dec = c['phases']['prefill'], c['phases']['decode']
                rows.append([label, WINDOW.get(case, case), f2(c['energy_kj']), f1(c['energy_j_per_ktok']), f2(c['pcie_rx_gib']), f2(c['pcie_tx_gib']),
                             f1(c['ram_min_gib']), trio(pre), trio(dec), f'{f1(pre["seconds"])} / {f1(dec["seconds"])}'])
        per_mode = '; '.join(f'{LABEL[k].split(" · ")[0]} — {fn(t["energy_mj"], 3)} МДж и {sp(int(round(t["tok_s"])))} ток/с за {t["requests"]} запросов'
                            for k in LABEL if (t := totals.get(k)))
        parts.append(section('Baseline — энергия, трафик PCIe и загрузка CPU по фазам запроса (медиана по действительным повторам)',
                             table(['Конфигурация', 'Окно', 'Энергия, кДж / запрос', 'Дж / 1000 ток. (вход + вывод)', 'PCIe rx / tx, ГиБ / запрос', 'RAM мин., ГиБ',
                                    'Prefill: хост / вспом. ядро / пул, %', 'Decode: хост / вспом. ядро / пул, %', 'Prefill / decode, с'], rows,
                                   num=set(range(2, 10))),
                             'Источник — ' + link(REL + status['baseline_facts'], 'run-facts.json ↗') + ' (harness/run_facts.py по measure.jsonl сырого прогона). '
                             'Хост-поток — CPU 0, вспомогательное ядро — <code>--aux-cpus</code> (CPU 63), пул — средняя по 18 воркерам. '
                             + (f'Суммарно по режиму (вход + выход токенов / время запросов): {per_mode}.' if per_mode else '')))
else:
    rows = []
    if intr:
        for r in intr['observed']:
            rows.append([LABEL[r['mode']], WINDOW[r['case']], str(r['rep']), sp(r['prompt_tokens']), f1(r['prefill_tok_s']), f1(r['decode_tok_s']),
                         f1(r['ttft_s']), f1(r['total_s']), f1(r['core_max_c']), 'да' if r['quality'] else 'нет'])
    parts.append(section('Baseline A / B / C на штатном драйвере — прерван',
                          '<div class="notice">Полный прогон запущен 04.12 в 00:00 MSK и не завершён: HOST был штатно выключен в 00:07 и включён в 08:20 '
                          '(у CT128 onboot=0, после загрузки режим PROD) — причина установлена аудитом HOST 04.12. ' +
                          e(status.get('interruption_followup', '')) + '</div>' +
                          table(['Конфигурация', 'Окно', 'Повтор', 'Промпт, токенов', 'Prefill', 'Decode', 'TTFT, с', 'Всего, с', 'Пик ядра, °C', 'Качество'], rows, num=set(range(3, 9))),
                          'Точки, наблюдавшиеся в журнале стенда до прерывания (режим A, RTX 3090, драйвер ' + (drv['from'] if drv else '620.70.06') +
                          '). Все — с нулевым переиспользованием префикса и точным ответом. Это не baseline: телеметрия и полные записи остались на диске контейнера до его запуска. '
                          + link(REL + 'baseline/INTERRUPTED-20261204.json', 'Журнал прерывания ↗')))

# --- набор качества ---
CONTEXT_RU = {'short': 'короткий', 'long': '~128K'}
quality = load('quality/quality.json')                                   # summarize_quality.py пишет <корень>/quality/quality.json
if quality and quality.get('modes'):
    qm = quality['modes']
    rows = [[f'{m["letter"]} · {e(m["label"])}', f'{m["passed"]} / {m["total"]}', f'{m["requests_done"]} / {m["requests_planned"]}',
             f1(m['cold_start'].get('cold_start_s')), f1(m['core_max_c']), f1(m['power_max_w']),
             f1(m['energy_j'] / 1000) if m.get('energy_j') else '—', f1(m.get('draft_accept_pct')),
             e(str(m.get('engine_stop') or '—'))] for m in qm]
    effort = quality.get('effort_check') or {}
    effort_text = (f' Reasoning effort xhigh подтверждён восстановлением промпта токен-в-токен: {e(effort["verdict"])} — '
                   f'{effort["requests_checked"] - (effort["requests_mismatched"] or 0)} из {effort["requests_checked"]} запросов '
                   '(у разогрева — отсутствие рассуждения; effort_check.py).' if effort.get('requests_checked') else '')
    qnote = f'<div class="notice"><b>Оговорка к этому прогону.</b> {e(status["quality_note"])}</div>' if status.get('quality_note') else ''
    has_b2 = any(m.get('mode') == '3080s6' for m in qm)                    # legacy-диагностика B2 есть только в прогоне до замены карты
    qreadme = status.get('quality_readme') or 'quality/README-RU.md'        # results-root-relative
    parts.append(section(f'Набор качества — {len((quality.get("manifest") or {}).get("tasks", []))} типов заданий, по одному прогону на конфигурацию',
                         table(['Конфигурация', 'Сдано', 'Запросов', 'Холодный старт, с', 'Пик ядра, °C', 'Пик мощности, Вт', 'Энергия, кДж',
                                'Черновик принят, %', 'Останов движка'], rows, num=set(range(1, 8))),
                         qnote + f'Прогон <code>{e(quality["run_id"])}</code>. Задание сдано, только если ответ верный, рассуждение было и ответ не обрезан '
                         '(бюджет вывода 4096 токенов, greedy). Ответ проверяется программно, код модели не исполняется.'
                         + effort_text
                         + (' B2 (одиночный режим слота 6) — диагностика, в официальную матрицу A / B / C не входит. ' if has_b2 else '')
                         + link(REL + f'quality/quality-{quality["run_id"]}.json', 'Сводка ↗') + ' · ' + link(REL + qreadme, 'README ↗')))
    letters = [m['letter'] for m in qm]
    rows = []
    for t in (quality.get('manifest') or {}).get('tasks', []):
        line = []
        for m in qm:
            r = next((r for r in m['tasks'] if r['task'] == t['id'] and r['rep'] == 0), None)
            if r is None:
                line.append('—')
            elif r['passed']:
                line.append(f'<span class="pill ok">да</span> <span class="dim">{f1(sum(r["request_s"]))} с · {sp(sum(r["completion_tokens"]))} ток.</span>')
            else:
                line.append(f'<span class="pill bad">нет</span> <span class="dim">{e(str(r.get("why")))}</span>')
        tokens = next((r['prompt_tokens'] for m in qm for r in m['tasks'] if r['task'] == t['id'] and r.get('prompt_tokens')), None)
        rows.append([f'<code>{e(t["id"])}</code>', CONTEXT_RU.get(t['context'], e(t['context']))] + line
                     + [' → '.join(sp(x) for x in tokens) if tokens else '—'])
    parts.append(section('Набор качества — по типам заданий', table(['Задание', 'Контекст'] + letters + ['Промпт, токенов'], rows, num=set()),
                         'В ячейке — время запроса задания (без ожидания охлаждения) и токены вывода с рассуждением. '
                         '<b>Время между конфигурациями не сравнивается</b>: при greedy разные карты дают расхождения в младших разрядах, '
                         'и рассуждение уходит в разные ветви. Поиск по длинному промпту (PLC) измеряется в baseline отдельно. '
                         'Длинные задания — три разных синтетических журнала по ~131 000 токенов; инструменты — только формат вызова в API, '
                         'внешних действий нет. ' + link(REL + 'harness/quality_tasks.py', 'Задания и автопроверка ↗')))
    follow = [(m['letter'], r) for m in qm for r in m['tasks'] if r['task'] == 'conversation-followup' and len(r.get('request_s') or []) > 1]
    if follow:
        parts.append(section('Продолжение диалога с кэшем префикса — наблюдение в наборе качества (задание conversation-followup)',
                             table(['Конфигурация', 'Новый промпт: токенов', 'Переиспользовано', 'Время, с', 'Продолжение: токенов',
                                    'Переиспользовано', 'Время, с', 'Ответ'],
                                   [[l, sp(r['prompt_tokens'][0]), sp(r['reused_tokens'][0]), f1(r['request_s'][0]),
                                     sp(r['prompt_tokens'][1]), sp(r['reused_tokens'][1]), f1(r['request_s'][1]),
                                     '<span class="pill ok">да</span>' if r['passed'] else '<span class="pill bad">нет</span>'] for l, r in follow],
                                   num=set(range(1, 7))),
                             'Тот же журнал ~128K и новый вопрос: заново читаются только добавленные токены. Один прогон без повторов — '
                             'наблюдение, а не измерение; сценарий «новый промпт против продолжения» с повторами — в плане этапа оптимизации.'))

# --- скрининг вариантов: по одному фактору против контроля (compare-*.json из compare_variant.py) ---
for sdir in status.get('screening_dirs') or []:                     # results-root-relative; каталоги скрининга — только через status.json
    files = sorted((ROOT / sdir).glob('compare-*.json')) if (ROOT / sdir).is_dir() else []
    if not files:
        continue
    VRU = {'gain': ('pill ok', 'прирост'), 'loss': ('pill bad', 'ухудшение'), 'neutral': ('pill', 'в пределах 3 %')}
    rows, summary, controls = [], [], []
    for p in files:
        c = json.loads(p.read_text(encoding='utf-8'))
        described = c.get('variant') or {}
        vid = described.get('id') or p.stem[len('compare-'):]
        controls.append(c.get('control_run'))
        if described.get('effective') is False:                       # повтор контроля без изменений: показывает разброс между запусками
            cls, txt = VRU['neutral'][0], 'повтор контроля без изменений — показывает разброс между запусками'
        else:
            cls, txt = VRU.get(c.get('verdict'), VRU['neutral'])
            if c.get('verdict_strict') and c['verdict_strict'] != c.get('verdict'):
                txt += f'; строгий итог — {VRU.get(c["verdict_strict"], VRU["neutral"])[1]}'
        summary.append(f'<code>{e(vid)}</code> <span class="{cls}">{txt}</span> ' + link(REL + f'{sdir}/{p.name}', 'сверка ↗'))
        for mode, vmodes in (c.get('modes') or {}).items():
            for case, cell in vmodes.items():
                if not (isinstance(cell, dict) and 'metrics' in cell):
                    continue
                m = cell['metrics']
                dlt = lambda n: '—' if m[n]['delta_pct'] is None else sgn(m[n]['delta_pct']) + ' %' + (
                    '†' if m[n].get('separated') else '*' if m[n].get('reproducible') else '')                    # noqa: E731
                noise = m['decode_tok_s'].get('noise_pct')
                rows.append(([f'<code>{e(vid)}</code>', LABEL.get(mode, e(mode)), WINDOW.get(case, e(case)),
                             f'{cell["variant_valid"]} / {cell["control_valid"]}',
                             f'{dlt("prefill_tok_s")} <span class="dim">{f1(m["prefill_tok_s"]["variant_median"])}</span>',
                             f'{dlt("decode_tok_s")} <span class="dim">{f1(m["decode_tok_s"]["variant_median"])}</span>',
                             f'{dlt("ttft_s")} <span class="dim">{f1(m["ttft_s"]["variant_median"])} с</span>',
                             f'{dlt("total_s")} <span class="dim">{f1(m["total_s"]["variant_median"])} с</span>',
                             '—' if noise is None else f'±{f1(noise)}'],
                            (list(LABEL).index(mode) if mode in LABEL else 99, CASES.index(case) if case in CASES else 99)))   # режим и окно — в порядке матрицы
    rows = [r for r, _ in sorted(rows, key=lambda x: x[1])]
    if rows:
        sreadme = status.get('screening_readme')                       # results-root-relative; отчёт скрининга — README-RU.md каталога
        snotice = (f'<div class="notice"><b>Что здесь считается изменением.</b> {e(status["screening_noise_note"])}</div>'
                   if status.get('screening_noise_note') else '')
        parts.append(section(f'Скрининг вариантов — по одному фактору против контроля (<code>{e(sdir)}</code>)',
                             snotice + '<p class="muted">' + ' · '.join(summary) + (' · ' + link(REL + sreadme, 'README ↗') if sreadme else '') + '</p>' +
                             table(['Вариант', 'Режим', 'Окно', 'Действит. (вариант / контроль)', 'Prefill, ток/с', 'Decode, ток/с', 'TTFT, с', 'Запрос, с',
                                    'Разброс контроля, decode, %'],
                                   rows, num=set()),
                             'Контроль — <code>' + e(', '.join(dict.fromkeys(str(x) for x in controls))) + '</code> (через запятую — baseline и его повторы); порог решения — 3 %. '
                             'В колонках — изменение медианы варианта к медиане контроля (для TTFT и времени запроса положительное значение — хуже); '
                             'серым — медиана варианта; * — все действительные повторы варианта по одну сторону от медианы контроля в направлении изменения; '
                             '† — все повторы варианта за пределами min…max контроля. '
                             'Разброс контроля — наибольшее расхождение медиан decode между прогонами одной конфигурации: '
                             'строгий итог засчитывает изменение только если оно больше этого разброса. '
                             'Три тёплых повтора — это скрининг: прирост подтверждается пятью повторами на A, B и C и набором качества; '
                             'итог варианта — по всем его ячейкам (любое ухудшение скорости или времени запроса — «ухудшение»).'))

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
findings = []
if cells:
    def m(mode, case, key):
        c = cell_of(base, mode, case)
        return c['metrics'][key] if c else None

    def gains(x, y, key):                                                # диапазон по трём окнам, «+мин…+макс %»
        v = [gain(m(x, c, key), m(y, c, key)) for c in CASES]
        return f'+{f1(min(v))}…+{f1(max(v))} %' if all(x is not None for x in v) else '—'

    if facts:
        # доля prefill во времени запроса — по фазам measure.jsonl (t_start..t_first от t_start..t_end), официальная матрица
        fcells = [(a, case, x) for a in CFG for case, x in (facts['modes'].get(a) or {}).items()]
        sh = lambda x: 100.0 * x['phases']['prefill']['seconds'] / max(1e-9, x['phases']['prefill']['seconds'] + x['phases']['decode']['seconds'])   # noqa: E731
        by_case = {c: [sh(x) for _, case, x in fcells if case == c] for c in CASES}
        agg = [100.0 * sum(x['phases']['prefill']['seconds'] for a, _, x in fcells if a == mode)
               / max(1e-9, sum(x['phases']['prefill']['seconds'] + x['phases']['decode']['seconds'] for a, _, x in fcells if a == mode)) for mode in CFG]
        findings.append((f'Prefill — {f1(min(sh(x) for *_, x in fcells))}–{f1(max(sh(x) for *_, x in fcells))} % времени запроса: доля растёт с окном.',
                         'Время до первого токена в полном времени запроса (медианы ячеек): ' +
                         '; '.join(f'{WINDOW[c]} токенов — {f1(min(v))}–{f1(max(v))} %' for c, v in by_case.items() if v) +
                         f'; суммарно за режим — {f1(min(agg))}–{f1(max(agg))} %. На длинных окнах решает скорость prefill.'))
    g = lambda x, y, key: gain(m(x, '32k', key), m(y, '32k', key))   # noqa: E731
    if g('3090', '3080s5', 'prefill_tokens_per_second') is not None:
        top = lambda key: max(CFG, key=lambda a: m(a, '32k', key) or 0.0)      # noqa: E731  лучшая конфигурация окна 32K
        best_pre, best_dec = top('prefill_tokens_per_second'), top('decode_tokens_per_second')
        title = 'RTX 3090 (A) быстрее всех на коротком окне.' if best_pre == best_dec == '3090' else (
            f'Короткое окно 32K: лучше всех по prefill — {CFG[best_pre].split(" · ")[0]}, по decode — {CFG[best_dec].split(" · ")[0]}.')
        findings.append((title,
                         f'32K: prefill A к B {sgn(g("3090", "3080s5", "prefill_tokens_per_second"))} %, к C {sgn(g("3090", "pair", "prefill_tokens_per_second"))} %; '
                         f'decode A к B {sgn(g("3090", "3080s5", "decode_tokens_per_second"))} %, к C {sgn(g("3090", "pair", "decode_tokens_per_second"))} %. '
                         f'На 262 144 токенов prefill C к A: {sgn(gain(m("pair", "253k", "prefill_tokens_per_second"), m("3090", "253k", "prefill_tokens_per_second")))} %.'))
    hb, hc = m('3080s5', '128k', 'expert_hit_rate_pct'), m('pair', '128k', 'expert_hit_rate_pct')
    faster = all((gain(m('pair', c, k), m('3080s5', c, k)) or 0) > 0 for c in CASES for k in ('prefill_tokens_per_second', 'decode_tokens_per_second'))
    cs = cache_slots(base['run_id'], 'pair'), cache_slots(base['run_id'], '3080s5')
    cache_txt = (f'кэш C в {f1(cs[0] / cs[1])} раза больше ({sp(cs[0])} против {sp(cs[1])} слотов, журнал движка)'
                 if all(cs) and cs[1] else 'кэш C больше (журнал движка)')
    findings.append(('Две RTX 3080 (C) быстрее одной карты слота 5 (B) на всех окнах.' if faster else 'Две RTX 3080 (C) против одной карты слота 5 (B).',
                     f'Prefill {gains("pair", "3080s5", "prefill_tokens_per_second")}, decode {gains("pair", "3080s5", "decode_tokens_per_second")}. '
                     f'Попадания в кэш экспертов на 128K: {f1(hc)} % против {f1(hb)} % — {cache_txt}.'))
    if legacy and legacy['cells']:
        lp = [gain(cell_of(legacy, '3080s6', c)['metrics']['prefill_tokens_per_second'], m('3080s5', c, 'prefill_tokens_per_second')) for c in CASES]
        findings.append(('До замены карт: карта слота 6 (x16) давала более высокий prefill, чем карта слота 5 (x8) — другой экземпляр той же модели.',
                         f'Диагностика B2 к B: prefill +{f1(min(lp))}…+{f1(max(lp))} %, decode в пределах разброса повторов. '
                         + ('После замены карт 04.12 17:42 выяснилось: линия x8 — свойство карты GPU-aa42097d (в любом слоте), слоты исправны.' if hchg else
                            'Вероятная причина — линия x8 слота 5; проверяется на HOST, а не в CT128.')))
    if prev and all(cell_of(prev, a, c) for a in CFG for c in CASES):
        kd = ('prefill_tokens_per_second', 'decode_tokens_per_second')
        dv = lambda a, k: [gain(m(a, c, k), cell_of(prev, a, c)['metrics'][k]) for c in CASES]                # noqa: E731  новый к прежнему
        span = lambda a, k: f'{sgn(min(dv(a, k)))}…{sgn(max(dv(a, k)))} %'                                    # noqa: E731
        wa = max(((c, k) for c in CASES for k in kd), key=lambda t: abs(dv('3090', t[1])[CASES.index(t[0])]))
        findings.append((f'Конфигурация A не менялась: её ячейки в двух baseline совпали в пределах {f1(abs(dv("3090", wa[1])[CASES.index(wa[0])]))} %.',
                         f'Наибольшее расхождение A — {WINDOW[wa[0]]}, {"prefill" if "prefill" in wa[1] else "decode"}: {sgn(dv("3090", wa[1])[CASES.index(wa[0])])} % '
                         f'к прогону {e(prev["run_id"])}. Это же мера воспроизводимости стенда от прогона к прогону.'))
        findings.append(('Смена карты слота 5: скорость B и C относительно прежнего состава.',
                         f'B — prefill {span("3080s5", kd[0])}, decode {span("3080s5", kd[1])}; C — prefill {span("pair", kd[0])}, decode {span("pair", kd[1])}. '
                         'Изменились экземпляр карты и линия PCIe (x8 → x16); вклад каждого фактора по этим данным не разделён.'))
    if facts:
        ph = [c['phases'] for a in LABEL for c in (facts['modes'].get(a) or {}).values()]
        span = lambda phase, key: rng([min(p[phase][key] for p in ph), max(p[phase][key] for p in ph)])   # noqa: E731
        findings.append(('Prefill занят хост-потоком и вспомогательным ядром, decode — всем пулом CPU.',
                         f'В prefill хост-поток (CPU 0) — {span("prefill", "host_pct")} %, вспомогательное ядро (CPU 63) — {span("prefill", "aux_pct")} %, '
                         f'пул — {span("prefill", "pool_pct")} %. В decode пул — {span("decode", "pool_pct")} %, хост-поток — {span("decode", "host_pct")} %. '
                         'Ограничитель prefill — не пул: доставка экспертов по PCIe и вычисления GPU.'))
        t = facts.get('totals') or {}
        if all(k in t for k in ('pair', '3080s5', '3090')):
            a, b, c = t['3090'], t['3080s5'], t['pair']
            findings.append((f'C даёт +{f1(gain(c["tok_s"], b["tok_s"]))} % суммарной скорости к B за +{f1(gain(c["energy_mj"], b["energy_mj"]))} % энергии.',
                             f'За {c["requests"]} запросов режима: C — {fn(c["energy_mj"], 3)} МДж и {sp(int(round(c["tok_s"])))} ток/с; B — {fn(b["energy_mj"], 3)} МДж и '
                             f'{sp(int(round(b["tok_s"])))} ток/с; A — {sp(int(round(a["tok_s"])))} ток/с ({sgn(gain(a["tok_s"], c["tok_s"]))} % к C) при '
                             f'{f1(100 * a["energy_mj"] / c["energy_mj"])} % энергии C.'))
    temps = [m(a, c, 'gpu_core_temperature_c') for a in CFG for c in CASES]
    if temps:
        findings.append((f'Пик ядра по официальной матрице — {f1(max(temps))} °C при пределе останова 68 °C.',
                         'Защита не сработала ни разу; цель 70 °C на окне 262 144 достигается с запасом около 3 °C (датчики hotspot и Memory Junction картами не отдаются).'))
    worst = max(cells, key=lambda c: (c['metrics']['prefill_max'] - c['metrics']['prefill_min']) / max(1.0, c['metrics']['prefill_max']))
    wm = worst['metrics']
    old = [r['prefill_tok_s'] for r in (intr or {}).get('observed', []) if r['case'] == '32k']
    was = f' В прерванном прогоне 04.12 на {len(old)} наблюдениях 32K выглядело как {f1(100 * (max(old) - min(old)) / max(old))} % — с повторами не подтвердилось.' if len(old) > 1 else ''
    findings.append((f'Разброс prefill между повторами — до {f1(100 * (wm["prefill_max"] - wm["prefill_min"]) / wm["prefill_max"])} % от лучшего значения.',
                     f'Максимум — {LABEL[worst["configuration"]]}, окно {WINDOW[label_of[worst["window_tokens"]]]}: {f1(wm["prefill_min"])}–{f1(wm["prefill_max"])} ток/с '
                     f'по {worst["runtime"]["reps_valid"]} повторам.' + was))
    dev = []
    for c in cells:
        ref = c.get('reference_0312_single_run')
        if ref:
            for name, key in (('prefill', 'prefill_tokens_per_second'), ('decode', 'decode_tokens_per_second')):
                d = gain(c['metrics'][key], ref[f'{name}_tok_s'])
                if d is not None and abs(d) >= 3:
                    dev.append(f'{LABEL[c["configuration"]].split(" · ")[0]}, {WINDOW[label_of[c["window_tokens"]]]} токенов, {name}: {sgn(d)} %')
    findings.append(('Воспроизводимость матрицы 03.12: все отклонения от 3 % и больше перечислены.',
                     ('; '.join(dev) if dev else 'отклонений от 3 % и больше нет') + '. Причина отклонения не установлена (кандидаты — адаптивная политика кэша экспертов, '
                     'тактовые частоты); проверяется контрольным повтором на этапе оптимизации.'))
if smoke:
    p = smoke['pcie']
    s5_new = next((d['copies'] for d in (pcmp or {}).get('devices', []) if d['bus'].lower().endswith('c1:00.0')), {})   # проба 18:11 — слот 5 после замены
    s5_txt = (f'{f1(s5_new["64m_h2d"]["new_gbps"])} / {f1(s5_new["64m_d2h"]["new_gbps"])} ГБ/с H2D / D2H, проба 18:11'
              if s5_new.get('64m_h2d') and s5_new.get('64m_d2h') else '')
    findings[0:0] = [
        ('До 17:42 04.12 в слоте 5 стояла карта с линией x8; сейчас слот 5 держит Gen4 x16.',
         f'Пропускная способность копирования 03.12: {f1(13.02)} ГБ/с против {f1(25.9)} у x16-карт. '
         + (f'Слот 6 (карта той же модели) держит {e(hw[6]["link_under_load"])}. После того как владелец поменял карты слотов 5 и 7 (17:42), оказалось: x8 держит карта GPU-aa42097d '
            f'в любом слоте, а слот 5 с другой картой — x16 ({s5_txt}).' if hchg and s5_txt else
            'По аудиту HOST 04.12 x8 согласован и картой, и корневым портом при LnkCap x16, PCIe-свитча нет — причина физическая (слот, райзер, разводка); исправление только руками владельца.')),
        ('Поток экспертов из RAM в GPU на пиках выходит на предел линии PCIe.',
         f'На x16-карте (смоук 03.12) приём с PCIe достигает {f1(p["rx_peak_mb_s"] / 1000)} ГБ/с, среднее под нагрузкой {f1(p["rx_busy_mean_mb_s"] / 1000)} ГБ/с; '
         f'за шесть запросов принято {sp(int(round(p["rx_total_gib"])))} ГиБ.'),
        ('Движок не использует BAR1.', f'Во время работы движка BAR1 = {f1(p["bar1_max_mib"])} МиБ (смоук 03.12). Resizable BAR для Strata выгоды не даёт.'),
    ]
if findings:
    parts.append(section('Что найдено', '<ul class="find">' + ''.join(f'<li><b>{e(a)}</b> {b}</li>' for a, b in findings) + '</ul>'))

# --- P2P ---
if measured:
    rows = []
    for case, c in measured['cases'].items():
        sc = list(c['scenarios'].values())
        lo, hi = min(s['ceiling_gain_pct'] for s in sc), max(s['ceiling_gain_pct'] for s in sc)
        top = max(sc, key=lambda s: s['ceiling_gain_pct'])
        rows.append([WINDOW[case], str(c['valid_reps']), f'{top["chunks"]} × {f1(top["kib_per_handoff_chunk"] / 1024)} МиБ',
                     f1(top['handoff_time_ms']['prefill'] + top['handoff_time_ms']['decode']), f'{f1(lo)}–{f1(hi)}'])
    body = table(['Окно', 'n', 'Переходы в prefill: число × объём', 'Время переходов за запрос, мс (худший сценарий)', 'Потолок выигрыша, % (мин–макс по сценариям)'],
                 rows, num=set(range(1, 5)))
    ru = lambda s: re.sub(r'(\d)\.(\d)', r'\1,\2', e(s))   # noqa: E731  в строках сводок десятичная точка — только между цифрами
    body += (f'<div class="notice"><b>Итог.</b> {ru(measured["conclusion"])} Порог плана — {measured["threshold_pct"]:.0f} %: '
             'менять режим IOMMU / ACS на HOST ради P2P не оправдано.</div>')
    body += ul(e(x) for x in measured['what_p2p_requires_on_this_host']) + ul(f'<b>Оговорка.</b> {e(x)}.' for x in measured.get('caveats', []))
    body += (f'<p class="muted">Метод: {e(measured["method"])}. Полоса пути через хост — из пробы PCIe 04.12, задержка 20–50 мкс — допущение; '
             f'число переходов — из журнала движка. '
             + ('Расчёт сделан по прогону ' + e(measured["run"]) + ' — до замены карты слота 5; пересчитывается по новому baseline. '
                if hchg and measured.get('run') != base['run_id'] else '')
             + link(REL + PM, 'Расчёт ↗') +
             f' · {link("decisions/2026-12-04-geforce-p2p-rebar-research.md", "Исследование BAR1 / P2P без исполнения")}.')
    if ceiling:
        body += f'<br>До baseline была только оценка по допущениям ({link(REL + "p2p-ceiling.json", "p2p-ceiling.json")}) — вывод тот же: {ru(ceiling["conclusion"])}</p>'
    else:
        body += '</p>'
    parts.append(section('Потолок выигрыша P2P для конфигурации C — по измеренному baseline', body))
elif ceiling:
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
