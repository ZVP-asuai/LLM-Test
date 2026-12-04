# GPU LAB — stage 4, digest 03: «System optimisation» (направления 23–31) + новые работы сообщества

Дата: 2026-12-04. Только настольное исследование (read-only). Сторонний код не запускался, репозиторий LLM-Test не изменялся, SSH/ct128.sh/host.sh не использовались.
Источники: docs/ и исходники Strata **v0.2.26** на GitHub (HTML/raw.githubusercontent.com; GitHub API — 2 вызова: дерево тега v0.2.26 и список issues/PR), поиск — локальный SearXNG (192.168.1.136:8888), страницы — WebFetch.
Маркировка: VERIFIED (URL) — подтверждено источником; INFERENCE — мой вывод; NOT FOUND — не найдено (запросы перечислены в конце).
Базовые негативные результаты лаборатории (CPU pool вариантов, K/V resident, K/V prefetch, меньший prefill chunk, cpu-share) учтены в «d) гипотеза» каждого раздела.

---

## 23. NUMA и CPU-pinning (EPYC 7452, 1 NUMA-узел)

**a) Механизм.** На single-socket Rome с одним NUMA-узлом кросс-узловых эффектов нет; значимы: (1) привязка spin-wait рабочих потоков пула к физическим ядрам без SMT-sibлингов; (2) группировка по CCD/CCX (7452: 8 CCD × 4 ядра, L3 16 MiB на CCX) для L3-локальности строк экспертов; (3) affinity прерываний PCIe root-порта GPU подальше от host-потока движка; (4) isolcpus/cpuset-«изоляция». best practice llama.cpp для одного узла: interleave/distribute не нужны («we generally want to interleave if we are using more than one NUMA node, otherwise it doesn't matter»), достаточно привязать процесс к узлу, ближайшему к GPU — у нас он один. VERIFIED: https://github.com/ggml-org/llama.cpp/discussions/19102

**b) Что уже есть в Strata v0.2.26.** Многое: пул по умолчанию = 1 worker на физическое ядро (без SMT), минус host-ядро, минус ещё одно при ≥17 ядрах, cap 32, уважает лимит CPU контейнера; workers spin-wait; двигаются только pool/host/aux-потоки (имена strata-pool-N, strata-host, strata-adapt, strata-io), потоки CUDA-драйвера подметаются через /proc/self/task. Флаги: `--pool-cores LIST`/`STRATA_POOL_CORES` (точная привязка, список вида `0,2,4,6`, `2-14:2`, experimental), `--pool-workers N`, `--pool-tasks N`, `--aux-cpus auto|LIST|off` (`STRATA_AUX_CPUS`, по умолчанию off; auto кладёт не-pool потоки на SMT-sibлинги host-ядра и свободные ядра), `STRATA_ADAPT_JOB_CPU`, `STRATA_AUX_STAGER=0`, `--host-core` (`STRATA_HOST_CORE`, Windows). NUMA-split пула включается только при ровно 2 узлах; «One node is exactly the pool as before and logs nothing». Движок сам ставит MPOL_LOCAL при numa_balancing=1 (`STRATA_NUMA_BALANCING=keep` — не наш случай: numa_balancing=0). Предупреждение: не оборачивать сервер в `numactl --cpunodebind`. VERIFIED: https://github.com/Niko1221/Strata/blob/v0.2.26/docs/DETAILS.md (разделы «CPU workers and thread placement», «Two sockets and NUMA», «Which logical processors», «Other threads»); исходники: engine/include/strata/kernels/cpu/numa_pool.hpp, platform/numa_balancing.hpp (raw.githubusercontent.com/Niko1221/Strata/v0.2.26/...). Измерения в docs: на Ryzen AI MAX+ пул на реальных ядрах дал 146 GB/s против 67 GB/s на «первых логических»; «24 workers decoded 44% slower than the default; 63 workers 35% slower» на 32-ядерном EPYC; `--aux-cpus auto` на **2x RTX 3080 20 GB, UD-Q4_K_XL, layer split** дал solo decode 79.7/80.4 vs 72.1/72.4 tok/s и two streams 90.8/90.7 vs 80.8/82.8 (+12%), context-switch host-потока 43.8k → 3.9k (DETAILS.md «Threads, sockets and sessions»).

**c) Контейнер vs HOST.** Внутри CT128: `--pool-cores`, `--pool-workers`, `--pool-tasks`, `--aux-cpus auto`, проверка startup-строки размещения. На HOST (нужно согласие владельца): affinity IRQ root-порта GPU (`/proc/irq/.../smp_affinity`; NVIDIA рекомендует разносить прерывания по CPU: https://enterprise-support.nvidia.com/s/article/what-is-irq-affinity-x), `iommu=pt` в cmdline ядра — в Strata-доке есть прямой замер: pinned-копии 7.7–9.2 GB/s при трансляции (DMA-FQ) против 12.3 GB/s с `iommu=pt`, «about 30% prompt speed» (DETAILS.md); isolcpus — host cmdline, ожидаемо мало (потоки и так пинятся).

**d) Гипотеза для этой лаборатории.** CPU pool уже 18 workers при cpuset 24 логических CPU; негативные результаты по «широкому пулу» согласуются с задокументированным спадом при перекрытии SMT/переподписке. Закрытые лабой пункты не реабилитируются. Не закрыто: (1) `--aux-cpus auto` — на идентичном классе GPU (2x3080 20GB) в доках +12% на двух потоках, у лабы не тестировался; (2) раскладка `--pool-cores` по границам CCX (24 логических из 24 физических ядер, без sibлингов, host-поток отдельно) + L3-локальность (синергия с STRATA_L3_PF, см. 26). INFERENCE: ожидаемый эффект decode +0–10% на мультипоточных сценариях, ~0 на одиночном decode, если пул уже корректно размещён.

**e) Статус: APPLICABLE-TEST-IN-CONTAINER** (`--aux-cpus auto`, `--pool-cores` по CCX); host-часть (iommu=pt, IRQ affinity) — **NEEDS-HOST-OWNER-APPROVAL** с высоким приоритетом у `iommu=pt` (есть документированный +30% prompt). Доказательства: b), c).

