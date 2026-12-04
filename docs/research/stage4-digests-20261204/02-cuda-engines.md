# GPU LAB — stage 4, направление 11–22: «CUDA и движки». Фактический дайджест

Дата: 2026-12-04. Метод: локальный SearXNG (curl JSON) + WebFetch страниц GitHub/HF/доков; GitHub REST API — 0 вызовов (использованы ранее сохранённые артефакты `evidence/strata-upstream-20261204/*.json`: tags.json, releases.json, pr7100.json, pr7310.json, rate.json). Сторонний код не скачивался, не собирался и не запускался; репозиторий LLM-Test только читался.

Локальные артефакты, на которые опирается текст:
- `C:\Users\WIN-TEST-AI\Documents\CT128\evidence\20261204-optimization\engine-help-20261204.txt` — захваченный `strata generate --help` (VERIFIED локально).
- `evidence\strata-upstream-20261204\tags.json` — тег v0.2.26 = commit 119f81f2eff98c9a4516fe563c90cb51ff9fd9f3 (VERIFIED локально, соответствует https://github.com/Niko1221/Strata/releases/tag/v0.2.26).
- `evidence\strata-upstream-20261204\releases.json` — релиз v0.2.26 опубликован 2026-12-04T15:58:49Z (VERIFIED локально).
- `LLM-Test\docs\plans\2026-12-04-gpu-lab-golden-baseline.md` — golden-профиль лаборатории (DFlash2 Q4_0-selq4, spec 8, conf 0.85, lookup-max-t 16, lookup-sizes 7,8,12,16, INT8 KV, resident 32768, ctx 262144, PLE RAM, expert-cache auto, prefill auto, 18 workers + host, reserve 2048 MiB, xhigh, PL3090 300 W); там же прямо указано: «PR #7310 direct signal/autonomous на новом engine — отдельные факторы» (VERIFIED локально).
- `LLM-Test\journal\2026\2026-12-01-ct128-gpu-lab.md` — «DFlash2 SM86 table v1/v2: forced replay +2.30% / +1.32% decode, ниже порога 3%»; «MTP 68.2–72.3 tok/s — не заменять DFlash2» (VERIFIED локально).

---

## 11. Ampere SM86 CUDA-ядра; «vLLM Ampere Optimized» и «SM8x Bench»

**a) Апстримы и зрелость.**
- «vLLM Ampere Optimized» = `avesed/vllm-ampere-optimized`, https://github.com/avesed/vllm-ampere-optimized (VERIFIED). Форк vLLM для Ampere: база vLLM v0.34.0 (Model Runner V2), последний wheel-релиз v0.3 (на базе vLLM 0.23), далее только Docker-образы `ghcr.io/avesed/vllm-ampere-optimized` (cu130 требует драйвер ≥ 580.65). Лицензия Apache-2.0. 26 stars, 185 коммитов, 3 forks. Цели: sm_80 и sm_86 (RTX 3090, A40, A6000, A10).
- «SM8x Bench» — **NOT FOUND** как отдельный проект. Запросы: `"SM8x Bench" OR "SM8x-Bench"`, `SM8x bench llama.cpp`, `"sm80" benchmark ggml`, `SM8x benchmark ampere 3090 engine`. «SM8x» встречается только как родовое обозначение Ampere/Ada (SM80/86/89): например, Forum FlashAttention-3 «Ampere / Ada GPUs (SM8x)» https://openreview.net/forum?id=tVConYid20 (VERIFIED), vLLM issue «SM8x (Ampere A100/A800) support…» https://github.com/vllm-project/vllm/issues/50576 (VERIFIED сниппет поиска). INFERENCE: владелец, вероятно, имел в виду не проект, а класс SM86-оптимизаций/бенчей на Ampere.
- Фон: `guqiong96/Lvllm` (форк vLLM с SM8x-гвардом `VLLM_SM8X_GUARD`, бенчмарк-референс 2× RTX 3090) https://github.com/guqiong96/Lvllm/releases (VERIFIED сниппет); рецепт vLLM для 1–2 потребительских Ampere `lulakien/inkling2-mini-3090-recipe` https://github.com/lulakien/inkling2-mini-3090-recipe (VERIFIED сниппет).

**b) Механизм.** В форке Avesed (VERIFIED README): Split-KV спекулятивный verify на FA2 (upstream varlen-ядро режет KV только для 1-токенных запросов; форк направляет verify-батчи K+1 токенов в `fwd_kvcache`; Qwen3.6-27B, MTP K=2, 16k: 61 → 95 tok/s); capture-safe FA2 paged decode (проверка длины KV на устройстве вместо host-sync, чтобы работал CUDA-graph capture); W4A8 через Humming; int8 W8A8 MoE с таблицами, затюненными под RTX 3090. Общие факты SM86 (GA102): 3-е поколение Tensor Cores с режимами INT8/INT4 — whitepaper GA102 https://www.nvidia.com/content/PDF/nvidia-ampere-ga-102-gpu-architecture-whitepaper-v2.pdf (VERIFIED, «four third-generation Tensor Cores» per SM; режимы INT8/INT4 подтверждены цитатой в https://mediatum.ub.tum.de/doc/1760006/3shr73x5r66aqokjwnk4ibepd.Rafael_Pi%C3%B1%C3%A1n_Abschlussarbeit.pdf). `ldmatrix`/`cp.async` на sm86 — INFERENCE (появились с SM80; отдельной fetched-цитаты нет). DP4A — «медленный нативный путь» на sm80/86 в llama.cpp: https://github.com/ggml-org/llama.cpp/issues/24616 (VERIFIED сниппет). Triton/FlashInfer на Ampere — см. п.13.

**c) Совместимость.** Форк Avesed: sm86 целевой, CUDA 13.0-образ; НО он обслуживает safetensors compressed-tensors кванты (W4A16/W4A8/W8A8), а не GGUF k-кванты — GGUF на странице не упоминается (VERIFIED README). Multi-GPU без NVLink: `--disable-custom-all-reduce` или `--pipeline-parallel-size 2` (VERIFIED README).

**d) Эквивалент в Strata v0.2.26.** Собственные MoE-ядра SM86 (Q4_K/Q6_K grouped GEMM, DP4A DFlash2) — есть (локальные знания + help). Идея «split-KV verify» в Strata не нужна как отдельный флаг: verify-окно уже обрабатывается движком; эквивалента FA2 нет (attention свой, int8 KV).

**e) Установка.** Только Docker/pip внутри контейнера возможно; но см. h).

**f) Безопасность.** Apache-2.0; сторонние Docker-образы третьего лица (26 stars, small project) — при любом использовании пуллить по digest, не `latest`. Телеметрии не заявлено (VERIFIED отсутствие в README).

