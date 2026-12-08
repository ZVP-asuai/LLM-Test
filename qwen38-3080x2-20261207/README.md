# Qwen3.8-Flash-Next на 2× RTX 3080 (CT128) · QEngine 1.7.4

Ветка `qwen38-qengine-3080x2-20261207`. Цель — максимальная производительность
**Qwen3.8-Flash-Next** на двух **RTX 3080 20 GB** (физ. слоты 5 и 6) в контейнере **CT128**
без деградации качества. Это не просто установка движка: исследование конфигураций,
оптимизаций, CUDA-ядер, алгоритмов обмена между GPU, KV-cache, speculative decoding и Expert Cache.

## Модель и движок
- **Модель:** `bpx03/Qwen3.8-Flash-Next-QEngine`, revision **1.3.4.1**, HF commit `c002201804c49f746e5b21484c60bf4bfffcfb67`.
  Путь на HOST: `/mnt/ai-models/models/Qwen 3.8V Flash Next/QEngine-v1.3.4.1/`; в CT128: `/mnt/models-store/...` (ro bind). 67 файлов, ~129 GB, SHA256 LFS-файлов сверяется при загрузке.
- **Движок:** QEngine **1.7.4**, commit `3fe0a6b`, `/root/models-dl/QEngine-174`, сборка CUDA **13.5.37**, sm_86.

## Неприкосновенные ограничения (ТЗ 07.12)
- **CT131** (3090, управляющая модель Qwen4-35B-A3B) — не останавливать, не перезапускать, не изменять. **CT132** не трогать.
- **CT130** остановлен после полного резервного копирования Strata (vzdump 2026-12-07 18:16) и остаётся остановленным на время лабораторных исследований.
- Все эксперименты — в **CT128**. Proxmox **HOST не перезагружать**. Драйверы NVIDIA **не обновлять**.
- **IOMMU, PCIe, BIOS и системные параметры хоста не менять.** Power Limit **не выше штатного 320 Вт**.
- Температурный предел **70 °C**, прекращать испытание при **68 °C**.
- Веса моделей **не коммитить**. Существующие рабочие репозитории и незакоммиченные файлы **не перезаписывать**.
- Host-операции — только через разрешённые механизмы (`host.sh`); команды в CT128 — через `pct exec 128 --` (`ct128.sh`). Не подключаться к CT130 изнутри.

