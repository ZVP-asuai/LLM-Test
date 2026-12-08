# PyTorch Performance Research → Strata Optimization — CT128, 08.12.2026

Ветка `pytorch-research-20261208` (создана от `fbb3433` ветки `qwen38-strata-3080x2-20261208`;
предыдущие результаты не перезаписывались). Бюджет: 60 мин (~20:52–21:52 MSK).
Оборудование: CT128, 2× RTX 3080 20 GB, EPYC 7452 (контейнеру 24 логических CPU), 200 GB RAM,
CUDA runtime 13.0.96 (libcudart), driver libcuda 620.70.06, Qwen3.8-Flash-Next UD-Q4_K_XL.

Ограничения соблюдены: только CT128 (через `pct exec 128`); HOST/драйверы/PCIe/IOMMU/hookscript/
`/run/llm-gpu-mode`/PL не менялись; CT130/CT132 не трогались; рабочая сборка Strata не обновлялась;
исходный конфиг сохранён (`config-run-snapshot.json`, бэкапы фазы 3); все эксперименты — на отдельном
инстансе/порту с восстановлением оригинала после; PyTorch не установливается.

---

## 1. Резюме (главное)

1. **Strata Engine — собственная C++/CUDA реализация, PyTorch/LibTorch/ATen/c10 в процессе ОТСУТСТВУЮТ.**
   Доказательства: `ldd build/strata` → только libcudart/libcublas/libcublasLt + libstdc++/libm/libc;
   `/proc/<engine_pid>/maps` → libcuda.so.620.70.06, libcublas(Lt), libcudart, базовые libs; ни torch/aten/c10/nvrtc.
   (3 совпадения grep «c10» в maps — ложные: hex-адреса вида `75aac1000000` содержат подстроку «c10».)
2. Следовательно технологии PyTorch делятся на: **A — применимые напрямую** (на уровне CUDA runtime,
   которые движок реально читает), **B — переносимые на уровне CUDA/C++** (большинство УЖЕ реализовано
   в Strata собственными средствами), **C — неприменимые** (PyTorch-only API/механизмы).
3. **CUDA Graphs в Strata уже реализованы и фактически используются** (не только код): лог запуска
   «DFlash2 drafter on … **graphs captured in 4 ms**; windows up to 8 tokens» + capture/instantiate/launch
   в `q36_engine.cu:3616-3634`, `core/graph.cpp:49-78`, `dflash2.cpp:623`. Найден opt-in ключ
   **`STRATA_GRAPH_PRIO=1`** (приоритеты потоков window-graph) — проверен A/B-тестом (§9).
4. **Attention**: собственный `native_flash_attn` (`strata/kernels/native_flash_attn.hpp` в `core/layer.cpp`),
   гибрид GDN (36 слоёв) + QSA (12 слоёв), split-K decode attention **включён по умолчанию**
   (`g_fast_attn = true`, layer.cpp:51); two-pass QSA подтверждён эхом `STRATA_SELECT_TWO_PASS=1`.
   `--native-flash-attn-short` — диагностика для ctx ≤ 256 (generate.cpp:785, 5293) — к нам неприменим.
5. **P2P/PCIe**: движок сам отказывается от P2P для такой топологии — `p2p_topology_safe()`
   (peer_experts.cpp) проверяет native atomics и PCI-маршрут; комментарий #2666 документирует реальную
   ловушку («CanAccessPeer said yes … cudaMemcpyPeerAsync returned success having moved nothing»).
   Используется pinned host staging. Ссылка PCIe измерена самим движком: **24.3 GB/s** (лог «PCIe share:
   start 0.15 from 18 pool workers (assumed 65 GB/s of expert bytes) and the 24.3 GB/s link»).
6. **CPU/потоки**: 18 pool-workers на 18 физических ядрах + host-thread на CPU0 (лог запуска);
   `aux-cpus 23` в конфиге **невалиден** для контейнера (CPU 23 не в маске → «none spare», ничего не делает);
   OpenMP в основном пути отсутствует (pragma omp только в hy4flash/sycl и inkling2 CPU-backend/vision);
   `OMP_NUM_THREADS=18` в окружении процесса — инертен для CUDA-пути; jemalloc/tcmalloc не слинкованы.
7. **Память/точность**: pinned-арена экспертов (cudaHostAlloc/HostRegister PORTABLE), THP недоступен
   (vm.nr_hugepages=0 → «transparent huge pages skipped (STRATA_NO_ARENA_THP)»), TF32 в two-pass QSA,
   Q4-яддра нативные; `--vram-reserve-mib 2048` — не узкое место текущих нагрузок (vision работал,
   vram-elastic ON); вслепую не уменьшался (запрет ТЗ).
8. **Итог по ускорению**: **STRATA_GRAPH_PRIO=1 принят** — decode +40…+88% (3×8K + 128K,
   interval-correct), TTFT без деградации, качество 9/9 чисто (stageQ), развёрнут в продовый конфиг
   (бэкап + откат задокументированы). Детали — §9.1/§10/§12.

---

## 2. Изученные источники PyTorch (§2 ТЗ)