**g) Гипотеза для лабы.** Слабая: наш decode = 71% expert-cache hit + спекулятивный verify на DFlash2 (accept ~70%); узкое место — стриминг экспертов по PCIe, а не GEMM. Идея форка «split-KV verify» дала 61→95 tok/s на плотной 27B с MTP K=2; у нас verify-окно spec=8 уже перекрывается со стримингом экспертов, прирост не ожидается.

**h) Статус: NOT-APPLICABLE** (как интеграция). Причины: (1) требует замены кванта на W4A16/W8A8 — запрещено ограничением «no quantization changes»; (2) смена движка = сравнение разных квантов, что план stage-4 прямо запрещает; (3) проект мал (26 stars). Идеи форка (split-KV verify, capture-safe decode) учтены как фон для п.12/15.

**i) Тест (если когда-нибудь понадобится):** микротест — `vllm serve` в контейнере на Avesed W4A16 чекпойнте, 1 запрос, 32K; откат — контейнер удалить. В текущем цикле не выполнять.

---

## 12. FlashAttention 2 Split-KV (= flash-decoding)

**a) Апстрим.** `Dao-AILab/flash-attention`, https://github.com/Dao-AILab/flash-attention (VERIFIED README): лицензия BSD-3-Clause, 25.4k stars / 3.3k forks, поддержка «Ampere, Ada, or Hopper GPUs (e.g., A100, RTX 3090, RTX 4090, H100)»; sm86 — fp16 да, bf16 с Ampere; ограничения по head-dim (>192 backward только A100/H100; 256 backward на consumer с 2.5.5 без dropout). CUDA 12.0+; FA3 — только H100; FA4 — Hopper/Blackwell. Точная последняя версия со страницы не видна (не зафиксирована — не выдумываю).

**b) Механизм.** Split-KV decode = flash-decoding: параллелизм по длине KV — KV делится на блоки между threadblock'ами, отдельный reduce-kernel объединяет частичные результаты; API `flash_attn_with_kvcache` (с v2.2), paged KV с v2.5, инплейс-апдейт кэша, RoPE (VERIFIED README). Первоисточник/механика: https://pytorch.org/blog/flash-decoding/ (VERIFIED). Практический эффект на verify-батчах спекулятивного декода — см. п.11 (61→95 tok/s у форка Avesed).

**c) Совместимость.** sm86 поддержан; KV — fp16/bf16 (int8 KV FA2 не умеет); paged KV формат FA2 не совпадает с форматом int8 KV Strata.

**d) Эквивалент в Strata.** Нет и не нужно в текущей архитектуре: attention собственный (pinned-ядра, int8 KV, --kv q4_0/k8v4), есть диагностический `--native-flash-attn-short` только для ≤256 контекста (help, VERIFIED локально). Точки интеграции внешней FA2 в Strata нет (ни флага, ни плагина).

**e) Установка.** Потребовалась бы правка исходников движка + пересборка в контейнере (CUDA 13.0.88; FA2 официально тестируется с CUDA 12.x — сборка под 13.0 не гарантирована).

**f) Безопасность.** BSD-3-Clause — совместим с чем угодно; бинарных блобов нет.

**g) Гипотеза.** Decode у нас упирается в стриминг экспертов (71% hit + PCIe) и в verify-окно; attention на 3090 при 32K–256K с int8 KV — не главный член. FA2 split-KV дал бы выигрыш только при длинном KV и батче 1 (наш случай по KV-длине — да, по «attention не узкое место» — INFERENCE нет), плюс потребовал бы отказ от int8 KV (потеря VRAM под экспертный кэш → минус hit-rate). Суммарно ожидаю нейтрально-отрицательный эффект.

**h) Статус: NOT-APPLICABLE** (нет пути интеграции в Strata; конфликт с int8 KV; сборка под CUDA 13 не гарантирована). Фон учтён: если Strata позже откроет FA2-бэкенд — вернуться.

**i) Тест.** Не применим. Косвенная проверка «а много ли вообще даёт decode-attention» — существующий `--gpu-stages` (время mixer/ffn+router/post из внеших событий; help, VERIFIED): если доля mixer- attention мала, тема закрыта окончательно. Откат не нужен (read-only диагностика).

---

## 13. FlashInfer

**a) Апстрим.** `flashinfer-ai/flashinfer`, https://github.com/flashinfer-ai/flashinfer (VERIFIED README): «Kernel Library for LLM Serving», Apache-2.0, 7.1k stars, 6451 коммит. Поддержка архитектур — таблица README: Ampere SM 8.0/8.6 (A100, A10, RTX 30 series) поддержан, с оговоркой «Not all features are supported across all compute capabilities». Blackwell добавлен в v0.4.0 (2025-10-08). CUDA: 12.9, 13.0, 13.4, 13.5 (PyTorch nightly). Релизы (VERIFIED https://github.com/flashinfer-ai/flashinfer/releases): последняя стабильная **v0.7.6.post1 — 2026-12-04**, v0.7.6 — 2026-11-25, v0.7.7rc1 (pre) — 2026-12-03. `flashinfer-cubin` больше не публикуется на PyPI (последняя 0.6.13).

**b) Механизм.** Ядра: attention (paged/ragged KV, decode/prefill/append, MLA, cascade, sparse, POD-attention), grouped GEMM (BF16/FP8/FP4), Fused MoE (routing top-k, FP8/FP4 эксперты), sorting-free sampling (top-k/top-p/min-p), chain speculative sampling, AllReduce/NVSHMEM, RoPE/RMSNorm (VERIFIED README).

**c) Совместимость/интеграция.** sm86 заявлен; CUDA 13.0 поддержан. Интеграции: SGLang, vLLM, TensorRT-LLM, HF TGI, MLC-LLM и др.; **llama.cpp FlashInfer не использует** (не упомянут — VERIFIED отсутствие); в Strata FlashInfer не упомянут ни в help, ни в docs (VERIFIED отсутствие).

**d) Эквивалент в Strata.** Собственные MoE/attention ядра покрывают те же роли; sampling/спекулятив уже реализованы (`--seed`, coupled draft и т.д.).

**e) Установка.** pip в контейнере возможно (wheel/JIT), но без точки интеграции в Strata бесполезно.

**f) Безопасность.** Apache-2.0, крупный проект; JIT-компиляция ядер при первом запуске (кэш) — обычная практика.

**g) Гипотеза.** На нашей нагрузке выигрыш не ожидается: MoE grouped GEMM у Strata свой и уже под Q4_K, attention int8 — свой. FlashInfer полезен как компонент vLLM/SGLang-трека, а не Strata.