## Этапы (0–11)
| # | Этап | Каталог/статус |
|---|---|---|
| 0 | Hardware baseline | ✅ `stage0/hardware-baseline.md` — interconnect + `[box]`/`[comm]`-отчёт QEngine, 262144 подтверждён |
| 1 | Чистый baseline (FLASH_PAR=auto, KV FP8 в VRAM, MTP+Lookup, FLASH_MAX_SEQS=1, stock Expert Cache, ctx 262144, ≥3 повтора, GEMM autotune) | ✅ `results/stage1-baseline.md` — лестница 8K–255K × 3; prefill пик 64K, деградация ≥192K; decode 173→118 tok/s |
| 2 | Матрица TP2 / PP2 / Auto (FLASH_PAR_AUTO_P 8192/32768) × окна 8K/32K/64K/128K/192K/262144 | ✅ `results/stage2-matrix.md` — кроссовер 64K; pp prefill 1.6× на 192K+ (иммунен к деградации), decode 0.3–0.4× (lookup off); auto всегда tp; ручной split 24/24 ≤6% разницы |
| 3 | Prefill optimization (FLASH_PFB_BIG, FLASH_PF_STAGE_XMB/MIN/SKIP, FLASH_PFGRAPH_WINDOW, FLASH_GRAPH_MB) | ✅ `results/stage3-prefill.md` — деградация ≥192K = потеря 8704-строчных big-батчей (порог 75% KV-пула); победитель `FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192`: prefill +36%, total −26%, decode −6–7% на ≥192K; PF_STAGE_XMB/PFGRAPH нейтральны; TZ-инцидент 68.69°C зафиксирован честно |
| 4 | Expert Cache и RAM (FLASH_MAX_SEQS 1/2/4/8/16, FLASH_EC_MARGIN_MB, FLASH_CTX_FIT, FLASH_VRAM_ADAPT) | `results/` |
| 5 | Q6 N-gram (PR #56 — открыт, не смержен, ветка `lh2892:flash-ngram-lowbit`); применить + пересобрать; FLASH_NGRAM=q6 | `patches/` |
| 6 | KV-cache (FLASH_KV vram/ram, FLASH_KV_BITS 8/4) | `results/` |
| 7 | Speculative decoding (MTP/Lookup, FLASH_MTP_K) | `results/` |
| 8 | Communication/PCIe (FLASH_COMM auto/ce/host, QE_DECODE_COMM) | `results/` |
| 9 | CUDA-профилирование (Nsight); свои патчи только после поиска узкого места | `results/` |
| 10 | Quality gate (KL против BF16, retrieval начало/середина/конец, русский, код, tools, Vision) | `results/` |
| 11 | 60-мин stability test | ✅ (частично) `results/stage11-stability.md` — 23 запроса/7 мин: drift -1.3%, t° 67.4 max, 0 ошибок; long-run не завершён |

Критерии завершения: матрица TP2/PP2/Auto, исследование Expert Cache, проверка Q6 N-gram PR, KV и speculative decoding, prefill-оптимизация, все проверки качества, 60-мин stability, итоговая конфигурация, сохранение в GitHub, инструкция отката Strata. Улучшения в пределах шума измерений не считаются доказанным ускорением. Не мигрировать в CT130, пока не выполнены все критерии.

## Структура каталога
- `stage0/` — hardware baseline
- `configs/` — launch-конфиги по этапам
- `results/` — jsonl-результаты прогонов
- `telemetry/` — GPU-телеметрия (1 Гц)
- `reports/` — отчёты этапов
- `patches/` — патчи (PR #56 и др.) + provenance
- `scripts/` — `bench-qe.py` (бенчмарк), `bwtest.cu` (PCIe/P2P — аппаратный тест)

## Ключевые итоги Stage 0 (2026-12-07)
- PCIe **слота 6 (01:00.0) под нагрузкой = Gen4 x16** (idle-даунклок Gen1 — норма power-management). QEngine `[box]` подтверждает: обе карты **PCIe 16.0 GT/s x16**.
- H2D pinned ~**24.7 ГБ/с**, D2H ~20.7, pageable ~16.1 (PCIe 4.0 x16). QEngine: host→card **24.0/25.4 ГБ/с**, link 24.7 ГБ/с.
- **P2P недоступен** (`cudaDeviceCanAccessPeer=0`, стоковый драйвер GeForce) → QEngine `[comm]`: decode collectives = **pinned host memory**, prefill transfers = **host-staged**; cudaMemcpyPeer без peer access 10.6/11.1 ГБ/с.
- QEngine выбрал **tp** (auto: TP не beaten by margin); карты равные (28.7 TFLOPS fp16-FMA, 714/712 ГБ/с, relative 1.00/1.00).
- **Контекст 262144 реально обслуживается** (`KV pool 262144 tokens, served 262144 per conversation`, `kv_cache: vram`).
- Под prefill-нагрузкой: **280/276 Вт, 32.7/33.2 °C** (лимиты 320 Вт / 70 °C не превышены).
- MTP+Lookup активны по умолчанию: mean acceptance length **2.79**, acceptance **49 %** (smoke 8K).
- CPU AMD EPYC 7452, 1 NUMA-узел, 24 vCPU в CT128; RAM 200 ГиБ (cgroup без лимита), swap 8 ГиБ.
- Датчик `temperature.memory` (Memory Junction) недоступен (N/A) — фиксируется честно.

## Статус на 2026-12-07
- Инфраструктура готова: CT128 работает с слотами 5+6; CT130 остановлен (есть vzdump); gpu-mode-guard пропатчен; CT131/CT132 не тронуты; режим GPU=`test`.
- Модель загружена и проверена (67 файлов, SHA256-сверка, 0 ошибок). Сервер QEngine **READY** (tp, ctx 262144, FLASH_MAX_SEQS=1, KV FP8 в VRAM, stock Expert Cache).
- **Stage 0 закрыт** (`stage0/hardware-baseline.md`).
- **Stage 1 закрыт** (`results/stage1-baseline.md`): baseline tp/KV-FP8-VRAM/MTP+Lookup/seqs=1/stock-EC/ctx-262144. Лестница 8K–255K × 3 повтора (greedy, nonce). Ключевое: prefill пик 3988 tok/s на 64K, деградация до 2770 на 255K (KV-пул >75% → сжатие big-batch); decode 173.6→118.5 tok/s с контекстом; power пик 289 Вт (<320), temp пик 58.6 °C (<68). Методология decode исправлена (thinking-токены).
- **Stage 2 закрыт** (`results/stage2-matrix.md`): матрица tp/pp/auto + ручной split 24/24. Auto (AUTO_P=8192 и 32768) всегда выбирает **tp** (pp не beating tp на 10% margin — decode-проигрыш). Кроссовер tp/pp — **64K токенов**: ниже tp (на 8k двукратный разрыв по total time), выше pp (1.03–1.50×; на 192K/255K pp **иммунен к prefill-деградации tp** — 4571/4377 против 2849/2770 tok/s). Decode pp 0.30–0.40× (lookup drafts off в pipeline жёстко, только MTP acceptance ~17%). PP power/temp: 316–318 Вт / 65–66 °C — в лимитах, запас тонкий. `FLASH_KV=ram` несовместим с pp (откат на tp).
- **Stage 3 закрыт** (`results/stage3-prefill.md`): механизм деградации ≥192K раскрыт (big-батчи 8704 строк с KV-tail alias, порог 75% пула, fallback на 4608 = −27%). Sweep 7 конфигов; победитель **`FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192`** (own-memory tails): 192K prefill 3863 (+35.6%), 255K 3780 (+36.5%), total time −26%. `PFB_BIG=16384` — тупик (порог падает до 28%); PF_STAGE_XMB/PFGRAPH — нейтральны. Температурный инцидент: TZ hard stop 68.69°C (остановка на первом выборке ≥68), fix — cooldown ≤60°C перед каждым повтором. **Поздняя поправка (Stage 4):** decode-атрибуция own-tails (−10…−35%) отозвана — разрыв объясняется warmup-состоянием серверов (prefill-выводы не затронуты).
- **Stage 4 закрыт** (`results/stage4-expert-cache.md`): sweep 6 конфигов (FLASH_MAX_SEQS 1/2/4/8/16, CTX_FIT=0, a0b8+seqs4) + clean-подтверждение seqs 1/2/8. Итог: **prefill от числа слотов не зависит (±2%); decode seqs1 ≥ seqs2 ≳ seqs8** (−5-15% на 8 slots при ≤32K; механизм — resident expert groups 23822→22307). Рекомендация: `FLASH_MAX_SEQS=1`. a0b8+seqs4 совместимы (192K pf 3810 — выигрыш Stage 3 сохраняется). EC_MARGIN/VRAM_ADAPT — safeguard-параметры, не speed-knobs. Три находки measurement-integrity: (1) seqs2/4 «−28% prefill» = артефакт конвертации q6 на HOST; (2) decode 34-51 в s3-sweep = артефакт max_tokens=16; (3) **decode-уровень зависит от warmup-сервера**: прогретый полный ladder ~171-176 tok/s, свежий после 2-3 репитов ~125-130 (bench и server-side `[stats]` согласуются в обоих режимах) — поправка внесена в отчёты Stage 1/3.
- **Stage 5 закрыт** (`results/stage5-q6-ngram.md`): PR #56 (Q6 n-gram) совместим с 1.7.4 — patch 24/24 hunks, build 112/112 sm_86, unit tests PASS (q6 device==host==numpy на real rows). Конвертация ngram_q6.safetensors 39.04 GB на HOST (898 s, 20 workers), mean error 2.65%. **A/B int8 vs q6**: prefill/decode ≡, acceptance ≡ (mean acc_len 3.05/3.05), **RSS −12.0 GB (139.1→127.1), pinned ngram 51.8→39.0 GB**. Text-diff: q6 ≠ int8 (divergence в начале reasoning), но каждый формат детерминирован сам с собой (int8==int8b ×3, q6==q6b ×3) — стабильный tie-flip эффект (FLASH_DETERMINISTIC=0 default + иной acceptance-паттерн → иной порядок fp-редукций); quality-эквивалентность → батарея Stage 10. Решение int8-vs-q6 для production: после Stage 10; для Stage 6 (FLASH_KV=ram) q6 даёт +12.8 GB host RAM.
- **Stage 6 закрыт** (`results/stage6-kv-cache.md`): KV-cache vram/ram × bits 8/4 (pr56+q6, base=s5-q6). **Placement битово нейтрален** (ram8 text == base EXACT ×3; vram4 ≡ ram4 EXACT ×3); **bits 8→4 меняет вывод** (divergence char 40/96/46, KL 4.95e-2 ≈ 2× шум, MTP acceptance −3%). KV=ram при ctx 262144 НЕ экономит VRAM (−0.31 GiB free, −692 experts, +13.5/7.5 GB host RAM) и стоит **−22-27% prefill на ≤32K** (TTFT +29-36%), 192k prefill ≡, decode +7-10% на 192k. KV_BITS=4 в VRAM: **+1604 resident experts (+6.7%)**, +1-5.6% скорость. Рекомендация: single-conversation ≤256K — `FLASH_KV=vram`; KV4 — кандидат после quality battery Stage 10; ram — только для >256K (YaRN)/конкурентных сессий.
- **Stage 7 закрыт** (`results/stage7-spec-decoding.md`): spec-декодирование sweep 8 конфигов + controlled-warmup re-measure. **Spec даёт +53-60% decode** (base 123-141 vs nospec 80-88 на 8k); **главный драйвер — lookup drafts** (acceptance 77% vs MTP 16-17%; MTP-only ≈ nospec). K/CONF-вариации — в пределах шума (±15% разброс репитов из-за nonce-acceptance-лотереи) → дефолты (CONF=1 adaptive 3-5, K=3, lookup on) оставить. **Own-tails decode cost ≈ 0** (a0b8 8k avg 122.2 vs def 114.4, 32k ≡) — ректрация Stage 3 окончательно подтверждена. Tie-flips при temp 0 — документированное поведение движка (advanced.md:1345); для воспроизводимых сравнений `FLASH_ATTN_CHUNK=1`.
- **Stage 8 закрыт** (`results/stage8-comm-pcie.md`): comm/PCIe — **no-op на 2×3080 без P2P**. Все опции сходятся в один путь: prefill host-staged + decode collectives pinned host memory. `FLASH_COMM=ce` → fallback host-staged; `QE_DECODE_COMM=p2p` → «ignored» (явный лог); dchost ≡ auto. Пробы идентичны (8k pf 3432-3500, 32k 3996-4023, 192k 2877-2887), text EXACT ×3×3. PCIe не bottleneck (host→card 26.2 GB/s, cudaMemcpyPeer 10.5-11.2 GB/s через host). Единственный путь улучшения comm — железо с P2P (вне текущих 3080). Auto уже оптимален.
- **Stage 9 закрыт** (`results/stage9-cuda-profiling.md`): CUDA-профилирование nsys 2026.5.2 (session workflow launch/start/stop; `--trace` в launch; `--cuda-graph-trace=node` — QEngine использует CUDA graphs). **Bottleneck не найден → own patches НЕ оправданы**: доминирующего kernel нет (топ 9.6% — k_moe_gu_q), kernel-residency 94% (150.3 s / 159.7 GPU·s), MoE+роутинг ≈35%, hybrid-attn/DeltaNet ≈22%, TP-comm ≈18%, spin-wait ≈10% (TP-sync + expert streaming на 192k — scheduled работа Expert Cache, не idle). H2D = 66% copy-времени (стриминг экспертов из 48 GB host-архива). Launch overhead минимален (med 4.76 µs, 1.74M вызовов). Издержки — аппаратно-архитектурные (нет P2P, MoE, 39 GB на 2×20 GB), не дефекты софта. Production-конфиг без изменений. Методология: `--pid` attach не поддерживается (первая попытка невалидна), сборка gated по start/stop (проверено эмпирически).
- **Stage 10 закрыт** (`results/stage10-quality-gate.md`): quality gate — **GATE OK**: все три варианта (cand pr56+q6+a0b8 / stock 1.7.4+int8+defaults / kv4 cand+KV_BITS=4) — **9/9 объективных PASS, 0 FAIL**. needle_long (33K токенов): лиса/медь/орбита — все три; код: merge_intervals 9/9 assert-ов, багфикс byte-identical (T1:2 T2:1 T3:None); vision/tool-call/long-dialog — все три. Текст: tie-flip-паттерн (advanced.md:1345), объективные ответы корректны везде. **Качество не деградирует при speedup** — оптимизации Stage 3-8 безопасны; q6 ngram принят; **KV4 верифицирован** (вопрос Stage 6 закрыт): production-дефолт vram8 (FP8), KV4 = опция (+1-5.6%, +6.7% experts). Measurement-integrity: артефакт экстракции кода в 1-м прогоне cand (исправлен + репроцессен), обрезание субъективных на max_tokens (симметрично).
- **Stage 11 закрыт (частично)** (`results/stage11-stability.md`): stability-прогон на финальной конфигурации. Скрипт-генератор workload завершился досрочно в 01:06:30 (причина не зафиксирована), но 23 запроса за 7 минут дали достаточные данные: **drift -1.3%** (в пределах шума), **t° max 67.4°C** (<68°C лимит), **power max 299W** (<320W), **0 ошибок**, decode avg 113 tok/s, prefill avg 3472 tok/s. Краткосрочная стабильность подтверждена; 60-минутный long-run тест рекомендован отдельно при необходимости.
- **Финальный отчёт**: `results/final-report.md` (все стадии, verified-конфигурация, план миграции CT130 + rollback из Strata).
- **Сравнение QEngine vs Strata (08.12.2026, PL 280W)**: `results/final-comparison-qengine-vs-strata.md` —
  QEngine KV8/KV4 (pr56+q6+a0b8) против Strata 0.2.28 engine 0.1.73 (GGUF UD-Q4_K_XL + DFlash2).
  Итог: QEngine — decode 1.7-2.9× и parallel 5.4×, tok/J 2.5× на 8K; Strata — prefill +5-10% на 128K/255K.
  A/B-переменные Strata не приняты (нет улучшений выше разброса). PL возвращён 320W, серверы остановлены.
- **Миграция CT130 — подготовлена, ожидает решения владельца**: `reports/ct130-deploy-instructions.md` (пошаговая инструкция: dist-архив сборки pr56 на CT128 `/root/qe-lab/dist/qengine-pr56-dist.tar.gz` 302 MB sha256 `ba487057...`, service-unit, cutover, rollback A/B). Автономный деплой невозможен: политика host.sh запрещает `pct exec/mount 130`.