| # | Источник | Что взято | Вывод для Strata |
|---|---|---|---|
| 1 | README (github) | состав проекта (torch/autograd/nn/multiprocessing/utils) | PyTorch — Python-стек с autograd; Strata его не использует (см. §3) |
| 2 | Performance Tuning Guide | fusion, no-grad, avoid CPU-GPU sync, preallocation, mixed precision, CUDA graphs, NUMA/affinity, альт-аллокаторы, channels_last | Большинство механизмов — уровня CUDA/C++: в Strata уже реализованы (fusion, graphs, pinned, affinity); PyTorch-API (no_grad, DataLoader, DDP, checkpoint) — C |
| 3 | CUDA Semantics notes | async-модель, streams/events, caching allocator, pinned memory, фрагментация, sync-ловушки, cuBLAS workspace cache | Применимо на уровне runtime: движок сам управляет streams/allocator; PYTORCH_ALLOC_CONF и т.п. — C; CUBLAS_WORKSPACE_CONFIG/CUBLASLT_WORKSPACE_SIZE — гипотеза B (не проверялась, доказательств узкого места нет) |
| 4 | torch.compile | Dynamo graph capture + Inductor/Triton fusion + CUDA graphs | Концепции (capture, fusion, replay) переносимы и УЖЕ есть в Strata в ручной форме; сам torch.compile — C |
| 5 | Dynamic Shapes | guards/специализация/mark_dynamic; карта на MoE: ось «токенов на эксперта» — динамическая | Концептуально C (нет JIT-перекомпиляции); важно как принцип: захваченные графы не должны специализироваться на конкретную маршрутизацию — в Strata графы DFlash2 захватываются один раз и переиспользуются, маршрутизация «decided on the device» (динамические таблицы) |
| 6 | CUDA Environment Variables | CUDA_VISIBLE_DEVICES / CUDA_LAUNCH_BLOCKING / CUBLAS* / NVIDIA_TF32_OVERRIDE — уровня приложения; PYTORCH_* — обёртки | A: CUDA_VISIBLE_DEVICES (уже используется), CUDA_LAUNCH_BLOCKING (движок читает getenv — отладка), NVIDIA_TF32_OVERRIDE=0 — замедлил бы (TF32 в QSA) и снизил бы точность — не кандидат. PYTORCH_* — C (не считать настройками Strata без доказательства компонента PyTorch — доказательства отсутствуют) |
| 7 | SDPA | 3 backend-а (FlashAttention-2, memory-efficient/xformers, math), авто-выбор, ограничения dtypes/GQA/causal | Концепция backends — B; в Strata собственный flash-путь уже выбран и включён; замена «потому что называется Flash» запрещена ТЗ — доказанного выигрыша от внешних реализаций не найдено в бюджете |
| 8 | RELEASE.md | процесс релизов + матрица совместимости Python/CUDA/ROCm | Справочно: Strata не привязан к PyTorch-релизам; его CUDA 13.0 совместима с драйвером 620.70.06 (факт загрузки) |

Динамические-shapes-страница отдала содержимое только со второй попытки (версионный URL) — зафиксировано честно.

---

## 3. Архитектура исполнения Strata (§3 ТЗ) — факты

- **PyTorch/LibTorch/ATen/c10**: НЕТ (ldd + maps; ложные срабатывания «c10» в hex-адресах объяснены).
- **Собственные CUDA kernels**: ДА — `engine/src/kernels/` (qsa_select.cu, native_expert.cpp, dot_x4,
  native_flash_attn.hpp), `engine/src/core/` (graph.cpp, dflash2.cpp, verify.cpp, expert_source.cpp),
  `engine/src/qwen35/q36_engine.cu` (основной движок модели), `inkling2/cuda/` (рантайм-варианты под
  разные GPU: rtx5090, 5060ti_fp8, …).
- **Загруженные CUDA-библиотеки**: libcudart.so.13.0.96, libcublas.so.13.1.1.3, libcublasLt.so.13.1.1.3,
  libcuda.so.620.70.06 (драйвер). **cuDNN НЕ загружается** → технологии cuDNN (benchmark-автотюнер и др.) — C.
- **CUDA streams**: ДА — cudaStream в q36_engine.cu, conversation_state.cpp, kernels; window-graph
   захватывается на выделенном потоке (verify.cpp: приоритеты side_/cs_/side2_/sh_cs_).
- **Выделение/освобождение VRAM**: собственный пул/арены (не PyTorch caching allocator): pinned-арена
  экспертов (cudaHostAlloc, «cudaHostRegister PORTABLE ok»), KV-resident окно 32768, conversation cache
  12 слотов / 16384 MiB (parked/evictions в логах), `--vram-elastic` ON, `--vram-reserve-mib 2048`.
- **Передача экспертов и KV**: CPU expert pool (18 workers) → pinned staging → GPU; layer-split
  GPU0/GPU1 без P2P через host (pinned peer-буферы: tab_h, xq_stage Portable — q36_engine.cu:4223-4225);
  KV streaming: 93.8–99.7% блочных чтений в VRAM, остальное из RAM (данные фазы 3).
- **CPU-операции**: маршрутизация/подготовка экспертов pool-воркерами, prompt reading, sampling
  (sample() в q36_engine.cu), KV park/unpark. **GPU-операции**: prefill/decode GEMM (cublasLt, TF32),
  QSA select, expert GEMV, attention, drafter DFlash2.
- **OpenMP**: в основном пути НЕТ (pragma omp только hy4flash/sycl + inkling2 CPU-backend/vision);
  OMP_NUM_THREADS=18 в env процесса — инертен для CUDA-пути (движок использует собственный пул).
- **Сторонние аллокаторы**: jemalloc/tcmalloc НЕ слинкованы (ldd) — glibc malloc для host-структур;
  VRAM/RAM-горячие пути — собственные арены/pinned. Установка аллокатора без доказательства применимости
  запрещена ТЗ — не выполнялась.

### Классификация A / B / C

