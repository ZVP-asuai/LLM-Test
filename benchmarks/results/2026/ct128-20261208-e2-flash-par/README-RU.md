# E2 — FLASH_PAR=pp против tp на сервере Qwen3.8 (CT128): измерено 08.12.2026

Опыт E2 плана закрытия (`HERMES-SUP/tools/ct128-closeout-plan.md`, раздел 4B): сравнить `FLASH_PAR=pp` (pipeline-параллелизм) с текущим профилем (tp, авто-выбор на двух картах) на работающем сервере Qwen3.8-Flash-Next. Выполнено 08.12 16:36–16:59 MSK (после E1, стенд освобождён).

## 1. Итог (вердикт)

**`FLASH_PAR=pp` на 2 × RTX 3080 проигрывает tp — сохранить tp (текущий профиль).** Измерено честно, три критерия:

1. **Побитовое равенство выхода при temp 0 — НЕ выполнено**: все 4 пробы (математика, логика, код, needle) дают DIFF по content и reasoning (finish совпадает — stop). Ожидание плана «выход побитово равен текущему профилю» не подтвердилось.
2. **Скорость — pp медленнее**: wall-время проб +32,8 % … +421,5 % (needle 5,17 с → 26,96 с). Собственная модель движка при старте pp-сервера подтвердила: decode 120 ток/с (pp) против 195 ток/с (tp), prefill 2,21 с против 2,24 с (паритет).
3. **Функциональность — pp отключает speculate-черновики**: лог старта `FLASH_PAR=pp: lookup drafts off (not supported by the pipeline stages)` — спекулятивное декодирование (дающее +53…60 % decode по линии Qwen3.8) в pp-режиме не работает.

Дополнительно: pp стартовал исправно (3 мин загрузка, API поднялся), режим применён (`parallel mode: pp (forced by FLASH_PAR=pp)`, 2 карты, peer access нет) — то есть это не сбой запуска, а измеренное худшее свойство режима для пары карт без P2P.

**Откат выполнен штатно** (убрать переменную = вернуться к текущему профилю): baseline-сервер перезапущен без `FLASH_PAR` в 16:59:24, API отвечает, PL 260 Вт, VRAM ~19,8 ГБ/карта, logtee (ротатор логов) поднят. Стенд в состоянии «до опытов».

## 2. Методика

- Сервер: QEngine 1.7.4 + PR #56 (`/root/models-dl/QEngine-pr56`), Qwen3.8-Flash-Next, 2 × RTX 3080, ctx 262144, `--vision 1`, API 127.0.0.1:8080, PL 260 Вт.
- Базовый профиль (tp): `QE_DEVICES=0,1 FLASH_KV=vram FLASH_KV_BITS=8 FLASH_MAX_SEQS=1 FLASH_NGRAM=q6 FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192 FLASH_BOX_REPORT=1` — точно как рабочий сервер до опытов.
- Пробы (temp 0, stream false): 4 запроса — `q_reason_math` (4096), `q_reason_logic` (4096), `q_code_python` (4096), `q_needle_context` (2048); каждый прогон записывает content + reasoning + finish + wall-время в jsonl.
- Порядок: tp-пробы (16:38–16:39) → стоп → сервер с `FLASH_PAR=pp` (16:52–16:55) → pp-пробы (16:56) → побитовая сверка по content/reasoning/finish → откат на baseline (16:59).
- Честная оговорка: первый скрипт (`run-e2-full.sh`, в `raw/`) содержал ошибку bash (развёртывание `${1}` не становится присваиванием env — `FLASH_PAR=pp: command not found`), pp-сервер не стартовал, скрипт сам откатился на baseline (16:52:10). Исправленный шаг (`run-e2-pp.sh`, через `env`) выполнен отдельно; tp-пробы первого скрипта действительны и использованы как baseline. Обе версии скриптов и логи сохранены — запись без правок.

## 3. Данные проб

| Проба | tp, с | pp, с | Δ wall | content | reasoning | finish |
|---|---:|---:|---:|---|---|---|
| math | 2,82 | 4,07 | +44,3 % | DIFF | DIFF | stop/stop |
| logic | 4,72 | 6,27 | +32,8 % | DIFF | DIFF | stop/stop |
| code | 7,20 | 13,26 | +84,2 % | DIFF | DIFF | stop/stop |
| needle | 5,17 | 26,96 | +421,5 % | DIFF | DIFF | stop/stop |

Полные ответы — `raw/e2-tp.jsonl`, `raw/e2-pp.jsonl`; сводка сверки — `raw/e2-compare.txt`; строки лога pp-сервера о режиме — `raw/e2-pp-mode-lines.txt`.

## 4. Файлы

- `raw/run-e2-full.sh` — первый скрипт (с ошибкой env-развёртывания; сохранён как есть), `raw/run-e2-pp.sh` — исправленный pp-шаг, `raw/e2-probes.py` — пробы, `raw/e2-restore.sh` — возврат Qwen3.8.
- `raw/e2-console.log`, `raw/e2pp-console.log`, `raw/logs-e2-tp.log`, `raw/logs-e2-pp.log` — консоли и логи проб.
- `raw/e2-tp.jsonl`, `raw/e2-pp.jsonl`, `raw/e2-compare.txt` — данные и сверка.
- `raw/battery-summary-retry.json` — сводка батареи E1 (попутно, это данные E1).

Связанные документы: [итоговый документ закрытия](../../../../docs/plans/2026-12-08-project-closeout-RU.md) (раздел 7), [E1 — Qwen4 на 2×3080](../ct128-20261208-e1-qwen4-3080x2/README-RU.md).