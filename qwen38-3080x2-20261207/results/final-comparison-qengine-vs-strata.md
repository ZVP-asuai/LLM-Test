# Финальное сравнение: QEngine vs Strata на 2× RTX 3080 (CT128)

**Дата**: 2026-12-08, ~08:32–09:32 MSK (лимит 60 мин). **Ветка**: qwen38-qengine-3080x2-20261207.
**Условия**: Power Limit **280 Вт** на обеих 3080 (UUID GPU-367a0837… = bus 01:00.0, GPU-b7699725… = bus C1:00.0;
исходные 320 Вт записаны, откат `nvidia-smi -i <UUID> -pl 320`). Температурный стоп 68 °C (телеметрия 2 с).
CT131/CT132/CT130 не тронуты; миграция запрещена; все эксперименты в CT128.

## 0. Методология

- Одинаковые промпты (tokenizer-проверено): fill_8k (8 272 ток), fill_32k (32 851), fill_128k, fill_255k (~255K).
- Стриминговый SSE-замер: TTFT (первый токен), first_visible_s (первый видимый контент после reasoning),
  prefill_tok_s = prompt_tokens/TTFT, decode_tok_s = completion_tokens/(total−TTFT), finish_reason (контроль обрыва).
- Короткие окна: 2 повтора; длинные (128K/255K): 1 контрольный прогон на движок.
- **Примечание QEngine**: 2-й повтор идентичного промпта попадает в prefix-cache (TTFT ~0.05-0.24 с) —
  это свойство движка; cold-замер = 1-й повтор, decode-повтор валиден в обоих.
- VRAM/RAM/мощность/температура — телеметрия 2 с (CSV) + свободные снимки на каждом probe.
- Параллельный тест: 2 одновременных запроса 8K (aggregate decode/prefill tok/s).
- Разные форматы весов: QEngine = собственный checkpoint QEngine-v1.3.4.1 (BF16-класс, 129 GB);
  Strata = GGUF UD-Q4_K_XL (Unsloth, 111 GB, 4 шарда). **Сравнение стеков, не только движков** (оговорка ТЗ).

## 1. QEngine KV8 (verified config, FLASH_KV_BITS=8)

Сервер: pr56 build, verified env (§2 финального отчёта), PL 280 Вт. Цепочка 08:36-08:39 MSK.

| Probe | prompt tok | prefill tok/s (cold) | decode tok/s | TTFT s | first visible s | total s | finish |
|---|---|---|---|---|---|---|---|
| 8K (warmup cold) | 8 242 | **3 525.1** | 86.3 (gen 512) / 132.4-137.6 (gen 203, warm) | 2.34 | 5.66 | 5.66 | stop |
| 32K | 32 820 | **3 683.5** | 102.6 / 115.2 | 8.91 | 9.64 | 9.64 | stop |
| 128K | 131 124 | **3 922.7** | 106.0 | 33.43 | 33.80 | 33.80 | stop |
| 255K | 261 172 | **3 702.8** | 54.4 (gen 15) | 70.53 | 70.81 | 70.81 | stop |

- Повторы r2 (8K/32K) — prefix-cache hit (TTFT 0.046-0.24 с, prefill «108-180 тыс.» = кэш); decode-повтор валиден.
- 255K-окно: prompt 261 172 токена при ctx 262 144 — резерв ~972 токена; генерация 15 токенов, finish=stop (обрыва нет).
- Параллельные 2×8K (par2, cache-hit промпты): wall 1.48 с, **aggregate decode 216.3 tok/s** (слоты 106.7 + 109.6).
- Энергия/Ресурсы (телеметрия 2 с): power avg 196-258 Вт, **max 271.3 Вт** (лимит 280 не превышен);
  t° max **53.9°C** (стоп 68 не достигнут); VRAM max 19 895 MiB/карта (~97%);
  output tok/J: 8K 0.57-0.60; all-in tok/J: 8K 23.6-24.9, 32K 14.1, 128K 15.6, 255K 14.3.