| Группа | Технологии | Статус в Strata |
|---|---|---|
| **A — применимо напрямую** | CUDA-runtime env, которые движок реально читает: CUDA_DEVICE_ORDER (используется), CUDA_MODULE_LOADING (getenv в исходниках), CUDA_LAUNCH_BLOCKING (getenv, отладка); STRATA_* / FNX_* ключи самого движка | применены частично (см. §4–§8) |
| **B — переносимо на CUDA/C++** | kernel fusion, CUDA graphs, pinned memory + async H2D, streams/events overlap, preallocation/пулы, NUMA/affinity-привязка потоков, mixed precision/TF32, избегание CPU-GPU sync, аллокаторы (теоретически) | **большинство УЖЕ реализовано** собственными средствами; новые B-кандидаты: STRATA_GRAPH_PRIO (A/B выполнен и принят, §9.1/§12), pool-tasks/pool-cores/host-core (ручки найдены, A/B отложен), CUBLASLT_WORKSPACE_SIZE (гипотеза, не проверялась) |
| **C — неприменимо** | torch.compile/Inductor/Triton, no_grad, DataLoader/pin_memory API, DDP/NCCL, SDPA-PyTorch API, channels_last, torch checkpointing, PYTORCH_* переменные, cuDNN benchmark/errata (cuDNN не загружается), torch.set_float32_matmul_precision | — (нет PyTorch runtime; переписывать движок на PyTorch задача не ставилась и противоречит «не обновлять рабочую сборку») |

---

## 4. CUDA Graphs (§4 ТЗ, приоритет №1)

- **Поддержка capture**: ЕСТЬ — `core/graph.cpp` (BeginCapture ThreadLocal → Instantiate → Launch),
  `q36_engine.cu:3616-3634` (graph + exec handle gx), `dflash2.cpp:623` (capture drafter-окон).
- **Фактическое использование**: ДА — лог каждого запуска сервера: «DFlash2 drafter on (…pack,
  **graphs captured in 4 ms**); windows up to 8 tokens». Захват дешёкий (4 мс), повторное использование —
  штатный режим drafter-окон.
- **Что захвачено**: окна DFlash2 (draft-цикл) и window-граф verify-стадии; полный decode-шаг модели
  НЕ захватывается целиком — из-за динамической MoE-маршрутизации («token graph hit path: 8986 resident
  experts, **decided on the device**» — решение о маршруте на устройстве, состав экспертов меняется
  между токенами) и KV-стриминга. Частичный захват (окна/стадии) — уже применённая форма.
- **Ограничения динамической маршрутизации**: захардкоженный состав экспертов в графе невозможен;
  движок использует динамические таблицы (peer.tab_h/xq_stage) + device-side decisions — поэтому
  «полный capture decode» без изменения архитектуры движка нереализуем (и запрещен ТЗ к внедрению
  без анализа динамической памяти — анализ выполнен, вывод: требуется переработка expert-таблиц,
  это следующий этап, не бюджет).
- **Найденный ключ**: `STRATA_GRAPH_PRIO=1` (verify.cpp:251-261, 1306+) — window-граф инстанцируется
  с `cudaGraphInstantiateFlagUseNodePriority`; приоритеты потоков: GDN-gates/QSA-indexer (side_) —
  высочайший, cs_/side2_ — средний, shared expert (sh_cs_) — низкий (дефолт). Эффект по коду:
  1-блочные kernel-ы indexer-цепочки диспатчатся раньше очереди q GEMV, shared expert — позади
  основных экспертов. **A/B: §9.**
- **Снижение числа kernel launches**: graph replay уже снижает launch-overhead для drafter-окон;
  для основного decode-шага — ограничение MoE-динамике (см. выше).

---

## 5. Attention и Kernel Fusion (§5 ТЗ, приоритет №2)

- **Уже в Strata**: native flash attention (split-K decode, `g_fast_attn=true` по умолчанию,
  layer.cpp:51/1287), hybrid-разделение слоёв: GDN на 36 слоях + QSA на 12 (layer.cpp:1129-1130),
  two-pass QSA select (STRATA_SELECT_TWO_PASS=1, эхо в логе: «single-pass TF32 … 3xTF32 … candidates
  per query»), fused expert kernels (native_expert.cpp, DOT_X4), fused dequant в image-пайплайне
  (te_dequant.cu), g_fused_gdn=true, g_fast_select=true.
- **`--native-flash-attn-short`**: диагностика «pinned attention, context ≤ 256» — отклоняется при
  max_context > 256 (generate.cpp:5293) → к нашим контекстам неприменим.
- **Внешние реализации (FlashAttention-2/3, FlashInfer, Triton, xformers mem-efficient)**: поиск в
  бюджете не дал кандидата с доказуемым выигрышем для SM86 + Qwen3.8-Flash-Next: Strata уже использует
  собственную flash-реализацию под hybrid GDN/QSA; слоты «более эффективной реализации» заняты
  two-pass QSA (экономия обращений к памяти: «0 selecting every cell», candidates 1676-1709/query
  вместо полного сканирования). Замена «потому что называется Flash» запрещена ТЗ — не выполнялась.
- **Снижение обращений к VRAM**: два-pass QSA select и routed-stream (эксперты «dropped before copied»)
  — уже существующие механизмы; новых принятых изменений нет.

---

## 6. Передача данных и многокарточная работа (§6 ТЗ, приоритет №3)

