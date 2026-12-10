# Компоненты: версии, происхождение, SHA256, библиотеки

Состояние на первую фиксацию (09.12.2026, этап 1), дополнено по итогам проверки комплекта. Полные суммы всех 5480
файлов комплекта переноса — `SHA256SUMS.bundle` (собран в CT128 09.12.2026 22:47, эталон — `bundle-manifest.sha256`;
распакованный архив свёрнут с манифестом, две сборки подряд совпали). В манифест не входит изменяемое состояние
службы в `home/` и каталог `ct130/state`. Первая фиксация содержала манифест на 5499 файлов — в него входили
лабораторные сценарии и это изменяемое состояние; текущий манифест — итоговый. Суммы модели — `model-sha256.txt`.
10.12.2026, версия 2: после решения владельца о работе без ключа API в манифесте заменены суммы пяти файлов
каталога `ct130` (`README-ct130.md`, `ct130-apply.sh`, `ct130-cleanup.sh`, `ct130-precheck.sh`, `ct130-rollback.sh`);
число файлов то же, новая сумма манифеста — в `bundle-manifest.sha256`.

## 1. Серверные компоненты

| Компонент | Версия | Происхождение | SHA256 архива | Куда установлен |
|---|---|---|---|---|
| Control (сервер API) | 0.1.78 — серверная часть релиза Strata 0.2.29 (`strata --version` → `strata 0.2.29 (build 0.1.78; python 3.12.15)`) | официальный архив `strata-control-0.1.78-linux-x86_64.tar.gz`, релиз v0.2.29, github.com/Niko1221/Strata; `COMMIT=3c18849d1ec6a9d737c05a691b0f339f502da6e5` | `5b240a63b304ef15f5d02eb7997ff4a3a58aaa01675b412de74243d9f169eaa8` (96 682 154 Б) | `final-20261209/terminal/0.1.78` (5437 файлов) |
| Движок Qwen3.8 | 0.1.73, linux-x86_64, CUDA 13; сборка `5fc48465d8f7+cuda13.0` | официальный архив `strata-engine-0.1.73-linux-x86_64-cuda-cuda13.tar.gz`, релиз v0.2.25; минимальный драйвер 580.65 | `cb26b74a4e62b0f820e600e3dad0d30d33bb69f8de0f2ad3916f9c882cee41a2` (612 551 028 Б; установлен — 975 540 386 Б) | `final-20261209/engine/0.1.73-linux-x86_64-cuda-cuda13` |
| Кодировщик изображений | `strata-vision` 0.1.73 (в архиве движка) | то же | `734cbb55f6bd9123491f29f2c9908cde5f1d59b28818bfbc71411821a1b47fdc` | там же |
| Драйвер NVIDIA | 620.70.06 | система, не менялся | — | `/opt/nvidia-host` (с хоста) |

Файлы движка (все — в `SHA256SUMS.bundle`; при установке сверены с `SHA256SUMS` издателя — журнал сверки в предыдущем
каталоге, `raw/workstation/install.out` и `install-check.out`; манифест компонента `engine-component.json` имеет
sha256 `fd6857cf7c0ae10b184691c043cf2fbc82e4474e9232fd0e5e154340b10344e3`, что совпадает с полем `manifest_sha256`
канала издателя). В каталоге 12 файлов: исполняемые `strata`, `strata-split-2-sm86`, `strata-split-2-sm120`,
`strata-vision`, библиотеки `libcublas.so.13`, `libcublasLt.so.13`, `libcudart.so.13`, описания `BUILD.json`,
`SYSTEM-LIBS.txt`, `engine-component.json` и два текста лицензий в `licenses/`. Основные:

| Файл | SHA256 |
|---|---|
| `strata` | `56be46b0bca100d7d08fae9a5618e7081812ed87a2101ea6ef880c093fa04bbc` |
| `strata-split-2-sm86` (специализированное ядро для sm_86 — RTX 3080) | `50363924b2dad5f13f6205edb07fd66933eb27b8d3985e2e9e5b7233db78ccb8` |
| `strata-vision` | `734cbb55f6bd9123491f29f2c9908cde5f1d59b28818bfbc71411821a1b47fdc` |