**f) Тест.** Микротест: startup-строки «CPU workers on logical processors …» и «strata aux cpus: …» при дефолте vs `--aux-cpus auto`; затем A/B по docs/BENCHMARK_PROTOCOL.md (README: https://github.com/Niko1221/Strata/blob/v0.2.26/docs/BENCHMARK_PROTOCOL.md) на полном UD-Q4_K_XL: дефолт / `--aux-cpus auto` / `--aux-cpus auto --pool-cores <24 физ. ядер>` (сначала читаю `lscpu -e` в CT для раскладки CCX). Риск: минимальный («moves threads only and never changes a result» — VERIFIED DETAILS.md). Откат: убрать флаги, рестарт.

**g) Безопасность.** Внешнего кода не требуется; numactl-обёртки не применять (см. b).

---

## 24. Pinned RAM и асинхронный DMA

**a) Механизм.** cudaHostAlloc/cudaHostRegister дают page-locked память: DMA без промежуточной копии, стабильная пропускная (lab: ~25 GB/s x16, ~13 GB/s x8). THP/2 MiB huge pages снижают TLB-miss на стороне CPU-вычислений; write-combined — для потоковых записей (в LLM-инференсе почти не используется). THP для memory-bandwidth-bound нагрузок — скорее «включено/always» (high single digits %): VERIFIED https://www.bigiron.cc/guides/transparent-hugepages-when-to-disable-and-when-to-keep ; «Containers inherit the host setting, so set it on the host» — оттуда же. Про огромные страницы как измеримую оптимизацию: https://ai.jakubjirak.com/p/huge-pages-llm-inference

**b) Что уже есть в Strata v0.2.26.** Почти всё: PinnedArena на Linux через `mmap(MAP_HUGETLB)` (2 MiB) с управлением THP через `STRATA_NO_ARENA_THP` (по умолчанию арена просит «no THP», =0 — просит THP); rings через `cudaHostAlloc(cudaHostAllocPortable)`; бюджет пина с учётом `ulimit -l` и `STRATA_PIN_RESERVE_MIB` (проверялось «4 GiB cudaHostRegister under ulimit -l 1 GiB»); guard'ы OOM `STRATA_PIN_GUARD` / `STRATA_PIN_RESERVE_GIB` (дефолт-резерв RAM, issue #1250 об OOM при page-locked копии); `STRATA_ARENA_PIN_GIB` (29 GiB дефолт на Windows), `STRATA_PARTIAL_PIN(_GIB)`, `STRATA_RESIDENT_PIN`, `STRATA_STAGE_PIN=1` (page-lock stage-буферов; на P100 +8%, но «Keep off until that is fixed» после порчи декода — VERIFIED DETAILS.md «Opt-in switches measured and left off»); KV-хост-копия: `STRATA_KV_HOST_REGISTER=1` форсирует cudaHostRegister (в sm_86-сетке НЕ включён как «not paying/mixed» — VERIFIED DETAILS.md, раздел RTX 30 series); `--ple-io ram` (lab уже включён); PLE-резидентность учитывает hugetlb-пул и MemAvailable (engine/include/strata/core/ple_residency.hpp). Лаба уже тестировала K/V prefetch (STRATA_KV_PREFETCH) без выигрыша — при этом док KV_PREFETCH.md (валидация именно на **2x RTX 3080 20 GB**, Qwen3.8-Flash-Next IQ3_S, 131K, INT8 KV, 32768 resident) показывает prefill −5.3% @32K и −4.1% @64K на длинных префиксах; если лаба тестировала на коротких промптах — пере-тест только на ≥32K. VERIFIED: https://github.com/Niko1221/Strata/blob/v0.2.26/docs/KV_PREFETCH.md , docs/SETTINGS.md (строки STRATA_NO_ARENA_THP, STRATA_PIN_*, STRATA_ARENA_PIN_GIB), docs/TROUBLESHOOTING.md (pinned/OOM), исходники core/pinned.hpp, core/pinned_ring.hpp, core/pin_budget.hpp.

**Опыт pinned в LXC.** cudaHostRegister/cudaHostAlloc работают в LXC как в Docker («Docker containers achieve almost native performance» — VERIFIED https://pureadmin.qub.ac.uk/ws/portalfiles/portal/614232274/40154423_Virtualization_Of_Accelerators_In_Cloud_Edge_Computing.pdf ); ограничитель внутри контейнера — memlock `ulimit -l` (учитывается движком: pin_budget.hpp). Отдельно: `--pcie-mode dma` + `STRATA_DMA_BATCH=1` (cudaMemcpyBatchAsync, CUDA 13.0+; у нас 13.0.88) — отправка групповых загрузок экспертов: submission-латентность −82.7%, total transfer −1.3%, «does not justify changing the default» — VERIFIED https://github.com/Niko1221/Strata/blob/v0.2.26/docs/BATCHED_DMA.md

**c) Контейнер vs HOST.** В контейнере: проверка `ulimit -l`, запуск с STRATA_DMA_BATCH / STRATA_KV_HOST_REGISTER / STRATA_NO_ARENA_THP=0 (переключение политики THP арены), STRATA_STAGE_PIN. На HOST/owner: host-level THP=always/madvise и резерв 2 MiB hugetlb (`vm.nr_hugepages`) — движок сам пробует MAP_HUGETLB и видит HugePages_Free (ple_residency.hpp); memlock-лимит контейнера правится в конфиге CT — согласие владельца.

**d) Гипотеза.** Главные пин-механизмы уже в движке и лабой использованы (ple-io ram, pinned KV). Негатив с K/V prefetch согласуется с docs при коротких контекстах; DMA_BATCH ожидаемо ~0 (доки); STRATA_KV_HOST_REGISTER уже измерен как «mixed» на sm_86 — не дублировать; STRATA_STAGE_PIN — риск бага, низкий приоритет. INFERENCE: ожидаемый прирост внутри контейнера ≈ 0–2%; больший потенциал у host-hugepages для CPU-вычислений пула (7452, 8-канальный DDR4) — но это уровень владельца.

**e) Статус: ALREADY-IN-ENGINE** (арена/THP/rings/budget), опциональный микротест **APPLICABLE-TEST-IN-CONTAINER**: STRATA_DMA_BATCH=1 (+--pcie-mode dma); memlock/hugetlb/THP-host — **NEEDS-HOST-OWNER-APPROVAL**.