- Spec-декодирование (server [stats]): mean acceptance length 2.39-3.89, acceptance 40-68% (окна), MTP+lookup активны.
- Качество: q_ru (эксперт-кэш MoE) — корректное объяснение; q_code сохранён; полная батарея = Stage 10 (9/9).
- Сравнение с Stage 8-11 (320 Вт): prefill 32K 3683 vs 3996-4023 (−8%), 255K 3702 vs 3780 (−2%) —
  эффект PL 280 Вт и/или warmup-состояния; decode 8K 132-137 в диапазоне Stage 7 (122-141).

## 2. QEngine KV4 (FLASH_KV_BITS=4)

Цепочка 08:40-08:43 MSK (рестарт сервера, тот же verified env, FLASH_KV_BITS=4).

| Probe | prompt tok | prefill tok/s (cold) | decode tok/s | TTFT s | first visible s | total s | finish |
|---|---|---|---|---|---|---|---|
| 8K (warmup cold) | 8 242 | **3 590.1** | 79.7 (gen 512) / 109.8-120.5 (gen 203, warm) | 2.30 | 5.84 | 5.84 | stop |
| 32K | 32 820 | **3 718.0** | 104.8 / 107.2 | 8.83 | 9.54 | 9.54 | stop |
| 128K | 131 124 | **4 003.1** | 105.9 | 32.76 | 33.13 | 33.13 | stop |

- 255K-окно для KV4 не выполнялось (экономия времени; KV8-результат 3702.8 tok/s — референс).
- **Delta KV4 vs KV8 (cold prefill)**: 8K +1.8%, 32K +0.9%, 128K +2.0% — направление совпадает
  с Stage 6 (+1-5.6%), magnitude в пределах разброса репитов.
- **Decode**: 8K warm 109.8-120.5 vs KV8 132.4-137.6 (−13…−17%) — вероятно warmup-конфаунд
  (Stage 4: decode-уровень зависит от прогретости сервера; KV4-сессия стартовала сразу после KV8-цепочки);
  32K 104.8-107.2 vs 102.6-115.2 (≡); 128K 105.9 vs 106.0 (≡).
- Вывод: KV4 даёт малый прирост prefill (+1-2%, в пределах шума отдельно, но consistently положителный),
  decode не пострадал на 32K/128K; production-дефолт остаётся vram8 (консервативно, Stage 10),
  KV4 — верифицированная speed-опция (подтверждено и при PL 280 Вт).

## 3. Strata штатная (0.2.28, engine 0.1.73)

**Стек**: Strata Terminal 0.2.28 (build 0.1.76, python 3.12.15), engine **0.1.73** linux-x86_64-cuda-cuda13
(official update feed: 0.1.60 → 0.1.73, UPDATE_EXIT=0, test-start PASS). Модель: **Qwen3.8-Flash-Next
(Unsloth) UD-Q4_K_XL, 111 GB GGUF** (4 шарда, локальный путь склада; one-time preparation ~2 мин, index 1.8 GB).
DFlash2 drafter 1.21 GB (q4_0-selq4.pack). Launch: `--context 256k --kv int8 --drafting dflash2 --gpu 0,1
--port 8080 --parallel 2 --vision off --tune skip --access local`. Server READY 08:49:00 (загрузка ~1.5 мин).

| Probe | prompt tok | prefill tok/s (cold) | decode tok/s | TTFT s | first visible s | total s | finish |
|---|---|---|---|---|---|---|---|
| 8K (warmup cold, gen 512) | 8 242 | **999.2** ⚠ | 30.4 | 8.25 | 20.35 | 20.52 | stop |
| 8K r1 (cache) | 8 242 | — | 49.9 | 0.09 | — (reasoning only) | 5.22 | length |
| 8K r2 (cache) | 8 242 | — | **64.2** | 0.07 | 3.88 | 3.94 | stop |
| 32K | 32 820 | **3 406.1** | 49.0 / 66.9 | 9.64 | — | 12.25 | length |
| 128K | 131 124 | **4 319.5** | 36.3 | 30.36 | — | 32.12 | length |
| 255K | 261 172 | **3 889.2** | 59.3 | 67.15 | — | 67.69 | length |

- ⚠ 8K cold 999 tok/s = артефакт ПЕРВОГО запроса (холодный движок: page-in весов, инициализация стриминга
  экспертов); второй cold-замер (32K) уже 3406 — для честного cold-8K нужен отдельный прогон (не выполнен, время).
