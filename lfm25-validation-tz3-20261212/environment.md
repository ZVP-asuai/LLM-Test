# Фактическая конфигурация окружения (ТЗ №3, проверено перед началом 12.12.2026)

## GPU и хост

| Параметр | Значение | Как проверено |
|---|---|---|
| Карта | NVIDIA GeForce RTX 3080, 20480 MiB | `nvidia-smi` внутри CT128 |
| PCI | `0000:01:00.0` | `nvidia-smi --query-gpu=pci.bus_id`; соответствие физическому слоту 6 установлено в ТЗ №1 (dmidecode HOST: `CPU SLOT6 PCI-E 4.0 X16`) |
| UUID | `GPU-367a0837-21e4-64b8-d522-5cc3cf7297b2` | `nvidia-smi` — та же карта, что в ТЗ №1/№2 |
| Драйвер | 620.70.06 (не менялся) | `nvidia-smi` |
| Power Limit | **300.00 Вт** — фактический, НЕ менялся в ТЗ №3 | `nvidia-smi --query-gpu=power.limit` |
| Температурный режим ТЗ №3 | лимит **70 °C** (страж убивает нагрузку), перед серией ожидание **≤65 °C** | скрипты run-speedA/quality3/cache3 |
| Датчики Hotspot / Memory Junction | **НЕДОСТУПНЫ**: драйвер 620.70.06 отвергает поля `temperature.hotspot`/`temperature.memory` («not a valid field», проверено в ТЗ №2) | в `thermal.csv` колонки `temp_hotspot_c,temp_memory_c` = UNAVAILABLE, подмены нет |
| Проброс GPU | `/dev/nvidia3` (Device Minor 3), единственная карта в CT128 | конфиг CT128, ТЗ №1 |
| Доступ | только `pct exec 128 -- …`; к HOST в ТЗ №3 не подключались | — |

## Контейнеры

- CT128 — лаборатория (все испытания здесь).
- CT130/CT132 (production) и остальные контейнеры — не затронуты.
- Конфигурация Proxmox/PCIe/IOMMU/драйверы/hookscript — не менялись.

## Движки (без обновлений и пересборок)

| Движок | Версия | SHA256 (первые 16) |
|---|---|---|
| llama.cpp | b13171 (v1.1.1-dev, commit 88405c1af) | `d45a47b24d10ce26` |
| TensorFold native | 1.0.5 (M3TiS) | `6f80b98e3d97113b` |

## Модели (склад /mnt/models = /mnt/ai-models/models, ro; не rootfs)

| Файл | Размер, байт | SHA256 (проверен в ТЗ №3) |
|---|---:|---|
| LFM2.5-24B-A2B-QAD-Q4_0.gguf | 13 578 190 880 | `d1c03f73ecaf61017d70419eec9e5dc0b05d50ae26c23d522829b934fbabf8a5` |
| LFM2.5-24B-A2B-Q4_K_M.gguf | 14 526 258 464 | `d3334405b96228eb9908cdebb5c6194908f2da64282bda852afc3a3910c64e7d` |

## Тестовая конфигурация (этап A, исходная по ТЗ №2)

`llama-server -m QAD-Q4_0 -ngl 99 -c 131072 -fa on -b 2048 -ub 2048 [--spec-type ngram-mod] --load-mode mlock --host 127.0.0.1 --port 8081 --parallel 1`

Параметры ngram-mod в b13171 (из `llama-server --help`, фактически применённые):
`--spec-type ngram-mod`, `--spec-ngram-mod-n-match 24` (по умолчанию), `--spec-ngram-mod-n-max 64` (по умолчанию).
Явно задавался только `--spec-type ngram-mod`; match/max — значения по умолчанию, зафиксированы как есть.

## Документы (НЕповторяющиеся, генератор make-tz3-docs.py, калибровка по /tokenize)

| Набор | Размер | prompt_n (факт) | Иглы (10/50/90 %) |
|---|---:|---:|---|
| NS32 (этап A/B) | 32K | 32 570 | К-2345-СИГМА, К-7470-ОМЕГА, К-4248-АЛЬФА |
| NS64 (этап A/B) | 64K | 65 324 | К-9374-АЛЬФА, К-7021-СИГМА, К-2420-АЛЬФА |
| NS124 (этап A/B) | ~124K | 124 087 | К-3147-АЛЬФА, К-8597-БРАВО, К-8097-БРАВО |
| B32/B64/B124 (этап B) | 32/64/124K | 32 577 / 65 278 / 124 692 | отдельный seed — другие значения (answers-key-quality.json) |

Бюджеты контекста: NS124 124 087 + вопрос+шаблон ~10 + ген 256 ≪ 131072; B124 124 692 + ~10 + 2048 = 126 750 ≤ 131 072 (ошибка ТЗ №2 с почти нулевым запасом не повторена).

## Замеры

- Мониторинг 2 с: `ts,phase,temp_gpu_c,power_w,util_pct,vram_used_mb,rss_server_mb,clocks_sm_mhz,temp_hotspot_c,temp_memory_c` → `logs/thermal.csv`.
- Снапшот GPU после каждого прогона — поле `gpu` в `results-speed.jsonl`.
- Спекулятив-статистика (acceptance, средний блок) — из лога сервера → `logs/specmod-acceptance.txt`.
