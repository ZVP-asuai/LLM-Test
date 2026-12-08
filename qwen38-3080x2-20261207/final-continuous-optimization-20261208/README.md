# Финальная непрерывная оптимизация QEngine (MASTER TASK 20261208)

Дата: 2026-12-08. Ветка `qwen38-qengine-3080x2-20261207`. Железо: 2× RTX 3080 20 GB (CT128).
Предыдущий этап (все параметры верифицированы): `../final-opt-20261208/` (commit b8fe0f2).

## Задача

Максимальная производительность Qwen3.8-Flash-Next при непрерывной круглосуточной работе БЕЗ искусственных
пауз охлаждения; PL-лестница 280→200 Вт как финальный эксперимент относительно эталона (критерий 97%);
температурная политика: ≤65 предпочтительно / 65-67 допустимо / 68 предупреждение / 70 жёсткий предел.

## Итог

- **Оптимальный PL: 260 Вт** (минимальный passing критерия 97%: rPref 0.979, rDec 1.011, rTTFT 1.003,
  thermal-throttling 0, tok/J +3.2% vs 280 Вт).
- **Continuous-soak 40 мин (worst-case, без пауз): все критерии §7 PASS** — 70/70 запросов штатно, 0 ошибок,
  равновесие GPU0 ~67.8°C / GPU1 ~63.4°C с 12-й минуты, тренд последних 10 мин -0.03°C/min, t°max 69.1 < 70.
- **Качество: 9/9 PASS + 2 subjective** (идентично эталону 280 Вт — PL не влияет на вычисления).
- Все параметры конфигурации — без изменений от эталона (новых ручек не найдено: пер-GPU бюджет экспертов
  отсутствует, vision VRAM уже минимальна при QE_VISION_STREAM=1).
- Миграция в CT130 не выполнялась (по указанию задачи); CT131/CT132 не тронуты.

## Состав каталога

- `report.md` — итоговый отчёт (§12 задачи, пункты 1-11 + дополнительные находки).
- `scripts/` — скрипты этапа: pl-ladder.sh (host, PL-лестница), pl-phase.sh/pl-warmup.sh (пробы уровня),
  soak-cont.sh (continuous-soak, warn68-режим), telemon2-start.sh (телеметрия 2 с + STOP68/70),
  ladder-analyze.py, soak-cont-analyze.py, plot-temp.py.
- `data/ladder/` — PL-лестница v1 (transient-данные) и v2 (steady-state): probes*.jsonl, phases*.log,
  host-log*.txt, telemetry2.csv, throttle-counters*.csv, analysis-ladder-v2.txt,
  графики ladder-v2-telemetry.png и soak-run2-telemetry.png.
- `data/soak-cont/` — continuous-soak run1 (30 мин, тренд +0.2 — равновесие не достигнуто) и run2
  (40 мин, PASS): probes*.jsonl, soak*.log, analysis-run1/2.txt, sysmon*.log, throttle*.csv.
- `data/soak60-partial/` — частичные данные старого soak60 (cooldown-методика, superseded по MASTER TASK §3;
  в зачёт не идут) + серверный лог сеанса qe-server60.log.
- `data/quality-pl260/` — quality battery на PL 260: summary.json, тексты, reasoning, vision_test.png.

## Ключевые числа (steady-state, ladder v2)

| PL | pref8k | pref255k | decLG | rPref | rTTFT | t1max | tok/J | вердикт |
|---|---|---|---|---|---|---|---|---|
| 260 | 3533.8 | 3644.4 | 91.6 | 0.979 | 1.003 | 58.3 | 6.49 | PASS (оптимум) |
| 270 | 3539.8 | 3644.1 | 102.7 | 0.993 | 1.002 | 59.4 | 6.36 | PASS |
| 280 | 3523.1 | 3676.9 | 90.6 | — | — | 58.4 | 6.29 | PASS (baseline) |
| 250 | 3164.3 | 3623.8 | 91.6 | 0.961 | 1.067 | 57.1 | 6.57 | FAIL |
| 200 | 3149.0 | 3375.5 | 96.2 | 0.916 | 1.108 | 51.5 | 7.88 | FAIL |

Полная таблица — `report.md` §2 и `data/ladder/analysis-ladder-v2.txt`.