**h) Статус: NOT-APPLICABLE** для Strata (нет пути интеграции; дублирует собственные ядра движка). Держать в фоне для любого будущего vLLM-эксперимента (см. п.11/22).

**i) Тест.** Не применим. Откат не требуется.

---

## 14. Marlin / Humming

**Marlin** — `IST-DASLab/marlin`, https://github.com/IST-DASLab/marlin (VERIFIED README): «Mixed Auto-Regressive Linear kernel» — FP16×INT4 GEMM, «close to ideal (4x) speedups up to batchsizes of 16–32». Apache-2.0, 1.2k stars, 14 коммитов (проект 2024 г., arXiv:2408.11743; страница не показывает дату последнего коммита — не выдумываю). Требует cc ≥ 8.0 (Ampere/Ada), CUDA ≥ 11.8, torch ≥ 2.0. Формат: weight-only INT4 с групповыми скейлами (экспорт `checkpoint.marlin.g128`, groupsize 128; свой улучшенный GPTQ в `gptq/`). AWQ, zero-points и **GGUF Q4_K на странице не упомянуты** (VERIFIED отсутствие). Фон: llama.cpp использует Marlin W4A16 как fallback для NVFP4 на SM80–SM90 (PR #22196) — https://gpuwerk.com/blog/nvfp4-vs-mxfp4-vs-fp8/ (VERIFIED сниппет).

**Humming** — НЕ форк Marlin, а новая JIT-библиотека GEMM-ядер проекта vLLM: `vllm-project/humming`, https://github.com/vllm-project/humming (VERIFIED README): Apache-2.0, 390 stars, 370 коммитов, анонс vllm.ai от 2026-10-21 («Announcing Humming: Fast, Flexible Kernels for Quantized Inference»). Поддержка «every NVIDIA architecture from SM75 onward»; BF16/INT4-активации с SM80+ (наш SM86 покрывается), FP8 с SM89+, FP4 с SM100+. Форматы: WNA16, W8A8, W4A8, W4A4, MXFP4/MXFP8, NVFP4; dense + MoE grouped GEMM. Установка: `pip install humming-kernels` (или `[cu12]`/`[cu13]`; cu13 требует PyTorch 2.11+ на Linux). В vLLM заменил Marlin для 8-битных активаций: «Marlin no longer supports 8-bit activations. Use `--quantization humming`» — https://docs.vllm.ai/en/stable/configuration/env_vars/ (VERIFIED сниппет). GGUF k-кванты — не упомянуты (VERIFIED отсутствие).

**c/d) Совместимость с нашей моделью.** Оба проекта работают с GPTQ/AWQ/compressed-tensors-стилем квантования; **UD-Q4_K_XL / Q4_K_M (GGUF k-кванты) не поддерживаются** ни Marlin, ни Humming (VERIFIED отсутствие упоминаний GGUF). Эквивалента в Strata не нужно — собственные Q4_K/Q6_K grouped GEMM ядра уже реализованы.

**e/f)** Установка — контейнер (pip/docker), безопасность: Apache-2.0 у обоих; Marlin — самостоятельный `.cu` файл без зависимостей.

**g) Гипотеза.** Применение потребовало бы переквантования модели (INT4 gs128 compressed-tensors) — запрещено (нет изменений квантования) и ломает сравнение движков на одном кванте. Существуют готовые переквантованные варианты сообщества (например, `Minachist/Qwen3.8-Flash-Next-INT4-Mixed-AutoRound` с vLLM-патчами под 2–4×24GB: decode 95–99 tok/s на 3×3090, 117–141 с MTP; prefill ~5900 tok/s @39k; KLD vs BF16 mean 0.0147/0.0117; лицензии: веса — Qwen Community License 1.0, патчи Apache-2.0) — https://huggingface.co/Minachist/Qwen3.8-Flash-Next-INT4-Mixed-AutoRound (VERIFIED card). Это ниже нашего baseline decode 110–115 tok/s на одной 3090.

**h) Статус: NOT-APPLICABLE** (несовместим формат весов с GGUF; путь использования = смена кванта → запрещено).

**i) Тест.** Не применим. Откат не требуется.

---

## 15. CUDA Graphs

**a/b) Фон.** NVIDIA: «Optimizing llama.cpp AI Inference with CUDA Graphs» — механика: GGML-граф → захват CUDA-графа → replay без launch-overhead — https://developer.nvidia.com/blog/optimizing-llama-cpp-ai-inference-with-cuda-graphs/ (VERIFIED). Ограничения llama.cpp: «CUDA graphs in llama.cpp are currently restricted to…» — issue о shape-stable padded ubатчах для multi-slot decode https://github.com/ggml-org/llama.cpp/issues/27009 (VERIFIED сниппет, 2026-08-13).

**c)** На GA102/SM86 CUDA Graphs полностью поддержаны (compute capability не влияет на Graphs — INFERENCE, общеизвестно; CUDA 13.0 в контейнере ок).

**d) Эквивалент в Strata v0.2.26: УЖЕ ЕСТЬ, и это дефолт.** `strata generate --help` (VERIFIED локально): `--no-capture` («run the layers directly instead of replaying graphs» — A/B-плечо), `--no-token-graph` («two graphs per layer (the host launches each) instead of one per token»), `--graph-only` («replay the 48 `pre` graphs…»), `--gpu-only-full` («replay pre+post for all 48 layers plus the LM head… THE TRUE PER-TOKEN GPU FLOOR»), `--gpu-stages` (захват слоя как трёх графов mixer/ffn+router/post и замер снаружи), `--stage-timing` (per-stage KERNEL-COUNT shares — способ проверить, что графы реально захватываются). Плюс спекулятивные окна: у каждого окна/размера свой граф (`--lookup-max-t`: «each extra window size costs a graph (~20–35 MiB of VRAM)»).

**e)** Ничего ставить не нужно.

**f)** —

**g) Гипотеза для 3090.** Графы уже включены; их эффект перекрывается стримингом экспертов (copies по PCIe вставлены между графами). Остаточная гипотеза — только проверка, что текущий профиль действительно на графах (не случилось ли откатов на host-launch из-за какого-нибудь флага/среды), и что число графов не раздуло VRAM в ущерб слотам экспертов (каждое лишнее окно lookup = −20–35 MiB экспертного кэша → чуть ниже hit-rate 71%).

**h) Статус: ALREADY-IN-ENGINE.** Доказательство: флаги help (выше) + отсутствие любого «включателя» графов — они дефолт.