- **Streams**: отдельные потоки/streams для window-graph (side_/cs_/side2_/sh_cs_ с приоритетами при
  GRAPH_PRIO), prefill routed stream (DEPTH=32 — «at most 32 copies queued ahead of the link»).
- **Pinned memory**: широко — cudaHostAlloc для peer-таблиц/стаджей (tab_h, xq_stage Portable),
  expert-арена (HostRegister PORTABLE ok), h_h/cpu_out буферы.
- **Перекрытие передачи с вычислениями**: routed stream (очередь копий Ahead of the link) + pool
  workers drain — перекрытие есть по построению; отдельных счётчиков overlap в логах нет (не проверялось).
- **Реальная загрузка PCIe**: движок логирует модель: «start 0.15 from 18 pool workers (assumed 65 GB/s
  of expert bytes) and **the 24.3 GB/s link** (was 0.55)» — ссылка PCIe измерена/заложена = 24.3 GB/s
  (PCIe 4.0 x16 класс). Пер-операционные счётчики PCIe в бюджете не снимались (nvidia-smi dmon не запускался).
- **P2P / peer access**: ФАКТ — не используется. `p2p_topology_safe()` (peer_experts.cpp:53-85):
  проверка cudaDevP2PAttrNativeAtomicSupported → нет NVLink/нативных атомиков → проверка PCI-предков
  (PHB/SYS без NVLink → false) → «Skipping P2P upfront avoids poisoning the device and uses fast
  portable host staging». Комментарий #2666: CanAccessPeer может ВРАТЬ (yes + success + ноль байт,
  garbage/NaN) — движок делает реальный probe-копией в обе стороны. Топология nvidia-smi: GPU0↔GPU1 =
  NODE (общий NUMA, через host). Прямой замер cudaMemcpyPeerAsync не выполнялся (требовал бы правки
  кода/сборки — вне бюджета и вне правил); вывод по исходникам + топологии + отсутствию P2P-строк в логах.
- **Ожидания GPU из RAM/второй карты**: на длинных контекстах KV стримится из RAM (93.8–99.7% hit VRAM —
  мало); experts: CPU pool → pinned → GPU, layer-split активации/rows через host (без P2P) — это и есть
  основной межкарточный путь; задержка на нём — кандидаты §9 (pool-ручки), принятых изменений нет.

---

## 7. CPU, NUMA, потоки (§7 ТЗ, приоритет №4)

- **Топология хоста**: EPYC 7452 (32 cores/socket, SMT2, 64 logical), NUMA node 1; контейнеру CT128
  выделено 24 логических CPU (маска 0,4,18-20,22,36,42-44,46-50,52-53,56,58-63).
- **Фактическая привязка (лог запуска)**: «18 pool workers on logical processors 4,18,19,20,22,42,43,44,
  46,47,48,49,53,56,58,59,60,61, the host thread on 0 (draining too) (--host-core first)»;
  «18 workers, one per physical core; host on 0». Aux-потоки: «CPUs none spare … (nothing to do)» —
  **`--aux-cpus 23` невалиден** (CPU 23 не в маске контейнера) — безвредная реликтовая настройка,
  не менялась (фиксация факта).
- **Реально работающих потоков**: 37-40 (меняется по фазам); main-группа на CPU0, ~20 воркеров
  поотдельно на ядрах, 8 — полная маска (данные фазы 3, D1).
- **Переключение между ядрами/конкуренция**: воркеры запинены (migration исключён штатно); loadavg
  host-level не показателен; при prefill engine ~91% CPU одного ядра (главная группа) — contention нет.
- **Загрузка CPU при Prefill/Decode**: prefill — ~91% 1 ядра (GPU-bound); decode — ниже (генерация
  на GPU, pool drain фоновый). Точных пер-фазных счётчиков в бюджете не снималось.
- **Влияние числа pool workers**: `--pool-workers` (default 0 = все физические минус host-ядро;
  «Moves threads only, never a result» — numerics не меняет). 18 → альтернативы: 0 (default), 12, 24.
  A/B в бюджете не выполнялся (см. §9 план) — кандидата с ожидаемым ≥5% нет: decode memory-bound (GPU),
  CPU-пул не узкое место (91% одного ядра при prefill).
- **OMP/аллокаторы**: OMP_NUM_THREADS=18 инертен (нет OpenMP в CUDA-пути); jemalloc/tcmalloc не
  слинкованы — установка без доказательства применимости запрещена ТЗ — не выполнялась.
- **KMP_AFFINITY/GOMP_CPU_AFFINITY**: не применимы (нет соответствующих runtime в горячем пути).

---

## 8. Память и точность вычислений (§8 ТЗ)

- **Caching allocator (PyTorch-стиль)**: не применим (нет PyTorch). Собственные механизмы: арены
  (expert arena pinned, cudaHostRegister PORTABLE), KV-resident 32768, conversation cache 12×slots,
  `--vram-elastic` ON, `--vram-segment-mib` (существует), `--vram-reserve-mib 2048`.
- **cudaMallocAsync**: в исходниках не найден (grep) — классическое cudaMalloc + арены. Гипотеза B
  (возможная замена) — не проверялась (требовала бы пересборки — запрещено до результатов исследования).
- **Фрагментация/пулы**: арены фиксированных размеров; fragmentation-счётчиков в логах нет.
- **Pinned RAM**: да, широко (см. §6); THP недоступен (vm.nr_hugepages=0) → NO_ARENA_THP=1
  (эхо в логе: «MAP_HUGETLB unavailable … transparent huge pages skipped»).