**f) Тест.** Микротест STRATA_DMA_BATCH=1: A/B на одном длинном cold-промпте 32K (смотреть `strata prefill` время) + decode-контроль; риск низкий (ошибка submission валит движок — см. BATCHED_DMA.md, откат: снять переменную). Для KV_HOST_REGISTER: A/B на decode при 262K-контексте; откат аналогично.

**g) Безопасность.** Ничего стороннего; BATCHED_DMA.md ссылается на NCCL как источник идеи, код чужой не переносился (VERIFIED там же).

---

## 25. AVX2 / AVX-512 / PDEP / VNNI для CPU-вычислений MoE

**a) Механизм.** CPU-часть движка — деинтерквинг Q4_K/Q5_K/Q6_K/Q8_0 (K-quants) + dot-продукты для «просроченных» экспертов. Zen 2 (EPYC 7452): AVX2, FMA, BMI2 (PDEP есть), **нет** AVX-512 и **нет** AVX-VNNI. PDEP в K-quant путях llama.cpp-класса не задействован; в Strata поиск PDEP по docs/настройкам — **NOT FOUND** (запросы в конце).

**b) Что уже есть в Strata.** ISA-пробинг и поархитектурные дефолты: для sm_86 по умолчанию включена битовая сетка `STRATA_SM86_PERF` (`STRATA_ADAPT_NOWAIT`, `STRATA_ADAPT_LAG=2`, **`STRATA_CPU_IQ_ALL_EXACT1=1`** — AVX-2 декод i-quant gate/up строк, бит-в-бит, end-to-end +0.4…+2.5%, `STRATA_NO_AVXVNNI` — отдельный переключатель VNNI, на Zen 2 просто не сработает), `STRATA_QSA_ROWS`, `STRATA_B6_MMVQ_ROWS` и др.; есть AVX2/AVX512-версии i-quant ядер (iq_avx2.hpp, kq_avx2.hpp, nvfp4_avx2.hpp) — на Zen 2 берётся AVX2-путь автоматически. CPU-pool для UD-Q4_K_XL: «ggml AVX2 dot» для Q4_K/Q5_K/Q6_K/Q8_0; опция мульти-токен AVX2 `STRATA_KQ256=1` (QUANTS.md). Ключевое: пул уже работает на 84–97% от пропускной способности RAM, «One token per expert (most of decode) is at the RAM bound» — VERIFIED https://github.com/Niko1221/Strata/blob/v0.2.26/docs/QUANTS.md и DETAILS.md «Speed settings»/sm_86-раздел. Сборки: STRATA_PORTABLE / STRATA_ISA_FLOOR / STRATA_QUANT_AVX2_EXTRA — **NOT FOUND** в docs v0.2.26 (поиск «portable», «isa», «quant_avx2» по SETTINGS/DETAILS/SOURCE_INSTALL.md; ближайшее — зеркала-форки с AVX-512+BMI2 lane для IQ2, VERIFIED https://github.com/mw00/project-maya/blob/main/docs/SETTINGS.md — не наш путь).

**c) Контейнер vs HOST.** Пересборка движка не планируется; всё тестирование — env-переменные в контейнере. ISA-апгрейд (AVX-512) — смена железа, не применимо.

**d) Гипотеза.** Пул упирается в RAM-пропускную, не в ISA: узкое место — память (согласуется с негативными результатами лабы по pool-вариантам и «heavy-first»). VNNI/AVX-512 недоступны на Zen 2 — закрыто аппаратно. Остался один честный микротест: `STRATA_KQ256=1` (если применим к GGUF-пути — startup-лог скажет).

**e) Статус: ALREADY-IN-ENGINE** (sm_86-дефолты + AVX2-путь); PDEP — **NOT FOUND**/не применим; ISA-апгрейд — **NOT-APPLICABLE**. Опциональный микротест KQ256 — **APPLICABLE-TEST-IN-CONTAINER**.

**f) Тест.** A/B `STRATA_KQ256=1` на decode-наборе BENCHMARK_PROTOCOL; выход: если <шума — закрыть навсегда. Риск: меняет порядок float-операций (может слегка менять токены) — проверять quality-гейтом; откат — снять переменную. Сanity-контроль сетки: `STRATA_SM86_PERF=0` один прогон (ожидаемо хуже) — подтверждает, что дефолты активны.

**g) Безопасность.** Не применимо (только env).

---

## 26. Expert cache и предзагрузка (LRU vs route-aware)

**a) Механизм.** VRAM-кэш экспертов + адаптация под разговор; route-aware = предзагрузка на основании маршрутизатора следующего слоя; hot/cold — PowerInfer-стиль (VERIFIED https://arxiv.org/abs/2312.12456 ). Исследования: Pre-gated MoE (префетч по гейтам предыдущего слоя — VERIFIED https://proceedings.neurips.cc/paper_files/paper/2024/file/d298cf34e4539f9134db7f38b42f69fe-Paper-Conference.pdf ), MOE-INFINITY (профили активации, 2.7–13.7x на CPU-инференсе — https://openreview.net/pdf?id=BL7WMLJKZM ), APEX (https://www.alphaxiv.org/abs/2608.11688 ), CommitMoE (https://ojs.aaai.org/index.php/AAAI/article/view/39454/43415 ), DoMoE (https://ijcai.org/proceedings/2026/657 ), FineMoE (https://intellisys.haow.us/assets/pdf/Hanfei_FineMoE_EuroSys26.pdf ). Свежее (2026): lmsys «Paged Experts» (LRU в CUDA-graph, политика замены почти не важна: LRU-2/decayed LFU/router-score в пределах 5% от LRU) — VERIFIED https://www.lmsys.org/blog/2026-12-02-paged-experts ; HF «180B Parameters, 32GB of RAM» (Qwen3.8-Flash-Next, LRU+префетч, «no cache policy beat LRU by much») — VERIFIED https://huggingface.co/blog/moe-expert-streaming . Вывод из сообщества: тюнить саму политику замены почти бесполезно; ценность — в префетче следующего слоя и в профиле маршрутов.

**b) Что уже есть в Strata.** Больше, чем в исследованиях: `--expert-cache N|auto` (бюджет слотов), expert-profile (`terminal/tools/make_profile.py` — строит профиль из своих промптов; learned-profile `expert_profile_save` — DETAILS.md), адаптивный тир `--adapt-every/--adapt-swaps/--adapt-decay` (+ STRATA_ADAPT_MID, STRATA_TINY_CACHE), **route-aware fetch в VRAM** `STRATA_ADAPT_FETCH=1|2` (+5.0…+10.2% decode на RTX PRO 5000/2x5060 Ti; требования: одна GPU, serial windows, `--pcie-frac`, без batch) — это то, что лаба уже тестировала как «adaptive fetch» без выигрыша (у 3090 кэш 71% — вероятно, уже в «15–65%» середине или требования не выполняются), **CPU-префетч следующего слоя `STRATA_L3_PF=1`** (`STRATA_L3_PF_TOP` 1–16): воркеры крутят роутер следующего слоя и читают top-4 эксперта из RAM в кэши, output не меняется; **на RTX 3090 (PCIe 4.0 x8) + Flash-Next UD-Q4_K_XL + 262K + int8 KV: decode +5.8% (chat) и +6.0% (34-turn agent replay)** — VERIFIED DETAILS.md строки STRATA_L3_PF и история 0.1.64; требования «CUDA, one GPU, a native pack with its experts in RAM, an AVX2 CPU; not with the NUMA split», движок сам пишет в startup-логе, включился или почему нет; `STRATA_FS_SLOTS` (foresight swap — предзаполнение слотов «предсказанных» экспертов) измерен и **оставлен off везде** — не ретестить; `STRATA_DISJOINT_ADAPT=1` — запрет дублирования слотов между helper и primary кэшем, валидация была на **двух модифицированных RTX 3080 20 GB** (+15.5% generation, но это «historical, combined build», не чистый апстрим) — VERIFIED https://github.com/Niko1221/Strata/blob/v0.2.26/docs/DISJOINT_EXPERT_CACHE.md ; режимы helper-кэшей: `--expert-cache-device1..3`, `--remote-expert-opt` (docs/MULTI_GPU.md, docs/SECOND_GPU.md).