**i) Тест.** Микротест: `--stats`/`--stage-timing` (сначала `--gpu-only-full`) на RTX 3090 — убедиться в capture (KERNEL-COUNT без host-gap-артефактов); затем A/B: baseline vs `--no-capture` и vs `--no-token-graph` на фикстуре REF-0 (32K и 128K, 3 тёплых повтора). Гипотеза-кандидат: убрать один lookup-size из `--lookup-sizes 7,8,12,16` и проверить, не вырастет ли hit-rate экспертов быстрее, чем упадёт acceptance (порог ≥3% decode, качество неизменно — verify без потерь). Откат: вернуть аргументы golden-профиля (план `2026-12-04-gpu-lab-golden-baseline.md` требует сверять effective argv).

---

## 16. NCCL Custom All-Reduce (2× RTX 3080 без P2P)

**a/b) Фон.** NCCL без P2P уходит на shared-memory транспорт: «Even with P2P disabled, NCCL falls back to shared system memory (/dev/shm)» — https://github.com/isaac-sim/IsaacLab/issues/4011 (VERIFIED сниппет); отчёт о зависании NCCL 2.30.4 на 2×GPU c переходом «transport changes to shared memory» — https://github.com/local-inference-lab/rtx6kpro/issues/15 (VERIFIED сниппет); NCCL PR #1922 (Windows): NET-путь используется, когда недоступны и P2P, и SHM — https://github.com/NVIDIA/nccl/pull/1922 (VERIFIED сниппет). Custom all-reduce vLLM эффективен в основном с NVLink: форк Avesed — «With NVLink, custom all-reduce gives +7–10% per decode step over NCCL», а без NVLink — «add `--disable-custom-all-reduce` or use `--pipeline-parallel-size 2`» (VERIFIED README).

**c)** На потребительском Ampere без P2P any all-reduce пойдёт через pinned host memory: две копии PCIe + CPU-стейджинг на каждый слой.

**d) Эквивалент в Strata: свой транспорт, NCCL не используется.** Layer-split — это pipeline, не TP: «A token crosses from one card to the next once per verify window (a few hundred KB through pinned RAM)», «No NVLink or peer-to-peer access is needed, cards on x4 or x1 slots work» — docs/MULTI_GPU.md v0.2.26 (VERIFIED https://raw.githubusercontent.com/Niko1221/Strata/v0.2.26/docs/MULTI_GPU.md). Peer-режим: PR #7310 добавил direct GPU-to-GPU PCIe-сигнализацию через mapped host флаги + `__threadfence_system()` (см. п.18). NCCL в help/доках Strata не упоминается.

**e/f)** — (ничего не ставим; сторонних блобов нет).

**g) Гипотеза.** Отрицательная: per-layer all-reduce через SHM на x16+x8 добавит латентность на каждый слой, тогда как layer-split обменивается лишь раз в verify-окно. Для MoE со стримингом экспертов TP-allreduce тем более невыгоден.

**h) Статус: NOT-APPLICABLE** (Strata использует собственный пайплайн/пинned-RAM/doorbell-транспорт; NCCL не нужен и несовместим с моделью коммуникаций движка).

**i) Тест.** Не применим. Откат не требуется.

---

## 17. Tensor Parallelism (`--split-mode row` у llama.cpp)

**a/b) Фон.** llama.cpp: режимы сплита layer/row(/tensor) документированы — https://github.com/ggml-org/llama.cpp/blob/master/docs/multi-gpu.md (VERIFIED наличие дока); «split mode row» существует «for 2.5 years» и режет тензоры по строкам — https://github.com/ikawrakow/ik_llama.cpp/discussions/1247 (VERIFIED сниппет); в 2026 у llama.cpp появились ещё «Split Mode Graph» и tensor-режим (обзор https://medium.com/@jagusztinl/llama-cpp-performance-breakthrough-for-multi-gpu-setups-04c83a66feb2 — VERIFIED сниппет). TP требует обмена активациями/all-reduce каждый слой.

**c)** Для 2×3080 (x16 + x8) без P2P обмен каждый слой = через pinned RAM; асимметрия линков усугубит (медленный x8 станет критическим путём каждого слоя).

**d) Эквивалент в Strata: отсутствует.** Ни `--split-mode row`, ни TP в help нет; есть только layer-split (`--layer-split`, `--trim-stage-weights`, `--pipeline-windows`) и peer/`--expert-cache-device*` (VERIFIED help). MULTI_GPU.md TP не упоминает.

**e/f)** —

**g) Гипотеза.** Против layer-split на нашей паре: per-layer sync дороже раз-в-окно handoff (сотни KB). Плейбук фиксирует, что TP иногда выигрывает у layer-split, но на 4 картах и другой модели (GLM-5.3-Flash: 48.3 → 66–68 tok/s; см. п. «Playbook») — перенос на 2 карты без P2P не обоснован. Дополнительный блокер: поддержка Qwen3.8 Flash Next (MoE, PLE/QSA/GDN-архитектура) в llama.cpp не подтверждена (для плотной Qwen3.8-27B и Qwen4-35B llama.cpp-сборки с DFlash2 существуют — https://github.com/Travellerr0x/qwen4-35b-8gb-vram, https://zedongpeng.com/blog/2026/qwen38-4090-decode/ — VERIFIED сниппеты; именно про Flash-Next MoE — NOT FOUND).

**h) Статус: NOT-APPLICABLE** (нет TP в Strata; в llama.cpp не подтверждена поддержка самой модели; ожидаемый эффект на 2×3080 без P2P — отрицательный).

**i) Тест.** Не применим в этом цикле. (Если появится подтверждение llama.cpp-поддержки Flash Next — сначала микротест загрузки, затем A/B layer vs row на 32K.) Откат: docker-контейнер/профиляgolden.

---

## 18. Expert Parallelism; Strata PR #7310 «peer experts»

