# REF-0 — восстановленная проверенная сборка Strata (этап 1 программы GOLDEN BASELINE)

Дата: 04.12.2026, 22:10 MSK. Назначение: зафиксировать, из чего собрана контрольная сборка лаборатории (REF-0), что из
прежних наработок принято и что отклонено по измерениям, и чего в архивах нет. Программа:
[2026-12-04-gpu-lab-golden-baseline.md](../../docs/plans/2026-12-04-gpu-lab-golden-baseline.md), этап 1.

## 1. Итог

- **REF-0 найден целиком и сверен по хешам.** Исходник upstream `Niko1221/Strata` v0.2.23 (commit
  `4560d03793482ef367294cfbd86a4df8d5679e72`), четыре локальных патча, двоичный файл
  `b8f63e4dabc4b7e9266cbfb09d9f744da10722f636c03b4fdde8cbd8f059d2f2`, Control 0.1.70, эффективная команда и окружение —
  всё совпадает с [квалификацией 30.11](../../benchmarks/results/2026/ct128-20261201/baseline/REPORT-RU.md). Контрольный
  harness 04.12 (`run_matrix.py`) запускает именно этот файл и эту конфигурацию.
- **В upstream v0.2.26 (commit `119f81f2eff98c9a4516fe563c90cb51ff9fd9f3`) нет ни одного из четырёх патчей.** Все четыре
  применяются к его исходникам без конфликтов (`git apply --check`, 04.12 21:55).
- **Индивидуальный вклад патчей никогда не изолировался** (прямо сказано в отчёте 30.11) — проверяется на этапе 2.
- **CT130 (production): конфигурация движка в архивах и в истории GitHub отсутствует — UNKNOWN.** Нужен read-only экспорт
  от владельца (раздел 5). Этап 2 опирается на REF-0 — самую полную подтверждённую лабораторную сборку.
- **Всё остальное из лаборатории 30.11–02.12 отклонено по измерениям** (раздел 4.2) — повторять не нужно.

## 2. Состав REF-0

### 2.1 Источник и сборка

На CT128: `/var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/` — `source/` (git-checkout commit
`4560d03` с четырьмя патчами в виде незакоммиченных правок в 8 файлах, то есть ровно `combined.diff`), `build/strata`,
`patches.sha256`, `binary.sha256`, `build.log`, `configure.log`, `ldd.txt`. Манифесты квалификации — рядом, в
`qwen-256k/final-qualified-20261130/` (`SHA256SUMS`, `config-tested.json`, `effective-engine-command.txt`,
`build-script-original.sh`, `CMakeCache.txt`, `platform.txt`, `ldd.txt`, `verification.log`).

Сборка (дословно из `build-script-original.sh`, пользователь `strata`, `CPUQuota=800%`, `Nice=5`):

```bash
cmake -S "$P/source/engine" -B "$P/build" -G Ninja -DCMAKE_BUILD_TYPE=Release \
  '-DCMAKE_CUDA_ARCHITECTURES=86-real;86-virtual' -DCMAKE_CUDA_COMPILER=/usr/local/cuda/bin/nvcc \
  -DCMAKE_CUDA_FLAGS_RELEASE:STRING= -DSTRATA_ENABLE_CUDA=ON -DSTRATA_GEOMETRY=flash_next -DSTRATA_PORTABLE=ON \
  -DSTRATA_NATIVE_EXPERTS=ON -DSTRATA_OWN_CPU_QUANT=ON -DSTRATA_BUILD_INKLING=OFF -DSTRATA_BUILD_INKLING2=OFF \
  -DSTRATA_BUILD_HY4=OFF -DSTRATA_BUILD_SPLIT=OFF -DSTRATA_BUILD_TESTS=OFF
cmake --build "$P/build" --target strata -j 8
```

Из `CMakeCache.txt`: C++ `-O3 -DNDEBUG`, флаги CUDA для Release пустые, архитектура `86-real;86-virtual`, включены по
умолчанию `STRATA_AMD_COMMUNITY_TUNING`, `STRATA_Q6K_EXPERTS`; `STRATA_WINDOW_MAX_T=auto`, `STRATA_ISA_FLOOR` пуст
(portable-диспетчеризация), `STRATA_QUANT_AVX2_EXTRA` пуст. Полная сборка — 138 объектов за 5 минут (14:40:59–14:45:54).