**c) Контейнер vs HOST.** Всё перечисленное — env/флаги внутри контейнера. HOST не нужен.

**d) Гипотеза.** LRU-политика и «adaptive fetch» закрыты (негатив лабы + подтверждение сообщества «политика не важна»). Открыто и перспективно: (1) `STRATA_L3_PF=1` — прямое попадание в конфиг 3090+UD-Q4_K_XL (док-замер +5.8–6.0%), у лабы Gen4 x16 и 8-канальный DDR4 (быстрее CPU-сторона) — эффект может быть иным, но ≥0; оговорка «native pack»: у лабы GGUF UD-Q4_K_XL — если не применим, startup-строка скажет, тест бесплатный; (2) `STRATA_DISJOINT_ADAPT=1` — если инстанс C использует helper-кэш (SECOND_GPU-режим), в противном случае инертен; (3) learned expert profile (`expert_profile_save`) под русско-кодовую нагрузку лабы — рост hit-rate выше 71%.

**e) Статус: APPLICABLE-TEST-IN-CONTAINER** — STRATA_L3_PF, STRATA_DISJOINT_ADAPT (при helper-режиме C), learned profile; ALREADY-IN-ENGINE — LRU/adaptive tier/fetch; NOT-APPLICABLE — STRATA_FS_SLOTS, смена политики замены.

**f) Тест.** STRATA_L3_PF=1: микротест — startup-строка; затем A/B 3 пары по BENCHMARK_PROTOCOL на mixed-нагрузке (чат + код + агент-реплей 142–174K). Риск: «output does not change» (VERIFIED) — риск только по времени; откат — снять. STRATA_DISJOINT_ADAPT=1: тот же протокол на C; историч. прирост повторить не обещают. Learned profile: собрать из 20–50 типовых запросов лабы make_profile.py, A/B hit-rate/decode.

**g) Безопасность.** Все функции — части движка v0.2.26; чужой код не нужен.

---

## 27. PCIe BAR1 / Resizable BAR

**a) Механизм.** BAR1 — апертура для host-доступа к VRAM; без ReBAR на Ampere она 256 MiB. ReBAR расширяет BAR1 (RTX 3090 — до 32 GiB: VERIFIED репорт «It reports a 32gb bar size» https://www.reddit.com/r/LocalLLM/comments/1w75nta/insane_pp_difference_before_and_after_with_p2p/ ; формат поля «BAR1 32768 MiB» — https://github.com/NVIDIA/open-gpu-kernel-modules/issues/1151 ). Для 3080 20 GB список поддерживаемых размеров — **NOT FOUND** (запросы в конце; TPU-база закрыта bot-check). MMIO-конфликты при многих GPU: случай 2x5090 на WRX90 — при нехватке MMIO BAR1 падал обратно до 256 MiB (VERIFIED https://vocus.cc/article/6a9628b5fd89780001bf4255 ).

**b) Что делает Strata.** Движок использует cudaMalloc + cudaMemcpyAsync из pinned-host (rings на cudaHostAlloc, эксперты через pinned-арену/`cudaHostRegister`); хост-маппинга BAR под веса не найдено ни в docs, ни в репо (BATCHED_DMA.md — «registered host allocations», device-visible alias — это staging-буферы, не потребители BAR1). Multi-GPU: «No card writes into another card's memory (NVIDIA…)» — VERIFIED docs/SPLIT_ENGINE.md; P2P не используется (у лабы тоже «No P2P»). Найденное применение большого BAR1 в сообществе — P2P-over-ReBAR-хак (reddit выше) — это сторонний приём, лабе запрещён правилами.

**c) Контейнер vs HOST.** Включение ReBAR = BIOS (Above-4G/ReBAR) + `NVreg_EnableResizableBar=1` — только HOST/owner.

**d) Гипотеза.** Замер лабы 25 GB/s на Gen4 x16 — это и есть потолок DMA-копий; размер BAR1 на него не влияет (копии идут через DMA-движки, не через маппинг апертуры). INFERENCE: ожидаемый эффект для Strata ≈ 0; риск (MMIO/стабильность при 3 GPU) — не нулевой.

**e) Статус: NOT-APPLICABLE** (для этого движка; host-путь возможен, но не рекомендуется; одобрение владельца тратить не на что). Доказательства: b), d).