**a/d) Статус апстрима — VERIFIED (локальный захват API + https://github.com/Niko1221/Strata/pull/7310).** PR #7310 «[Engine] peer_experts: unified zero-P2P direct hardware signaling & autonomous dual-GPU decode window»: **merged 2026-12-02T06:57:47Z** (→ входит в v0.2.26 от 2026-12-04; тег = 119f81f2), +756/−55, 14 файлов, base main. Содержание (из body PR):
1. `STRATA_PEER_DIRECT_SIGNAL=1` — direct hardware GPU-to-GPU PCIe flag handoff: `PeerExperts::launch()`, `scatter_rows_and_signal_f32()`, `signal_stream_done()` сливают scatter строк с `__threadfence_system()` и mapped host completion-флагом — первичный GPU поллит «в железе», без per-layer host spin-wait (`cudaStreamQuery`).
2. `STRATA_PEER_AUTONOMOUS=1` — автономное dual-GPU decode-окно через mapped PCIe doorbells (`Verifier`, `PeerExperts`, `generate.cpp`), работает даже когда эксперты spill за обе карты.
3. Тюнинг на паре RTX 5080 Gen5 x16 + RTX 4060 Ti Gen4 x2 (Windows, p2p=0), Qwen 3.8 Flash-Next Swift-IQ2_XS: 22.11 → 54.48 tok/s (2.46x, дефолт `--mmap-experts`), → 192.00 (9.13x, `--spec 4 --resident-experts` + `STRATA_PEER_HOT=0.0` + `STRATA_ROUTE_TAIL_SKIP=7` + `STRATA_ADAPT_OVERLAP=1` + `STRATA_ADAPT_SIGNAL=copy`), → 232.63 tok/s при `--spec 8 --resident-experts --ram-keep-gib 8` + `STRATA_DF_PDL=1`.
4. Автодетект асимметричной пары (`asymmetric_dual_gpu_info()` в terminal/setup.py) + `--peer-asymmetric-tune` записывает рекомендованные env в cfg.
Смежный PR #7100 «Cache frequently streamed Inkling experts in pinned RAM» (тоже merged 2026-12-02): opt-in `STRATA_INK_DYNAMIC_PINNED_MIB` — pinned-кэш часто стримимых экспертов (VERIFIED pr7100.json).

**b) Требования.** P2P НЕ нужен (PR спроектирован под `p2p=0`); resizable BAR не упоминается — сигнализация через mapped host memory (userspace). На Linux pinned-память ограничивает `mlock`/rlimit (`ulimit -l`) — поднимается внутри контейнера (userspace), host менять не надо.

**c) Совместимость с 2×3080.** Флаг `--peer-device N` есть в help v0.2.26 (VERIFIED локально; «a second GPU as an adaptive expert-cache tier (rows over P2P…)» — т.е. экспертные **данные** ходят обычными cudaMemcpy, сигнализация — по PR #7310). Асимметрия x16+x8 — ровно кейс `--peer-asymmetric-tune` (горячие эксперты на быстрой карте, `STRATA_PEER_HOT=0.0`). Ограничение MULTI_GPU.md: `--peer-device` не работает с `--pipeline-windows` и с layer-split (VERIFIED).

**e)** Только env/флаги внутри контейнера.

**f)** Код в мердже Strata (MIT), без блобов.

**g) Гипотеза для лабы.** Прямой аналог замеренного кейса PR (асимметричная пара без P2P, MoE, спекулятив). Наша база: peer-режим на 2×3080 ещё тюрится (план golden: «завершить проверку C peer-device (резервы 4096/6144, prefill rows…)»). Ожидание: на C (2×3080) `STRATA_PEER_DIRECT_SIGNAL=1` + `STRATA_PEER_AUTONOMOUS=1` уберут host-s settle-накладные расходы per-layer; прирост будет зависеть от hit-rate peer-тира; на A/B одиночных картах — не применимо. Важно из PR: выигрыш сильно зависит от `--ram-keep-gib` (page-locking!) — в контейнере проверить фактический pinned (строка `pinned … GiB` в логе), при cgroup-лимите память может не залочиться целиком.

**h) Статус: ALREADY-IN-ENGINE / APPLICABLE-TEST-IN-CONTAINER** (env-оптимизация; менять ничего на HOST не нужно).

**i) Тест.** Микротест: одна сессия 1K токенов на C с логом peer-тира, сверить `pinned`, отсутствие per-layer `cudaStreamQuery`-spinner в логе; затем A/B на C: golden vs `+STRATA_PEER_DIRECT_SIGNAL=1 STRATA_PEER_AUTONOMOUS=1` (и отдельно `--peer-asymmetric-tune`-набор из PR) на 32K/128K, 3 повтора, порог ≥3% + контроль качества (window-hashes/качество-гейт лабы). Откат: снять env (дефолт не меняется), вернуться к профилю golden. Не совмещать с `--pipeline-windows` (несовместимо с peer-device).

---

## 19. DFlash2 / MTP / DSpark