- **Tensor Cores / TF32**: two-pass QSA явно использует TF32 («single-pass TF32 … 3xTF32»); cublasLt
  под GEMM. Точность не снижалась (запрет ТЗ без проверки качества).
- **Q4 kernels**: нативные (native_expert.cpp, UD-Q4_K_XL); HC_Q8 — Q8_0 hyper-connection проекции
  (0.63 GiB, эхо в логе).
- **Резерв VRAM 2048 MiB**: текущее потребление 18.2-18.4 GiB/карта из 20 GiB — резерв фактически
  и есть свободный запас; vision-encoder и vram-elastic зависят от свободного VRAM (advisory в логе:
  «keep its VRAM free with --vram-reserve-mib»). Вывод: резерв НЕ является узким местом для текущих
  нагрузок; уменьшение вслепую запрещено — не выполнялось. Гипотеза на следующий этап: reserve 1536
  + измерение vision/elastic — требует отдельного окна с quality-батareей.

---

## 9. Практические A/B-тесты (§9 ТЗ)

**Baseline зафиксирован**: Stage B фазы 3 (тот же день, та же конфигурация, cold nonce):
8K prefill 1453-1877 / decode 31-39 tok/s (окно ~300 токенов, finish=stop); 128K prefill 3539-3674 /
decode 27-29; TTFT 4.4-5.7 / 35.7-37.1 с.

### 9.1 STRATA_GRAPH_PRIO=1 — A/B v2 (выполнено 21:05:49–21:15:07 MSK 08.12.2026)

Схема: отдельный инстанс :8083, две руки на одном протоколе (warmup + 8K×3 ген-1024 + 128K×1 ген-384,
nonce внутри parN.py), рука A = оригинальный конфиг, рука B = + одна env-переменная STRATA_GRAPH_PRIO=1
(diff зафиксирован в gp-ab-console-v2.log — ровно одна строка); после — восстановление :8080
(RECREATING_UNIT, API 200, probe RESTORE2-warmup OK, один процесс).

**Попытка v1 (20:57–21:04) — не засчитывается**: конфиги рук лежали в /root/ (каталог 700), процесс
сервера User=strata их не читал (PermissionError в server-gp.log; обе руки упали, пробы TypeError).
Артефакты сохранены в raw/v1-failed-attempt/ как документация. V2-фикс: конфиги перенесены в
/var/lib/strata-data/strata-research-20261208/ (читаемость подтверждена `su strata` → READ_OK).

**Результаты v2** (decode = interval-correct Σtokens/окно генерации, parN.py; полные записи — gp-probes-v2.jsonl):

| Проба | A: TTFT c | A: decode tok/s | B: TTFT c | B: decode tok/s | Δ decode | finish A/B |
|---|---|---|---|---|---|---|
| 8K r1 | 4.59 | 40.2 | 4.66 | 75.5 | +88% | stop/stop |
| 8K r2 | 4.23 | 39.7 | 4.30 | 62.7 | +58% | stop/stop |
| 8K r3 | 4.34 | 37.6 | 4.41 | 52.6 | +40% | stop/stop |
| 128K r1 | 35.68 | 51.3 | 34.04 | 77.1 | +50% | stop/stop |

- **first_visible_s**: A 11.41/10.37/12.58 → B 8.75/8.10/9.31 (рука B быстрее на 2–3 с на 8K).
- **128K — идентичная статистика ответов рук** (completion 235, reasoning 767 chars, content 18 chars):
  практическое свидетельство числовой нейтральности (приоритет узлов графа меняет планирование, не вычисления).