**f) Тест.** Если когда-либо делается: включить, сверить `nvidia-smi -q | grep -A2 BAR1`, повторить прогон DMA-микробенча BATCHED_DMA (docs/BATCHED_DMA.md) — сравнить GB/s. Откат: выключить в BIOS/драйвере. До тех пор — не делать.

**g) Безопасность.** P2P-хаки и модифицированные драйверы не запускать (правила лабы: no third-party code/host changes).

---

## 28. KV-cache и Prefix Cache

**a) Механизм.** int8 KV экономит RAM/PCIe против fp16 ~2x; paged KV и prefix caching убирают повторный prefill в диалогах/агентах. KIVI (2-bit, tuning-free: K per-channel, V per-token) и свежие (WUSH-KV https://arxiv.org/abs/2609.38121 , TurboQuant) — исследовательские форматы со сменой качества. VERIFIED KIVI: https://arxiv.org/abs/2402.02750

**b) Что уже есть в Strata.** Форматы `--kv int8|q4_0|k8v4|fp16` (lab — int8; смены формата ломают «quality must be preserved» → вне области); KV-streaming `--kv-streaming` + `--kv-resident 32768` (lab уже); `--kv-grow` (VRAM только под достигнутые ячейки; требует одну GPU — на 2-GPU split не работает); conversation cache: `--conversation-cache-mib/-slots/-min-tokens/-min-free-mib`, park/restore, `--conversation-cache-swap-block-mib`, `--conversation-cache-park-gain`, `--conversation-cache-rewind-keep N` (агентские ветки: повтор не паркуется, читаются только новые токены), `--conversation-spill-persist` (SSD-тир между рестартами), `--prompt-cache-tail`, `--prompt-cache-spread`, `--prompt-cache-every` (не размер чанков!), `STRATA_CACHE_MESSAGE_BOUNDARY=1` (checkpoint на границе сообщений при редактировании последнего сообщения; на layer-split исключён) — VERIFIED DETAILS.md «Conversation cache», docs/MESSAGE_BOUNDARY_CACHE.md, docs/PROMPT_CACHE_TAIL.md. Автосайзинг: без опций 40% свободной RAM (в CT128 с 200 GiB — очень большой кэш; замер в docs на 2x3080 20GB в 90 GiB контейнере: `--memory-limit-mib 101376` → 135 парков 0 пропусков; при 78000 — пропуски). Проблема «draft не видит закэшированных строк на 2-GPU layer split» в v0.2.26 отражена issue **#7893**: «Qwen4-35B-A3B on a 2-GPU layer split starts without the MTP draft layer, silently (183 vs 226 tok/s with STRATA_MTP_KEEP=1)» — VERIFIED https://github.com/Niko1221/Strata/issues/7893 . KVA (аппроксимация холодного префила, `STRATA_KVA=1`) — research, off, «lost records and agent loops» при split 24 — VERIFIED docs/KVA.md: не для продакшена.

**c) Контейнер vs HOST.** Всё внутри контейнера (env/флаги).

**d) Гипотеза.** Основные рычаги уже в движке и у лабы включены (int8, resident, ram). Реальные оставшиеся приросты для диалогов/агентов: (1) **проверить на инстансе C (2-GPU split), что DFlash2/MTP draft реально активен** — риск silent-отключения по #7893 (у лабы C = слой-сплит из двух 3080); (2) `--conversation-cache-rewind-keep` и `--conversation-cache-min-tokens` для мультиагентных развилок (lab-нагрузка reasoning xhigh создаёт «stripped reasoning» — ровно их кейс); (3) `--prompt-cache-tail` для редактируемых веток (одиночная GPU A). Квантование KV ниже int8 — закрыто требованием качества.

**e) Статус: ALREADY-IN-ENGINE** (почти всё); **APPLICABLE-TEST-IN-CONTAINER**: rewind-keep, min-tokens, prompt-cache-tail, проверка draft на C; **NOT-APPLICABLE**: KIVI/q4_0-KV/KVA (качество).

**f) Тест.** C: grep startup-лога на «draft»/DFlash2, A/B decode tok/s с `STRATA_MTP_KEEP=1` если draft молча отсутствует. rewind-keep: реплей реальной агентной сессии (8+ поворотов) — метрика «prompt tokens re-read» (`/metrics` → conversation_cache). Риск: параметры park/restore не меняют арифметику; откат — снять флаги.

**g) Безопасность.** Встроенные опции; `--conversation-spill-persist` пишет на диск внутри контейнера — учесть место.

---

## 29. Draft-словарь для русского (DFlash2/MTP)

**a) Механизм.** Draft (MTP-слой/DFlash2) предлагает токены только из подмножества словаря; верификация — по полному словарю, поэтому качество не меняется (lossless при T=0 — VERIFIED https://github.com/ggml-org/llama.cpp/issues/25187 ). Русско-ориентированное подмножество повышает acceptance на русском и сокращает матрицу draft-head (меньше байт на шаг draft).

**b) Что уже есть в Strata.** Полноценная фича: `--draft-vocab en|cyrillic|fr|latin` (setup) — «cyrillic» добавляет кириллицу; дефолт содержит все CJK-токены; auto-pick cyrillic/latin по языкам системы (в LXC локаль может быть C/POSIX — авто-выбор НЕ сработает!); замеры Strata: Russian 180.0 → **227.6 tok/s (+26%)** с `cyrillic` на RTX PRO 5000; английский ~не меняется; `--mtp-draft-vocab FILE` — своё подмножество; инструмент **`terminal/tools/draft_vocab.py` строит и инспектирует подмножества** — VERIFIED https://github.com/Niko1221/Strata/blob/v0.2.26/docs/DETAILS.md (раздел Draft layer). У Dashкейса сообщества: MiaAI-Lab (DGX Spark, vLLM-контекст) — `draft_vocab_ru_en_code_65k.txt`: покрытие русского 31.5% → 99.7%, Russian 32.5/30.0 → 53.1 tok/s («+63%…+77%»), рецепт: 47k-файл как floor + Википедия языка, byte-fallback pinned; скрипты `build_draft_vocab*.py` (AGPL-3.0 — только скрипты репо; VERIFIED https://github.com/MiaAI-Lab/Qwen3.8-Flash-Next-Single-DGX-Spark ). FR-Spec-подход (обрезка output.weight драфта + d2t): открытый llama.cpp issue #25187, валидирован **на Qwen3.8-Flash-Next MTP и DFlash2**: LM-head драфта −85%, end-to-end +4–10% на одного пользователя (Qwen3.8-27B на 5090: 69.2 → 73.6 tok/s); acceptance слегка падает (0.76 → 0.74); «Ranks do not transfer» — словарь надо строить под свою нагрузку. VERIFIED: https://github.com/ggml-org/llama.cpp/issues/25187 ; обзор FR-Spec/Masked MTP: https://tiyuvta.ai/research/masked-mtp-drafts/ ; противоположный подход (полный словарь, низкоранговый draft-head): https://nebius.com/blog/posts/slimspec-faster-speculative-decoding-without-cutting-the-vocabulary