**Что такое DFlash2.** Это drafter-формат/механизм спекулятивного декода, ставший междвижковым стандартом: NVIDIA NIM для Alpamayo — «DFlash2 proposes seven draft tokens» (VERIFIED https://docs.nvidia.com/nim/alpamayo/speculative-decoding); Reflection Developer Docs («The DFlash2 drafter speeds up Beam's generation», VERIFIED https://developers.reflection.ai/speculative-decoding); LM Studio включает DFlash2 через обычный Speculative Decoding с двумя GGUF-файлами (VERIFIED https://habr.com/ru/articles/1073504/); llama.cpp-связки с DFlash2-драфтером GGUF (VERIFIED https://github.com/Travellerr0x/qwen4-35b-8gb-vram); измерение Qwen3.8-27B на 4090 — 322 tok/s с DFlash2 (VERIFIED https://zedongpeng.com/blog/2026/qwen38-4090-decode/). Родственный проект: «DFly2» от AngelSlim (Tencent) — драфтер-чекпойнты `DS-V4.1-Flash-DFly2-B6`, «each draft layer reads the KV cache», vLLM support «in progress» (VERIFIED https://huggingface.co/AngelSlim/DS-V4.1-Flash-DFly2-B6). Ранее журнал лабы отмечал «DFly2 не найдена как проект» — теперь найдена (HF-чекпойнты, отдельный формат).

**MTP.** Родной draft-слой модели; Strata: «MTP drafts up to…», verify-окно `--spec N`, `--spec-min-p` (help). В release 0.2.25 MTP подаётся как опция «which makes answers faster and leaves them unchanged» (VERIFIED releases.json).

**DSpark.** НЕ часть Strata и НЕ формат Strata. Это **обученный draft-head** для спекулятивного декода от Avesed под vLLM: `Avesed/Qwen3.6-27B-DSpark` — 4B параметров BF16, apache-2.0, теги «dflash», сёрвится методом `"method":"dspark"`, num_speculative_tokens=7 через `ghcr.io/avesed/vllm-ampere-optimized`; ~2x decode на английском, на длинных off-distribution промптах «accepted almost nothing»; 2026-10-09 перезалив safetensors (было ~20% нулевых строк embed_tokens) (VERIFIED https://huggingface.co/Avesed/Qwen3.6-27B-DSpark и README форка). Существует только для Qwen3.6-27B (и DSpark-вариант у NInfer для Inkling-2-Mini — VERIFIED README ninfer). Для Qwen3.8 Flash Next DSpark-чекпойнт **NOT FOUND** (запрос: `Qwen3.8 Flash Next DSpark`).

**В Strata v0.2.26 всё уже есть (ALREADY-IN-ENGINE; VERIFIED help):** `--draft mtp|dflash2`, `--draft-model PACK` (сборка пакета `tools/dflash2_pack.py`), `--draft-fallback mtp|none`, `--draft auto` + `--draft-rule df2|mtp|learn` (выбор драфтера на запрос), `--draft-conf P` (порог произведения вероятностей селектора), `--draft-cap N` (макс. окно, по картам), `--spec`/`--spec-min-p`/`--spec-follow`, `--mtp-q4 all|proj|head` (4-битные копии драфт-слоя), `--mtp-draft-vocab FILE` (файл подмножества словаря драфт-головы `rt/draft_vocab.bin`), `--suffix-draft` (prompt-lookup), `--lookup-max-t`/`--lookup-sizes`/`--lookup-chain`, `--coupled-draft`. Рекомендации под Qwen3.8 Flash Next = golden-профиль лабы: DFlash2 Q4_0-selq4, spec 8, conf 0.85, lookup-max-t 16, lookup-sizes 7,8,12,16 (VERIFIED локально). Локальные замеры: «DFlash2 SM86 table v1/v2: +2.30%/+1.32% — ниже порога 3%», «MTP 68.2–72.3 tok/s — не заменять DFlash2» (VERIFIED journal 2026-12-01).

**Фоновые идеи извне (не в Strata):** Infernix использует «Inco AI's DFlash2, 8 бит, 776 MB для Flash-Next — 5–17% быстрее, чем родной MTP модели» и Tencent DSpine («12–17% быстрее на коде») (VERIFIED README Infernix, п.21); Playbook: кириллический draft-словарь поднял acceptance 32% → 54% (VERIFIED п. «Playbook»).

**g) Гипотезы для лабы.** (1) Sweep `--draft-conf`/`--spec-min-p` вокруг 0.85 и `--draft-cap` (исторически был `--draft-cap 16`, который Control не передавал — проверить effective argv; план golden это прямо требует). (2) Если в рабочей нагрузке много русского текста — вариант draft-словаря (`--mtp-draft-vocab`) как A/B: это меняет только drafting, не финальные токены (verify без потерь), риск только по скорости. (3) DFlash2-пакет с другим битрейтом селектора — уже отклонено лабой (+1.32–2.30% < 3%), не повторять без новой гипотезы. DSpark/DSpine/DFly2 — недоступны в Strata и/или не для нашей модели.

**h) Статус: ALREADY-IN-ENGINE** (DFlash2+MTP+lookup). DSpark: **NOT-APPLICABLE** (нет чекпойнта под Flash Next; в Strata метода dspark нет). DFly2/DSpine: **NOT-APPLICABLE** (чужие экосистемы vLLM/Infernix).

**i) Тест.** Микротест: на A (3090) `--spec-follow` фикстура — acceptance/окна при conf 0.80/0.85/0.90; затем полный A/B 32K+128K, 3 повтора, порог ≥3% decode и контроль качества; откат — аргументы golden.

---

## 20. NInfer-3090

**a)** `ashalliants/ninfer-3090` — форк `Don-Chad/ninfer-3090`; https://github.com/ashalliants/ninfer-3090 (VERIFIED README): специализированный C++20/CUDA inference-сервер (OpenAI/Anthropic API) под RTX 3090 (sm_86) и Tesla V100 (sm_70, только Linux-сборка). 115 stars, 19 forks, 3 958 коммитов; релизы v0.16.0 упоминаются с перемеренными бенчами от 2026-10-14 (дата последнего релиза на странице не видна — не выдумываю). Лицензия: LICENSE-файл есть, тип со страницы не виден (INFERENCE: тип не подтверждён). Прекомпилированные архивы Windows x64 и Linux x64; сборка: CUDA 12.8+, CMake 3.28+, MSVC 14.4x/GCC 13.

**b)** Собственные SM86-ядра, CUDA Graphs, paged KV с общим пулом, 7 форматов KV (bf16, int8, fp8, rk8v4, k8v4, nvfp4, rk4v4), n-gram copy drafting, DFlash2 (`--draft-tokens 7`, acceptance 85.7% на фикстуре) и MTP3, DSpark для Inkling-2-Mini; когорты C1–C8 (батчинг). Формат модели — собственный `.ninfer` v3 (конвертер `tools/convert`, GGUF конвертируются; для Inkling-2-Mini — «lossless, byte-for-byte»).

**c)** Цели строго RTX 3090/V100; модельный ряд: Qwen3.8-27B (dense, рекомендованная, 17.68 GiB, «194.6 tok/s code / 133.2 chat», «up to 2.1x faster than llama.cpp»), Qwen3.6-35B-A3B, Ternary Bonsai 2/2.5, Inkling-2-Mini, Qwen4-35B-A3B (V100). **Qwen3.8-Flash-Next — только «preview, Windows», IQ2_XS («512-expert MoE at 2 bits per weight, all 33 GiB of experts pinned in host RAM»)** (VERIFIED README). HN-обсуждение прямо сравнивает с Strata: «strata is a little slower… ninfer-3090 is very optimized for a Qwen 3.8» (VERIFIED https://news.ycombinator.com/item?id=49958120).

**d)** Эквивалентов наших функций (PLE/QSA/peer-experts) в ninfer нет; наоборот, ninfer — источник идей (формат KV rk4v4 и т.п.).

**e)** Контейнерно можно (Linux-архив), но…

**f) Безопасность.** Бинарно-первичные релизы для sm_86 (гарантий source-сборки нет); launcher по умолчанию 127.0.0.1, но `NINFER_HOST=0.0.0.0` открывает «unauthenticated» сервер в LAN (VERIFIED README); проект спонсируется NeverMetered (платный хостед-сервис) (VERIFIED README); телеметрия не заявлена.

**g)** Для нашей задачи (MoE Flash Next, GGUF UD-Q4_K_XL, Linux-контейнер) подходящей конфигурации нет: Flash Next только preview/Windiows/2-bit (смена кванта — запрещено), плотная 27B — другая модель.

**h) Статус: NOT-APPLICABLE** (замена движка = смена модели/кванта/формата; ниже наш baseline по релевантной конфигурации). Полезен как внешний референс скорости плотного 27B на 3090 и как источник приёмов.

**i)** Не тестируем. Откат не нужен.

---

## 21. Infernix (анализ исходников/проекта)