## 2. Что НЕ является установленным серверным компонентом

- **Engine 0.1.74 для Linux/CUDA не существует**: в канале издателя версия 0.1.74 есть только как `release-0.1.74-sycl-win`
  (Windows, Intel SYCL). Установлен и работает 0.1.73 — новейший движок для Linux/CUDA в канале на 09.12.2026.
- **AppImage `Strata-0.2.29-linux-x86_64.AppImage`** (sha256 `300b7f3008de8647ceecf46f265fe26804826bd53e0880660ad7e46c0ef66ddb`,
  совпадает с `latest.json` и `SHA256SUMS.txt` издателя) — графическое приложение; скачан и сверен, **не запускался и
  сервером не является**. Серверная часть того же релиза — Control 0.1.78.
- **Пакет DFlash2** `qwen3.8-flash-next-dflash2.strata1.q4_0-selq4.pack` (sha256
  `4df2e5ab2b47c064afbe662e16e4f06569877125c2d0e2123a4ac755266c664c`, 339 694 592 Б) — скачан и сверен; в окончательной
  конфигурации не используется (выбран MTP). В комплект CT130 не входит.
- Отдельный движок Qwen4 не используется.

## 3. Локальные артефакты (не официальные пакеты)

| Артефакт | Что это | SHA256 |
|---|---|---|
| Пакет модели `unsloth-ud-q4_k_xl-ablm06` (10 файлов: `dense.bin`, `conversions.json`, `compat-bf16.json`, `index.txt`, `native_experts.txt`, `tokenizer/…`) | локальный пакет конверсии модели и токенизатор, созданный на стенде; читается движком (`--pack`); источник пакета по его `compat-bf16.json` — `/mnt/models/M06-abliterated/…`; идентичность модели — `REPORT.md`, раздел 2 | `dense.bin` — `f53174059b262ed342b82e143af62056081948ef5e5f1903a1a70eeb73fa4a23`; остальные — в `SHA256SUMS.bundle` |
| `expert-profile.bin` | профиль загрузки экспертов для размещения кэша (`--expert-profile`) | `8f59b4aa8873209dff11c11e37bcda9529a1335b724a1afeea37bf6388975baf` |
| Слой MTP `rt-q4_0` (`experts.bin`, `experts.txt`, `dense.bin`, `dense.txt`) | слой-черновик в штатном формате движка; собран 01.12.2026 штатным `tools/mtp_rt.py` Control из `mtp-q4_0.gguf` (sha256 `5175c859ea07f6afc299bc16fdc2e8fe4d0f2a77daa7acf2ac665cf95764818c`). Исходник — блок MTP (31 тензор, 5.214 ГБ) официального BF16-чекпойнта на Hugging Face, эксперты квантованы в Q4_0; `dense.bin` совпадает по сумме с `strata/rt/dense.bin` из `SC117/…-GSQ-RCO-abliterated-GGUF`, `experts.bin` отличается (`REPORT.md`, раздел 2) | `experts.bin` — `cb101ab35f946698ef09dddc942c41620ac03de40483a661ea07052b59ff16c5`; `dense.bin` — `c724dc0b0822ada5d2977bf5bde821605feabaa64ea2e0045b67ca656329070a` |

Исполняемые файлы движка — официальные, без изменений. Переменные `STRATA_*` (13 имён) — штатные имена официального
движка. Прежняя сборка движка с локальными патчами (`…/qwen-256k/rebase-0223/port-legacy/build/strata`) в окончательной
конфигурации **не используется**.

## 4. Модель (не менялась, не скачивалась)

Путь: `/mnt/models/Qwen 3.8V Flash Next/Qwen 3.8V Flash (Q4) U/` (CT130: `/mnt/models-store/…`). Два независимых прохода
дают одинаковые суммы.