**c) Контейнер vs HOST.** Всё внутри контейнера (флаг запуска + опционально сгенерированный файл словаря).

**d) Гипотеза.** Если лаба сейчас на дефолтном словаре (CJK-богатом, ~47k en+code по умолчанию; русский вне en-подмножества почти не покрыт), переход на `--draft-vocab cyrillic` — самый дешёвый оставшийся выигрыш в lab: draft-голова меньше и acceptance на русском выше; VRAM ~110 MiB освобождается под expert cache. Негативные результаты лабы это направление не закрывали.

**e) Статус: ALREADY-IN-ENGINE** как фича; **APPLICABLE-TEST-IN-CONTAINER** как конфигурация (проверить какой файл сейчас используется → выставить `cyrillic`/свой файл).

**f) Тест.** Шаг 1: из startup-лога определить активный draft-vocab; Шаг 2: A/B дефолт vs `--draft-vocab cyrillic` на русско-язычном наборе (метрики: tok/s, acceptance, tokens forced-check на качество). Шаг 3 (опционально): сгенерировать ru+code подмножество draft_vocab.py из реальных промптов лабы, сравнить с cyrillic. Риск: «Chinese/Japanese gets almost no drafts» — не важно для лабы (ru+code); качество не меняется по построению (верификация полная). Откат — вернуть дефолт.

**g) Безопасность.** Скрипты MiaAI — AGPL и для другого движка (vLLM): не запускать, использовать только как рецепт; строить словарь штатным draft_vocab.py из Strata.

---

## 30. Power limit и частоты

**a) Механизм.** Декод LLM ограничен памятью → падение power limit почти не режет tok/s до «обрыва» (когда ядро не успевает кормить память), а tok/s/W растёт; префил — compute-bound, страдает сильнее. Данные: свит Jean Brito (3090, Qwen 27B, decode): 350W→32.0 tok/s, 300W→33.0, 275W→32.7, 250W→31.7 (пик 0.127 tok/s/W), 200W→20.6 (обрыв); VERIFIED https://openclawdc.com/blog/undervolt-gpu-24-7-local-agent/ ; club-3090: «230W sweet spot — миф»; для air-cooled смешанной нагрузки 290W (потеря 5–7% TPS), префил/RAG-пик ~250W, **MoE сдвигает decode-knee ниже (~210W для 35B-A3B-класса)** — VERIFIED https://github.com/noonghunna/club-3090/blob/master/docs/HARDWARE.md ; 4x3090 vLLM стабильно на 220W: http://himeshp.blogspot.com/2025/03/vllm-performance-benchmarks-4x-rtx-3090.html ; Puget: −10–20% PL сохраняет >95% throughput (пересказ: https://www.spheron.network/blog/sustained-load-gpu-throttling-we-measured-the-hidden-clock-t/ ); 3090@250W с Qwen3.8-27B (vLLM+DFlash2): ~127 tok/s single-user — VERIFIED https://thakicloud.com/tech-blog/en/dev/hyperqwen-qwen38-3090/ . Memory junction temp: GDDR6X-карты 3080/3090 отдают её в Windows через nvidia-smi/NVML (VERIFIED https://forums.developer.nvidia.com/t/request-gpu-memory-junction-temperature-via-nvidia-smi-or-nvml-api/168346 ); в Linux-драйвере долго не экспонировалась ( https://www.reddit.com/r/LocalLLaMA/comments/1h56yko/... ) — совместимо с наблюдением лабы «not exposed»; сторонний ридер gddr6 ( https://github.com/olealgoritme/gddr6 ) — kernel-модуль на host, запрещён.

**b) Что уже есть в Strata.** Ничего про power/clocks (по дизайну движка); в docs только замечание «RAM below rated speed slows the CPU half» и советы про EXPO/XMP (TROUBLESHOOTING.md). В/issues есть power-limit отметки в бенчмарках (например, DISJOINT/KV_PREFETCH docs: «250 W и 280 W. No power increase»).

**c) Контейнер vs HOST.** `nvidia-smi -pl`, `-pm 1`, `-lgc` — **«Requires root»** (VERIFIED https://docs.nvidia.com/deploy/nvidia-smi/index.html ); в непривилегированном LXC менять нельзя — только на HOST владельцем. Чтение `nvidia-smi -q --display=POWER,TEMPERATURE,CLOCKS` внутри контейнера доступно без root — можно измерять.

**d) Гипотеза.** Правило лабы: понижение разрешено, повышение нет. A=3090 уже 300W (ниже стока 350W); C=3080-и на 320W. Для decode-heavy 24/7-профиля лабы: 3090 275–300W (между 250W-пиком эффективности и защитой префила), 3080-е 275–290W; префил-нагрузку замерять отдельно (клуб-3090: префил-пик 250W+, т.е. резать ниже ~280W для A с prefill 2400 tok/s — с осторожностью). Инференс: tok/s/W можно поднять на ~20–35% почти без потери скорости; при «до 4 параллельных запросов» важна стабильность под суммарной нагрузкой — тестировать на полной матрице.

**e) Статус: NEEDS-HOST-OWNER-APPROVAL** (все изменения -pl/-lgc/-pm на HOST; замеры — внутри контейнера).

**f) Тест.** Host: `nvidia-smi -pm 1; nvidia-smi -pl 275 -i <id>` пошагово 320→300→275→250; в контейнере: A/B матрица BENCHMARK_PROTOCOL на каждом шаге (prefill + decode + 4-slot), логировать POWER (W) и tok/s → строить кривую tok/s/W; температурный лимит 70 °C — контроль по `temperature.gpu` (junction недоступна — принять риск по GPU-температуре и снизить шаг при приближении). Риск: низкий, полностью обратимо (`-pl` обратно, либо ресет). Роллбек: вернуть 300/320.