**a)** `Wallawalla47/Infernix`, https://github.com/Wallawalla47/Infernix (VERIFIED README): **это inference-движок** (C++/CUDA, single-GPU, агентный, Windows-first; НЕ дистро). Форк/наследник NInfer: читает `.ninfer` и собственные `.infernix` (GGUF конвертируются bit-exact). Apache-2.0. 340 stars, 48 forks, 2 980 коммитов, 11 issues. Релиз-зипы `infernix-<version>-windows-x64.zip` (конкретный номер на странице не показан — не выдумываю); бенчи датированы 2026-11-27/28 и 2026-11-29/30 — активный проект. Сторонний док с CLI-референсом: https://infernixllm.com/ (VERIFIED сниппет).

**b/c)** Тюнинг под **RTX 5090 / RTX PRO 6000 Blackwell (sm_120a)**: «release binary — RTX 50-series only, NVIDIA driver 580 or later», «CUDA 13.2 miscompiles sm_120a code» (поэтому сборка на CUDA 13.4); **Ampere/sm86 не заявлены**. Модели: Qwen3.8-Flash-Next (эксперты 63 GiB NVFP4 / 46.9 GiB IQ3_S стримятся из RAM с VRAM-кэшем и SSD-тиром), Qwen3.8-27B, Qwen3.6, Qwen3.5-122B-A10B, Inkling 2 Mini. Драфтеры: **DFlash2 (Inco AI's, int8, 776 MB для Flash-Next — «5–17% faster than the model's own MTP»)**, DSpark, MTP, Tencent DSpine («12–17% faster on code»), n-gram тома (52.4 GB FP8). Фичи: `--vram-past-budget` (+~0.6 GiB VRAM поверх бюджета Windows), префикс-кэш VRAM/RAM/диск (84–91% хитов в агентных реплеях), `--spec auto`, INT8 KV, `--max-context auto`.

**d)** Эквиваленты в Strata: expert streaming RAM→VRAM — есть; INT8 KV — есть (`--kv int8`); префикс-кэш — есть (`--prompt-cache*`); `--spec auto`-аналог — `--draft auto` + `--draft-rule learn`. Чего нет в Strata: SSD-тир экспертов, DSpine, DRaftervolumes такого размера.

**e/f)** Только Windows/Linux-сборки самого проекта; для нас установка бессмысленна. Apache-2.0, телеметрия не заявлена.

**g)** Прямое применение = 0 (не собирается/не таргетируется под sm86). Полезные идеи для проверки в Strata: (1) DFlash2-драфтер в 8-битном варианте (в нашей lab-конфигурации селектор Q4_0-selq4; прирост 5–17% над MTP у Infernix согласуется с нашим выводом «не заменять DFlash2 на MTP»); (2) SSD-тир экспертов — у нас hot-set в RAM, тема закрыта baseline'ом.

**h) Статус: NOT-APPLICABLE** (hardware mismatch: только RTX 50/sm_120a; смена формата модели).

**i)** Не тестируем. Откат не нужен.

---

## 22. Lucebox

**a)** `Luce-Org/lucebox`, https://github.com/Luce-Org/lucebox (VERIFIED README): открытый **inference-движок** для гетерогенного/потребительского железа (движок вендорской рабочей станции «Lucebox Zero 495», https://www.lucebox.com/engine — «Apache 2.0, on GitHub»). Лицензия Apache-2.0. 3.0k stars, 310 forks, 2 166 коммитов, 30 issues, 98 PR — активный (страница обновляется; конкретный релиз-тег на странице не показан — не выдумываю).

**b)** Ядра HIP под RDNA4/RDNA3.5 + CUDA-билд («runs on NVIDIA GPUs from Volta onward; CI tests it on a DGX Spark»; community-tested RTX 4090/5090/**3090**/2080 Ti). Техники: спекулятивный декод (DFlash2 для Qwen 27B, MTP для Flash-Next, DSpark для DeepSeek/Inkling), **PFlash — «спекулятивный префилл»** (сжатие длинных промптов до префилла, первый токен «3.7x sooner on average»), **KVFlash** (KV paging в системную память, «decode speed flat from 64K to 256K»), paged attention, continuous batching, prefix cache («up to 92.2% on AgentX»), Megakernel в optimizations/. Формат: **GGUF** (например Qwen3.8-27B-UD-IQ4_XS) + mtp.safetensors драфтеры. Заявленные скорости: Qwen 3.8 **Flash-Next 84.8 tok/s**, Qwen3.8-27B 108.6 tok/s; «faster than llama.cpp, Strata and DwarfStar on the same hardware».

**c)** Для нас: CUDA-билд должен работать на sm86 (Volta+), Docker-образы `ghcr.io/...:cuda12`; но тюнинг вендора — под AMD (two-chip R9700+iGPU), под NVIDIA заявлен CI на DGX Spark (sm_121) и community-3090. CUDA 12-образ в контейнере с хостовыми либами драйвера 620.70.06 — совместимо (driver≥билд).

**d)** Эквиваленты/пересечения со Strata: спекулятив+MTP есть, KV streaming есть, prefix cache есть. Уникальное у Lucebox — PFlash (speculative prefill). В Strata аналога speculative prefill нет (VERIFIED help/docs отсутствие).

**e)** Контейнер: docker :cuda12 или сборка из исходников (cmake) — внутри контейнера, host не трогается.

**f)** Apache-2.0, исходники открыты; телеметрия не заявлена; осторожность — маркетинговые числа вендора (сравнение «faster than Strata» не на нашем железе/кванте).

**g) Гипотеза.** Честный engine-A/B на **том же GGUF** (UD-Q4_K_XL) на RTX 3090: у Lucebox заявлено 84.8 tok/s на Flash-Next — против нашего baseline 110–115 tok/s со спекулятивом у Strata заявленное число ниже; интерес не в «быстрее ли», а в проверке KVFlash (плоский decode 64K→256K) против нашего `--kv-resident` и PFlash против нашего prefill-пайпа на длинных промптах. Ожидание: паритет или проигрыш по decode, возможный выигрыш по TFT на очень длинных промптах.

**h) Статус: APPLICABLE-TEST-IN-CONTAINER** (низкий приоритет; container-only; same-quant сравнение допустимо правилами). Не подменять сравнение квантов.

**i) Тест.** Микротест: поднять :cuda12-образ в контейнере, загрузить UD-Q4_K_XL 1K-токен smoke, замерить decode/принятие; затем A/B против Strata golden на 32K/128K/256K (decode, TTFT, энергия/токен), 3 повтора. Откат: остановить контейнер; Strata-профиль не меняется.

---

## «Inference Optimization Playbook»