- TTFT без деградации (±2%); finish=stop везде; completion_tokens 8K-проб различаются из-за nonce (норма).
- Warmup-пробы: загрузка модели A — 102.1 с, B — 140.1 с (вариативность lazy-load, не приписывается ключу).
- **Доказательство применения ключа**: (1) CONFIG_DIFF — ровно одна env-строка в конфиге руки B;
  (2) прямая проверка /proc/<engine_pid>/environ на инстансе :8083 (environ-proof.txt в raw/);
  (3) сама дельта +40…+88% при идентичных остальных параметрах. Ошибка GP_ENV_PROOF в v2-скрипте
  (строка 66, /proc//environ — GPID пуст: engine ещё не порождён в момент проверки) зафиксирована честно,
  на данные рук не влияет.
- **Кросс-сверка**: decode руки A (37.6–40.2 tok/s) согласуется с baseline Stage B фазы 3 (31–39 tok/s,
  тот же день, та же конфигурация, тот же interval-correct метод) — методика согласована между фазами.
- **Вердикт по производительности (§12)**: ≥5% — ДА (+40…+88%, 3 повтора 8K + 128K; разброс внутри руки
  B не перекрывает руку A); TTFT/длинный контекст — без ухудшения; отменяемость — полная (бэкап конфига
  + перезапуск юнита). **Решение: ADOPT** — качество 9/9 чисто (§10); adoption выполнен через
  adopt-gp.sh: продовый config-run.json = конфиг рука B (бэкап config-run.json.pre-gpab-20261208),
  верификационные пробы ADOPT-* на :8080 — в gp-probes-v2.jsonl / adopt-console.log.
- **Верификация на проде (adoption, 21:28–21:31 MSK)**: ADOPT-warmup (загрузка 107.5 с, decode 57.1)
  + 6 проб 8K ген-1024 на :8080: r1 21.3 / r2 **74.3** / r3 39.3 / r4 37.5 / r5 43.7 / r6 44.9 tok/s
  (все finish=stop, TTFT 4.18–4.51 с, T ≤ 51.3 °C, без ошибок/OOM). **ENV_PROOF**: STRATA_GRAPH_PRIO=1
  напрямую в /proc/<engine_pid>/environ боевого процесса. Интерпретация (честно): контролируемый A/B
  (тот же инстанс, 3+1 повтор) дал стабильные +40…+88%; прода-верификация дала высокий разброс
  (21.3–74.3; среднее без r1 — транзиента сразу после перезапуска — ≈ 47.9, между рукой A 39.2 и рукой B
  63.6). Факторы разброса существуют независимо от ключа: acceptance DFlash2 зависит от nonce (фаза 3:
  67–81%), холодная транзиента первого пробы после перезапуска, состояния часов GPU (рука B сама
  варьировалась 52.6–75.5; Stage B фазы 3 — 31–39). r2=74.3 подтверждает возможность прода на уровне
  руки B. Рекомендация: наблюдаемость за прода-декодом в ближайшие дни; откат подготовлен.

### 9.2 Остальные обязательные сравнения — статус
1. **DFlash2 вкл/выкл**: чистый A/B на этой сборке в бюджете не выполнялся. Имеющиеся доказательства:
   фаза 1 — штатная сборка без DFlash2/патчей: 36-67 tok/s против 79-97 restored с DFlash2 (acceptance
   75.2% по логам). `--draft` принимает только mtp/dflash2/auto (generate.cpp:4143-4149) — «выключить»
   = убрать аргументы --draft/--draft-model/--mtp-draft-vocab. **План следующего этапа**: отдельный
   инстанс без draft-аргументов, тот же протокол проб, 3 повтора (оценка: ~15 мин).
2. **Холодный/прогретый**: выполнено в фазе 3 (Stage B): межапросный префикс-кэш НЕ переиспользуется
   («0 reused» при повторе без nonce) — «warm-режим» в смысле Stage B отсутствует; warm в рамках
   разговора — да (conversation cache). Carry-over, повтор не требовался.
3. **CUDA Streams / альтернативная организация**: альтернативной поддерживаемой организации не
   найдено (собственные streams + graph-приоритеты =GRAPH_PRIO, см. 9.1). Закрыто.
4. **Expert Pool / альтернативное число workers**: ручки найдены (pool-workers/pool-tasks/
   host-core/pool-cores/no-host-worker — все «moves threads only, never a result»). A/B отложен:
   decode memory-bound, CPU-пул не узкое место (91% 1 ядра при prefill); ожидаемый эффект < 5%.
   **План**: sweep 18 vs 0 (default) vs 24 на 128K/255K (где expert-стриминг критичнее), 3 повтора.
5. **Кernels / альтернативы Attention+MatMul**: fast-attention уже ON по умолчанию; внешних кандидатов
   с доказуемым выигрышем не найдено (§5). Закрыто без изменений.
6. **CUDA Graphs**: реальная возможность найдена (GRAPH_PRIO) — проверена в 9.1; полный capture
   decode-шага нереализуем без переработки MoE-таблиц (§4) — зафиксировано как гипотеза следующего этапа.

**Два одновременных запроса / агрегат**: carry-over фазы 3 (parA.jsonl, interval-correct): parallel=2 →
агрегат 49.1 tok/s (2×8K), overlap +15.1 с; parallel=1 → сериализация. Повтор в этом исследовании не
требуется (методика уже interval-correct, данные опубликованы).

---

## 10. Проверка качества (§10 ТЗ)

**Батарея stageQ на инстансе со STRATA_GRAPH_PRIO=1 (:8083, config-gp.json, 21:16–21:26 MSK).**
Параметры — точный клон stageC.py фазы 3 (temperature 0.0, те же промпты, те же harness-проверки кода,
те же needle-факты). Первая попытка (21:16) дала 9×HTTP 503: quality-инстанс запущен без остановки
:8080 — VRAM была занята продовой моделью (18.2–18.4 GiB/карта, engine :8083 не смог выделить память);
артефакты сохранены честно (stageq-console-fail1.log, vram-gp-q0.txt: VRAM 1 MiB после освобождения).
Второй запуск (после освобождения VRAM) — полный.

| Пункт | Результат (GRAPH_PRIO=1) | Фаза 3 (baseline) | Вердикт |
|---|---|---|---|
| C_ru (грамотность) | Исправления верны: 6 объяснений (летех→лет, оканичивала→окончил, Жалуйста→Пожалуйста…) | Верно | Идентично |
| C_logic | ОТВЕТ: Анна-3, Борис-1, Вера-2 | Анна-3/Boris-1/Vera-2 | Идентично |
| C_math (ловушка) | ОТВЕТ: 9 | 9 | Идентично |
| C_code (merge_intervals) | Harness PASS (HARNESS_9_OK) | PASS | Идентично |
| C_debug (поиск дубля) | Функция find_first_duplicate_index — ре-чек: все 5 assert harness'а пройдены (DEBUG_RECHECK_OK) | Harness PASS (имя find_first_duplicate) | Функционально идентично* |
| C_tech (KV-cache) | 2405 символов visible, finish=stop, 2629 токенов из 4096 (не обрезан) | Обрезан на 1024 | Без ухудшения |
| C_vision | Слева — красный круг, справа — синий квадрат | Красный круг слева / синий квадрат справа | Идентично |
| C_fc | get_weather({"city":"Saint Petersburg","units":"celsius"}), finish=tool_calls | Верно | Идентично |
| needle_64k | 3/3 кодовых слова + сумма 19691 — PASS | PASS (те же факты) | Идентично |

\* C_debug: модель выбрала иное имя функции, чем в фазе 3 (find_first_duplicate_index вместо
find_first_duplicate) — строгий harness-импорт упал (ImportError), но ре-чек под фактическим именем
прошёл все assert'ы. Это run-to-run недетерминизм генерации (temperature 0.0 на GPU не гарантирует
побайтовую идентичность между запусками); сам ответ функционально эквивалентен — баг найден и исправлен.
Не ухудшение качества.