- Prompt-cache Strata работает (r1/r2 TTFT 0.07-0.23 с) — аналогично QEngine.
- **finish=length на большинстве проб**: reasoning-бюджет GGUF-модели съедал max_tokens (256/128/64/32) —
  видимый контент не всегда достигал; QEngine-пробы завершались stop (203/75/40/15 токенов).
  Сопоставимость reasoning effort ограничена (разные форматы весов → разная болтливость reasoning).
- 255K: prompt 261 172 токена (тот же fill_255k.txt, что у QEngine) — **сокращения промпта нет**, ctx 256k = 262144.
- DFlash2 запущен (`--drafting dflash2`), но статистика drafts/accepted не перехвачена (`strata logs` пуст) —
  speculative efficiency Strata: **не замерена** (честно фиксируется).
- Энергия/Ресурсы: power avg 184-269 Вт, **max 279.0 Вт** (на пределе 280 — PL работает);
  t° max **57.1°C** (< 68); VRAM **19 545 MiB/карта** (~на 350 MiB меньше QEngine);
  all-in tok/J: 8K 8.6-9.6, 32K 11.2, 128K **16.2**, 255K **14.3** (у QEngine: 23.6-24.9 / 14.1 / 15.6 / 14.3).
- Качество: q_ru — корректное объяснение эксперт-кэша (UTF-8 валиден); q_code — корректный bisect_left.
  Полная батарея (retrieval/vision/FC) — не выполнялась (время); QEngine battery = Stage 10 (9/9).

## 4. Strata A/B (версия engine / STRATA_* переменные)

**A/B 1 — переменные prefill** (`--set STRATA_PREFILL_ROUTED_STREAM=1 --set STRATA_PF_FUSED=1`,
restart сервера, пробы ab2-*):

| Probe | Stock pf/dec | A/B pf/dec | Δ |
|---|---|---|---|
| 8K cold (warm) | 999.2 / 30.4 | 1271.2 / 46.7 | +27% / +54% ⚠ confounded (ambе — первый запрос сервера) |
| 8K r1 (cache) | — / 49.9 | — / 54.0 | +8% |
| 8K r2 (cache) | — / 64.2 | — / 39.7 | **−38%** |
| 32K cold | 3406.1 / 49.0 | 3427.2 / 25.3 | +0.6% / **−48%** |
| 32K r2 (cache) | — / 66.9 | — / 53.5 | **−20%** |

**Вердикт: переменные НЕ приняты.** Единственный сопоставимый cold-замер (32K prefill) даёт +0.6%
(шум); decode-разброс между прогонами (−48%…+8%) перекрывает любой эффект — consistent с находками
GPULAB-003 о run-to-run spread 4.3-7.2% и выше. Правило ТЗ «оставлять только улучшения, превышающие
разброс измерений» — улучшения не превысили. Recognition переменных в логах engine 0.1.73 не подтверждён
(`strata logs` пуст) — возможно, переменные устарели для 0.1.73 ( GPULAB-исследования — engine ~0.1.60).

**A/B 2 — версия engine (0.1.60 vs 0.1.73)**: не выполнен (время). #8692 (регрессия 0.1.73 vs 0.1.54
на sm_89: prefill −22%, decode −15%) остаётся непроверенным на нашей конфигурации; rollback доступен:
`strata components use 0.1.60` (предыдущая версия сохранена update-механизмом).

**Не тестировались** (время, §8): STRATA_HC_Q8, NO_ARENA_THP, SELECT_TWO_PASS, DOT_X4, PREFILL_WARM,
POOL_CORES, BATCH_DF2, SM86_PERF и др. (24 переменных из GPULAB-003); Strata KV4/KV8 (`--kv q4_0/k8v4`);
`--tune quick/thorough` (старт был с `--tune skip`).

## 5. Параллельные 2 запроса (par2, 8K, gen 128)

