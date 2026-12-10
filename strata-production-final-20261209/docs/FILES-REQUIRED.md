# Перечень необходимых файлов

То, без чего служба не работает. Суммы всех файлов комплекта — `components/SHA256SUMS.bundle`; суммы модели —
`components/model-sha256.txt`; суммы конфигураций и сценариев — `CHECKSUMS.sha256` этого каталога.

## 1. Модель (примонтированное хранилище, не копируется)

`/mnt/models/Qwen 3.8V Flash Next/Qwen 3.8V Flash (Q4) U/` в CT128; `/mnt/models-store/…` в CT130.

| Файл | SHA256 |
|---|---|
| `Qwen3.8-Flash-Next-UD-Q4_K_XL-00001-of-00004.gguf` | `4448186216b3af4cc558bbce2c3213f01608f8f8b2e5267a9767971dd3ec8082` |
| `Qwen3.8-Flash-Next-UD-Q4_K_XL-00002-of-00004.gguf` | `6f3e21a5ae10c9124c2405061d89f90b575a0704b2927f059621b7936850b276` |
| `Qwen3.8-Flash-Next-UD-Q4_K_XL-00003-of-00004.gguf` | `bb24c1d9c42c129ad93d427d3be6ca9a8d5ca6bf07ca9a50ddca03328d08c702` |
| `Qwen3.8-Flash-Next-UD-Q4_K_XL-00004-of-00004.gguf` | `3d6a9aee4ade5740394da9bcb9fa22ea9343471f246af6914f8fcc8327ceab8e` |
| `Qwen 3.8V Flash (Q4) U mmproj BF16.gguf` | `b1a82259702816a5330d7bd7607cd9676b11780e79ff7348c21103ff3ce49bd0` |

Модель должна читаться от пользователя `strata` (проверяет precheck).

## 2. Комплект (каталог `final-20261209`)

| Подкаталог | Файлов | Что | Ключевые суммы |
|---|---|---|---|
| `terminal/0.1.78/` | 5437 | Control 0.1.78 с собственным Python 3.12.15 (`python/bin/python3.12`, пакет `serve`) | по манифесту |
| `engine/0.1.73-linux-x86_64-cuda-cuda13/` | 12 | движок: `strata`, `strata-split-2-sm86`, `strata-split-2-sm120`, `strata-vision`, `libcublas.so.13`, `libcublasLt.so.13`, `libcudart.so.13`, `BUILD.json`, `SYSTEM-LIBS.txt`, `engine-component.json`, `licenses/` | `strata` — `56be46b0bca100d7…` |
| `pack/unsloth-ud-q4_k_xl-ablm06/` (в CT128 — `/var/lib/strata-data/packs/…`) | 10 | пакет модели и токенизатор (`dense.bin`, `conversions.json`, `compat-bf16.json`, `index.txt`, `native_experts.txt`, `tokenizer/`) | `dense.bin` — `f53174059b262ed3…` |
| `expert-profile.bin` (в CT128 — `/var/lib/strata-data/expert-profile.bin`) | 1 | профиль экспертов | `8f59b4aa8873209d…` |
| `mtp/rt-q4_0/` (в CT128 — `/var/lib/strata-data/ct128-lab-20261201/mtp-qwen38/rt-q4_0`) | 4 | слой MTP: `experts.bin`, `experts.txt`, `dense.bin`, `dense.txt` | `experts.bin` — `cb101ab35f946698…` |
| `home/` | — | HOME пользователя `strata` (рабочие файлы Control; пересоздаётся службой) | — |
| `logs/` | — | журнал движка и сервера (создаётся при установке) | — |
| `config-ct130.json` (CT130) / `config-final.json` (CT128) | 1 | конфигурация | `b3b6efb62145dd29…` / `8848fc9ba1d90f44…` |
| `ct130/` | — | сценарии: `ct130-ready.py`, `ct130-precheck.sh`, `ct130-apply.sh`, `ct130-verify.sh`, `ct130-cleanup.sh`, `ct130-rollback.sh`, `strata-final-ctl.sh`, `README-ct130.md`, `SHA256SUMS.bundle` | по `CHECKSUMS.sha256` |

Полные 64-символьные суммы — в `components/SHA256SUMS.bundle` (внутри комплекта) и `components/COMPONENTS.md`.

## 3. Системные файлы (не входят в комплект)

| Файл | Где | Зачем |
|---|---|---|
| `/etc/systemd/system/strata-final.service` | CT128, CT130 | юнит; ставит `ct130-apply.sh` (CT130) или копия `configs/strata-final.service` (CT128) |
| `/etc/strata/strata.env` | CT130 | `STRATA_API_KEY` (root:600) — нужен только для работы с ключом. С 10.12.2026 CT130 работает **без ключа** (решение владельца), файла в контейнере нет; юнит читает его, только если он появится |
| `/opt/nvidia-host` | CT128, CT130 | библиотеки драйвера NVIDIA (примонтировано с хоста, только чтение) |
| пользователь `strata` | CT128, CT130 | от него работает служба |
| системный `/usr/bin/python3` | CT128, CT130 | сценарии готовности и установки (модули `json`, `urllib`, `ssl`) |
| glibc, libstdc++ | CT128, CT130 | системные библиотеки; движку нужно glibc не новее 2.34, GLIBCXX — не новее 3.4.30 |

## 4. Лаборатория CT128: что нужно юниту дополнительно

| Файл | Зачем |
|---|---|
| `final-20261209/bin/final-ready.py` | проверка готовности юнита CT128 (`ExecStartPost`) |
| `final-20261209/bin/final-lib.py` | модуль, который подгружает `final-ready.py` (без него юнит CT128 не стартует); sha256 `821330c3ba55f2d7…`, копия — `scripts/final-lib.py` |
| `final-20261209/bin/final-rollback.sh` | откат к прежней конфигурации — удалён при очистке CT128 09.12.2026, больше не существует |
| `final-20261209/README.txt` | памятка (`Documentation=` юнита) |

Остальное содержимое CT128 (старые сборки, пакеты, промежуточные результаты, кэши) для работы службы не нужно и
удалено при очистке 09.12.2026; сохранены только QEngine (решение владельца) и два каталога, которые удалить нельзя
или не было оснований, — `raw/ct128/README.md`. Перечни — `docs/FILES-TO-DELETE.md`.