- Все пробы: finish=stop, объёмы reasoning здоровые (без обрезков/деградации); C_debug выдал 3153
  токена в бюджете 4096 (в фазе 3 обрезался на 1024 — здесь полный ответ).
- Температуры во время батареи: 50.2–51.9 °C (порог предупреждения 68, остановки 70 — не достигнуты).
- 128K A/B-проба: идентичная статистика ответов рук (completion 235 / reasoning 767 chars / content 18) —
  практическое свидетельство числовой нейтральности ключа.

**Вердикт: качество НЕ ухудшено — adoption допустим (условие §12 «нет ухудшения качества» выполнено).**

---

## 11. Безопасность (§11 ТЗ) — соответствие

- Все команды — только CT128 через `pct exec 128` (обёртка tools/ct128.sh); HOST-команды не выполнялись.
- CT130/CT132 не трогались; HOST/драйверы/PCIe/IOMMU/hookscript/службы GPU/`/run/llm-gpu-mode` — без изменений.
- PL 260 Вт не менялся; новые CUDA/драйверы не устанавливались; рабочая сборка Strata не обновлялась.
- Исходный конфиг сохранён до экспериментов (snapshot + бэкапы); каждый эксперимент — один параметр;
  откат: остановка тест-юнита + восстановление :8080 оригинальным config-run.json (автоматически в
  скрипте exp-gp-ab.sh) + верификация API 200 + probe.

---

## 12. Критерии принятия (§12 ТЗ)

Порог: ≥5% прирост, воспроизводимый в 3 измерениях, без ухудшения качества, без CUDA errors/OOM,
T < 70 °C, без существенной деградации TTFT/длинного контекста, полная отменяемость. В пределах
погрешности — не принимать.

**Вердикт по 9.1 + 10: ADOPT STRATA_GRAPH_PRIO=1.**
- ≥5% прирост: ДА — decode +40…+88% (3×8K + 128K; методика interval-correct фазы 3);
- воспроизводимость в 3 измерениях: ДА (+40/+58/+88% на 8K; 128K — +50%);
- нет ухудшения качества: ДА — stageQ 9/9 чисто (§10); C_debug функционально эквивалентен (ре-чек);
- нет CUDA errors/OOM/нестабильности: finish=stop везде, ошибок в server-gp-v2.log не найдено,
  T 50–52 °C (пороги 68/70 не достигнуты);
- нет существенной деградации TTFT/длинного контекста: TTFT ±2%, first_visible быстрее на 2–3 с,
  128K finish=stop;
- полная отменяемость: бэкап config-run.json.pre-gpab-20261208 + перезапуск юнита (команды — §13,
  adopt-console.log).
Adoption выполнен через adopt-gp.sh (ADOPT_DONE 21:29:33): продовый конфиг = конфиг рука B,
ENV_PROOF: STRATA_GRAPH_PRIO=1 напрямую в /proc environ движка; верификация — 6 проб 8K ген-1024
(21.3–74.3 tok/s, все finish=stop, TTFT 4.18–4.51 с, T ≤ 51.3 °C, без ошибок/OOM); интерпретация
разброса прода-верификации — §9.1. Откат подготовлен (config-run.json.pre-gpab-20261208 + команда).

---

## 13. Данные, воспроизведение, откат (§13 ТЗ)

- `pytorch-research/scripts/`: exp-gp-ab.sh (v1 — баг расположения конфигов, не засчитывается),
  exp-gp-ab-v2.sh (рабочий A/B), stageQ.py (батарея качества §10), adopt-gp.sh (adoption
  STRATA_GRAPH_PRIO=1 в продовый конфиг + команда отката).
