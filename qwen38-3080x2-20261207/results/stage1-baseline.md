# Stage 1 — Чистый baseline · Qwen3.8-Flash-Next на 2× RTX 3080 (CT128)

- **Дата:** 2026-12-07 (MSK)
- **Движок:** QEngine **1.7.4**, commit `3fe0a6b`, build CUDA 13.5, sm_86.
- **Модель:** `bpx03/Qwen3.8-Flash-Next-QEngine` rev **1.3.4.1** (HF commit `c002201804c49f746e5b21484c60bf4bfffcfb67`).

## 1. Конфигурация под тестом (baseline)

| параметр | значение | источник |
|---|---|---|
| `FLASH_PAR` | `auto` → выбран **tp** | старт-лог: «auto: no peer access, but TP not beaten by the margin over the mix» |
| KV-cache | **FP8 (E4M3), в VRAM** (`FLASH_KV_BITS=8` default, `kv_cache: vram`) | `/v1/models`, docs |
| Speculative decoding | **MTP + Lookup** (вкл. по умолчанию), n-gram INT8 51.8 GB pinned | старт-лог, `[stats] SpecDecoding` |
| `FLASH_MAX_SEQS` | **1** | `/v1/models` `max_num_seqs:1` |
| Expert Cache | **stock** (host-backed: ~38.1 GB experts в RAM, 23822/23892 из 61440 групп на устройстве) | старт-лог `[flash] expert budget` |
| Контекст | **262144** (обслуживается реально) | `context: requested 262144, KV pool 262144, served 262144` |
| GEMM autotuning | workspace зарезервирован при загрузке (26 MB/карту); персистентной tune-таблицы по умолчанию нет (калибровка in-memory/lazy per-shape) | engine-лог, поиск по кэшу |

Сервер: `s0-s1-baseline`, PID 1020, port 8080, monitoring `:9393`. Загрузка модели ~88 с.

## 2. Методология

- **Лестница контекста:** 8K / 32K / 64K / 128K / 192K / 255K токенов (точно по токенизатору Qwen; 255K = 261199 prompt_tok ≈ верх пула 262144).
- **≥3 повтора** на размер (`--repeats 3`).
- **Greedy** (`temperature 0.0`) для воспроизводимости скорости.
- **`--nonce`:** уникальный префикс на каждый повтор → сервер не переиспользует кэшированный префикс → **полный cold prefill** на каждый замер (иначе повторы 2–3 мерили бы hit кэша, а не prefill).
- **`max_tokens 256`:** модель думает (~190 thinking-токенов) + короткий ответ; обрывается по лимиту. Одинаково для всех конфигов → сравнение корректно.
- **Исправление замера decode (важно):** QEngine стримит thinking-токены как `delta.reasoning_content`, ответ — как `delta.content`. Прежняя версия bench считала только `content`, поэтому `decode_span` мерил только ответ, а `completion_tokens` включал thinking → `decode_tok_s` завышался в ~6–8 раз (1000+). Исправлено: окно генерации покрыто **любым** токеном (reasoning+content), `decode_tok_s = (completion_tokens-1)/span`. Проверка: bench 170.89 ≈ server 171.5 tok/s (eval time).
- **Бенчмарк:** `scripts/bench-qe.py` (stdlib, SSE-стрим, `usage` из стрима). Лестница: `scripts/run-ladder.sh` / `run-s1.sh`.

## 3. Результаты baseline (среднее из 3 повторов)

| ctx | prompt_tok | completion_tok | TTFT s | answer_TTFT s | prefill tok/s | decode tok/s | total s |
|---|---:|---:|---:|---:|---:|---:|---:|
| 8k | 8267 | 203 | 2.25 | 3.26 | 3671 | 173.6 | 3.42 |
| 32k | 32846 | 203 | 8.27 | 9.38 | 3972 | 158.0 | 9.55 |
| 64k | 65614 | 203 | 16.45 | 17.55 | **3988** | 160.2 | 17.72 |
| 128k | 131151 | 203 | 33.67 | 34.85 | 3895 | 149.0 | 35.03 |
| 192k | 196686 | 203 | 69.03 | 70.35 | **2849** ↓ | 132.0 | 70.56 |
| 255k | 261199 | 203 | 94.31 | 95.78 | **2770** ↓ | 118.5 | 96.02 |

Сырые данные: `results/s1-base.jsonl` (18 записей). Телеметрия: `results/s1-telemetry-clean.csv`.

**Server-side сверка** (`/api/stats`, ground-truth движка, совпадает с bench): 32k prefill 4031 / decode 157.8; 64k 4046 / 159.8; 128k 3970 / 148.1; 192k 2889 / 131.0 tok/s.