**Идентичность (этап 2, подробности — `REPORT.md`, раздел 2, исходные данные — `raw/identity/`).** Пять файлов
побайтно совпадают с репозиторием `huihui-ai/Huihui-Qwen3.8-Flash-Next-abliterated-v2-GGUF`, каталог
`unsloth-UD-Q4_K_XL/`: это **подтверждённый по SHA256 вариант abliterated** (huihui-ai, v2) в квантовании UD-Q4_K_XL.
С файлами `unsloth/Qwen3.8-Flash-Next-GGUF` (UD-Q4_K_XL) они не совпадают; это не сборка «GSQ-RCO Abliterated»
(там другие квантования и суммы). `mmproj` совпадает с `ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-GGUF`. В метаданных
GGUF пометок abliteration нет — имя файла `UD-Q4_K_XL` само по себе источник не указывает. Поведение модели на отказы
в этой задаче не проверялось и здесь не заявляется.

| Файл | Размер, Б | SHA256 |
|---|---|---|
| `Qwen3.8-Flash-Next-UD-Q4_K_XL-00001-of-00004.gguf` | 10 946 624 | `4448186216b3af4cc558bbce2c3213f01608f8f8b2e5267a9767971dd3ec8082` |
| `Qwen3.8-Flash-Next-UD-Q4_K_XL-00002-of-00004.gguf` | 49 859 583 136 | `6f3e21a5ae10c9124c2405061d89f90b575a0704b2927f059621b7936850b276` |
| `Qwen3.8-Flash-Next-UD-Q4_K_XL-00003-of-00004.gguf` | 49 376 141 504 | `bb24c1d9c42c129ad93d427d3be6ca9a8d5ca6bf07ca9a50ddca03328d08c702` |
| `Qwen3.8-Flash-Next-UD-Q4_K_XL-00004-of-00004.gguf` | 12 087 983 520 | `3d6a9aee4ade5740394da9bcb9fa22ea9343471f246af6914f8fcc8327ceab8e` |
| `Qwen 3.8V Flash (Q4) U mmproj BF16.gguf` | 907 543 008 | `b1a82259702816a5330d7bd7607cd9676b11780e79ff7348c21103ff3ce49bd0` |

## 5. Конфигурации и юниты

| Файл | SHA256 |
|---|---|
| `config-final.json` (CT128) | `8848fc9ba1d90f444ac5395b64122894d4d300d8a686020132574a55759aa731` |
| `config-ct130.json` (CT130) | `b3b6efb62145dd291e06e611d111ba81248d653a82760e287749d15f88725e34` |
| `strata-final.service` (юнит CT128, он же установлен в системе) | `5967e5cacd8f05614df9607067d5f08116021b6d9fc98d7249e43a9fc01432fb` |

Суммы остальных файлов каталога (сценарии проверки готовности, применения, отката, юнит CT130) — `CHECKSUMS.sha256`.

## 6. Библиотеки и зависимости

| Что | Версия / требование | Откуда известно |
|---|---|---|
| glibc | в лаборатории 2.39 (Ubuntu 24.04); исполняемым файлам движка нужно не новее GLIBC 2.34 | `SYSTEM-LIBS.txt` движка, проверка `ct128-libc.out`, `ct128-libc2.out` (предыдущий каталог) |
| libstdc++ | в лаборатории GLIBCXX 3.4.33; движку нужно не новее GLIBCXX 3.4.30 | то же |
| CUDA | `libcublas.so.13`, `libcublasLt.so.13`, `libcudart.so.13` — в каталоге движка; драйверу нужно быть не старше 580.65 | `BUILD.json` движка |
| Python сервера | 3.12.15 в комплекте Control (модули `ssl`, `sqlite3` проверяются precheck) | `strata --version` |
| Системный `python3` | нужен только сценариям (`ct130-ready.py`, `ct130-apply.sh`): модули `json`, `urllib`, `ssl` | юнит (`ExecStartPost=/usr/bin/python3 …`) |
| Библиотеки драйвера NVIDIA | из `/opt/nvidia-host` (примонтировано с хоста) | поле `lib_dirs` конфигурации |

Совместимость библиотек на месте проверяется до каких-либо изменений: `ct130-precheck.sh` запускает встроенные Python
и движок комплекта в системе CT130 и печатает версию системы и glibc.