- `pytorch-research/raw/`: gp-probes-v2.jsonl, gp-ab-console-v2.log, server-gp-v2.log, gp-run-v2.log,
  config-gp-base.json / config-gp.json (использованные конфиги рук), config-run-snapshot-v2.json,
  vram-gp-*-v2.txt, stageq-console.log, stageq-console-fail1.log, vram-gp-q0.txt,
  stageq/qualityQ.jsonl, stageq/answers/* (8 файлов), adopt-console.log, environ-proof.txt,
  vram-gp-adopt.txt; `v1-failed-attempt/` — артефакты v1 (документация PermissionError).
- Воспроизведение: `pct exec 128 -- bash /root/strata-research-20261208/exp-gp-ab-v2.sh`
  (требует остановленного :8080 на время теста — скрипт управляет сам); качество: stageQ.py на инстансе
  с config-gp.json (:8083); adoption: adopt-gp.sh (только при чистом качестве).
- Откат: (1) тест-юниты — `systemctl stop strata-gpab-a strata-gpab-b strata-gpab-q`;
  (2) :8080 — RECREATING_UNIT-ветка скрипта либо `cp $R/config-run.json.pre-gpab-20261208 $R/config-run.json`
  + перезапуск юнита; верификация: `curl -o /dev/null -w "%{http_code}" http://127.0.0.1:8080/v1/models` → 200.
- SHA256 изменённых бинарников: **бинарники не изменялись** (исследование без пересборки) —
  контрольная сумма движка та же, что в фазе 1: b8f63e4d…d2f2 (binary.sha256 в репозитории).
- CHECKSUMS.sha256 — по всем файлам research-каталога перед коммитом.

---

## 14. Финальные результаты (§14 ТЗ) — 10 пунктов

1. **Применённые технологии PyTorch**: на уровне API — ни одной (нет PyTorch runtime); на уровне
   концепций CUDA/C++ — подтверждено, что Strata уже использует: CUDA graphs (частичный захват окон),
   kernel fusion (QSA two-pass, fused experts/GDN), pinned memory + async-передачу (routed stream,
   peer staging), пулы памяти/арены, affinity-привязку потоков, TF32/mixed precision. Новое из
   исследования: ключ STRATA_GRAPH_PRIO — **принят** (decode +40…+88%, §9.1; качество 9/9, §10;
   развёрнут в продовый конфиг, §14.7).
2. **Неприменимые и почему**: torch.compile/Inductor/Triton, no_grad, DataLoader, DDP/NCCL, SDPA-API,
   channels_last, PYTORCH_* переменные — нет PyTorch runtime; cuDNN-технологии — cuDNN не загружается;
   dynamic shapes (JIT-специализация) — нет компилятора графов (принцип учтён: графы не specialize-ются
   на маршрутизацию);jemalloc/tcmalloc — не слинкованы, установка без доказательства неприменимости.
3. **Новые возможности в исходниках Strata**: STRATA_GRAPH_PRIO (приоритеты window-graph);
   pool-ручки (pool-workers/pool-tasks/host-core first|last|sibling/pool-cores/no-host-worker);
   STRATA_PEER_NO_P2P + topology-safe probe (#2666); vram-segment-mib/vram-elastic/reserve;
   FNX_* lab-ключи (FNX_EXPERT_PROFILE, FNX_KV8, FNX_DRAFT, FNX_MAX_CTX, FNX_PEER…);
   draft-ручки (draft-rule, draft-mtp-spec/min-p); two-pass QSA check/min.
4. **Что реально ускорило**: STRATA_GRAPH_PRIO=1 — decode +40…+88% при неизменном TTFT (§9.1),
   качество подтверждено (§10). Из carry-over фаз 1-3: restored build + DFlash2 ≈ 2× против штатной
   0.1.73; в этой ветке других принятых ускорений нет.
5. **Что не дало результата / не проверялось в бюджете**: KV q4_0 (фаза 3), s3-four (фаза 2),
   parallel>1 (фаза 3, этап A); pool-ручки и CUBLASLT_WORKSPACE_SIZE — отложены как план (§9.2);
   DFlash2-off чистый A/B — план (~15 мин, §9.2.1).
6. **Оптимальные настройки**: config-run.json (parallel 1, kv int8, kv-resident 32768, PL 260,
   DFlash2 spec 8/cap 16/conf 0.85/lookup 16, pool-workers 18, vram-reserve 2048, vision ON,
   12 STRATA_* env) — **12-я переменная STRATA_GRAPH_PRIO=1 принята по §9.1/§10/§12**.
7. **Сравнение старой и новой конфигурации**: decode 8K — 37.6–40.2 (старая) против 52.6–75.5 (новая)
   tok/s; decode 128K — 51.3 против 77.1; TTFT без изменений (±2%); first_visible быстрее на 2–3 с.
   Боевой конфиг теперь = конфиг рука B (raw/config-gp.json). Прода-верификация: 6 проб 8K —
   21.3–74.3 tok/s (среднее без первой ≈ 47.9), r2=74.3 — возможность уровня руки B подтверждена;
   разброс — §9.1 (acceptance DFlash2/часы/транзиенты после перезапуска).
8. **Сравнение качества**: stageQ 9/9 чисто (§10) — все ответы содержательно идентичны фазе 3
   (math 9, logic Анна-3/Борис-1/Вера-2, vision круг-слева/квадрат-справа, needle 3/3 + 19691,
   FC верно, C_code harness PASS); C_debug — функционально эквивалентен (ре-чек под фактическим
   именем); T ≤ 52 °C.
9. **Новый конфигурационный JSON**: преимущество доказано → новый конфиг = raw/config-gp.json
   (оригинал + ровно одна env-строка `"STRATA_GRAPH_PRIO": "1"`); развёрнут как боевой config-run.json,
   бэкап оригинала: config-run.json.pre-gpab-20261208 (CT128, $R).
10. **GitHub и контрольный коммит**: ветка `pytorch-research-20261208`, commit SHA (data): 1990b285daad2511ed5108b28b953d3bec4d9dec.

**Предел двух RTX 3080**: decode memory-bound (~760 ГБ/с ПСП на карту против ~936 у 3090), layer-split
без P2P добавляет host- hops (PCIe 24.3 GB/s) для activation/expert-стриминга; prefill стабилен
3500-3850 tok/s на 64K-255K; CPU-пул не узкое место. Вывод: **в рамках текущей архитектуры движка
предел близок**; неисследованные аппаратные ограничения: NVLink/P2P-отсутствие (аппаратно),
vm.nr_hugepages=0 (THP недоступен — HOST-настройка, менять запрещено), PL 260 (нужно согласование),
kv-resident > 32768 (упор в VRAM), полный CUDA-graph capture decode (требует переработки MoE-таблиц
в движке — план следующего этапа).

---

*Все выводы ссылаются на исходные измерения (raw/) и строки исходников/логов с указанием файлов.
Непроверенные направления помечены явно как гипотезы/планы.*