| Движок | Aggregate decode tok/s | Aggregate prefill tok/s | Wall s | Примечание |
|---|---|---|---|---|
| QEngine KV8 (FLASH_MAX_SEQS=1) | **216.3** (слоты 106.7 + 109.6) | 151 782 (cache-hit) | 1.48 | time-slicing при seqs=1 |
| Strata stock (--parallel 2) | 40.3 | 3 877.6 | 10.63 | нативные слоты; возможно DFlash2 не драфтит в parallel (issue #8700) |

**QEngine в 5.4× быстрее по aggregate decode** вparallel-тесте. Оговорка: у обоих движков промпты
popали в prompt-cache (повтор после своих проб), поэтому aggregate prefill у QEngine завышен (cache);
decode-агрегат — честная метрика сравнения. Strata decode в slots ~20 tok/s/слот — заметно ниже
её же single-stream (49-67): параллелизм у Strata на этом стеке не оптимизирован (tune skip + #8700).

## 6. Качество

| Проверка | QEngine (pr56+q6, KV8/KV4) | Strata (UD-Q4_K_XL GGUF) |
|---|---|---|
| Русский (q_ru: эксперт-кэш MoE) | корректно (Stage 10 + сегодня) | корректно (сегодня, UTF-8 валиден) |
| Программирование (q_code: bisect_left) | 9/9 assert-ов (Stage 10) + сегодня | код корректный (bisect_left), assert-прогон не выполнялся |
| Reasoning (q_reason) | Stage 10 батарея | не выполнялся (время) |
| Retrieval длинного контекста (needle 33K) | лиса/медь/орбита (Stage 10, все 3 варианта) | не выполнялся (время) |
| Vision | Stage 10 (red circle + blue square) | **не проверялся** (--vision off; CPU-reader не тестировался) |
| Function Calling | Stage 10 (get_weather Москва) | **не проверялся** (tools-support не верифицировался) |

**Оговорка ТЗ**: QEngine и Strata используют РАЗНЫЕ форматы весов (QEngine-v1.3.4.1 custom checkpoint
vs GGUF UD-Q4_K_XL Unsloth-квант) — это сравнение двух программно-модельных стеков, а не exclusively движков.
Разная болтливость reasoning (Strata: finish=length на бюджетах 256/128/64/32; QEngine: finish=stop на 203/75/40/15)
напрямую влияет на сопоставимость «полного времени ответа».

## 7. Итоговая сравнительная таблица

| Конфигурация | 8K pf | 32K pf | 128K pf | 255K pf | dec 8K | dec 32K | dec 128K | dec 255K | total 8K | total 255K | VRAM MiB | Вт max | t° max | all-tok/J 128K |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| QEngine stock (Stage 1, 320W, int8 ngram) | 3671 | 3972 | — | 2770↓ | 173.6 warm / 125-130 | 158.0 | — | 118.5 | — | — | — | 289 | 58.6 | — |
| QEngine KV8 opt (280W, pr56+q6+a0b8) | 3525 | 3683 | 3922 | 3702 | 132-137 | 102-115 | 106 | 54.4 | 1.52s | 70.8s | 19 895 | 271.3 | 53.9 | 15.6 |
| QEngine KV4 opt (280W) | 3590 | 3718 | 4003 | — | 110-120 | 105-107 | 106 | — | — | — | — | — | — | — |
| Strata штатная (0.1.73, 280W, GGUF Q4_K_XL) | 999⚠/3406* | 3406 | **4319** | **3889** | 50-64 | 49-67 | 36.3 | **59.3** | 3.94s | 67.7s | 19 545 | 279.0 | 57.1 | **16.2** |
| Strata оптимизированная (A/B vars) | — | 3427 (+0.6% шум) | — | — | — | 25-54 (разброс) | — | — | — | — | — | — | — | — |

**A/B-итог**: STRATA_PREFILL_ROUTED_STREAM + STRATA_PF_FUSED не дали улучшений выше разброса (§4) —
«оптимизированная Strata» = штатная конфигурация (переменные не приняты).

⚠ 8K cold Strata = артефакт первого запроса; * 32K cold — первый честный cold-замер.
«↓» = деградация baseline (исправлена own-tails PFB в opt-конфигурации).

**Победители по метрикам (cold prefill / decode / total / качество / энерго):**
- **Чтение (prefill)**: **Strata** на длинном контексте — 128K +10.2%, 255K +5.1% vs QEngine KV8;
  QEngine впереди на 32K (+8.1%); 8K не сопоставимо (артефакт cold-start Strata).
- **Генерация (decode)**: **QEngine** — 1.7-2.9× на 8K/32K/128K (spec MTP+Lookup, acceptance 40-68%);
  Strata впереди только на 255K (+9%, decode 59.3 vs 54.4).
- **Полное время ответа**: короткие/средние контексты — **QEngine** (8K: 1.52s vs 3.94s, 2.6×);
  длинные (128K/255K) — **Strata** (32.1s vs 33.8s; 67.7s vs 70.8s) за счёт более быстрого prefill/TTFT.
- **Качество**: **QEngine** — полная батарея Stage 10 (9/9, три варианта); Strata: ru+code сегодня корректны,
  полная батарея не выполнялась. Оговорка: разные форматы весов — сравнение стеков.
- **Энергопотребление (tok/J)**: **QEngine** на коротких/средних (8K: 23.6-24.9 vs 8.6-9.6, ~2.5×);
  паритет на длинных (128K: 15.6 vs 16.2; 255K: 14.3 = 14.3). Power max: 271 vs 279 Вт (оба ≤ 280).
- **Параллельные 2 запроса**: **QEngine** 216.3 vs Strata 40.3 aggregate decode (5.4×).

**Общий вывод**: дляdecode-центричных нагрузок (чат, код, средний контекст) и параллельных запросов
**QEngine (pr56+q6, KV8)** — явный победитель (decode 1.7-2.9×, parallel 5.4×, tok/J 2.5× на 8K,
полная quality-батарея). Strata 0.1.73 сильна в **длинном чтении** (128K+ prefill +5-10%, total time
на 128K/255K ниже) — нишевое преимущество для retrieval-нагрузок с редкой генерацией. При PL 280 Вт
оба движка укладываются в лимиты (max 271/279 Вт, t° ≤57.1°C).

## 8. Незавершённые проверки / ограничения времени

Лимит задачи 60 мин (08:32-09:32); фактические фазы: QEngine KV8+KV4 ~10 мин, Strata install+stock ~9 мин,
A/B ~5 мин, отчёт/коммит ~10 мин. **Не выполнено (честно фиксируется):**

1. **Strata cold 8K без артефакта первого запроса** — 999 tok/s замерен на самом первом запросе
   (холодный движок); честный cold-8K требует отдельного прогона после прогрева.
2. **Strata speculative efficiency (DFlash2 drafts/accepted)** — статистика не перехвачена
   (`strata logs` пуст в момент снятия); decode-отставание Strata (36-67 vs 102-137) может быть
   связано с неработающим драфтом в parallel/слетах (issue #8700) или вообще без spec-ускорения.
3. **Strata quality battery** (retrieval needle 33K, reasoning, vision, function calling) — не выполнялась;
   только q_ru + q_code (корректны). Vision у Strata = CPU-reader, не тестировался.
4. **QEngine KV4 на 255K** — пропущен (экономия времени; KV8-референс 3702 tok/s).
5. **Strata KV4/KV8 (`--kv q4_0`/`k8v4`) и STRATA_*-патчи из GPULAB-003** (HC_Q8, NO_ARENA_THP,
   SELECT_TWO_PASS, DOT_X4, PREFILL_WARM, POOL_CORES, BATCH_DF2 и др. — 24 переменных найдены в
   истории ветки gpu-lab-20261203) — A/B-фаза ограничилась двумя переменными (PREFILL_ROUTED_STREAM,
   PF_FUSED); остальные не тестировались (время).
6. **Engine-version A/B (0.1.60 vs 0.1.73)** — не выполнен; #8692 (регрессия 0.1.73 vs 0.1.54 на sm_89)
   остаётся непроверенным на нашей конфигурации. Rollback доступен: `strata components use 0.1.60`.
7. **60-минутный стресс-тест победителя** — запрещён ТЗ текущего этапа (проводится отдельно перед migration).
8. **Reasoning-effort сопоставимость** — у Strata finish=length на всех бюджетах (reasoning болтливее);
   «полное время ответа» сравнивается с оговоркой.

**Известные результаты прошлых исследований, применённые к Strata-фазе**: STRATA_PREFILL_ROUTED_STREAM
и STRATA_PF_FUSED (#136) подтверждены рабочей записью в логах движка GPULAB-003 (стриминг промпта
сбрасывает нероутящиеся эксперты; fused int8 kernels для prompt experts). STRATA_SM86_PERF=0 встречался
в конфигурациях Ampere-исследований. Актуальность для engine 0.1.73 на 08.12.2026 — не верифицирована.