### 2.2 Патчи

Файлы — [patches/qualified](../../benchmarks/results/2026/ct128-20261201/patches/qualified/) (хранятся побайтно,
`.gitattributes`: `*.patch` и `*.diff` без преобразования концов строк). Хеши совпали в трёх местах: рабочее дерево
REF-0 на CT128, публичный экспорт 01.12 (`export-manifest.json`) и архив в репозитории
(`ct128-20261130-20261201-evidence.tar.xz`, SHA-256 `0956ac83…`).

| Файл | SHA-256 | Что делает | Активен в REF-0? | Статус в upstream (04.12) |
|---|---|---|---|---|
| `staging.patch` (P1-sm86) | `64a220cf…a9465c` | `Verifier::kStagingBlobs` — число VRAM-слотов staging-области PCIe-потока экспертов — из `constexpr 16` в величину времени исполнения: env `STRATA_STAGING_BLOBS` (по умолчанию 16, зажим 4…64) | Собран, **выключен**: переменная в `config-tested.json` не задана — поведение как без патча | Локальный; такой настройки upstream нет |
| `foresight-retry.patch` (P2-sm86) | `0656cd52…d23f3f` | `foresight_swap_from_env`: если один `cudaMalloc` при инициализации свопа не удался (эластичный кэш выше потолка), до 6 повторов с паузой 750 мс × номер и уменьшением слотов вдвое после третьего. Успех с первой попытки = прежнее поведение | Только при нехватке VRAM при старте; в обычном запуске не срабатывает | Локальный. Косметический дефект: сообщение «retry … after:» печатает пустую причину (`err.clear()` стоит перед печатью) |
| `equal-tail.patch` (PR #6249) | `b70ad498…cef6c2` | Opt-in `STRATA_PREFILL_EQUAL_TAIL=N`: короткий последний чанк промпта не уступает место второму потоковому проходу | Собран, **выключен**: opt-in, переменная не задана | [PR #6249](https://github.com/Niko1221/Strata/pull/6249) открыт, не слит |
| `pr7015.diff` (PR #7015) | `155a184d…c9412` | `Dflash2Drafter::draft_rows`: при `--lookup-max-t > 8` строки окна до последней идут в контекст черновика, раунд выполняется для последней; устраняет обрыв запроса «draft rows out of range» | **Активен**: в конфигурации `--lookup-max-t 16 --lookup-sizes 7,8,12,16` | [PR #7015](https://github.com/Niko1221/Strata/pull/7015) закрыт 30.11.2026 без слияния; [issue #6339](https://github.com/Niko1221/Strata/issues/6339) открыт — дефект upstream не исправлен |
| `combined.diff` | `7fa4aee6…cc2a7` | Итоговый `git diff` восьми файлов рабочего дерева REF-0 | | |

Полные хеши — в [`patches/qualified/SHA256SUMS`](../../benchmarks/results/2026/ct128-20261201/patches/qualified/SHA256SUMS).

Следствие по исходнику: из четырёх патчей при запуске REF-0 работает только `pr7015` (и только когда окно поиска длиннее
8 строк). Остальные три либо выключены по умолчанию, либо лежат на пути ошибки. Это предмет проверки измерением на этапе 2.

### 2.3 Двоичный файл и Control

- `…/rebase-0223/port-legacy/build/strata`: 82 677 136 байт, 30.11 14:45, SHA-256 `b8f63e4d…` (сверен 04.12 21:49).
- Динамические библиотеки: `libcudart.so.13`, `libcublas.so.13`, `libcublasLt.so.13` из `/usr/local/cuda-13.0`
  (V13.0.88), системные `libstdc++`, `libc`. Отсутствующих нет.
- Control: `strata-control-0.1.70-linux-x86_64` в `/var/lib/strata-data/ct128-lab-20261130/engines/`.
- Прежняя резервная сборка (rollback): `/opt/strata-ab-lookup7015-92vv1b8g/strata`, SHA-256 `1f1267b0…`, Control 0.1.67 —
  только для истории, со старым Control.

### 2.4 Платформа и зависимости

| Компонент | Версия |
|---|---|
| CUDA toolkit / nvcc | 13.0, V13.0.88 (`/usr/local/cuda-13.0`; 13.5 установлена, не использовалась) |
| Компилятор C++ | g++ 13.3.0 (Ubuntu 13.3.0-6ubuntu2~24.04.1) |
| CMake / Ninja | 3.28.3 / 1.11.1 |
| Драйвер NVIDIA | 620.70.06 |
| GPU при квалификации | RTX 3090 24 576 МиБ, PL 300 В (штатный предел 390 В), PCIe gen4 x16 |
| CPU | AMD EPYC 7452, cpuset контейнера `0,4,18-20,22,36,42-44,46-50,52-53,56,58-63` |
| Модель | Qwen3.8 Flash Next UD-Q4_K_XL (pack `unsloth-ud-q4_k_xl-ablm06`), черновик DFlash2 Q4_0, `draft_vocab.bin` |

## 3. Эффективная конфигурация запуска

Полная команда — [effective-argv-template.txt](../../benchmarks/results/2026/ct128-20261201/baseline/effective-argv-template.txt)
(пути заменены на `<STRATA_DATA>` / `<MODELS>`); исходник на CT128 — `final-qualified-20261130/effective-engine-command.txt`
(SHA-256 исходника `26c51f9d…`). Фактические `args`, `env`, `user_args` — [config-template.json](../../benchmarks/results/2026/ct128-20261201/baseline/config-template.json).

| Группа | Эффективные значения |
|---|---|
| Контекст и K/V | `--max-context 262144 --kv int8 --kv-resident 32768 --vram-elastic --ple-io ram` |
| Кэш экспертов и резерв | `--expert-cache auto --vram-reserve-mib 2048 --expert-profile <…>/expert-profile.bin` |
| Prefill | `--prefill auto` (чанк 32768) |
| Черновик | `--draft dflash2 --draft-model <…dflash2.strata1.q4_0-selq4.pack> --draft-fallback none --mtp-draft-vocab <…>/draft_vocab.bin --spec 8 --draft-conf 0.85 --lookup-max-t 16 --lookup-sizes 7,8,12,16` |
| CPU-пул | `--pool-cores 4,18,19,20,22,42,43,44,46,47,49,53,56,58,59,60,61,62 --pool-workers 18 --pool-tasks 0 --aux-cpus 63` |
| Кэш диалога, прочее | `--conversation-cache-slots 12 --conversation-cache-mib 16384 --conversation-cache-min-tokens 1024 --vision`; Control: `parallel 1`, `no_key true`, порт 18081 |
| Окружение движка | `STRATA_HC_Q8=1`, `STRATA_ROUTE_TAIL_SKIP=0`, `STRATA_SELECT_TWO_PASS=1`, `STRATA_PREFILL_ROUTED_STREAM=1`, `STRATA_ADAPT_FETCH=2`, `STRATA_READ_AHEAD=8`, `STRATA_ROUTE_RESIDENT=0`, `STRATA_NO_ARENA_THP=1`, `STRATA_PREFILL_ROUTED_STREAM_DEPTH=32`, `STRATA_DOT_X4=0`, `STRATA_PREFILL_WARM=0`, `STRATA_POOL_CORES=<список пула>` |

Расхождение «в JSON — но не передано»: `--draft-cap 16` есть в `args` и в `user_args` конфигурации, но Control его
движку не передаёт (в эффективной команде его нет). Действует окно `--spec 8`.

## 4. Прежние наработки: принято и отклонено

Первичные записи — [lab-journals](../../benchmarks/results/2026/ct128-20261201/lab-journals/README.md): рабочие журналы
CT128 за 30.11, 01.12 и 02.12 (перенесены с CT128 04.12, хеши сверены) и четыре `resume-*.json`, не вошедших в публичный
архив. Сводки — [журнал 01.12](../../journal/2026/2026-12-01-ct128-gpu-lab.md), [журнал 02.12](../../journal/2026/2026-12-02-ct128-gpu-lab.md).

### 4.1 Что вошло в REF-0 и на основании чего (журнал 30.11)

| Решение | Основание |
|---|---|
| `STRATA_DOT_X4=0` | без X4=0 качество 229K на сборке 0.1.70 не проходило (неверные ID архивных записей; у rebase-aff18 — пропущенный «alarm182»); с X4=0 оба теста пройдены, decode +8,3 % при потере prefill < 2 % |
| `--lookup-max-t 16` вместо 8 | Lookup8: prefill 2439,6 / decode 73,4 против 2464,8 / 74,5 — оставлен 16 |
| `--kv-resident 32768` | 20480 и 65536 не лучше на новом движке; подтверждено 04.12: пункты 9–10 скрининга — без эффекта |
| 18 воркеров с закреплением | affinity-18: prefill 2461,5 / decode 83,8 против 74,5; port-aff18 — единственный кандидат, прошедший 260K (decode 114,0) и 229K (98,8) |
| `--pool-tasks 0`, aux на CPU 63 | экран decode-pool-tasks (победитель 0); перенос auxiliary отклонён (21:36) |
| Чанк prefill 32768 (auto), `HC_REGION` выкл. | чанк 40960 с заимствованием слотов — без прироста скорости; chunk16 — prefill 2360,8 / decode 78,3 (хуже prefill) |
| `parallel 1` | parallel 2: −20,4 % по времени (43,3 против 34,5 с), затем −24 % по агрегату |
| Резерв 2048 МиБ | stock auto считал кэш от резерва 700 МиБ; для сравнения движков уравняли в 2048. 04.12: резерв 1024 МиБ — первый кандидат (пункт 8) |
| CPU 49 остаётся в пуле | замена 49 → 63 с переносом aux на 36: replay прошёл, свободная генерация A/B/B/A — нет (advance = false) |

### 4.2 Отклонённое по измерениям (не повторять на том же движке)

| Группа | Что проверялось | Итог |
|---|---|---|
| MoE-ядра SM86 | staging Q5_1 down; cp.async cache-policy (cg↔ca, L2-hint); Q4_K aligned-copy, tail64, vector-load; per-instance occupancy | все — ниже порога 5 % на микро-повторе (слой 0, реальные веса), точность побитная; advance = false |
| QSA (select) | QSA Long (score DX + multi-CTA top-k); DX selective; Top-K adaptive; Wide Top-K opt1; TP1 tiles 4/16/32; TF32 preconvert | микро-повторы дают +25 % в Top-K, но полная модель +0,32 % prefill; QSA Long — качество 3/4 (отказ); tiles −2,8…−4,6 %, preconvert −0,4 % |
| Prefill | batch 32 (−2,1 %); topk-adaptive; batch-pipeline DMA; fused route-shadow (eligible 0,04 %) | отклонено; вывод авторов серии — не сокращать lookahead, перекрытие prefetch уже эффективно |
| CPU-пул | `STRATA_POOL_DEP` mode 1 (−9,2 %); early-quant (+0,1 %), heavy-first (+1,8 %), phase-asym | все ниже порога; 108 000 вызовов, хеши первых 64 вызовов побитные |
| DFlash2 GEMM | таблица DP4A-вариантов SM86 v1/v2; `STRATA_DF2_GEMM_TC=1`; малые столбцы ncols 1…7 | v2 не проходит стартовый диагностический порог; TC — не быстрее |
| Runtime-переключатели | `STRATA_KQ_SPLIT=1`, V2K, GDN conv+L2 mode1, adaptive lag/min-gain, L2 prefetch, shared stream, graph priority, DFlash2 fork, KQ256 | победитель — значение по умолчанию (0) либо ниже порога |
| Ч Черновики | MTP Q2/Q4 pooled/stream; df2-q4 на CUDA 13.5 | decode 68–82 против 107–115 на 260K — отказ |
| CUDA 13.5 | сборка release-matched, те же флаги | один действительный прогон: prefill −1,5 %, decode −3,0…+3,8 % — причинности нет; оставлена 13.0 |
| Другие модели/движки (02.12) | Bonsai 2.5 27B: PrismML и NInfer с DSpine — [ct128-20261202/bonsai-2.5](../../benchmarks/results/2026/ct128-20261202/bonsai-2.5/README.md) | другой движок и другая модель: NInfer MTP3 — decode 198–222, prefill 2247–2279 на коротких промптах; 260K — prefill 1096–1130. Учтено в направлениях 17–18 этапа 4 |

## 5. Чего нет: CT130 (production)

Искали 04.12: вся история веток репозитория (`git log --all`, по именам файлов и тексту), файлы аудита HOST, хранилище
CT128 (`/var/lib/strata-data`, `/root`, `/opt`, `/home`). Найдены только косвенные сведения: production CT130 работает на
RTX 3090 слота 1 (PCIe `82:00.0`), health-проба `http://127.0.0.1:8080/health` внутри CT130, юнит управляется скриптом
`llm-gpu` на HOST, драйвер-каталог `/opt/nvidia-libs/620.70.06`. Файлы `pct config CT130 *.txt` в `/opt/bench` на CT128 —
учебные заготовки бенчмарка с другого узла (`lab-node-1`, 10.20.30.130), к production отношения не имеют. Профиль
Inkling 2 Mini в [README каталога](README.md) — лабораторный профиль CT128 от 24.11, не CT130. С первого коммита
репозитория (24.11) CT130 упоминается только как «production, не подключаться».

**Неизвестны:** версия Strata/Control, двоичный файл и его SHA-256, аргументы и окружение движка, набор патчей, модель и
черновик, лимиты VRAM. CT130 агенту недоступен (программа 04.12, §0).

**Запрос владельцу (read-only, ничего не меняет):** изнутри CT130 — `ps -o args= -C strata` (или юнит-файл), `sha256sum`
двоичного файла, версия Control, `config.json` Control (без ключей), `env` процесса движка (`tr '\0' '\n' < /proc/<pid>/environ | grep ^STRATA_`).
Без этого S1 остаётся UNKNOWN, и GOLDEN строится от S0/S2/S3.

## 6. Выводы для этапа 2

1. Переносить нужно все четыре патча: в v0.2.26 их нет, применяются чисто теми же файлами (те же SHA-256).
2. `pr7015` обязателен для `--lookup-max-t 16` — дефект #6339 в upstream открыт.
3. Ожидание (проверяется измерением, по одному патчу и все вместе): S2 (stock) и S3 (с патчами) на наших нагрузках
   отличаются только на окнах поиска длиннее 8 строк; P1, P2 и equal-tail по умолчанию не активны. Если подтвердится —
   решение о включении P1/P2/equal-tail в GOLDEN принимается по их opt-in значениям (`STRATA_STAGING_BLOBS`,
   `STRATA_PREFILL_EQUAL_TAIL`), а не по факту сборки.
4. Для S2/S3 — та же команда сборки и тот же тулчейн (CUDA 13.0.88, g++ 13.3.0), чтобы менялся один фактор: версия.
   Сравнение CUDA/флагов — отдельными сборками после S2/S3.
5. Upstream идёт быстро: v0.2.23 → v0.2.26 — 1499 коммитов. Перед сборкой фиксировать commit, не тег «на
   будущее».

## 7. Воспроизведение REF-0

1. `git clone https://github.com/Niko1221/Strata && git checkout 4560d03793482ef367294cfbd86a4df8d5679e72`.
2. Наложить по порядку `staging.patch`, `foresight-retry.patch`, `equal-tail.patch`, `pr7015.diff` (`git apply`), сверить
   `git diff` с `combined.diff` (`sha256sum -c patches/qualified/SHA256SUMS`).
3. Собрать командой из раздела 2.1; сверить SHA-256 `strata` с `b8f63e4d…` (совпадение хеша бинарника не гарантировано —
   зависит от тулчейна; гарантируется воспроизводимость по исходнику и флагам).
4. Взять `strata-control-0.1.70-linux-x86_64` и `config-template.json` (подставить пути), `parallel 1`, xhigh в запросах.
5. Проверка: короткий промпт, затем 32K/128K/256K — ответы должны совпасть с `answer_sha256` контрольных прогонов
   ([baseline-raw-20261204b](../../benchmarks/results/2026/ct128-20261203/baseline-raw-20261204b/)).

## 8. Ограничения

- Вклад каждого патча в скорость не измерялся ни в лаборатории 30.11, ни сейчас — только исходник и upstream-статусы.
- `journal-20261130.md` — рабочие заметки исполнителя того времени; числа в них приведены как есть, без пересчёта.
- Хеш исходника `equal-tail.patch` в `patches.sha256` REF-0 совпадает с экспортом; `combined.diff` хешом в REF-0 не
  заверялся (есть только в `export-manifest.json`).
