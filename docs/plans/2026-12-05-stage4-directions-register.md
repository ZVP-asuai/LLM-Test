# Реестр направлений stage 4 — GPU-лаборатория CT128 (31 направление)

Сводный реестр 31 исследовательского направления из трёх дайджестов stage 4; по состоянию на 2026-12-05. Статусы приведены по результатам лаборатории на этот момент (скрининг `screen-20261204a`, этап 2, разбор словаря черновика); столбец «Ожидаемый эффект» — настольные данные, ничего не устанавливалось и не запускалось по этому реестру.
Источники: дайджесты в репозитории — `docs/research/stage4-digests-20261204/01-drivers-hardware.md` (напр. 1–10), `02-cuda-engines.md` (11–22 + Playbook), `03-system-and-new-work.md` (23–31 + EXTRA); метаданные GitHub API — `docs/research/stage4-digests-20261204/gh-meta-20261205/` (pr-7310/7015/6249/7810/7812/7861/7878/7879, issue-6339/7893/7910 — разобраны, не исполнялись) и `…/upstream-20261204/` (tags.json, engine help). Замеры лаборатории — `benchmarks/results/2026/ct128-20261203/` (screen-20261204a, stage2-20261204c/e) и `docs/plans/GPU-LAB-EXECUTION-STATE.md`.
Контекст лабы: Strata v0.2.26 (`Niko1221/Strata`, тег = commit 119f81f2eff98c9a4516fe563c90cb51ff9fd9f3, релиз 2026-12-04T15:58:49Z), модель Qwen3.8 Flash Next (UD-Q4_K_XL GGUF, MoE, эксперты стримятся из pinned RAM в VRAM-кэш), DFlash2-драфтер, int8 KV; HOST: Proxmox, ядро 7.0.14-31-pve, драйвер 620.70.06, IOMMU on, ACS не объявлен, P2P недоступен, BAR1 256 MiB, PCIe Gen4; CT128: 24 лог. CPU (cpuset), 200 GiB RAM, unprivileged LXC; конфиги: A = 3090 24GB (PL 300 W), B = 3080 20GB (Gen4 x16, 320 W), C = 2×3080 20GB (slots 5+6, layer split); slot 7 — вне доступа.
Маркировка дайджестов сохранена (VERIFIED / INFERENCE / NOT FOUND). Все числа — из дайджестов; где источник данных нет — «НЕТ ДАННЫХ». Числа чужих бенчей относятся к другому железу/моделям и отмечены в карточках. Статусы лаборатории: PENDING (не измерялось), RUNNING, PASS (эффект воспроизведён), REJECTED (измерено — эффекта нет или ухудшение), BLOCKED (нужно HOST-изменение — отдельное согласование владельца), NOT APPLICABLE (техническое обоснование в карточке).

Как читать колонку «Статус»: до прогонов в CT128 каждое направление имеет настольную оценку применимости (BLOCKED-HOST-OWNER / NOT-APPLICABLE / APPLICABLE-TEST-IN-CT128 / ALREADY-IN-ENGINE); измеренные в лабе направления несут статус лаборатории с числами.

---

## 1. Сводная таблица (31 строка)