**g) Безопасность.** Не поднимать лимиты (правило лабы); no undervolt-инструменты сторонние (Linux voltage-редакторов нет — VERIFIED openclawdc).

---

## 31. Одновременная работа всех GPU (A = 3090 и C = 2x3080 как независимые инстансы)

**a) Механизм.** Два независимых движка делят: CPU-пул (spin-wait воркеры!), пропуск RAM (пул на 84–97% RAM-bound), PCIe root complex (все пары NODE, Gen4), и по пакету запросов каждый может держать до 4 слотов. Конкуренция за ядра опаснее, чем за PCIe: см. 23 (24 workers на 32-ядерном EPYC −44%).

**b) Что уже есть в Strata.** Инстансы: конфиг на запуск с `--gpu`/`gpu_roles`, скрытие карт через `CUDA_VISIBLE_DEVICES` + `--layer-split auto` для остальных (VERIFIED docs/MULTI_GPU.md «…other cards hidden with CUDA_VISIBLE_DEVICES and --layer-split auto kept for several»); `--parallel N` (1–64) и `--batch/--slots` на инстанс; `--pool-cores`/`--aux-cpus auto` на инстанс (см. 23); `--memory-limit-mib` для контейнерных лимитов (STRATA_MEMORY_LIMIT_MIB; кейс 2x3080 20GB в 90 GiB контейнере — VERIFIED DETAILS.md); два движка одной модели делят expert-arena через `--shared-expert-arena` в split-serve режиме (docs/SPLIT_SERVE.md — но это про prefill/decode роли, «measured slower than layer split on every workload» для одинаковых карт — не наш путь); llama-swap-роутер: docs/LLAMA_SWAP.md. Прямой замер на нашем классе: `--aux-cpus auto` на 2x RTX 3080 20 GB, layer split, **два потока (два инстанса-клиента): 90.8/90.7 vs 80.8/82.8 tok/s** — VERIFIED DETAILS.md.

**c) Контейнер vs HOST.** Разнесение pool-ядер между инстансами — в контейнере (`--pool-cores` на каждый инстанс, непересекающиеся списки из 24 логических CPU cpuset'а); изменение cpuset — владельцу. Энергометрия по входу — владельцу; внутри контейнера достаточно per-GPU POWER из nvidia-smi.

**d) Гипотеза.** При двух инстансах с дефолтами каждый пул захватит все допустимые ядра → переподписка spin-wait воркеров; при разнесении `--pool-cores` (например, A: 12 логических физических, C: остальные 12 + sibлинги под aux) суммарный полезный throughput должен быть ≥2x одиночного при умеренном росте per-request latency; RAM-пропуск (8-канальный DDR4) — главный общий потолок: два пула на 90% RAM-bound не сложатся линейно. Инференс: ожидание aggregate 1.6–2.2x от одного инстанса, per-request latency −10–25%.

**e) Статус: APPLICABLE-TEST-IN-CONTAINER.** Доказательства: b) + llama.cpp-практика multi-instance на разнесённых ядрах (CEUR: «multiple inference instances in parallel on disjoint cores» — https://ceur-ws.org/Vol-4164/paper11.pdf ; мульти-GPU гайд llama.cpp: https://github.com/ggml-org/llama.cpp/blob/master/docs/multi-gpu.md ; NUMA/биндинг-гайд: https://gist.github.com/DocShotgun/a02a4c0c0a57e43ff4f038b46ca66ae0 ).

**f) Тест.** Дизайн: (1) соло-бейзлайны A и C по BENCHMARK_PROTOCOL; (2) два инстанса, дефолты (ожидаем деградацию — зафиксировать); (3) два инстанса с непересекающимися `--pool-cores` + `--aux-cpus auto`; (4) то же + `--parallel 4` на инстансе. Метрики: per-request latency (p50/p95), aggregate useful tok/s, per-GU POWER (W) → tok/s/W суммарно. Риск: застревание в RAM-bandwidth (визуально: рост CPU-времени на missed expert); откат — вернуться к одному инстансу/дефолтам (конфиги независимы).

**g) Безопасность.** Два инстанса — два выхода API: разнести порты; следить, чтобы 200 GiB RAM хватило на два пин-арена (пин-бюджет движка считает сам; при нехватке — STRATA_PIN_GUARD сработает, см. TROUBLESHOOTING.md).

---

## EXTRA: новые работы (2026), полезные для Ampere/3090/3080-20GB