**Найден: `alesha-pro/inference-optimization-playbook`**, https://github.com/alesha-pro/inference-optimization-playbook (VERIFIED README): «field notebook for tuning LLM inference on consumer GPUs» — именно про «making huge MoE LLMs fast on consumer GPUs» на rigs типа 4× RTX 3090 с экспертами в RAM. MIT, 152 stars, 26 forks, 7 коммитов; структура: `playbook/` (15 глав), `ledger/` (138 гипотез с вердиктами «worked / failed / works only under conditions» и тегами условий), `cases/`, `protocol/`, `tools/` (route_sim.py, fit_cost.py), оформление как skill для кодинг-агентов. (Альтернативные кандидаты, если владелец имел в виду статью: Runpod «LLM Inference Optimization Playbook» 2026-11-10 https://www.runpod.io/articles/guides/llm-inference-optimization-playbook и Microsoft «LLM Inference Optimization Stack» https://techcommunity.microsoft.com/blog/appsonazureblog/the-llm-inference-optimization-stack-a-prioritized-playbook-for-enterprise-teams/4498818 — оба VERIFIED как существующие; но по содержанию (consumer-GPU MoE, DFlash2, expert cache) под наш контекст подходит именно alesha-pro.)

**Гипотезы плейбука, применимые к этой лабе (с числами автора):**
1. **Стоимостная модель** «time = constant + misses × cost of a miss» и выбор «где обслужить miss» (CPU-канал vs PCIe-копия) — у лабы уже есть ответ (пул CPU не узкое место, PCIe-стриминг быстрее); использовать как рамку для peer-тира (п.18).
2. **Prefill: DMA из pinned RAM + авто-чанкинг** — DeepSeek 32K prefill 430 → 2 199 tok/s; **сбор K/V в VRAM раз на чанк** — 3.3x на 64K prefill. У нас prefill ≈2 400 tok/s и уже есть `--prefill auto:32768`, pinned-арена; остаточная гипотеза — `STRATA_PREFILL_HELP=1` на сплите C и сверка, что чанки 32768 не вытесняют экспертные слоты (кэш «может одолжить буферы» — help).
3. **Кириллический draft-словарь: acceptance 32% → 54%** — применимо к `--mtp-draft-vocab`/DFlash2-паку, если в нагрузке есть русскоязычные промпты (безопасно для качества — verify).
4. **INT8 KV + адаптивный MTP** (Ling: warm decode 120.3 → 143.8 tok/s) — у нас INT8 KV уже в golden; адаптивность уже есть (`--spec-min-p`, `--draft-conf`).
5. **CUDA graph per token** (Inkling 128.7 tok/s @344K) — уже дефолт Strata (п.15).
6. **TP вместо layer-split на 4 картах** (GLM: 48.3 → 66–68 tok/s) — на 2 картах без P2P не переносим (п.17).
7. **NVMe-стриминг: buffered reads +45–92% против O_DIRECT** — у Strata `--ple-io direct` (unbuffered, дефолт) vs `mmap`/`ram`; лаба уже на «PLE RAM», но для деградаций файлового кэша — готовое A/B-плечо (`--ple-io mmap`).
8. **Hot-expert профилирование/размещение** — реализовано в Strata (`--expert-profile[-save]`, `--expert-cache-per-layer`: 2.97% → 21.4%/70.4% hit на 8/64 слота/слой — help), осталось подтвердить на нашем трейсе.
9. **Ловушка квантов**: «quant benchmark 27% decode gain but real generation only 2%» — предостережение против трека п.14.
10. Автор прямо предупреждает: вердикты условные («the cheapest way to serve an expert miss flipped between models on the same rig») — переносить только с тегами условий.

**Статус: APPLICABLE** (источник гипотез; read-only, ничего не устанавливает).

---

## Сводная таблица

| № | Направление | Статус | Однострочное обоснование |
|---|---|---|---|
| 11 | SM86 ядра / vLLM Ampere Optimized | NOT-APPLICABLE | форк требует смены кванта (W4A16/W8A8); «SM8x Bench» NOT FOUND |
| 12 | FA2 Split-KV | NOT-APPLICABLE | нет пути интеграции в Strata; конфликт с int8 KV |
| 13 | FlashInfer | NOT-APPLICABLE | sm86 поддержан, но интеграции со Strata/llama.cpp нет |
| 14 | Marlin / Humming | NOT-APPLICABLE | GGUF k-кванты не поддерживаются; путь = переквантование (запрещено) |
| 15 | CUDA Graphs | ALREADY-IN-ENGINE | дефолт Strata; проверяем capture и стоимость лишних lookup-графов |
| 16 | NCCL custom all-reduce | NOT-APPLICABLE | Strata использует свой pinned-RAM/doorbell транспорт, без P2P |
| 17 | Tensor parallelism | NOT-APPLICABLE | в Strata нет TP; поддержка модели в llama.cpp не подтверждена; 2 карты без P2P |
| 18 | Peer experts (PR #7310) | APPLICABLE-TEST-IN-CONTAINER | в v0.2.26, opt-in env; ровно наш кейс асимметрии без P2P |
| 19 | DFlash2 / MTP / DSpark | ALREADY-IN-ENGINE | полный набор флагов; DSpark не для Flash Next и не в Strata |
| 20 | NInfer-3090 | NOT-APPLICABLE | .ninfer-формат; Flash Next только preview Windows IQ2_XS |
| 21 | Infernix | NOT-APPLICABLE | только RTX 50/sm_120a; идеи (DFlash2 int8, DSpine) — фон |
| 22 | Lucebox | APPLICABLE-TEST-IN-CONTAINER | Apache-2.0, GGUF, CUDA-билд; честный same-quant A/B, низкий приоритет |
| — | Inference Optimization Playbook | APPLICABLE (источник гипотез) | alesha-pro, MIT, 138 гипотез; 3–4 идеи переносимы как A/B |

## Главные оговорки
1. **Единственный реально новый, безопасный и адресный ход цикла — PR #7310 env-флаги** (`STRATA_PEER_DIRECT_SIGNAL=1`, `STRATA_PEER_AUTONOMOUS=1`, `--peer-asymmetric-tune`, возможно `STRATA_DF_PDL=1`) на C (2×3080): контейнер-only, откат = снять env. Все остальные «ускорители» (Marlin/Humming/FlashInfer/FA2/Ampere-fork) ведут к смене кванта или движка — вне правил stage 4.
2. Даты/версии, которых нет на увиденных страницах (последний релиз NInfer/Lucebox/Infernix, тип лицензии NInfer, последняя версия flash-attention), сознательно не выдуманы — помечены «не видна на странице»; при необходимости добрать точечно.
3. Числа из PR #7310 получены на другой паре карт (5080+4060 Ti) и Windows/WDDM; в LXC-контейнере с 200 GiB RAM дополнительно проверить фактический page-locking (`pinned GiB` в логе, rlimit mlock) — от него зависела половина выигрыша в PR.