| № | Направление | Источник (URL) | Версия / commit | Лицензия | Зрелость | Аудит исходников | Совместимость (SM86 / драйвер / ядро) | Путь | A / B / C | Риск | Контроль и откат | Ожидаемый эффект | Статус |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | QuixiAI/open-gpu-kernel-modules — P2P на базе 620.70.06 | github.com/QuixiAI/open-gpu-kernel-modules | форк upstream 620.70.06 (merge 09.11.2026); коммит 40b9ec2 от 28.11.2026; ~117 коммитов | MIT/GPL-2.0 dual NVIDIA (не менялась) | research-fork: 50★, без релизов, 1–2 автора | дифф мал (4 файла + uvm-фикс), читаемый; своего аудита нет | GA102 (RTX 3090 поимённо); база = наш control 620.70.06; требуются ReBAR + `iommu=pt` + Secure Boot MOK | HOST (модули ядра) | C (потенциально); A/B — нет | зависание драйвера снимается только ребутом; «validate P2P correctness yourself» | переустановка stock 620.70.06 через DKMS; снять iommu=pt/ReBAR | layer-split ≈1,1 % (наш замер); TP/EP + NCCL-форк: промпт +15–19 % (референс 3×3090) | BLOCKED-HOST-OWNER |
| 2 | noon-at-cgn/geforce-dynbar1-p2p — P2P через динамический BAR1 | github.com/noon-at-cgn/geforce-dynbar1-p2p | патчи на open-модули 615.71.09; коммит 06.11.2026; 119 коммитов | MIT/GPLv2 NVIDIA | 39★; активный; «verified only on one setup» (2×3080 20GB modded) | внешний security-review: ~6500 строк, «no malicious code found»; риск тихой порчи данных | GA102 (3080 20GB подтверждена); обязателен даунгрейд 620.70.06→615.71.09; Linux 7.0.x — протестирован форком Cinderella-Man | HOST | нет до одобрения владельца | «hang the machine or corrupt memory»; BAR1 < VRAM — отказ | trial-load; `/etc/depmod.d/p2p.conf`-флоу с бэкапами; возврат stock 615.71.09 | как п.1: layer-split ≈0–1,1 % | BLOCKED-HOST-OWNER |
| 3 | Cinderella-Man/how-to-enable-p2p-on-nvidia-gpus — гайд | github.com/Cinderella-Man/how-to-enable-p2p-on-nvidia-gpus | коммиты 03–04.12.2026; NCCL-форк v2.32.7-vramshare.4; 105 коммитов | на странице не указана (драйвер MIT/GPLv2) | 286★; docs/, CHANGELOG; самый популярный вход | опубликованный security-review; patch-libcuda-p2p.py: 133 строки, 4 байтовых паттерна | Ubuntu 26.04, CUDA 13.5, патченный 615.71.09; Linux 7.0.x/Proxmox протестирован; порт на Debian 13 нужен | HOST (исполнение); сам гайд — документ | все пары при включённом P2P; выгода только TP/EP | «nvidia-smi P2P OK был неверным в 8 случаях»; краш vLLM all-reduce уронил машину | trial-load + `p2p-fallback.sh`; установка только после integrity-теста | stock Strata ≈0 (strata.md); с PR #7380/#7554 промпт +15–19 %, ген ~+2 % (3×3090 IQ3_S) | BLOCKED-HOST-OWNER |
| 4 | EKI-INDRADI/open-gpu-kernel-module-ai-patch | github.com/EKI-INDRADI/open-gpu-kernel-module-ai-patch | форк aikitoria, база 615.71.09, ветка 615.71.09-p2p; коммиты ветки 11.09.2026 | NVIDIA dual | низкая: 24★, 0 forks, собственной активности нет | своего review нет; в репо патченный userspace libcuda.so.1 (бинарный блоб) | GA102 (30-я серия); ReBAR в firmware обязателен; ядро 7.0.x-pve не заявлено | HOST | — | несовпадение версий libcuda → неработоспособный CUDA; Strata #4935 без A/B P2P on/off | возврат stock-модулей 615.71.09 | идентичен п.1–3 | BLOCKED-HOST-OWNER (низкий приоритет) |
| 5 | A1RM4X/CachyOS-P2P-Nvidia — DKMS-обёртка | github.com/A1RM4X/CachyOS-P2P-Nvidia | коммиты 24–31.10.2026 (Hermes-Bot); 28 коммитов | MIT (обёртка; модули aikitoria) | персональный сетап-скрипт: 6★ | sha256-пиннинг PKGBUILD; бинарных блобов нет | CachyOS/Arch-only (pacman, Limine, mkinitcpio); на Debian 13/PVE не применимо | HOST (в терминах CachyOS) | — | «cards capped at 256 MB will build but P2P fails» — прямое подтверждение нашего BAR1-блокера | `uninstall.sh`, `verify-boot-chain.sh --fix` | как п.1–3; ценность — источник DKMS/compat-скриптов | NOT-APPLICABLE |
| 6 | Cinderella-Man/drmshare → vramshare (DMA-BUF) | github.com/Cinderella-Man/vramshare | 110–144 строки в nvidia-drm; коммиты 03–04.12.2026; NCCL v2.32.7-vramshare.4 | не показана (nvidia-drm MIT/GPLv2) | 24★, 101 коммит; экспериментальное | дифф мал; NCCL-форк скачивается prebuilt-блобом | Maxwell→Ampere проверено; 2 карты за одним чипсетом — не работает; opt-in опция host-драйвера | HOST (opt-in опция nvidia-drm) | — | experimental; V100 в чипсетном слоте может фризить | «reversible via one command»; при ручной загрузке исчезает после ребута | stock Strata ≈0: нет NCCL/Vulkan-пути в движке | NOT-APPLICABLE |
| 7 | Zagitta/gpu-unlock — tensor-rate unlock | github.com/Zagitta/gpu-unlock | коммит 28.10.2026 (merge PR #250); 37 коммитов | GPL-2.0-only (модуль); firmware NVIDIA — свои условия | 21.9k★; «RTX 30: stable, 100+ user reports» | недокументированные регистры + FLR = firmware-вмешательство | RTX 30 stable; модуль грузится до бинда драйвера (версия-агностичен); в LXC неприменимо | HOST (initramfs + cmdline) | — | ≈ firmware-эксплойт (запрещено); сбой initramfs = система без GPU; тепло при лимите 70 °C | без cmdline-параметров «does nothing»; удалить drop-in из initramfs | ≈0: кап бьёт FP16/BF16/TF32 с FP32-accum, у нас FP16-accum; 2× тензор = троттлинг | NOT-APPLICABLE (UNSAFE, запрещено правилами) |
| 8 | KohakuBlueleaf/KohakUnlock | github.com/KohakuBlueleaf/KohakUnlock | 26 коммитов; драйверы в тестах open 595.99.02 / Windows 621.01 | GPL-2.0 | research-репо: 419★, дисклеймеры | свой дисклеймер: «damage hardware… no guaranteed recovery» | TU102 валидировано; 3090 — через Zagitta; 595 ≠ наша 620.70.x | HOST (initramfs/kernel-модули) | — | «hang a GPU or host, prevent boot, corrupt data, or damage hardware» | откат не гарантирован | 2080 Ti 59.9→111 TFLOPS; 3090 73→123; для FP16-accum инференса ≈0 | NOT-APPLICABLE (UNSAFE, research-only) |
| 9 | nvdriver/nvdriver — Rust clean-room драйвер | github.com/nvdriver/nvdriver | 1061 коммит на master; последние 04.12.2026 | MIT | 6.6k★, 856 forks; очень активен, ранняя стадия охвата | clean-room, блобов не заявлено; «Most GPU families are targets only» | V100 verified; 3090/3080 Ti «~75 % Core/CUDA» bring-up; ядро 7.0.x и CUDA 13 parity не заявлены | HOST (полная замена драйвера) | — | rewrite уровня RM: огромная площадь багов; инцидент V100 HBM OC (issue #76) | вернуть stock DKMS-модули; промежуточные состояния могут не грузиться | теоретич. P2P/ReBAR без патчей; при ~75 % bring-up риск неприемлем | NOT-APPLICABLE сейчас (мониторить до GA102 parity) |
| 10 | Драйвер 620.70.06 (control) vs 620.70.10 | docs.nvidia.com: RN 620-70-06 (HTML) + DC PDF 620 v2.0 | .06: релиз 04.11.2026; .10: 23.11.2026 (DC-переиздание) | официальные подписанные сборки NVIDIA | production-ветка R620 («recommended») | — (вендор) | обе CUDA 13.x, Debian 13; open-модули — единственный путь; GeForce в DC-заметках .10 не перечислены | HOST (смена DKMS-пакета) | — | .10: «Fixed Issues: None in this release»; редкие unkillable CUDA-процессы после смены веток | переустановка 620.70.06 + DKMS rebuild; разовый ребут | разницы для GA102-инференса не задокументировано; .10 уже на HOST, не загружен | NOT-APPLICABLE (оставить control 620.70.06) |
| 11 | SM86-ядра; «vLLM Ampere Optimized» / «SM8x Bench» | github.com/avesed/vllm-ampere-optimized | база vLLM v0.34.0; wheel v0.3; образы ghcr cu130 | Apache-2.0 | 26★, 185 коммитов — малый проект | телеметрии не заявлено; при использовании — pull по digest | sm_80/sm_86; cu130 требует драйвер ≥580.65; кванты W4A16/W4A8/W8A8; GGUF не упоминается | другой движок (docker/pip) | — | «SM8x Bench» NOT FOUND (родовое обозначение SM8x); смена кванта запрещена | контейнер удалить | split-KV verify: 61→95 tok/s (плотная Qwen3.6-27B, MTP K=2, 16k) — у нас verify уже перекрыт стримингом | NOT-APPLICABLE |
| 12 | FlashAttention 2 Split-KV (flash-decoding) | github.com/Dao-AILab/flash-attention | точная последняя версия не видна на странице | BSD-3-Clause | 25.4k★ / 3.3k forks | исходники открыты, без блобов | sm86: fp16 да, bf16 с Ampere; CUDA 12.0+; int8 KV не умеет; сборка под CUDA 13.0 не гарантирована | другой движок (правка исходников Strata) | — | отказ от int8 KV → −VRAM под эксперт-кэш → ниже hit-rate | не применим (нет точки интеграции) | нейтрально-отрицательный: decode упирается в стриминг экспертов (71 % hit) | NOT-APPLICABLE |
| 13 | FlashInfer | github.com/flashinfer-ai/flashinfer | v0.7.6.post1 (2026-12-04); v0.7.7rc1 (2026-12-03) | Apache-2.0 | 7.1k★, 6451 коммит — крупный проект | открытый код; JIT-компиляция ядер (обычная практика) | Ampere SM 8.0/8.6 заявлен («not all features…»); CUDA 12.9/13.0/13.4/13.5 | другой движок (компонент vLLM/SGLang) | — | в Strata и llama.cpp интеграции нет (VERIFIED отсутствие) | не требуется | не ожидается: дублирует собственные MoE/attention-ядра Strata | NOT-APPLICABLE |
| 14 | Marlin / Humming | github.com/IST-DASLab/marlin; github.com/vllm-project/humming | Marlin: 14 коммитов (2024, arXiv:2408.11743); Humming: анонс 2026-10-21 | Apache-2.0 (оба) | Marlin 1.2k★; Humming 390★, 370 коммитов | открытый код; Marlin — самостоятельный .cu без зависимостей | Marlin: cc ≥ 8.0, CUDA ≥ 11.8, torch ≥ 2.0; Humming: SM75+, cu13 требует PyTorch 2.11+ Linux | другой движок / смена кванта | — | GGUF Q4_K не поддержан обоими (VERIFIED отсутствие); путь = переквантование (запрещено) | не требуется | Marlin ≈4x до bs 16–32 (FP16×INT4); переквант Minachist: decode 95–99 tok/s < наших 110–115 | NOT-APPLICABLE |
| 15 | CUDA Graphs | developer.nvidia.com/blog/optimizing-llama-cpp-ai-inference-with-cuda-graphs | Strata v0.2.26 (`--help`) | MIT (Strata) | дефолт движка | свой движок | GA102/SM86: Graphs поддержаны полностью; CUDA 13.0.88 в контейнере | CT128 | A/B/C | каждое lookup-окно = свой граф (+20–35 MiB VRAM) → −экспертный кэш | вернуть аргументы golden-профиля | уже включён; остаточная гипотеза — verify capture и цена лишних lookup-графов | ALREADY-IN-ENGINE (дефолт вкл.; A/B-плечи --no-capture / --no-token-graph) |
| 16 | NCCL custom all-reduce (2× GPU без P2P) | github.com/isaac-sim/IsaacLab/issues/4011; NVIDIA/nccl PR #1922 | NCCL 2.30.4 (сниппет) | НЕТ ДАННЫХ | крупный апстрим | — | без P2P NCCL уходит на SHM (/dev/shm) или NET; custom AR даёт +7–10 %/шаг только с NVLink (README форка Avesed) | другой движок | — | per-layer all-reduce через SHM на x16+x8 = латентность каждый слой | не требуется | отрицательный: layer-split Strata обменивается раз в verify-окно (сотни KB) | NOT-APPLICABLE |
| 17 | Tensor Parallelism (`--split-mode row`, llama.cpp) | github.com/ggml-org/llama.cpp/blob/master/docs/multi-gpu.md | llama.cpp master; в 2026 добавлены Split Mode Graph / tensor | НЕТ ДАННЫХ | TP «for 2.5 years»; активный проект | — | 2×3080 (x16+x8) без P2P: обмен активациями каждый слой через pinned RAM; поддержка Flash-Next MoE в llama.cpp NOT FOUND | другой движок | — | медленный x8 становится критическим путём каждого слоя | docker-контейнер / golden-профиль | референс TP>layer-split (GLM, 4 карты: 48.3→66–68 tok/s) не переносим на 2 карты без P2P | NOT-APPLICABLE |
| 18 | Expert Parallelism; Strata PR #7310 «peer experts» | github.com/Niko1221/Strata/pull/7310 | merged 2026-12-02T06:57:47Z; +756/−55, 14 файлов; head 299728db; в v0.2.26 (119f81f2) | MIT (Strata) | в мердже апстрима v0.2.26 | код в мердже, без блобов | SM86 ок; `--peer-device N` в help v0.2.26; не работает с --pipeline-windows и layer-split | CT128 (env/флаги) | только C (peer-тир на второй карте) | выигрыш зависит от фактического page-locking (`ulimit -l`, cgroup) и hit-rate peer-тира | снять env (дефолт не меняется); вернуться к golden | референс PR (5080+4060Ti, p2p=0): 22.11→54.48→192.00→232.63 tok/s — числа с другого железа. **Замер лабы 04.12 (C, `pair-peer`, резерв 600 МиБ по умолчанию): decode +13,5 / +15,5 / +15,8 % (128K / 32K / 256K), prefill −36,0 / −23,8 / −40,9 %, время запроса +8,9…+57,0 %** — буферы помощника промпта на второй карте не вместились, промпт считала одна карта | ИЗМЕРЕНО, УХУДШЕНИЕ при резерве по умолчанию; следующий шаг — `--peer-reserve-mib 4096` (этап 3, `s3-peer-r4096`, затем `s3-peer-sig`): PENDING |
| 19 | DFlash2 / MTP / DSpark | docs.nvidia.com/nim/alpamayo; help Strata v0.2.26 | v0.2.26; golden: DFlash2 Q4_0-selq4, spec 8, conf 0.85 | MIT (Strata) | DFlash2 — междвижковый стандарт (NIM, LM Studio, llama.cpp) | свой движок | SM86 table v1/v2 лабой: +2,30/+1,32 % (ниже порога 3 %); MTP 68.2–72.3 tok/s — не заменять DFlash2 | CT128 | A/B/C | DSpark для Flash Next NOT FOUND; #6339: lookup-max-t > 8 ломал запрос (PR #7015 закрыт без мерджа) | аргументы golden | sweep `--draft-conf`/`--spec-min-p` вокруг 0.85, `--draft-cap`; словарь — см. 29. **Замеры лабы:** `--draft-conf 0.95` — кандидат (decode +2,9 / +4,9 % на 32K / 128K, принятие 94,2–94,9 %), `0.75` — слабый (+3,3 / +4,1 %, принятие 87 %); `--draft-cap` Control не передаёт, на Ampere потолка нет; lookup-окна 12 и 16 (PR #7015, issue #6339) — переносятся в этап 2 (S3: decode +6,2 / +6,1 / +4,0 % к REF-0) | ALREADY-IN-ENGINE; конфигурация измерена частично — подтверждение 0.95 на движке этапа 3: PENDING |
| 20 | NInfer-3090 | github.com/ashalliants/ninfer-3090 | v0.16.0 упоминается (бенчи 2026-10-14); дата последнего релиза не видна | LICENSE есть, тип не виден на странице | 115★, 19 forks, 3958 коммитов | бинарно-первичные релизы; `NINFER_HOST=0.0.0.0` — unauthenticated сервер | sm_86 (3090) / sm_70 (V100); формат .ninfer v3; Flash Next — только preview, Windows, IQ2_XS | другой движок | — | смена формата/кванта/модели запрещена; спонсор NeverMetered | не тестируем | Qwen3.8-27B dense: 194.6 tok/s code на 3090 — референс, не наша модель | NOT-APPLICABLE |
| 21 | Infernix | github.com/Wallawalla47/Infernix | релиз-зипы без номера на странице; бенчи 2026-11-27–30 | Apache-2.0 | 340★, 2980 коммитов; активен | исходники открыты; телеметрия не заявлена | только RTX 50 / sm_120a; «CUDA 13.2 miscompiles sm_120a»; драйвер ≥580; Ampere не заявлен | другой движок | — | hardware mismatch; смена формата модели | не тестируем | DFlash2 int8 (776 MB): 5–17 % над MTP; DSpine: 12–17 % на коде — фон для 19 | NOT-APPLICABLE |
| 22 | Lucebox | github.com/Luce-Org/lucebox | релиз-тег не показан; 2166 коммитов | Apache-2.0 | 3.0k★, 310 forks; активен | исходники открыты; маркетинговые числа вендора | «Volta onward»; CI на DGX Spark; community-3090; docker :cuda12 с host-драйвером 620.70.06 совместимо | CT128 (docker) | A (3090) | сравнение «faster than Strata» — не на нашем железе/кванте | остановить контейнер; Strata-профиль не меняется | заявлено 84.8 tok/s Flash-Next < наших 110–115; интерес: KVFlash, PFlash (префилл 3.7x sooner) | APPLICABLE-TEST-IN-CT128 (низкий приоритет) |
| 23 | NUMA и CPU-pinning (EPYC 7452) | docs Strata v0.2.26 DETAILS.md; llama.cpp discussion #19102 | v0.2.26 | MIT (Strata) | встроено | свой движок | Zen 2: AVX2/BMI2, без AVX-512/VNNI; 1 NUMA-узел; pool по умолчанию = 1 worker на физ. ядро | CT128; host-часть (iommu=pt, IRQ) — OWNER | A/B/C | минимальный: «moves threads only and never changes a result» | убрать флаги, рестарт | `--aux-cpus auto`: +12 % two-streams на 2×3080 20GB (90.8/90.7 vs 80.8/82.8); iommu=pt: ~+30 % промпт (host). **Замер лабы:** A, один запрос (`--aux-cpus 63` → `auto`, screen-20261204a п. 13) — без эффекта (decode +0,7 / +0,9 %, «gain» только по одной медиане 32K; парно −0,6 / +3,6 / −11,0 %) → REJECTED для A | A — REJECTED (без эффекта); C (два одновременных запроса) — PENDING (`s3-aux-auto`); host-часть — BLOCKED-HOST-OWNER |
| 24 | Pinned RAM и асинхронный DMA | docs Strata v0.2.26 (SETTINGS/DETAILS/BATCHED_DMA/KV_PREFETCH) | v0.2.26; CUDA 13.0.88 | MIT (Strata) | встроено | свой движок | LXC: cudaHostAlloc/Register работают как в Docker; лимит — `ulimit -l`; DMA_BATCH: CUDA 13.0+ (есть) | CT128; hugetlb/THP/memlock — OWNER | A/B/C | STRATA_STAGE_PIN: порча декода («Keep off until that is fixed»); DMA_BATCH ≈0 по докам | снять переменные; вернуть golden | DMA_BATCH: submission −82,7 %, total −1,3 % («не оправдывает смену дефолта»); хост-hugepages — потенциал пула | ALREADY-IN-ENGINE (опц. тест STRATA_DMA_BATCH=1 + --pcie-mode dma) |
| 25 | AVX2 / AVX-512 / PDEP / VNNI для CPU MoE | docs Strata v0.2.26 (QUANTS.md, DETAILS.md) | v0.2.26 | MIT (Strata) | встроено (ISA-пробинг, поархитектурные дефолты) | свой движок | Zen 2: AVX2-путь автоматически; AVX-512/VNNI отсутствуют аппаратно; PDEP в Strata NOT FOUND | CT128 | A/B/C | KQ256 меняет порядок float-операций — нужен quality-гейт | снять переменную | пул уже на 84–97 % RAM-bound («One token per expert is at the RAM bound»); ISA-апгрейд = смена железа | ALREADY-IN-ENGINE (опц. тест STRATA_KQ256=1) |
| 26 | Expert cache и предзагрузка (LRU vs route-aware) | docs Strata v0.2.26 DETAILS.md; lmsys Paged Experts; HF blog moe-expert-streaming | v0.2.26 | MIT (Strata) | встроено | свой движок | L3_PF: одна GPU, experts in RAM, AVX2 CPU; док-замер именно на 3090 (Gen4 x8) + UD-Q4_K_XL + 262K + int8 KV | CT128 | A/B (L3_PF — одна GPU); C (DISJOINT при helper-кэше) | L3_PF: «output does not change»; DISJOINT: +15,5 % — историческая сборка | снять переменные | L3_PF: decode +5,8 % (chat) / +6,0 % (34-turn agent replay) на 3090; политика замены почти не важна (lmsys: в пределах 5 % от LRU) | APPLICABLE-TEST-IN-CT128; в лабе L3_PF не измерялся — скрининг этапа 3 `s3-l3pf` (A, B): PENDING; adapt-async / adaptive fetch измерены 04.12 — без эффекта (REJECTED) |
| 27 | PCIe BAR1 / Resizable BAR | reddit r/LocalLLM 1w75nta; OGKM issue #1151 | ReBAR на 3090 → BAR1 32 GiB (репорт) | — (BIOS/параметр драйвера) | — | — | без ReBAR BAR1 256 MiB; размеры для 3080 20GB NOT FOUND; MMIO-конфликты при 3 GPU (кейс 2×5090 WRX90) | HOST (BIOS Above-4G/ReBAR + NVreg_EnableResizableBar=1) | — | MMIO/стабильность при 3 GPU; риск не нулевой | выключить в BIOS/драйвере | ≈0 для Strata: DMA-копии идут через DMA-движки, не через маппинг апертуры (INFERENCE) | NOT-APPLICABLE |
| 28 | KV-cache и prefix cache | docs Strata v0.2.26 (DETAILS/MESSAGE_BOUNDARY_CACHE/PROMPT_CACHE_TAIL); issue #7893 | v0.2.26 | MIT (Strata) | встроено | свой движок | `--kv-grow` требует одну GPU; STRATA_CACHE_MESSAGE_BOUNDARY исключён на layer-split; KVA — research off | CT128 | A (prompt-cache-tail); C (draft-check, rewind-keep) | park/restore не меняют арифметику; spill-persist пишет на диск в контейнере | снять флаги | #7893: 2-GPU split молча без MTP draft — 183 vs 226 tok/s с STRATA_MTP_KEEP=1 (Qwen4-35B-A3B) | проверка #7893 сделана в лабе: на C драфтер DFlash2 активен (журнал движка, принятие 89,5–95,7 %) — не наш случай; `--kv-grow` измерен 04.12 — ухудшение на длинных окнах (REJECTED); rewind-keep / prompt-cache-tail: PENDING |
| 29 | Draft-словарь для русского (DFlash2/MTP) | docs Strata v0.2.26 DETAILS.md; llama.cpp issue #25187 | v0.2.26; FR-Spec: LM-head драфта −85 % | MIT (Strata); скрипты MiaAI — AGPL-3.0 (не запускать) | встроенная фича + tool draft_vocab.py | свой движок | lossless: verify по полному словарю; в LXC локаль C/POSIX — авто-выбор cyrillic НЕ сработает | CT128 | A/B/C | «Chinese/Japanese gets almost no drafts» — для лабы (ru+code) не важно; риск только по скорости | вернуть дефолтный словарь | Russian 180.0→227.6 tok/s (+26 %) на RTX PRO 5000; VRAM ~110 MiB освобождается. **Разбор в лабе 05.12:** активен штатный словарь (106 299 идентификаторов, из них кириллических 141 из 18 519); в рассуждениях модели на русских задачах вне словаря 8,1 % токенов (цепочки в среднем 20,5 токена, полное окно из 8 — у 73 % позиций) — верхняя граница принятия ≈92 %, что и видно в замерах; готовый кириллический (58 963): вне словаря 1,5 %; собран лабораторный (124 779 = штатный + вся кириллица + 158 токенов ответов, вне словаря 0,06 %) | PENDING — скрининг этапа 3: `s3-dv-cyr`, `s3-dv-lab` (A, затем B, C) |
| 30 | Power limit и частоты | openclawdc.com; club-3090 HARDWARE.md | — | — (настройка драйвера) | — | — | `nvidia-smi -pl/-pm/-lgc` — «Requires root»; чтение POWER/TEMP/CLOCKS в контейнере без root | HOST (изменения); замеры — CT128 | A/B/C | замер 05.12: A power-capped в обеих фазах при PL 300 Вт (заводской default карты 390 Вт; из CT128 не меняется) → подъём до 390 Вт: оценка по частоте prefill до +30 %, decode до +13 % (2130 против 1630 / 1880 МГц), только при ≤ 68 °C; вниз: 3090: 200W→20.6 tok/s (обрыв) | вернуть 300/320 W; `-pl` обратно либо ресет | 3090 decode: 350W→32.0, 300W→33.0, 275W→32.7, 250W→31.7 tok/s (пик 0.127 tok/s/W); MoE сдвигает knee ниже (~210W для 35B-A3B-класса) | BLOCKED-HOST-OWNER (из CT128 -pl: Insufficient Permissions, 05.12) |
| 31 | Одновременная работа A и C (два инстанса) | docs Strata v0.2.26 (MULTI_GPU.md, DETAILS.md); llama.cpp multi-gpu | v0.2.26 | MIT (Strata) | встроено | свой движок | общий потолок — RAM-пропуск (8-канальный DDR4); пул 84–97 % RAM-bound; конкуренция за ядра опаснее, чем за PCIe | CT128 (cpuset не меняем) | A+C | переподписка spin-wait воркеров при дефолтах (24 workers на 32-ядерном EPYC: −44 %) | вернуться к одному инстансу/дефолтам | ожидание aggregate 1.6–2.2x одиночного, per-request latency −10–25 % | APPLICABLE-TEST-IN-CT128 |

---

## 2. Карточки направлений

**1. QuixiAI/open-gpu-kernel-modules — P2P на базе 620.70.06**
- Механизм: патч только open kernel-модуля, 4 файла (nv-pci.c — всегда пытается BAR-resize; kernel_bif.c — p2pOverride=0x11; g_kern_bus_nvoc.c / kern_bus_gp100.c — BAR1-P2P HAL); userspace не меняется.
- Что уже есть: host ровно на control-версии 620.70.06 (merge upstream 09.11.2026); коммит 28.11.2026 (40b9ec2) добавляет KVM/VFIO P2P — потенциально для Proxmox.
- Гипотеза: layer-split — в пределах измеренных лабой ~1,1 %; docs/strata.md: stock Strata не получает выгоды от P2P (весь межкарточный трафик через RAM); выгода только в TP/EP с NCCL-форком Strata (PR #7380/#7554, не слиты): промпт +15–19 %, генерация ~+2 % (3×RTX 3090, Qwen3.8-Flash-Next IQ3_S, CUDA 13.5 — чужое железо).
- Тест в CT128: невозможен без host-изменений; полный план P2P-тестов (canAccessPeer по 6 направленным парам, p2pBandwidthLatencyTest, integrity-тест с нечётными смещениями, soak 30+ мин, FNX_PEER=0/1 на идентичность вывода) — дайджест 01, «Сводный раздел».
- HOST: установить патченные модули 620.70.06 вместо DKMS stock; включить ReBAR (снять NVreg_EnableResizableBar=0 и/или включить в BIOS); параметр ядра `iommu=pt`. Откат: переустановка stock-модулей 620.70.06 + снятие iommu=pt/ReBAR.
- Риски: зависание драйвера снимается только ребутом; NCCL зависает при слишком маленьком BAR1; атомарности `ForceP2P=0x211` — «at your own risk»; при BAR1 256 MiB P2P не заработает («cards capped at 256 MB will build but P2P fails»).
- Статус: BLOCKED-HOST-OWNER — ближайший к control вариант патча; для текущего layer-split эффекта почти нет, оправдан только вместе с NCCL-форком движка.

**2. noon-at-cgn/geforce-dynbar1-p2p — динамический BAR1**
- Механизм: P2P через динамические окна BAR1 (выделяются под peer-аллокацию, снимаются при unmap); ключи RMDynBar1P2PEnable (=1; GA102 включён по умолчанию), RMForceStaticBar1=0; счётчики nv_dynbar1_calib/delta, uvm_bar1_gate_trips.
- Что уже есть: нет; требуется стек 615.71.09 (userspace + GSP ровно 615.71.09) — даунгрейд с 620.70.06.
- Гипотеза: тот же эффект, что п.1 (layer-split ≈0–1,1 %); доп. минус — даунгрейд драйвера без функционального выигрыша перед п.1.
- Тест в CT128: невозможен; после host-включения — integrity-тест обязателен (риск silent corruption на непроверенных платформах).
- HOST: патченные модули 615.71.09 + matching userspace/GSP; ресайз BAR1 boot-уровнем через companion github.com/noon-at-cgn/geforce-bar1-resize («without flashing anything»; кейс 2×3090: 256 MB→32 GB без прошивки VBIOS); `iommu=pt`. Откат: depmod-возврат на stock 615.71.09 (флоу с бэкапами), trial-load.
- Риски: «it can hang the machine or corrupt memory»; проверено только на паре memory-modded 3080 20GB; смешанные пары разных архитектур не поддерживаются.
- Статус: BLOCKED-HOST-OWNER — самая зрелая и единственная независимо-аудитированная P2P-цепочка, но требует даунгрейда драйвера и boot-ресайза BAR1.

**3. Cinderella-Man/how-to-enable-p2p-on-nvidia-gpus — гайд**
- Механизм: процедура замены open-модулей на патченные 615.71.09 (userspace stock); trial-загрузка, integrity-тест (step 14) до закрепления; docs/: strata.md, security-review.md, benchmarks.md и др.; инструменты contrib/p2p-integrity.cu, p2p-check.sh.
- Что уже есть: главный факт для лабы — docs/strata.md, полевой отчёт по нашему движку: stock Strata от P2P не выигрывает ничего; выигрывают только неслитые PR форка Strata #7380 (частичные суммы промпта через NCCL) и #7554 (прямая запись доли токена в чужую VRAM).
- Гипотеза: на 3×3090 (IQ3_S, CUDA 13.5) с PR-ами: промпт +15–19 %, генерация ~+2 %; «with Strata's own prompt exchange, P2P made things 10 to 12 % slower»; NCCL поверх P2P на 9–10 % медленнее через RAM при третьей карте за чипсетом; у нас одна карта на x8 и пара PHB — шансы ниже.
- Тест в CT128: гайд сам по себе — документ; читать strata.md/security-review.md; исполнение — только после host-пилота.
- HOST: те же, что п.2. Откат: `p2p-fallback.sh`; бэкапы/пиннинг в contrib-флоу.
- Риски: «nvidia-smi P2P OK был неверным в 8 случаях»; краш vLLM all-reduce уронил машину; обязательная верификация — жадный промпт идентичен с FNX_PEER=0.
- Статус: BLOCKED-HOST-OWNER (исполнение); документ полезен уже сейчас — задаёт методику и честные ожидания.

**4. EKI-INDRADI/open-gpu-kernel-module-ai-patch**
- Механизм: тот же класс статического BAR1-P2P на 615.71.09; смешанные пары требуют патч libcuda (patch-libcuda-p2p.py); для 3090 PCIe — `NVreg_RegistryDwords="RMForceP2PType=1"`.
- Что уже есть: ничего; требования — Above 4G Decoding + Resizable BAR в firmware, `amd_iommu=on iommu=pt`.
- Гипотеза: эффект идентичен п.1–3; Strata issue #4935 (dual 3060 12GB, патч 610.57.04): полоса P2P 10–13 GB/s, но A/B P2P on/off НЕТ — доказательств выигрыша в layer-split не даёт.
- Тест в CT128: не применим до host-решения.
- HOST: драйвер 615.71.09 + ReBAR в firmware + iommu=pt. Откат: stock-модули.
- Риски: бинарный патченный libcuda.so.1 без отдельного security-review; нет фиксов под Linux 7.0/Proxmox.
- Статус: BLOCKED-HOST-OWNER, низкий приоритет — если одобрена ветка 615.71.09, брать noon-at-cgn/Cinderella-Man напрямую.

**5. A1RM4X/CachyOS-P2P-Nvidia**
- Механизм: «one-command install» aikitoria-модулей через DKMS на CachyOS: перевод на nvidia-open-dkms, IgnorePkg, pacman hook + weekly timer, kernel API compat-патчи.
- Что уже есть: ничего применимого; CachyOS/Arch-only (pacman, Limine, mkinitcpio).
- Гипотеза: эффекта для нас нет; ценность — готовые DKMS-скрипты и compat-патчи при портировании P2P на Proxmox.
- Тест в CT128: нет.
- HOST: неприменимо без портирования.
- Риски: прямо подтверждает наш блокер: «cards capped at 256 MB will build but P2P fails; verify ReBAR VBIOS — not rare on RTX 3090s»; suspend/resume может ломаться.
- Откат: uninstall.sh, verify-boot-chain.sh --fix (в экосистеме Arch).
- Статус: NOT-APPLICABLE — дистрибутив не совпадает.

**6. Cinderella-Man/drmshare → vramshare (DMA-BUF)**
- Механизм: 110–144 строки в nvidia-drm: opt-in опция, Vulkan одной карты импортирует VRAM другой через DMA-BUF; для CUDA — drop-in NCCL-форк (libnccl.so.2); «not CUDA P2P».
- Что уже есть: ничего; драйвер остаётся stock.
- Гипотеза: предназначено для разных поколений GPU; у нас все три SM86 — P2P-патчи покрывают; Strata не использует NCCL/Vulkan-import → для stock Strata выгоды нет.
- Тест в CT128: не применим (проверялся бы только DMA-BUF import + NCCL all-reduce).
- HOST: включение opt-in опции nvidia-drm (перезагрузка/перезагрузка модуля). Откат: «reversible via one command».
- Риски: experimental; не работает для двух карт за одним чипсетом; применимость к PHB-паре slot7↔slot1 не подтверждена.
- Статус: NOT-APPLICABLE — revisit при смене движка или смешанных поколениях.

**7. Zagitta/gpu-unlock — tensor-rate unlock**
- Механизм: отдельный kernel-модуль из initramfs до бинда драйвера: пишет speed selectors (SS0 0x88888888 + 4 бита SS1) и выполняет FLR; снимает кап «half-rate FP16/BF16/TF32 with FP32 accumulation».
- Что уже есть: ничего; opt-in через cmdline `gpu_unlock.targets=all`.
- Гипотеза: ≈0 для нашего инференса: GGUF/Strata-ядра — FP16-аккумуляция (кап не задевает, INFERENCE); даже при 2× тензорной скорости лимит 70 °C почти наверняка упрётся в троттлинг.
- Тест в CT128: не применим (всё на host); проверка была бы GEMM-бенч FP16-accum vs FP32-accum + температурный профиль.
- HOST: модуль в initramfs + cmdline. Откат: удалить drop-in из initramfs.
- Риски: firmware-уровневое вмешательство (категория «firmware exploit» правил лабы); сбой на этапе initramfs/FLR может оставить систему без GPU.
- Статус: NOT-APPLICABLE (UNSAFE; владельцу — только как справка: сообщество большое и стабильное, но задача не требует).

**8. KohakuBlueleaf/KohakUnlock**
- Механизм: privileged firmware execution (initramfs-модули tu104_execute.ko / tu104_diag.ko), Windows/UEFI signed-EFI путь для Ada.
- Что уже есть: ничего; драйверы в тестах 595.99.02 / 621.01 ≠ наша 620.70.x.
- Гипотеза: тот же аргумент, что п.7: FP16-accum кап почти не задевает + лимит 70 °C → эффект ≈0 при максимальном риске.
- Тест в CT128: не применим.
- HOST: initramfs/kernel-модули, физический доступ/консоль обязательны. Откат: не гарантирован.
- Риски: собственный дисклеймер: «can hang a GPU or host, prevent boot, corrupt data, or damage hardware with no guaranteed recovery».
- Статус: NOT-APPLICABLE (UNSAFE; прямое «damage hardware»; research-only).

**9. nvdriver/nvdriver (Rust clean-room)**
- Механизм: полная замена host kernel-драйвера своим clean-room модулем nvidia_rs.ko + companion-модули; работает с немодифицированным userspace; заявляет «77/77 parity-suite checks vs stock 580.178.04».
- Что уже есть: ничего; снимает software-локи: P2P/ReBAR, compute на mining-картах и т.п.
- Гипотеза: теоретически P2P/ReBAR без патчей NVIDIA, но при ~75 % bring-up на GA102 и непроверенном GSP/CUDA 13 пути риск неприемлем; layer-split всё равно упирается в ~1 %.
- Тест в CT128: не применим сейчас (при тестировании: parity-suite репо + p2pBandwidthLatencyTest + сверка outputs со stock).
- HOST: замена драйвера целиком. Откат: вернуть stock-модули (DKMS на host), промежуточные состояния могут не грузиться.
- Риски: `#![no_std]` rewrite уровня RM; инцидент V100 HBM OC (issue #76); GPC-clock капнут 1290 MHz.
- Статус: NOT-APPLICABLE сейчас — мониторить до GA102 parity; затем переоценка с владельцем.

**10. Драйвер 620.70.06 (control) vs 620.70.10**
- Механизм: смена DKMS-пакета host-драйвера; .10 — DC-переиздание ветки через 19 дней; release notes .10: «Fixed Issues: None in this release».
- Что уже есть: control 620.70.06 (релиз 04.11.2026, production-ветка для GeForce); кандидат 620.70.10 уже установлен на HOST, но не загружен (лаб. факт).
- Гипотеза: разницы для GA102-инференса не задокументировано; рассчитывать на .10 как источник фиксов оснований нет.
- Тест в CT128: замеры до/после по BENCHMARK_PROTOCOL, если владелец решит сменить.
- HOST: смена версии — только с одобрения владельца. Откат: переустановка 620.70.06 + DKMS rebuild; разовый ребут после смены веток (кейс 610→615).
- Риски: known issues обеих версий идентичны; у 620.70.06 фикс «GPU utilization stuck at 100 % после SIGINT» — потенциально интересен нашим частым рестартам (INFERENCE).
- Альтернативы: 615.71.09 — только если одapproved P2P-путь 2/3; 610.57.04 — база aikitoria/#4935; 580 LTS — запасной; 620.73.04 — статус ветки не подтверждён, не рассматривать.
- Статус: NOT-APPLICABLE для смены — оставить control 620.70.06.

**11. SM86-ядра; «vLLM Ampere Optimized» / «SM8x Bench»**
- Механизм: форк vLLM для Ampere: split-KV спекулятивный verify на FA2, capture-safe FA2 paged decode, W4A8 через Humming, int8 W8A8 MoE под RTX 3090.
- Что уже есть: Strata имеет собственные MoE-ядра SM86 (Q4_K/Q6_K grouped GEMM, DP4A DFlash2); verify-окно уже обрабатывается движком.
- Гипотеза: слабая: decode = 71 % expert-cache hit, узкое место — стриминг экспертов по PCIe, а не GEMM; «SM8x Bench» NOT FOUND как проект.
- Тест в CT128: не выполнять в этом цикле (если бы: `vllm serve` на Avesed W4A16, 1 запрос, 32K).
- HOST: не нужен (docker/pip в контейнере).
- Риски: W4A16/W8A8 = смена кванта (запрещено); смена движка = сравнение разных квантов (запрещено планом stage-4).
- Откат: контейнер удалить.
- Статус: NOT-APPLICABLE как интеграция; идеи (split-KV verify, capture-safe) — фон для 12/15.

**12. FlashAttention 2 Split-KV (flash-decoding)**
- Механизм: параллелизм decode по длине KV: блоки KV между threadblock'ами + reduce-kernel; API flash_attn_with_kvcache (с v2.2), paged KV с v2.5.
- Что уже есть: в Strata attention свой (pinned-ядра, int8 KV, --kv q4_0/k8v4); диагностический `--native-flash-attn-short` только для ≤256 контекста; точки интеграции FA2 нет.
- Гипотеза: decode упирается в стриминг экспертов и verify-окно; FA2 дал бы выигрыш только при длинном KV + батче 1, но потребовал бы отказ от int8 KV (−VRAM под эксперт-кэш → −hit-rate): суммарно нейтрально-отрицательно.
- Тест в CT128: не применим; косвенная проверка доли attention — `--gpu-stages` (время mixer/ffn+router/post; read-only).
- HOST: не нужен; нужна была бы правка исходников + пересборка (CUDA 13.0; FA2 тестируется с 12.x — не гарантировано).
- Риски: KV fp16/bf16 only — конфликт с int8 KV; paged KV формат FA2 ≠ формат Strata.
- Откат: не требуется.
- Статус: NOT-APPLICABLE; если Strata откроет FA2-бэкенд — вернуться. Связанные open-PR Strata: #7879 «4.3x-5.1x faster QSA decode attention (batch64)» (+229/−33, 5 файлов) и #7861 «1.54x faster GDN recurrence (−1.88 ms/step)» (+521/−3, 9 файлов, base 067c61cde) — оба open на 2026-12-05.

**13. FlashInfer**
- Механизм: библиотека ядер: attention (paged/ragged), grouped GEMM, Fused MoE, sorting-free sampling, chain speculative sampling, AllReduce/NVSHMEM.
- Что уже есть: Strata покрывает те же роли своими ядрами; llama.cpp и Strata FlashInfer не используют (VERIFIED отсутствие).
- Гипотеза: выигрыш не ожидается; полезен как компонент vLLM/SGLang-трека (фон для п.11/22).
- Тест в CT128: не применим (pip в контейнере возможен, но без точки интеграции бесполезен).
- HOST: не нужен.
- Риски: нет (Apache-2.0, крупный проект).
- Откат: не требуется.
- Статус: NOT-APPLICABLE для Strata.

**14. Marlin / Humming**
- Механизм: Marlin — FP16×INT4 GEMM («close to ideal (4x) speedups up to batchsizes of 16–32», groupsize 128); Humming — JIT GEMM-ядра vLLM (WNA16/W8A8/W4A8/MXFP4/NVFP4), в vLLM заменил Marlin для 8-битных активаций.
- Что уже есть: собственные Q4_K/Q6_K grouped GEMM ядра Strata; GGUF k-кванты не поддержаны ни Marlin, ни Humming (VERIFIED отсутствие).
- Гипотеза: применение = переквантование модели — запрещено; готовый переквант Minachist (Qwen3.8-Flash-Next-INT4-Mixed-AutoRound): decode 95–99 tok/s на 3×3090, 117–141 с MTP; prefill ~5900 tok/s @39k; KLD vs BF16 mean 0.0147/0.0117 — ниже нашего baseline 110–115.
- Тест в CT128: не применим.
- HOST: не нужен.
- Риски: ловушка квантов из Playbook: «quant benchmark 27% decode gain but real generation only 2%».
- Откат: не требуется.
- Статус: NOT-APPLICABLE (несовместим формат весов).

**15. CUDA Graphs**
- Механизм: GGML-граф → захват CUDA-графа → replay без launch-overhead; в Strata — дефолт.
- Что уже есть (help v0.2.26): `--no-capture`, `--no-token-graph`, `--graph-only` (48 `pre` графов), `--gpu-only-full` («THE TRUE PER-TOKEN GPU FLOOR»), `--gpu-stages`, `--stage-timing` (per-stage KERNEL-COUNT); каждое lookup-окно = свой граф (+20–35 MiB VRAM).
- Гипотеза: графы уже включены; эффект перекрывается стримингом экспертов; проверить, что capture реально активен и что число графов не раздуло VRAM в ущерб слотам (hit-rate 71 %).
- Тест в CT128: `--stats`/`--stage-timing` (сначала `--gpu-only-full`) на A; затем A/B: baseline vs `--no-capture` и vs `--no-token-graph` на REF-0 (32K/128K). Гипотеза-кандидат: убрать один lookup-size из `--lookup-sizes 7,8,12,16` — не вырастет ли hit-rate быстрее, чем упадёт acceptance (порог ≥3 % decode).
- HOST: не нужен.
- Риски: минимальные; сравнение effective argv с golden (план 2026-12-04-gpu-lab-golden-baseline.md).
- Откат: вернуть аргументы golden.
- Статус: ALREADY-IN-ENGINE (дефолт включён; A/B-плечи — флаги выше).

**16. NCCL custom all-reduce (2× GPU без P2P)**
- Механизм: без P2P NCCL уходит на shared-memory (/dev/shm) или NET-транспорт; custom all-reduce vLLM даёт +7–10 %/шаг только с NVLink.
- Что уже есть: Strata использует свой транспорт: layer-split = pipeline, «a token crosses from one card to the next once per verify window (a few hundred KB through pinned RAM)», «No NVLink or peer-to-peer access is needed» (docs/MULTI_GPU.md v0.2.26); NCCL в help/доках не упоминается.
- Гипотеза: отрицательная: per-layer all-reduce через SHM добавит латентность каждый слой; для MoE со стримингом экспертов TP-allreduce тем более невыгоден.
- Тест в CT128: не применим.
- HOST: не нужен.
- Риски: несовместимость с моделью коммуникаций движка.
- Откат: не требуется.
- Статус: NOT-APPLICABLE.

**17. Tensor Parallelism (--split-mode row)**
- Механизм: разрезание тензоров по строкам, обмен активациями/all-reduce каждый слой (llama.cpp; в 2026 добавлен Split Mode Graph / tensor).
- Что уже есть: в Strata TP отсутствует: только layer-split (`--layer-split`, `--trim-stage-weights`, `--pipeline-windows`) и peer/`--expert-cache-device*`.
- Гипотеза: per-layer sync дороже раз-в-окно handoff; референс Playbook (TP>layer-split: GLM 48.3→66–68 tok/s) — на 4 картах и другой модели; поддержка Qwen3.8 Flash Next (MoE, PLE/QSA/GDN) в llama.cpp NOT FOUND (для плотной 27B и Qwen4-35B сборки с DFlash2 есть).
- Тест в CT128: не применим в этом цикле (при появлении поддержки: сначала микротест загрузки, затем A/B layer vs row на 32K).
- HOST: не нужен.
- Риски: x8-линк — критический путь каждого слоя.
- Откат: docker-контейнер / golden.
- Статус: NOT-APPLICABLE.

**18. Expert Parallelism; Strata PR #7310 «peer experts»**
- Механизм: STRATA_PEER_DIRECT_SIGNAL=1 — direct GPU-to-GPU PCIe flag handoff (scatter строк слит с `__threadfence_system()` и mapped host-флагом; первичный GPU поллит «в железе», без per-layer `cudaStreamQuery`); STRATA_PEER_AUTONOMOUS=1 — автономное dual-GPU decode-окно через mapped PCIe doorbells. P2P НЕ нужен.
- Что уже есть: PR merged 2026-12-02T06:57:47Z (+756/−55, 14 файлов; head 299728db..., merge b6bfc6b6...) → внутри v0.2.26 (119f81f2); смежный PR #7100 (тоже merged 2026-12-02): `STRATA_INK_DYNAMIC_PINNED_MIB` — pinned-кэш часто стримимых Inkling-экспертов.
- Гипотеза: ровно наш кейс (асимметричная пара без P2P, MoE, спекулятив): на C `STRATA_PEER_DIRECT_SIGNAL=1` + `STRATA_PEER_AUTONOMOUS=1` уберут per-layer host-накладные; референс PR (RTX 5080 Gen5 x16 + 4060 Ti Gen4 x2, Windows, p2p=0, Swift-IQ2_XS): 22.11→54.48 tok/s (2.46x, дефолт `--mmap-experts`), →192.00 (9.13x, `--spec 4 --resident-experts` + STRATA_PEER_HOT=0.0 + STRATA_ROUTE_TAIL_SKIP=7 + STRATA_ADAPT_OVERLAP=1 + STRATA_ADAPT_SIGNAL=copy), →232.63 (`--spec 8 --resident-experts --ram-keep-gib 8` + STRATA_DF_PDL=1) — числа с другого железа/ОС.
- Тест в CT128: микротест на C — одна сессия 1K токенов, лог peer-тира, сверить строку `pinned … GiB` и отсутствие per-layer spinner; затем A/B на C: golden vs env-набор (флага `--peer-asymmetric-tune` в исходнике v0.2.26 нет — grep по generate.cpp), 32K/128K, порог ≥3 % + quality-гейт. НЕ совмещать с `--pipeline-windows` (несовместимо с peer-device) и layer-split.
- HOST: не нужен (pinned-лимиты поднимаются внутри контейнера; проверить cgroup: page-locking мог зависеть от половины выигрыша в PR).
- Риски: `--ram-keep-gib` сдвигает границу RAM/файл — в PR менял acceptance; STRATA_PEER_HOT=0.0 держит горячих экспертов на быстрой карте.
- Откат: снять env (дефолт не меняется), вернуться к golden.
- Статус: только C (на одиночных A/B не применимо). **Измерено 04.12** (`screen-20261204a`, п. 1, `pair-peer`): 12 из 12 действительны; decode +13,5 / +15,5 / +15,8 % (128K / 32K / 256K) к C-бейзлайну REF-0, но prefill −36,0 / −23,8 / −40,9 % и время запроса +8,9…+57,0 % → REJECTED при резерве по умолчанию. Причина по журналу движка: «strata serve: prefill peer: the peer's buffers do not fit (raise --peer-reserve-mib or lower --peer-prefill-rows) - the prompt path stays on the primary GPU»; при резерве 600 МиБ вторая карта заполняется экспертами (6349 экспертов, 18,56 ГиБ) и для буферов помощника промпта места не остаётся (по исходнику v0.2.26 `Prefill::set_peer`, prefill.cpp:3393–3597: без P2P идёт компактный путь с кольцом из 48 staging-слотов и буферами ~T_max×N — больше 600 МиБ). Декод при этом быстрее разбиения слоёв. Следующий шаг — этап 3: `s3-peer-r4096` (`--peer-device 1 --peer-reserve-mib 4096`), при успехе `s3-peer-sig` (+ STRATA_PEER_DIRECT_SIGNAL=1, STRATA_PEER_AUTONOMOUS=1): PENDING.

**19. DFlash2 / MTP / DSpark**
- Механизм: DFlash2 — драфтер спекулятивного декода (междвижковый стандарт: NVIDIA NIM Alpamayo «seven draft tokens», LM Studio, llama.cpp-связки); MTP — родной draft-слой; verify целевой моделью — качество не меняется.
- Что уже есть (help v0.2.26): `--draft mtp|dflash2`, `--draft-model PACK`, `--draft auto` + `--draft-rule df2|mtp|learn`, `--draft-conf P`, `--draft-cap N`, `--spec`/`--spec-min-p`/`--spec-follow`, `--mtp-q4`, `--mtp-draft-vocab FILE`, `--suffix-draft`, `--lookup-max-t`/`--lookup-sizes`/`--lookup-chain`, `--coupled-draft`. Golden лабы: DFlash2 Q4_0-selq4, spec 8, conf 0.85, lookup-max-t 16, sizes 7,8,12,16.
- Гипотеза: sweep `--draft-conf`/`--spec-min-p` вокруг 0.85 и `--draft-cap` (исторически был `--draft-cap 16`, который Control не передавал — сверить effective argv); кириллический словарь — см. 29. Локальные замеры: DFlash2 SM86 table v1/v2 +2,30/+1,32 % — ниже порога 3 %, не повторять без новой гипотезы; MTP 68.2–72.3 tok/s — не заменять DFlash2.
- Тест в CT128: на A `--spec-follow` фикстура — acceptance/окна при conf 0.80/0.85/0.90; затем полный A/B 32K+128K, 3 повтора, порог ≥3 % + quality-гейт. Заодно проверить окна lookup > 8: issue #6339 (open, engine 0.1.62: «--lookup-max-t past 8 with --draft dflash2 ends the request», +11..13 % на file rewrites после фикса) и PR #7015 (закрыт без мерджа 2026-11-30, +25/−6, 3 файла; тест автора: 381/412 tok/s vs ~280–330 с окнами, капнутыми на 8) — golden использует lookup-max-t 16, убедиться, что запросы не падают.
- HOST: не нужен.
- Риски: DSpark NOT FOUND для Flash Next (есть только Qwen3.6-27B и Inkling-2-Mini); DFly2/DSpine — чужие экосистемы (vLLM/Infernix); issue #7910: DFlash2-гейт с жёсткой геометрией (32/8/128/256/2560) блокирует community draft-модели — кастомные draft-модели не прикрутить, только словари. FOR-QWEN4-STAGE: PR #7810 «causal block attention in DFlash2 (STRATA_DF2_ATTN_MODE)» (+116/−12, 9 файлов, open) — меняет ядра под Qwen4-35B-A3B (causal attention), наша модель — non-causal intra-block attention.
- Откат: аргументы golden.
- Статус: ALREADY-IN-ENGINE (конфигурация: --draft-conf / --spec-min-p / --draft-cap / --draft-vocab). **Измерено в лабе:** `--draft-conf 0.95` — кандидат (decode +2,9 / +4,9 %, принятие 94,2–94,9 %), `0.75` — слабый; окна lookup 12 и 16 (PR #7015) — в этапе 2 (S3 против REF-0: decode +6,2 / +6,1 / +4,0 %, ответы совпали 9 из 9); словарь — см. 29. PENDING: подтверждение `--draft-conf 0.95` на движке этапа 3 (5 повторов).

**20. NInfer-3090**
- Механизм: C++20/CUDA-сервер под 3090/V100: собственные SM86-ядра, CUDA Graphs, 7 форматов KV (bf16…rk4v4), n-gram drafting, DFlash2 (--draft-tokens 7, acceptance 85,7 %) и MTP3, когорты C1–C8; формат .ninfer v3.
- Что уже есть: ничего у нас; источник идей (формат KV rk4v4 и т.п.).
- Гипотеза: подходящей конфигурации нет: Qwen3.8-27B dense — другая модель (194.6 tok/s code, 17.68 GiB); Flash Next — только «preview, Windows», IQ2_XS (смена кванта запрещена).
- Тест в CT128: не тестируем.
- HOST: не нужен (Linux-архив возможен в контейнере, но бессмыслен).
- Риски: бинарно-первичные релизы; `NINFER_HOST=0.0.0.0` открывает unauthenticated сервер в LAN; спонсор NeverMetered.
- Откат: не нужен.
- Статус: NOT-APPLICABLE; полезен как внешний референс скорости и приёмов (prompt-lookup ≈ наш).

**21. Infernix**
- Механизм: C++/CUDA движок (Windows-first, single-GPU, агентный), наследник NInfer: .ninfer/.infernix, тюнинг под RTX 5090 / sm_120a; DFlash2 (Inco AI int8, 776 MB для Flash-Next — «5–17% faster than the model's own MTP»), DSpark, MTP, DSpine («12–17% faster on code»), n-gram тома (52.4 GB FP8), `--vram-past-budget` (+~0.6 GiB), префикс-кэш 84–91 %.
- Что уже есть: эквиваленты в Strata: expert streaming, INT8 KV, `--prompt-cache*`, `--draft auto`+`--draft-rule learn`. Нет в Strata: SSD-тир экспертов, DSpine.
- Гипотеза: прямое применение = 0 (sm86 не заявлен; «CUDA 13.2 miscompiles sm_120a»); полезные идеи: DFlash2 в 8-битном варианте (согласуется с нашим «не заменять DFlash2 на MTP»), SSD-тир (у нас hot-set в RAM, закрыт baseline).
- Тест в CT128: не тестируем.
- HOST: не нужен.
- Риски: hardware mismatch; смена формата.
- Откат: не нужен.
- Статус: NOT-APPLICABLE.

**22. Lucebox**
- Механизм: открытый движок для гетерогенного железа: HIP RDNA4/RDNA3.5 + CUDA-билд; DFlash2/MTP/DSpark, PFlash («спекулятивный префилл», первый токен «3.7x sooner on average»), KVFlash (KV paging в RAM, «decode speed flat from 64K to 256K»), GGUF + mtp.safetensors.
- Что уже есть: в Strata спекулятив+MTP, KV streaming, prefix cache есть; аналога speculative prefill нет (VERIFIED отсутствие).
- Гипотеза: честный same-quant A/B на UD-Q4_K_XL: заявлено 84.8 tok/s Flash-Next против наших 110–115 — интерес не «быстрее ли», а KVFlash и PFlash против нашего prefill-пайпа на длинных промптах.
- Тест в CT128: микротест: :cuda12-образ, UD-Q4_K_XL, 1K smoke; затем A/B против Strata golden на 32K/128K/256K (decode, TTFT, энергия/токен), 3 повтора.
- HOST: не нужен.
- Риски: маркетинговые числа вендора (не наше железо/квант); не подменять сравнение квантов.
- Откат: остановить контейнер; Strata-профиль не меняется.
- Статус: APPLICABLE-TEST-IN-CT128 (низкий приоритет).

**23. NUMA и CPU-pinning (EPYC 7452)**
- Механизм: на single-socket Rome с 1 NUMA-узлом значимы: пул без SMT-сиблингов, группировка по CCD/CCX (7452: 8 CCD × 4 ядра, L3 16 MiB на CCX), affinity прерываний, isolcpus; interleave не нужен («otherwise it doesn't matter» — llama.cpp #19102).
- Что уже есть: пул = 1 worker на физ. ядро (минус host-ядро, cap 32), spin-wait, имена потоков, /proc/self/task-подметание; флаги `--pool-cores`/`STRATA_POOL_CORES`, `--pool-workers`, `--pool-tasks`, `--aux-cpus auto|LIST|off` (дефолт off), `STRATA_ADAPT_JOB_CPU`, `--host-core`; NUMA-split только при 2 узлах; не оборачивать в `numactl --cpunodebind`.
- Гипотеза: (1) `--aux-cpus auto` — на идентичном классе (2×3080 20GB, UD-Q4_K_XL, layer split, docs) solo 79.7/80.4 vs 72.1/72.4, two streams 90.8/90.7 vs 80.8/82.8 (+12 %), ctx-switch host-потока 43.8k→3.9k — у лабы не тестировался; (2) раскладка `--pool-cores` по границам CCX + L3-локальность (синергия с STRATA_L3_PF, см. 26). Ожидание: decode +0–10 % на мультипоточных, ~0 на одиночном.
- Тест в CT128: микротест startup-строк («CPU workers on logical processors …», «strata aux cpus: …») при дефолте vs `--aux-cpus auto`; A/B по docs/BENCHMARK_PROTOCOL: дефолт / `--aux-cpus auto` / `--aux-cpus auto --pool-cores <24 физ. ядер>` (сначала `lscpu -e` в CT).
- HOST: affinity IRQ root-порта GPU (`/proc/irq/.../smp_affinity`) и `iommu=pt` (DETAILS.md: pinned-копии 7.7–9.2 GB/s при DMA-FQ против 12.3 GB/s с iommu=pt, «about 30% prompt speed») — BLOCKED-HOST-OWNER, у iommu=pt высокий приоритет. Откат: убрать параметр/маски.
- Риски: минимальные («moves threads only and never changes a result»).
- Откат (контейнер): убрать флаги, рестарт.
- Статус: A — измерено 04.12 (`aux-auto`, screen-20261204a п. 13): decode +0,7 / +0,9 % в пределах разброса контроля, парно −0,6 / +3,6 / −11,0 % → REJECTED (без эффекта); C (два одновременных запроса) — PENDING (`s3-aux-auto`); host-часть — BLOCKED-HOST-OWNER.

**24. Pinned RAM и асинхронный DMA**
- Механизм: cudaHostAlloc/Register — page-locked DMA (лаба: ~25 GB/s x16, ~13 GB/s x8); THP/2 MiB huge pages снижают TLB-miss; для bandwidth-bound — «включено/always» (high single digits %), «Containers inherit the host setting».
- Что уже есть: PinnedArena через `mmap(MAP_HUGETLB)` + `STRATA_NO_ARENA_THP`; rings cudaHostAllocPortable; pin-бюджет с учётом `ulimit -l` и STRATA_PIN_RESERVE_MIB; guard'ы STRATA_PIN_GUARD/PIN_RESERVE_GIB; STRATA_ARENA_PIN_GIB, STRATA_PARTIAL_PIN(_GIB), STRATA_RESIDENT_PIN; STRATA_STAGE_PIN=1 (+8 % на P100, но порча декода — «Keep off until that is fixed»); STRATA_KV_HOST_REGISTER=1 (на sm_86 «not paying/mixed»); `--ple-io ram` (лаба включила); `--pcie-mode dma` + STRATA_DMA_BATCH=1 (cudaMemcpyBatchAsync): submission −82,7 %, total −1,3 %, «does not justify changing the default».
- Гипотеза: прирост внутри контейнера ≈0–2 %; больший потенциал у host-hugepages для CPU-пула (7452, 8-канальный DDR4) — уровень владельца. KV_PREFETCH.md (валидация на 2×3080 20GB, IQ3_S, 131K): prefill −5,3 % @32K и −4,1 % @64K — если лаба тестировала на коротких промптах, пере-тест только на ≥32K.
- Тест в CT128: микротест STRATA_DMA_BATCH=1: A/B на одном длинном cold-промпте 32K (`strata prefill` время) + decode-контроль; KV_HOST_REGISTER — A/B decode при 262K (уже измерен «mixed» на sm_86 — не дублировать).
- HOST: THP=always/madvise + `vm.nr_hugepages` (движок сам пробует MAP_HUGETLB и видит HugePages_Free) + memlock-лимит контейнера (конфиг CT) — владелец. Откат: вернуть настройки.
- Риски: ошибка submission DMA_BATCH валит движок (откат: снять переменную); STAGE_PIN — не включать.
- Откат (контейнер): снять переменные, golden.
- Статус: ALREADY-IN-ENGINE (арена/THP/rings/budget); опц. микротест STRATA_DMA_BATCH=1. Связанный PR #6249 (open, не в v0.2.26): «STRATA_PREFILL_EQUAL_TAIL=N» — короткий последний чанк промпта вместо второго streamed pass; на 4080 SUPER + 4060 Ti, UD-Q4_K_XL: tail vs base −33,3 % (чтение 16,194 токенов), −24,1 %, −16,3 %…0 % у floor; median expert copies 1910→1780 ms, K/V staging 1302→524 ms. Применение = сторонний патч → аудит + ожидание мерджа.

**25. AVX2 / AVX-512 / PDEP / VNNI для CPU MoE**
- Механизм: CPU-часть — деинтерквинг Q4_K/Q5_K/Q6_K/Q8_0 + dot-продукты «просроченных» экспертов; Zen 2: AVX2/FMA/BMI2 (PDEP есть), нет AVX-512 и AVX-VNNI.
- Что уже есть: ISA-пробинг и sm_86-дефолты: сетка STRATA_SM86_PERF (STRATA_ADAPT_NOWAIT, STRATA_ADAPT_LAG=2, STRATA_CPU_IQ_ALL_EXACT1=1 — AVX2-декод i-quant строк, end-to-end +0,4…+2,5 %; STRATA_NO_AVXVNNI — на Zen 2 не сработает), STRATA_QSA_ROWS, STRATA_B6_MMVQ_ROWS; AVX2-версии i-quant ядер; мульти-токен STRATA_KQ256=1 (QUANTS.md). Пул на 84–97 % пропускной способности RAM: «One token per expert (most of decode) is at the RAM bound».
- Гипотеза: узкое место — память, не ISA; VNNI/AVX-512 закрыты аппаратно; PDEP в Strata NOT FOUND. Остался один честный микротест: STRATA_KQ256=1.
- Тест в CT128: A/B `STRATA_KQ256=1` на decode-наборе BENCHMARK_PROTOCOL; sanity: `STRATA_SM86_PERF=0` один прогон (ожидаемо хуже — подтверждает активность дефолтов); если KQ256 < шума — закрыть навсегда.
- HOST: не нужен (ISA-апгрейд = смена железа).
- Риски: KQ256 меняет порядок float-операций — проверять quality-гейтом.
- Откат: снять переменную.
- Статус: ALREADY-IN-ENGINE (sm_86-дефолты + AVX2-путь); NOT FOUND: STRATA_PORTABLE / STRATA_ISA_FLOOR / STRATA_QUANT_AVX2_EXTRA. FOR-QWEN4-STAGE рядом: PR #7812 «−88 % Qwen4 router latency via batched CUDA 256/8 routing» (+227/−12, 10 файлов, open; base = 119f81f2 — тэг v0.2.26) — роутер Qwen4, не наш.

**26. Expert cache и предзагрузка (LRU vs route-aware)**
- Механизм: VRAM-кэш экспертов + адаптация; сообщество (lmsys Paged Experts 2026-12-02: LRU-2/decayed LFU/router-score в пределах 5 % от LRU; HF «180B Parameters, 32GB of RAM»: «no cache policy beat LRU by much»): тюнить политику почти бесполезно, ценность — префетч следующего слоя и профиль маршрутов.
- Что уже есть: `--expert-cache N|auto`, expert-profile (make_profile.py), адаптивный тир, route-aware fetch STRATA_ADAPT_FETCH=1|2 (+5,0…+10,2 % на RTX PRO 5000/2×5060 Ti; лаба тестировала «adaptive fetch» без выигрыша), CPU-префетч STRATA_L3_PF=1 (+STRATA_L3_PF_TOP 1–16; воркеры крутят роутер следующего слоя, top-4 из RAM; output не меняется), STRATA_FS_SLOTS (off везде — не ретестить), STRATA_DISJOINT_ADAPT=1 (запрет дублирования слотов helper/primary; валидация на двух модифицированных 3080 20GB: +15,5 % generation, «historical, combined build»).
- Гипотеза: (1) STRATA_L3_PF=1 — прямое попадание: док-замер на RTX 3090 (PCIe 4.0 x8) + Flash-Next UD-Q4_K_XL + 262K + int8 KV: decode +5,8 % (chat) и +6,0 % (34-turn agent replay); у лабы Gen4 x16 и 8-канальный DDR4 — эффект может быть иным, но ≥0; оговорка «native pack» — если GGUF-путь не применим, startup-строка скажет, тест бесплатный. (2) STRATA_DISJOINT_ADAPT=1 — только если C использует helper-кэш (SECOND_GPU-режим). (3) learned expert profile под русско-кодовую нагрузку — hit-rate выше 71 %.
- Тест в CT128: L3_PF: микротест startup-строки; A/B 3 пары по BENCHMARK_PROTOCOL на mixed-нагрузке (чат + код + агент-реплей 142–174K). DISJOINT: тот же протокол на C. Learned profile: 20–50 типовых запросов через make_profile.py, A/B hit-rate/decode.
- HOST: не нужен.
- Риски: L3_PF «output does not change» — риск только по времени; требования «CUDA, one GPU, experts in RAM, AVX2 CPU; not with the NUMA split».
- Откат: снять переменные.
- Статус: APPLICABLE-TEST-IN-CT128. В лабе: `--adapt-async 1` и adaptive fetch — без эффекта (04.12, REJECTED); STRATA_L3_PF=1 не измерялся — скрининг этапа 3 `s3-l3pf` на A и B: PENDING; learned expert profile — после него. Рядом FOR-QWEN4-STAGE: PR #7878 «3.8x faster Layer-1 PLE and 2.3x faster MoE router via cuBLAS BF16 (STRATA_PLE_CUBLAS_BF16 / STRATA_ROUTER_CUBLAS_BF16)» (+381/−8, 7 файлов, open) — ядра Qwen4.

**27. PCIe BAR1 / Resizable BAR**
- Механизм: BAR1 — апертура host-доступа к VRAM; без ReBAR на Ampere 256 MiB; ReBAR на 3090 → 32 GiB (репорт); для 3080 20GB размеры NOT FOUND.
- Что уже есть: Strata использует cudaMalloc + cudaMemcpyAsync из pinned-host; хост-маппинга BAR под веса нет (BATCHED_DMA.md — registered host allocations = staging-буферы); «No card writes into another card's memory» (docs/SPLIT_ENGINE.md); P2P не используется.
- Гипотеза: замер лабы 25 GB/s на Gen4 x16 — потолок DMA-копий; размер BAR1 на него не влияет (копии через DMA-движки, INFERENCE); ожидаемый эффект ≈0; риск MMIO/стабильности при 3 GPU не нулевой (кейс 2×5090 WRX90: BAR1 падал обратно до 256 MiB).
- Тест в CT128: не делается; если когда-либо: `nvidia-smi -q | grep -A2 BAR1` + DMA-микробенч BATCHED_DMA до/после.
- HOST: BIOS Above-4G/ReBAR + NVreg_EnableResizableBar=1 — только владелец; но «одобрение тратить не на что».
- Риски: прямое применение большого BAR1 в сообществе — P2P-over-ReBAR-хак (запрещён правилами).
- Откат: выключить в BIOS/драйвере.
- Статус: NOT-APPLICABLE для этого движка.

**28. KV-cache и prefix cache**
- Механизм: int8 KV ≈2x экономии против fp16; paged/prefix caching убирает повторный prefill в диалогах/агентах; KIVI и свежие форматы — со сменой качества (вне области).
- Что уже есть: `--kv int8|q4_0|k8v4|fp16` (лаба: int8), `--kv-streaming` + `--kv-resident 32768`, `--kv-grow` (одна GPU), conversation-cache: `-mib/-slots/-min-tokens/-min-free-mib`, park/restore, `-swap-block-mib`, `-park-gain`, `--conversation-cache-rewind-keep N` (агентские ветки), `--conversation-spill-persist` (SSD-тир), `--prompt-cache-tail/-spread/-every`, STRATA_CACHE_MESSAGE_BOUNDARY (исключён на layer-split). Автосайзинг: 40 % свободной RAM (в CT128 с 200 GiB — очень большой); кейс docs: 2×3080 в 90 GiB: `--memory-limit-mib 101376` → 135 парков, 0 пропусков; при 78000 — пропуски.
- Гипотеза: (1) проверить на C (2-GPU split), что DFlash2/MTP draft реально активен — риск silent-отключения по issue #7893 «Qwen4-35B-A3B on a 2-GPU layer split starts without the MTP draft layer, silently (183 vs 226 tok/s with STRATA_MTP_KEEP=1)» (open, 2026-12-04); (2) `--conversation-cache-rewind-keep` и `-min-tokens` для мультиагентных развилок (reasoning xhigh создаёт «stripped reasoning» — ровно их кейс); (3) `--prompt-cache-tail` для редактируемых веток (A). Квантование KV ниже int8 — закрыто качеством; KVA (STRATA_KVA=1): «lost records and agent loops» при split 24 — не для продакшена.
- Тест в CT128: C: grep startup-лога на «draft»/DFlash2; A/B decode с STRATA_MTP_KEEP=1, если draft молча отсутствует. rewind-keep: реплей реальной агентной сессии (8+ поворотов), метрика «prompt tokens re-read» (/metrics → conversation_cache).
- HOST: не нужен.
- Риски: park/restore не меняют арифметику; spill-persist пишет на диск — учесть место.
- Откат: снять флаги.
- Статус: проверка draft на C — сделана (DFlash2 активен, принятие 89,5–95,7 %; issue #7893 не наш случай); `--kv-grow` и `--kv-prefetch` — измерены 04.12 (ухудшение на длинных окнах / без эффекта: REJECTED); rewind-keep, prompt-cache-tail: PENDING (низкий приоритет — в матрице лабы нет агентных развилок).

**29. Draft-словарь для русского**
- Механизм: draft предлагает токены только из подмножества словаря; верификация по полному словарю → lossless при T=0; ru-подмножество повышает acceptance и сокращает draft-head.
- Что уже есть: фича Strata: `--draft-vocab en|cyrillic|fr|latin` (setup), дефолт с CJK; auto-pick cyrillic/latin по системным языкам — в LXC (локаль C/POSIX) НЕ сработает; `--mtp-draft-vocab FILE`; инструмент terminal/tools/draft_vocab.py. Замер Strata: Russian 180.0 → 227.6 tok/s (+26 %) с cyrillic на RTX PRO 5000; VRAM ~110 MiB освобождается.
- Гипотеза: лаба — на штатном словаре (проверено 05.12: файл `/var/lib/strata-data/dflash2/draft_vocab.bin` байт-в-байт равен `data/draft_vocab.bin` пакета Control 0.1.74, SHA-256 b1e1d3a7…; 106 299 идентификаторов = английский, код и все CJK-письменности: 55 328 иероглифов, кана, хангыль; кириллических 142 из 18 580). Разбор корпусом ответов модели (36 фрагментов рассуждений, 16 432 токена): вне штатного словаря 8,11 % токенов — это кириллические куски русских слов и терминов из промпта («Г», «М», «Ч», «ДД», «чис», «ло», « стоит»), средняя непрерывная цепочка внутри словаря 20,5 токена, полное окно из 8 — у 73 % позиций; то есть верхняя граница принятия черновиков ≈92 % — ровно столько и видно в замерах (957 из 1039). Готовый `draft_vocab_cyrillic.bin` (58 963 идентификаторов, вся кириллица): вне словаря 1,53 %, цепочка 56, полные окна у 87 %; не хватает только слов предметной области (« ACTIVE», «=A», «_transfer», «(zone», « pumps»). Собран лабораторный `draft_vocab_lab.bin` (штатный + вся кириллица + 158 токенов корпуса ответов с покрытием 0,99; 124 779 идентификаторов, 499 116 байт, SHA-256 922a9de3…): вне словаря 0,06 %. Заметное расхождение с ожиданием по названию: видимые ответы качества — JSON/код, рассуждения — по-английски с русскими вставками, поэтому выигрыш должен проявиться на времени рассуждения (xhigh), а не на русском тексте ответа.
- Тест в CT128: шаг 1 — из журнала движка определён активный словарь («106299-token draft head (275.7 MiB)»); шаг 2 — A/B штатный vs `s3-dv-cyr` (готовый кириллический) и vs `s3-dv-lab` (лабораторный), окна 32K + 128K, 3 повтора, затем 5; метрики: decode, принятие черновиков, идентичность ответов, VRAM головы; шаг 3 — на B и C, затем русский matched-сценарий (`matched-ru`) и набор качества.
- HOST: не нужен.
- Риски: «Chinese/Japanese gets almost no drafts» — не важно (ru+code); FR-Spec (#25187, валидирован на Qwen3.8-Flash-Next MTP и DFlash2: LM-head −85 %, end-to-end +4–10 %, acceptance 0,76→0,74; «Ranks do not transfer») — словарь строить под свою нагрузку; скрипты MiaAI (AGPL, vLLM-контекст, ru_en_code_65k: покрытие 31,5 %→99,7 %, +63…77 %) — не запускать, только рецепт. Для лабы: лабораторный словарь построен по ответам набора качества — на нём же он и проверяется, поэтому решающий критерий — окна матрицы (другие промпты) и совпадение ответов.
- Откат: вернуть дефолт.
- Статус: ALREADY-IN-ENGINE как фича; конфигурация — PENDING (скрининг этапа 3, A → B → C).

**30. Power limit и частоты**
- Замер 05.12 (телеметрия прогонов REF-0, S2, S3 на A; скрипт разбора `phase_power.py`): **A упирается в Power Limit 300 Вт и в prefill, и в decode** — флаг SwPowerCap (`0x4`) активен в 93–100 % проб обеих фаз, средняя мощность 282–294 Вт при пределе 300; средняя частота SM по пробам 1600–1650 МГц в prefill и 1850–1900 в decode при максимуме карты 2130 (сами пробы плавают 1425–1995); ядро 60–66 °C при защитной остановке 68 °C (вентилятор 62–70 %). `nvidia-smi` для карты слота 1 (шина 82:00.0): Power Limit 300 Вт, **заводской default 390 Вт**, диапазон 100–480 Вт. Карта работает на 23 % ниже заводского номинала, и предел мощности — главный ограничитель скорости на A.
- B (RTX 3080 20 ГБ, слот 5): 320 Вт = заводской default = максимум (диапазон 100–320); prefill под потолком (299–311 Вт, флаг в ≈95 % проб), decode 270–281 Вт, флаг в 50–95 % проб — запаса по мощности нет, выгода только через энергоэффективность (меньше джоулей на токен). C (пара 3080): prefill 233–292 Вт, decode ≈200 Вт при util 38–47 % — в decode мощность не ограничивает.
- **Сценарий «вверх» (скорость, A).** Ожидание: compute-bound фазы растут с частотой; верхняя оценка по частоте — prefill до +30 % (2130 против ≈1630 МГц под потолком), decode до +13 % (2130 против ≈1880); реальный выигрыш — по замеру, ожидаемо ниже верхней оценки. Ограничение — температура: при 297 Вт и вентиляторе 62–70 % ядро 65,7 °C; при 350–390 Вт нужна более агрессивная кривая вентилятора (штатная допускает 80+ °C; slowdown 95 °C), температура памяти GDDR6X датчиком не экспонируется (N/A). Энергия на 1000 токенов вырастет.
- **Сценарий «вниз» (эффективность, tok/s/W).** decode MoE memory-bound → до «излома» почти не теряет скорости; референсы: 3090 decode 350→32.0, 300→33.0, 275→32.7, 250→31.7 tok/s (пик 0.127 tok/s/W), 200→20.6 (обрыв); club-3090: 290 Вт теряет 5–7 % TPS; Puget: −10–20 % PL сохраняет >95 % throughput. Но для A этот сценарий прямо противоречит скорости (A уже на 300 Вт и упирается в них) — имеет смысл только как режим «тихо/экономно» по выбору владельца.
- Правила: план 03.12 п. 8 — «Не превышать заводские электрические и температурные ограничения. Не повышать Power Limit выше заводского максимума» → подъём до 390 Вт (заводской default) в пределах правила; выше 390 — не предлагать. Предел 70 °C / защита 68 °C остаются. Решение — владельца: это электрическая настройка и действие на HOST.
- Проверено 05.12 02:03: из CT128 `nvidia-smi -pl 300 -i 1` (то же значение, без изменения) → `Insufficient Permissions`; root в контейнере без нужной capability. Текущие 300 / 320 Вт задаёт HOST: после его ребута 04.12 карта показывает 300 Вт при заявленном default 390 — какая настройка это делает, неизвестно (HOST не подключается); в harness это предусловие `LIMIT = {1: 300, 5: 320, 6: 320}`, чужое значение — остановка `POWER_LIMIT`).
- Тест в CT128 (после каждого шага на HOST): матрица окон 32/64/128/253K по 3 повтора + параллельные запросы 2–4; на каждом шаге — prefill/decode, средняя мощность, частота SM, ядро (защита 68 °C), Дж/1000 ток; разбор `phase_power.py` (доля проб под потолком) и `prefill_gap.py` (пауза перед первым токеном).
- HOST (владелец), по шагам с замером после каждого: `nvidia-smi -pl 320 -i <id>` → `-pl 350` → `-pl 390` (id карты на HOST — по шине 00000000:82:00.0); вентилятор на время теста — фиксированные обороты (способ уточняется на HOST: `nvidia-smi` fan control /Coolbits), достаточные для ≤ 68 °C. Откат: `nvidia-smi -pl 300 -i <id>`, вентилятор — авто; после ребута HOST значения вернутся к стартовой настройке.
- Риски: температура выше 68 °C при штатной кривой → защитная остановка; рост нагрева соседних карт при одновременной работе A+C; temperature.gpu вместо junction памяти — принять риск; сторонние undervolt-инструменты не использовать.
- Статус: BLOCKED-HOST-OWNER (оба сценария; изменение PL — на HOST, замеры — в CT128). В GOLDEN-A фиксируется: PL 300 Вт, доля проб под потолком, температура.

**31. Одновременная работа A и C (два инстанса)**
- Механизм: два независимых движка делят CPU-пул (spin-wait воркеры!), пропуск RAM (пул на 84–97 % RAM-bound), PCIe root complex; по 4 слота запросов каждый.
- Что уже есть: конфиг на запуск с `--gpu`/`gpu_roles`, скрытие карт CUDA_VISIBLE_DEVICES + `--layer-split auto`; `--parallel N` (1–64), `--batch/--slots`; `--pool-cores`/`--aux-cpus auto` на инстанс; `--memory-limit-mib`; `--shared-expert-arena` (split-serve — «measured slower than layer split on every workload», не наш путь); llama-swap-роутер (docs/LLAMA_SWAP.md). Прямой замер класса: `--aux-cpus auto` на 2×3080 20GB layer split, два потока: 90.8/90.7 vs 80.8/82.8 tok/s.
- Гипотеза: при дефолтах каждый пул захватит все допустимые ядра → переподписка spin-wait; при разнесении `--pool-cores` (A: ~12 физ. ядер, C: остальные + сиблинги под aux) aggregate ≥2x при умеренном росте latency; RAM-пропуск — главный общий потолок (два пула на 90 % RAM-bound не сложатся линейно): ожидание 1.6–2.2x, per-request latency −10–25 %.
- Тест в CT128: (1) соло-бейзлайны A и C; (2) два инстанса с дефолтами (зафиксировать деградацию); (3) непересекающиеся `--pool-cores` + `--aux-cpus auto`; (4) то же + `--parallel 4`. Метрики: p50/p95 latency, aggregate tok/s, per-GPU POWER.
- HOST: разнесение pool-ядер — в контейнере; изменение cpuset — владельцу (только если тесты покажут голод). Энергометрия по входу — владельцу; внутри контейнера достаточно per-GPU POWER.
- Риски: застревание в RAM-bandwidth (рост CPU-времени на missed expert); 200 GiB на два пин-арена — движок считает сам (STRATA_PIN_GUARD).
- Откат: один инстанс/дефолты (конфиги независимы); разнести порты API.
- Статус: APPLICABLE-TEST-IN-CT128.

---

## 3. HOST-запросы владельцу

1. **iommu=pt на host (из направлений 23, 1–4).** Что: добавить `iommu=pt` в cmdline ядра Proxmox. Ожидаемый результат: pinned-копии 7.7–9.2 GB/s (DMA-FQ) → 12.3 GB/s, «about 30% prompt speed» (DETAILS.md, VERIFIED). Откат: убрать параметр, ребут. Риск: убирает DMA-изоляцию IOMMU (отмечено в security-review P2P-экосистемы); ребут в maintenance-окно. Приоритет: высокий — самый дешёвый host-ход с документированным эффектом.
2. **Power Limit карт (направление 30) — два сценария.** Основание (замер 05.12): на A (RTX 3090, слот 1) и prefill, и decode идут под потолком 300 Вт (флаг power-cap в 95–100 % проб, ядро 60–66 °C), при этом заводской default этой карты — 390 Вт (диапазон 100–480). Из CT128 предел не меняется (`Insufficient Permissions`). **Сценарий «вверх», скорость:** `nvidia-smi -pl 320 -i <id>` → `-pl 350` → `-pl 390` по шагам с замером после каждого (матрица 32/64/128/253K, защита 68 °C), вентилятор — обороты, удерживающие ≤ 68 °C. Ожидаемый результат: до +20 % к prefill и decode на A (верхняя оценка по частоте: 2130 против ≈1630 МГц в prefill и ≈1880 в decode), рост энергии на 1000 токенов. Откат: `nvidia-smi -pl 300 -i <id>`, вентилятор — авто. Риск: температура при штатной кривой вентилятора; соседние карты при A+C. **Сценарий «вниз», экономия:** `-pl` пошагово 320→300→275→250 (B/C от 320 Вт), после каждого шага — та же матрица, кривая tok/s/W. Ожидание: +20–35 % tok/s/W почти без потери скорости на decode, prefill теряет больше. Откат тот же. Риск: низкий; обрыв при 200 Вт (3090: 20.6 tok/s). Приоритет: сценарий «вверх» для A — самый крупный из известных резервов скорости; для B и C (уже на заводском максимуме 320 Вт) доступен только сценарий «вниз».
3. **Hugepages/THP/memlock (направление 24).** Что: host-level THP=always/madvise + резерв 2 MiB (`vm.nr_hugepages`); memlock-лимит контейнера CT128 в конфиге CT. Ожидаемый результат: CPU-пул (7452, 8-канальный DDR4) — потенциал выше контейнерных 0–2 %; полный page-locking арен (строка `pinned … GiB`). Откат: вернуть настройки. Риск: низкий.
4. **Affinity IRQ PCIe root-порта GPU (направление 23).** Что: `/proc/irq/.../smp_affinity` — разнести прерывания GPU подальше от host-потока движка (рекомендация NVIDIA). Ожидаемый результат: меньше конкуренции прерываний с пулом (точных чисел в дайджестах нет). Откат: маска по умолчанию. Риск: низкий.
5. **P2P-пилот (направления 1–4) — только по отдельному решению.** Что (вариант 1, QuixiAI, база = control 620.70.06): установка патченных модулей (`install.sh`, trial-load), включение ReBAR (снять `NVreg_EnableResizableBar=0` и/или BIOS), `iommu=pt`; опционально `NVreg_RegistryDwords="ForceP2P=0x211"` («at your own risk»). Вариант 2/3 (noon-at-cgn + гайд Cinderella-Man): даунгрейд на патченные 615.71.09 + matching userspace/GSP, boot-ресайз BAR1 (geforce-bar1-resize, без прошивки), `RMForceStaticBar1=0`, `iommu=pt`. Ожидаемый результат: для stock Strata layer-split ≈ +0…1,1 % (наш замер и strata.md); +15–19 % промпт / ~+2 % ген — только с NCCL-форком Strata (PR #7380/#7554, не слиты). Откат: `p2p-fallback.sh` / depmod-возврат на stock; переустановка 620.70.06. Риски: зависание снимается только ребутом; тихая порча данных (integrity-тест обязателен до закрепления); полный план тестов — дайджест 01. Рекомендация: не запускать, пока лаба на layer-split.
6. **Не запрашивать (обоснованный отказ):** смена 620.70.06→620.70.10 («Fixed Issues: None in this release»); ReBAR/BAR1-ресайз standalone (эффект ≈0 для Strata, MMIO-риск); isolcpus (потоки и так пинятся); gpu-unlock/KohakUnlock/nvdriver (UNSAFE/незрелые); cpuset CT128 — рассматривать только после тестов п.31 (два инстанса).

---

## 4. Приоритет очереди A/B в CT128 (дешёвые и вероятные — первыми)

Очередь с учётом замеров лаборатории на 05.12 (статусы по каждой строке обновляются по мере прогонов; идентификаторы — варианты таблицы `harness/variants/stage3-variants.json`, драйвер `stage3_run.sh`):

1. **Словарь черновика (напр. 29):** `s3-dv-cyr`, `s3-dv-lab` на A (32K + 128K, 3 повтора), затем B и C. Причина: 8,1 % токенов рассуждений вне штатного словаря; смена одного аргумента, без риска для качества (проверка идентичности ответов обязательна).
2. **Режим peer с резервом 4096 МиБ (напр. 18):** `s3-peer-r4096` на C (32K + 128K + 253K, 3 повтора); при выигрыше — `s3-peer-sig`. Причина: 04.12 decode +13…+16 % к разбиению слоёв, но промпт на одной карте из-за не поместившихся буферов.
3. **STRATA_L3_PF=1 (напр. 26):** `s3-l3pf` на A, затем B. Причина: док-замер +5,8 / +6,0 % на 3090 с этой же моделью; выход не меняется.
4. **STRATA_DOT_X4 по умолчанию (из окружения REF-0):** `s3-dotx4-def` на A. Причина: переменная унаследована от старой сборки, с 0.2.23 умолчание изменилось.
5. **STRATA_KQ256=1 (напр. 25):** `s3-kq256` на A + quality-гейт. Причина: последний неоткрытый ISA-переключатель; при < шума закрыть.
6. **Подтверждение кандидатов скрининга 04.12 (5 повторов × 4 окна):** `s3-vram-1024`, `s3-conf-095` на A; на B — `s3-vram-1024`; после — объединённый профиль (`factors: auto`).
7. **Конфигурация C, разбиение слоёв:** `s3-chunk16k` (кусок промпта 16K), `s3-aux-auto` (для параллельных запросов); `s3-dv-lab` на C.
8. **Два инстанса A+C с непересекающимися --pool-cores (напр. 31)** — этап 5, после одиночных профилей.
9. **--gpu-stages: доля mixer/attention (напр. 12, read-only)** — закрыть тему attention-оптимизаций.
10. **STRATA_DMA_BATCH=1 + --pcie-mode dma (напр. 24)** — микротест на cold-промпте 32K; доки говорят ≈0.
11. **Learned expert profile (напр. 26)** — после L3_PF.
12. **--conversation-cache-rewind-keep / --prompt-cache-tail (напр. 28)** — низкий приоритет.
13. **Lucebox same-quant A/B (напр. 22)** — низкий приоритет.
14. **Тулчейн: версия CUDA и флаги сборки (п. 6 программы: «сравнить, где обосновано»)** — после GOLDEN, как вариант против неё. Текущий рецепт S3 зафиксирован по CMakeCache сборки: CUDA 13.0.88 (`/usr/local/cuda`, libcudart и libcublas 13), `CMAKE_BUILD_TYPE=Release` (`-O3 -DNDEBUG` для C/C++, для nvcc — её флаги по умолчанию), `CMAKE_CUDA_ARCHITECTURES=86-real;86-virtual` (SASS sm_86 + PTX), 17 переключателей скорости sm86 включены по умолчанию. Кандидаты: сборка S3 с CUDA 12.x (пакеты nvidia-cuda-nvcc / cublas cu12 в отдельном окружении внутри CT128, без замены системных библиотек; драйвер 620 обратно совместим) и `--use_fast_math` (меняет точность — обязателен полный набор качества). Обоснование очерёдности: на A движок в обеих фазах упирается в потолок 300 Вт, а не в вычисления (README этапа 2, 9.6), поэтому выигрыш компилятора ограничен энергоэффективностью и по порядку ниже разброса между прогонами; новая сборка требует полного цикла проверки (матрица + качество) — тот же формат, что у любого направления.

Первоначальная очередь по дайджестам (сохранена для истории; пункты 1 и 5 выполнены — см. статусы направлений 28 и 19):

1. **Проверка draft на C (#7893, напр. 28):** grep startup-лога на DFlash2/MTP; при молчаливом отсутствии — STRATA_MTP_KEEP=1. Причина: нулевая стоимость, защищает корректность всех остальных замеров на C.
2. **STRATA_L3_PF=1 на A (напр. 26):** A/B на mixed-нагрузке. Причина: док-замер +5,8/+6,0 % ровно на 3090+UD-Q4_K_XL; output не меняется; тест бесплатный.
3. **--aux-cpus auto (напр. 23):** A/B на C (и A). Причина: задокументировано +12 % на two-streams на идентичном классе (2×3080 20GB layer split); «moves threads only».
4. **--draft-vocab cyrillic на A (напр. 29):** A/B на русскоязычном наборе. Причина: самый дешёвый крупный выигрыш (+26 % Russian на референсе; lossless по построению).
5. **Sweep --draft-conf / --spec-min-p / --draft-cap (напр. 19):** conf 0.80/0.85/0.90 + сверка effective argv (golden требует). Причина: бесплатно, закрывает гипотезу «был ли --draft-cap 16 потерян».
6. **Capture-проверка и цена lookup-графов (напр. 15):** --gpu-only-full + --stage-timing; затем drop-one из --lookup-sizes. Причина: verify + возможный выигрыш hit-rate (каждое окно = −20–35 MiB эксперт-кэша).
7. **Peer-env на C (напр. 18, PR #7310):** STRATA_PEER_DIRECT_SIGNAL=1 + STRATA_PEER_AUTONOMOUS=1 (+`--peer-asymmetric-tune`), контроль `pinned … GiB`. Причина: единственный новый адресный механизм в v0.2.26; ровно кейс асимметрии без P2P; откат = снять env.
8. **Learned expert profile (напр. 26):** make_profile.py из 20–50 промптов лабы, A/B hit-rate/decode. Причина: рост hit-rate выше 71 %; встроенный tool.
9. **STRATA_KQ256=1 (напр. 25):** decode A/B + sanity STRATA_SM86_PERF=0. Причина: последний неоткрытый ISA-переключатель; при < шума закрыть навсегда.
10. **STRATA_DISJOINT_ADAPT=1 на C (напр. 26):** только при активном helper-кэше. Причина: исторические +15,5 % на 2×3080 20GB; инертен без helper-режима.
11. **--conversation-cache-rewind-keep / --prompt-cache-tail (напр. 28):** реплей агентной сессии, метрика re-read токенов. Причина: ровно кейс reasoning-развилок лабы; риска качества нет.
12. **STRATA_DMA_BATCH=1 + --pcie-mode dma (напр. 24):** микротест на cold-промпте 32K. Причина: доки говорят ≈0 (−1,3 % total) — дёшево закрыть вопрос навсегда.
13. **Два инстанса A+C с непересекающимися --pool-cores + --parallel 4 (напр. 31).** Причина: ожидание aggregate 1.6–2.2x; дороже по времени, идти после одиночных оптимизаций.
14. **Lucebox same-quant A/B (напр. 22):** docker :cuda12, UD-Q4_K_XL, 32K/128K/256K. Причина: проверка PFlash/KVFlash-идей; низкий приоритет — заявленные 84.8 tok/s ниже наших 110–115.
15. **--gpu-stages: доля mixer/attention (напр. 12, read-only).** Причина: бесплатно закрывает тему «attention-оптимизации» окончательно.

---

## 5. Пробелы (NOT FOUND / «не видна на странице» / не проверено)

- **«SM8x Bench»** — NOT FOUND как проект (напр. 11); вероятно, имелся в виду класс SM86-оптимизаций.
- **ReBAR/BAR1 размеры RTX 3080 20 GB** — NOT FOUND (TechPowerUp закрыт bot-check; публичные данные только 3090/5090/PRO) (напр. 27).
- **PDEP в Strata** — NOT FOUND (grep docs/исходников) (напр. 25).
- **STRATA_PORTABLE / STRATA_ISA_FLOOR / STRATA_QUANT_AVX2_EXTRA** — NOT FOUND в docs v0.2.26 (напр. 25). Уточнение 05.12: первые два — переключатели CMake сборки (CMakeCache: `STRATA_PORTABLE:BOOL=ON`, `STRATA_ISA_FLOOR:STRING=` пусто; при сборке обнаружено `STRATA_HAVE_AVXVNNI_INTRINSICS=1`), их смысл в документации не описан — читать в исходниках `engine/CMakeLists.txt` перед любым A/B флагов.
- **Документированный «replicas»** (несколько инстансов в одном сервере) — упомянут только как несовместимость в SPLIT_SERVE.md (напр. 31).
- **Прямой бенчмарк «BAR1 не влияет на cudaMemcpy»** — не найден; вывод INFERENCE из механизма DMA (напр. 27).
- **llama.cpp-поддержка Qwen3.8 Flash Next (MoE PLE/QSA/GDN)** — NOT FOUND (есть сборки для плотной 27B и Qwen4-35B) (напр. 17).
- **DSpark-чекпойнт для Flash Next** — NOT FOUND (напр. 19).
- **Последняя версия flash-attention** — «не видна/не зафиксирована на странице» (напр. 12).
- **NInfer: дата последнего релиза и тип лицензии** — не видны на странице (напр. 20).
- **Infernix: номер релиза** — не показан на странице (напр. 21).
- **Lucebox: релиз-тег** — не показан на странице (напр. 22).
- **Marlin: дата последнего коммита** — страница не показывает (напр. 14).
- **nvdriver: GSP-эквивалентность и CUDA 13 parity** — не заявлены; «Most GPU families are targets only» (напр. 9).
- **620.73.04** — статус ветки (beta/new-feature) не подтверждён; не рассматривать без проверки (напр. 10).
- **Strata PR #7380/#7554** (NCCL-форк для P2P-выгоды) — «неслитые» на момент strata.md; статус на 2026-12-05 не проверялся — добрать при P2P-решении (напр. 1–3).
- **Strata issue #4935** — бенчмарк aikitoria-патча без A/B P2P on/off — доказательной базы нет (напр. 4).
- **PR #6249** — автором «Not run»: сборка tip с новым engine/-layout, byte-for-byte сравнение текста, другие карты/паки (карточка 24).
- **LXC в DC release notes драйвера** — не упоминается (поддержка через container-toolkit — INFERENCE) (напр. 10).

---

## 6. План исполнения этапа 4 (записан 05.12 15:25 MSK, до прогона пакета)

Правила те же (issue #3, правила владельца 05.12 04:44): одно изменение за раз, скрининг 3 тёплых повторов, существенный выигрыш — от 3 % и выше шума контроля того же дня, три гипотезы подряд без эффекта — направление закрыто; второстепенный вопрос — не более 60 минут. Всё, что требует HOST, — BLOCKED до отдельного согласования владельца (раздел 3). Движок — S3, профили GOLDEN: A = `s3-ctrl`, B = C = `s3-vram-1024`. От таблицы статусов раздела 1 этот раздел отличается датой: ниже — состояние после этапа 3.

### 6.1. Что измеряется в CT128 — пакет `stage4-20261205a`

Таблица — `benchmarks/results/2026/ct128-20261203/harness/variants/stage4-variants.json`; драйвер этапа 3 (`stage3_launch.sh` с `TABLE=stage4-variants.json`), часть `matrix`, `--cold-cache=warm`. Контроль — GOLDEN того же дня (5 повторов на окно; для A — `golden-20261205a4`, для B и C — свои прогоны).

| Запись | Напр. | Правка к профилю GOLDEN | Окна × повторы | Ожидание | Лимит |
|---|---|---|---|---|---:|
| `3090:s4-dma` | 24 | `--pcie-mode dma` + `STRATA_DMA_BATCH=1` | 32K × 3 | по документации Strata −1,3 % итога (отправок −82,7 %); закрывает направление измерением | 15 мин |
| `3090:s4-kq256` | 25 | `STRATA_KQ256=1` | 32K × 3 | пул на 84–97 % упирается в RAM — в пределах шума; при выигрыше обязателен набор качества (меняет порядок float-операций) | 15 мин |
| `3080s5:s4-vram-512` | 26 | `--vram-reserve-mib 512` | 32/64/128/253K × 3 | продолжение резерва 1024 (+6…+13 % decode на B); риск — отказ по VRAM на 253K, тогда запись отмечена как сбой | 40 мин |
| `pair:s4-vram-512` | 26 | `--vram-reserve-mib 512` | 32/64/128/253K × 3 | то же для C (у 1024: +2…+6 %) | 40 мин |

```
TABLE=stage4-variants.json bash $S/stage3_launch.sh stage4-20261205a "--parts=matrix --cold-cache=warm" \
  3090:s4-dma:3:32k 3090:s4-kq256:3:32k 3080s5:s4-vram-512:3:32k,64k,128k,253k pair:s4-vram-512:3:32k,64k,128k,253k
```

Кандидат (≥ 3 % выше шума во всех окнах) — 5 повторов и набор качества; победитель входит в FINAL-B / FINAL-C, иначе FINAL совпадает с GOLDEN. Разброс одной конфигурации на A (GOLDEN-A, раздел 8): prefill и время до первого токена 0,6–2,5 %, decode 4,3–5,2 %, время запроса 1,0–7,2 % — вариант засчитывается только вне этого разброса относительно однодневного контроля. Имена флагов и переменных сверены с текстом движка S3 (поиск по файлу, без запуска): `--pcie-mode dma / direct`, `STRATA_DMA_BATCH`, `STRATA_KQ256`, `--vram-reserve-mib`, `STRATA_SM86_PERF` — все есть.

### 6.2. Направление 31 — A и C одновременно (этап 5, один ограниченный опыт)

`harness/run_dual.py` (163 теста harness OK): два независимых сервера Control — A на своей карте и C на паре, непересекающиеся половины пула ядер (9 + 9), общая арена экспертов (`--shared-expert-arena`, файл в /dev/shm: одному инстансу нужно ≈93 ГиБ приватной памяти, из них арена 71,7 ГиБ — строка журнала движка «loaded 71.73 GiB»; двум без общей арены нужно ≈240 ГиБ при 200 ГиБ у контейнера). Каждый юнит — под `MemoryMax` (72G, автор файла арены 120G) и `MemorySwapMax=0`: не разделивший арену инстанс убивается в своём юните. Этапы: `solo-3090`, `solo-pair`, `dual` — одни и те же фикстуры окна, пакеты стартуют одновременно; ответы dual сверяются с соло. Защита harness общая на оба инстанса (68 °C, Power Limit, чужой процесс, RAM < 24 ГиБ), пакет дольше 900 с — останов.

Порядок (исправлен 05.12 16:30 по разбору GOLDEN-A): (1) смоук `--parallel=1 --batches=1 --case=32k` — не более 30 минут; останов при любой защитной остановке, ошибке сервера или anon > 60 ГиБ у инстанса (арена не разделилась); (2) если смоук чист — замер `--parallel=1 --batches=3` (три пары одновременных запросов, ещё ≈25 минут). **Часть «2 и 4 запроса на инстанс» снята:** с профилем GOLDEN (`--lookup-max-t 16 --lookup-sizes 7,8,12,16`) пакетный режим аварийно завершает движок — `verify: window size out of range` при окне lookup из 12 / 16 строк (GOLDEN-A: 10 аварий на 24 пакета, 42 ошибки запроса из 72), а прошедшие без аварии пакеты дают суммарно 46 ток/с против 125 у одного запроса ([GOLDEN-A, раздел 7](../../benchmarks/results/2026/ct128-20261203/golden-20261205a4/README-RU.md); то же записано в baseline 01.12). Это документированное N/A по плану (раздел 4: «если не помещается — documented N/A и безопасное прекращение»); вариант «lookup 8 в пакетном режиме» — в списке будущих исследований (6.4). Перед опытом — архив состояния Control (`/opt/strata-0221`: `.config`, `.local/state`, `.local/share/strata/Strata-data`): два сервера делят один HOME; после — сверка и восстановление. Альтернативы распределения: A + B (карта слота 6 простаивает) — только если в dual инстанс C окажется много медленнее соло.

### 6.3. Состояние 31 направления после этапа 3 (05.12 15:25)

| № | Состояние | Основание |
|---|---|---|
| 1–4 | BLOCKED-HOST-OWNER | план для владельца — раздел 3, п. 5; из CT128 не исполняется |
| 5, 6 | NOT-APPLICABLE | CachyOS/Arch-only; движок не использует NCCL / Vulkan-импорт |
| 7, 8 | NOT-APPLICABLE (запрещено правилами) | вмешательство в firmware; для FP16-аккумуляции ≈0 |
| 9 | NOT-APPLICABLE сейчас | bring-up GA102 ≈75 %, заявлен V100 |
| 10 | NOT-APPLICABLE | 620.70.10: «Fixed Issues: None in this release»; смена драйвера на HOST — всё равно BLOCKED |
| 11 | NOT-APPLICABLE | смена кванта запрещена; verify перекрыт стримингом экспертов |
| 12 | NOT-APPLICABLE | точки интеграции нет, нужен отказ от int8 KV. Диагностика `--gpu-stages` (по справке движка: «захватывает слой тремя графами, печатает таблицу и выходит») — не выполнялась: отдельный запуск в обход harness, в список будущих исследований |
| 13 | NOT-APPLICABLE | движок FlashInfer не использует |
| 14 | NOT-APPLICABLE | GGUF-кванты не поддержаны ни Marlin, ни Humming |
| 15 | ALREADY-IN-ENGINE | журнал движка GOLDEN-A: окна верификации 1–8, 12, 16 захвачены CUDA-графами («captured»), «token graph hit path: 4925 resident experts»; контроль `--no-capture` не нужен. Убрать окно 7: освобождает ≈30 МиБ ≈ 10 слотов из 4925 (< 0,3 %) — арифметически ниже шума, в будущие исследования |
| 16, 17 | NOT-APPLICABLE | layer-split обменивается раз в окно; TP в Strata нет, llama.cpp модель не поддерживает |
| 18 | REJECTED | этап 3: `s3-peer-r4096` — decode +9…+15 %, но prefill −34…−44 % и запрос дольше на 19…62 %; при 4 запросах −20 % и ошибка сервера «verify: window size out of range» |
| 19 | ALREADY-IN-ENGINE; конфигурация REJECTED | `s3-conf-095` на A — проигрыш (пакет b); окна lookup 12 и 16 — в S3 с этапа 2 |
| 20, 21 | NOT-APPLICABLE | другой формат или квант; Infernix — только RTX 50 |
| 22 | NOT-APPLICABLE | в CT128 нет среды контейнеров (docker, podman, nerdctl, ctr — проверено 05.12 чтением); заявленные 84,8 ток/с ниже измеренных на стенде |
| 23 | A — REJECTED; HOST — BLOCKED | `--aux-cpus auto` без эффекта (04.12); на C не запускался — в будущие исследования; `iommu=pt`, affinity IRQ — владелец |
| 24 | ALREADY-IN-ENGINE + измерение `s4-dma` (пакет) | hugepages / THP / memlock — BLOCKED (раздел 3, п. 3) |
| 25 | ALREADY-IN-ENGINE + измерение `s4-kq256` (пакет) | журнал движка: «sm_86 (Ampere): 17 exact speed switches on by default»; контроль `STRATA_SM86_PERF=0` не нужен — активность дефолтов видна в журнале |
| 26 | частично REJECTED; `s4-vram-512` (пакет) | `STRATA_L3_PF=1` на A — проигрыш −6…−15 % (отнимает ядра у промпта и decode); резерв 1024 — PASS на B и C; learned profile — в будущие исследования (адаптивный ярус и так подстраивается за первые запросы, медиана тёплых повторов его не видит); DISJOINT — без helper-кэша инертен |
| 27 | NOT-APPLICABLE | копии идут через DMA-движки, не через BAR |
| 28 | REJECTED / NOT-APPLICABLE | `--kv-grow`, `--kv-prefetch` — ухудшение / без эффекта (04.12); драфтер на C активен (проверено); rewind-keep и prompt-cache-tail — в матрице нет развилок и правок промпта, измерять не на чем |
| 29 | REJECTED (конфигурация) | `s3-dv-lab`: на A — проигрыш, на B — нейтрально; `s3-dv-cyr` и C — в будущие исследования |
| 30 | BLOCKED-HOST-OWNER | из CT128 `Insufficient Permissions`; план — раздел 3, п. 2 |
| 31 | этап 5: один ограниченный опыт `run_dual.py` — два инстанса по одному запросу; 2 и 4 запроса на инстанс — documented N/A (GOLDEN-A, раздел 7) | см. 6.2 |

Тулчейн (пункт 14 очереди): **не выполняется**. Сборка S3 с `--use_fast_math` или CUDA 12.x требует полного цикла проверки (матрица + качество, ≈3 часа на режим), а выигрыш по порядку ниже разброса между прогонами: на A движок в обеих фазах упирается в потолок 300 Вт, на B — в 320 Вт, на C в decode мощность не ограничивает, но загрузка GPU 38–47 % (простой в обмене между картами, а не вычисления). В список будущих исследований.

### 6.4. Список будущих исследований (не выполнять в основной программе)

- Словарь черновика: `s3-dv-cyr` (готовый кириллический), `s3-dv-lab` на C (напр. 29).
- Порог черновика: `s3-conf-075` на A, `s3-conf-095` на B и C (напр. 19).
- Режим peer с сигнальными флагами PR #7310: `s3-peer-sig` (напр. 18) — только вместе с решением проблемы промпта на одной карте.
- Конфигурация C: `s3-chunk16k` (кусок промпта 16K), `s3-aux-auto` для параллельных запросов (напр. 23); на B — `s3-l3pf`, `s3-dotx4-def`.
- `--gpu-stages` / `--stage-timing`: доля mixer / ffn / post на реальном графе — чтобы закрыть тему attention-ядер числом (напр. 11–13).
- CUDA Graphs: цена окна lookup 7 (напр. 15); learned expert profile (напр. 26); `--conversation-cache-rewind-keep`, `--prompt-cache-tail` на агентной нагрузке (напр. 28).
- Тулчейн: сборка с `--use_fast_math` и с CUDA 12.x против GOLDEN.
- Lucebox: сравнение на одном кванте — нужна среда контейнеров или собственная сборка (напр. 22).
- Аллокатор движка против остановок перед первым токеном (jemalloc / mimalloc, `MALLOC_TOP_PAD_` без явного trim); upstream-отчёт об ошибке «verify: window size out of range»: в режиме peer при 4 запросах (пакет e) и в пакетном режиме с явным `--lookup-max-t 16` (GOLDEN-A: 10 аварий на 24 пакета — верификатору `--batch` нужен запрет или отсечение окон длиннее его предела). Пакетный режим с `--lookup-max-t 8 --lookup-sizes 7,8` как отдельный профиль параллельности (01.12: пакет двух запросов дольше — 43,34 с против 34,54 с) — только если понадобится многозапросный режим на одном инстансе.
- **«DAK: Direct-Access-Enabled GPU Memory Offloading»** — точный arXiv-номер не проверен; в дайджест не включён как факт (EXTRA 03).