1. **lmsys «Paged Experts»** (2026-12-02, SGLang main, `--enable-paged-experts`) — стриминг MoE-экспертов из pinned RAM в слоты VRAM внутри CUDA-graph, LRU, NVMe-тир; архитектурно = Strata's expert cache; полезно как внешний валидатор (политика замены почти не важна; CPU-offload vs paging — анализ). https://www.lmsys.org/blog/2026-12-02-paged-experts — ценность: контраст/подтверждение дизайна Strata, идей для заимствования мало.
2. **HF blog «180B Parameters, 32GB of RAM»** (2026-11-18) — стриминг Qwen3.8-Flash-Next (48 слоёв/512 экспертов/10 активных) с LRU+префетч: 13.9 tok/s vs Strata 14.8 на M5 32GB («6% behind Strata»). https://huggingface.co/blog/moe-expert-streaming — ценность: подтверждает превосходство Strata-подхода; рецептов для 3090 нет.
3. **ashalliants/ninfer-3090** (2026-11-26) — нишевый C++20/CUDA движок под SM86 для Qwen3.8-27B: DFlash2 (K=7)+MTP3+n-gram drafting, KV rk4v4/int8, cuBLAS prefill 3246 tok/s, hot embedding rows, paged host context cache 8 GiB pinned, 194.6 tok/s code на 3090 @315W. https://github.com/ashalliants/ninfer-3090 — ценность: референс точек сравнения (у лабы 110–115 tok/s decode на UD-Q4_K_XL 262K — не apples-to-apples, но полезно) и приёмов (n-gram draft для копирующего кода; Strata это умеет — prompt-lookup).
4. **llama.cpp issue #25187 (FR-Spec draft-vocab trimming для нативного MTP)** — открыт, валидирован на Qwen3.8-Flash-Next MTP и DFlash2, +4–10% single-user, lossless; рецепт ранжирования словаря. https://github.com/ggml-org/llama.cpp/issues/25187 — ценность: методология для direction 29 (штатный draft_vocab.py Strata закрывает).
5. **MiaAI-Lab/Qwen3.8-Flash-Next-Single-DGX-Spark** — draft-словари 65k для 6 языков, включая **ru_en_code_65k**: Russian +63…77% (vLLM-контекст), покрытие 31.5%→99.7%; скрипты сборки. https://github.com/MiaAI-Lab/Qwen3.8-Flash-Next-Single-DGX-Spark — ценность: рецепт состава ru-словаря (AGPL; код не запускать, только идея).
6. **Strata PRs/Issues (ноябрь–декабрь 2026)**: #7878 «3.8x faster Layer-1 PLE and 2.3x MoE router via cuBLAS BF16» (https://github.com/Niko1221/Strata/pull/7878 ), #7879 «4.3–5.1x QSA decode attention (batch64)» (…/pull/7879), #7810 «+21% DFlash2 decode via causal block attention» (…/pull/7810), #7812 «−88% router latency» (…/pull/7812), #7861 «1.54x GDN recurrence» (…/pull/7861) — все про будущие релизы: следить за 0.2.27+; **#7893** — 2-GPU layer split молча без MTP draft (актуально для инстанса C, см. 28); **#7910** — DFlash2 gate с жёсткой геометрией блокирует community draft-модели (…/issues/7910) — кастомные draft-модели не прикрутить, только словари; #7896/#7895 — включение IQ2-форматов в q4_lite (не наш квант).
7. **llamAmpere** — llama.cpp-форк под SM86 (TurboQuant KV, кастомные verify-ядра, Qwen3.8-27B) — https://github.com/JakeATX/llamAmpere ; обзор нишевых движков: https://carteakey.dev/blog/local-inference/the-rise-of-overfit-inference-engines/ ; репозиторий рецептов club-3090 (power-knee, охлаждение, PCIe Gen3-штрафы, iommu=pt): https://github.com/noonghunna/club-3090/blob/master/docs/HARDWARE.md — ценность: power/платформенные практики; движок не запускать.
8. **Power/эффективность 3090**: свит Jean Brito + гайды 24/7: https://openclawdc.com/blog/undervolt-gpu-24-7-local-agent/ и https://openclawdc.com/blog/quiet-cooling-local-ai-workstation/ ; HyperQwen (3090@250W, 127 tok/s, W4A8+int8 KV+DFlash2): https://thakicloud.com/tech-blog/en/dev/hyperqwen-qwen38-3090/ ; 4x3090 vLLM @220W: http://himeshp.blogspot.com/2025/03/vllm-performance-benchmarks-4x-rtx-3090.html ; DeepSeek-V4-Flash на 8x3090 (кейс больших MoE на Ampere): https://www.lyth.de/en/deepseek-v4-flash-on-8x3090/ — ценность: кривые для direction 30.
9. **Прочее**: AnnoyingTechnology/nvidia-4090-flash-next-inference (2026-11-08, pinned Strata CUDA 12.4, всё в RAM — референс RAM-resident режима): https://github.com/AnnoyingTechnology/nvidia-4090-flash-next-inference ; KIVI/WUSH-KV (KV-квантование — вне качества, см. 28); статья «DAK: Direct-Access-Enabled GPU Memory Offloading» упоминается в агрегаторе https://github.com/Zhaojp-Frank/AwesomePaper-for-AI/blob/main/2026.07.md (точный arXiv-номер не проверен — в дайджест не включается как факт).

---

## NOT FOUND и запросы

- **RTX 3080 20 GB: список размеров ReBAR/BAR1** — NOT FOUND. Запросы: «RTX 3080 20GB resizable BAR BAR1 size techpowerup 40960», «RTX 3090 resizable BAR BAR1 32GB size nvidia-smi»; TechPowerUp закрыт bot-check (возвращал капчу), тема на reddit/форумах только для 3090/5090/PRO-карт.
- **PDEP в Strata (docs/исходники/настройках)** — NOT FOUND (grep по скачанным docs/заголовкам; поиск «llama.cpp AVX2 BMI2 PDEP q4_K» дал только упоминание AVX-512+BMI2-lane в форке project-maya). Запрос: «llama.cpp AVX2 BMI2 PDEP q4_K dequant».
- **STRATA_PORTABLE / STRATA_ISA_FLOOR / STRATA_QUANT_AVX2_EXTRA** — NOT FOUND в docs v0.2.26 (grep по SETTINGS.md, DETAILS.md, SOURCE_INSTALL.md). Запрос: локальный grep «portable|isa|quant_avx2».
- **Документированный «replicas» (несколько инстансов в одном сервере)** — ключ упомянут только в SPLIT_SERVE.md как несовместимость; отдельной документации не нашёл (grep по всем docs).
- **Замер «BAR1 не влияет на cudaMemcpy»** в лоб — прямого бенчмарка не нашёл; вывод — INFERENCE из механизма DMA + отсутствия BAR-маппинга в Strata.

---

## Пояснение простым языком (для владельца)

На этой стадии я только читал документацию и чужие отчёты — ничего в лабе не менял и ничего не запускал. Итог: почти все «системные» идеи уже встроены в движок Strata; из непроверенного в самом контейнере остались четыре дешёвых эксперимента — CPU-префетч экспертов (STRATA_L3_PF, на точно таком же железе давал +6%), анти-дублирование кэшей на паре 3080 (STRATA_DISJOINT_ADAPT), русский draft-словарь (потенциально самый крупный прирост скорости на русских текстах) и разведение ядер между двумя инстансами. Что без вас никак: сменить power limit карт (нужен root на хосте; понижение до ~275 Вт почти бесплатно по скорости и заметно экономит электричество), включить iommu=pt на хосте (есть чужой замер +30% на промптах), зарезервировать huge pages и поднять memlock контейнеру. Проблемы по ходу: часть современных источников закрыта антиботом (TechPowerUp), а по ReBAR у 3080 20 GB публичных данных не нашлось вообще — это зафиксировано честно, как «не найдено». Внешней помощи от владельца требует только блок хост-изменений (power, iommu=pt, hugepages, cpuset); остальное тестируется в контейнере штатными переключателями движка с полным откатом.