> **Поздняя поправка (Stage 4, §5):** decode-уровни этого отчёта (173.6 на 8k и др.) измерены на **полностью прогретом сервере** (server.log содержит два прогона ladder; финальный — после построения всех decode-shape graphs). Свежий сервер после 2-3 репитов одного размера даёт плато ~125-130 tok/s на 8k (s4c-seqs1: server 130.26/126.05 ≈ bench 129.7/125.5). Bench и server-side согласуются в обоих режимах; сравнения decode между Stage 1 и поздними стадиями должны контролировать warmup-протокол. Prefill-цифры от warmup не зависят.

## 4. Ключевые наблюдения baseline

1. **Prefill пик на 64K (3988 tok/s), деградация на 192K/255K (2849/2770).** Механизм (из логов + docs): `FLASH_PFB_BIG` (default 8192 на 2 карты) использует строки, отображённые на KV-tails, **только пока in-use KV в первых 75% пула (~196K токенов)**; выше — откат к 4096-строчным батчам. Подтверждено сервером: «prefill batches of 4608 rows instead of 8704: the KV rows in use (pool position 198656) reach the big-batch tails». → **Мишень Stage 3** (`FLASH_PFB_BIG` 4096/8192/16384, `FLASH_PFB_ALIAS`) и **Stage 4** (`FLASH_CTX_FIT`).
2. **Decode монотонно падает с контекстом: 173.6 (8K) → 118.5 tok/s (255K).** Причина — рост KV-внимания на каждый decode-шаг при длинном контексте (12 sparse-attention слоёв). Это фундаментальная характеристика, не дефект.
3. **TTFT ~линеен до 128K** (~0.26 s/1K токенов), **супер-линеен на 192K/255K** (0.35 s/1K) из-за п.1.
4. **answer_TTFT = TTFT + ~1.0–1.5 с** — это время thinking (~190 токенов до ответа). Для speed-бентчмарков thinking включён (дефолт модели), но отдельно мерится `answer_ttft_s`.
5. **Speculative decoding (MTP+Lookup) активен:** mean acceptance length 2.79–4.30, acceptance rate 49–66% (lookup часто выше на repetitive reasoning-тексте: 103/128). Decode-скорость (118–174 tok/s) — **с учётом спекуляции** (stock-конфиг). → Деталь в Stage 7.

## 5. Power / Temp под нагрузкой (безопасность)

Из чистой телеметрии (фазы 192K/255K, самые горячие) + spot-замеров:

| Метрика | Пик | Лимит (ТЗ) | Статус |
|---|---|---|---|
| Power GPU0 | **289 Вт** | 320 Вт | ✅ запас 31 Вт |
| Power GPU1 | **287 Вт** | 320 Вт | ✅ |
| Temp GPU0 | **58.6 °C** | 68 °C (stop) / 70 °C (limit) | ✅ запас ~9 °C |
| Temp GPU1 | **53.8 °C** | 68 °C | ✅ |
| Util | 100 % | — | prefill/decode насыщают карты |

- Spot-кривая temp по размерам: 8K 32.7 °C → 64K 48 °C → 128K 52 °C → 192K/255K 57–58.6 °C.
- **Temпературный лимит 68 °C ни разу не превышен** (финал 49.6 °C). Примечание постфактум: watchdog с порогом 66 °C не срабатывал также из-за бага float-сравнения в bash (исправлен 07.12; для Stage 1 это неважно — пик 58.6 °C был ниже и порога, и лимита ТЗ). Power Limit 320 Вт не превышен.
- Полупассивное охлаждение держит ~58 °C при 289 Вт — запас до 68 °C есть, но на 255K близок к плато; при Stage 11 (60 мин) temp-контроль обязателен.

## 6. Вывод

Чистый baseline зафиксирован: **tp-режим, KV FP8 в VRAM, MTP+Lookup, FLASH_MAX_SEQS=1, stock Expert Cache, ctx 262144**. Производительность детерминирована (повторы стабильны: prefill ±2%, decode ±5%). Две точки роста для дальших этапов:
- **Prefill-деградация на ≥192K** (KV-пул >75% → сжатие батчей) → Stage 3/4.
- **Decode-спад с контекстом** (173→118 tok/s) → фундаментально, но спекуляция (Stage 7) и comm-путь (Stage 8) могут сгладить.

Этот baseline — референс для сравнения Stage 2 (TP2/PP2/Auto) и всех последующих оптимизаций. Улучшения в пределах шума (prefill ±2%, decode ±5%) не считаются доказанным ускорением.

---
*Артефакты: `results/s1-base.jsonl`, `results/s1-telemetry-clean.csv`, серверный лог CT128`/root/qe-lab/s0-s1-baseline/server.log`. Скрипты: `scripts/bench-qe.py`, `run-ladder.sh`, `analyze-s1.py`.*