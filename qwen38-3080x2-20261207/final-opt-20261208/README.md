# Финальная оптимизация QEngine на 2× RTX 3080 (2026-12-08)

Каталог этапа по финальному ТЗ (только QEngine; Strata полностью исключена).
Ветка `qwen38-qengine-3080x2-20261207`, remote ZVP-asuai/LLM-Test.
Сборка: QEngine **1.7.4** (commit `3fe0a6b`) + PR #56 (q6 n-gram) + own-tails (`FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192`).
Модель: Qwen3.8-Flash-Next-QEngine rev 1.3.4.1 (129 GB), KV8 в VRAM, ctx 262144.
Хост: CT128 (лаборатория), 2× RTX 3080 20 GB; CT130/CT131/CT132 не тронуты.

## Отчёты по этапам

| Этап | Файл | Итог |
|---|---|---|
| 1. Power Limit | `etap1-power-limit.md` | **Оптимальный PL = 280 Вт**: производительность ≡ 300/320 Вт (±1.5% prefill, decode в шуме), tok/J +5-15%, t°max 61.2 vs 65.0 °C |
| 2. Expert Cache | `etap2-expert-cache.md` | Дефолты оптимальны для single-conversation (fast-scan включён, reclaim/lend неактивны); единственный рычаг (resident experts через KV4) проверен и отклонён |
| 3. CUDA | `etap3-cuda.md` | ncu недоступен в CT128; Stage 9 (identical config): bottleneck не найден (топ kernel 9.6%, residency 94%) → патчи не оправданы |
| 4. KV-cache | `etap4-kv-cache.md` | **Оставить KV8**: KV4 даёт prefill +1.4-3.8% (resident experts +6.9%) но decode −12..−23% на ≤128K (acceptance −5..−8 п.п.); 3 лестницы KV4 |
| 5. Spec decoding | `etap5-spec-decoding.md` | Дефолты сохранены (CONF=1 adaptive, K=3, lookup on); acceptance 3.7-4.0 стабилен на всех контекстах; lookup ~80% vs MTP ~36%; DFlash2 — нет чекпойнта для модели |
| 6. Parallel | `etap6-parallel.md` | **Оставить FLASH_MAX_SEQS=1**: aggregate при 2 конкурентных 341-349 tok/s против 163-190 при seqs=2/4 (~1.8×); per-request под конкурентностью тоже 1.8×; aggregate-потолок движка ~315-350 tok/s |
| 7. Версии/патчи | в `final-report.md` | 1.7.4 — последний релиз; в main после build только доку; открытых применимых PR/issues нет (#58/#69 — не наши, #60/#62 — фикс в 1.7.3+) |
| 8-9. Методология+качество | `etap8-9-final.md` (в работе) | Финальный конфиг: холодная+тёплая лестницы (long-gen, decode ≥256), quality battery |
| Финал | `final-report.md` (А-Л) | Сводный отчёт по ТЗ §17 |

## Финальная конфигурация (предварительно, подтверждение в Этапах 8-9)

```
PL 280W (обе карты), QEngine 1.7.4 pr56+q6, KV8 vram, ctx 262144, FLASH_MAX_SEQS=1,
FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192, FLASH_NGRAM=q6, MTP+Lookup дефолты
QE_DEVICES=0,1 CUDA_VISIBLE_DEVICES=0,1 QE_RUNSH_DEVICES=qe FLASH_BOX_REPORT=1
server/run.sh 8080 --model "<model>" --max-ctx 262144
```

## Данные и скрипты

- `data/` — probes jsonl, battery-логи, фрагменты серверных логов, выдержки телеметрии (без больших бинарных трейсов).
- `scripts/` — воспроизводимые скрипты: батареи, цепочки, анализаторы, watchdog-телеметрия.

## Ключевые методические находки этапа

1. **Nonce должен быть в НАЧАЛЕ промпта** — суффикс не сбивает поблочный prefix cache (проверено: cached 8192/8275).
2. **Тёплый движок обязателен для сравнений decode** — первый прогон после загрузки server даёт −30-40% decode (артефакт, не эффект конфигурации).
3. **Дробные температуры** — драйвер отдаёт «33.88»; целочисленные сравнения молча ломают cooldown и STOP68-watchdog (исправлено awk).
4. **Acceptance-лотерея** — spec-декодирование даёт ±10-15% разброс decode между прогонами (бимодально 44-66%); сравнения только по нескольким прогонам.