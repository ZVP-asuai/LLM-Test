# Окружение ТЗ №4 (аудит этапа A, 13.12.2026)

## GPU и хост

| Параметр | Значение |
|---|---|
| GPU | NVIDIA GeForce RTX 3080, 20480 MiB |
| PCI / UUID | `0000:01:00.0` (слот 6) / `GPU-367a0837-21e4-64b8-d522-5cc3cf7297b2` — та же карта, что в ТЗ №1–3 |
| Драйвер / CUDA | 620.70.06 (не менялся) / cudart из поставки b13171 |
| Power Limit | 300.00 Вт — факт, НЕ менялся |
| Температурный режим | лимит 70 °C (страж), возобновление после ≤65 °C |
| Hotspot / Memory Junction | UNAVAILABLE (драйвер отвергает поля), подмены нет |

## CPU / RAM / NUMA

- AMD EPYC 7452 32-Core (2 потока/ядро), но в CT128 он-лайн только **24 CPU**: `0,4,18-20,22,36,42-44,46-50,52,53,56,58-63` (квота контейнера), 40 CPU off-line.
- RAM: 48 ГиБ (доступно ~47), buff/cache до 41.
- NUMA / потоки: варианты 8/16/24 он-лайн CPU (детали в logs/audit4.txt).

## Движок

- llama.cpp **b13171** (v1.1.1-dev, commit 88405c1af), бинарник /opt/ct128-lab/llamacpp/llama-server,
  SHA256 `d45a47b2…` (как в ТЗ №3, не пересобирался). Нужные механизмы подтверждены `--help` И запуском:
  `--n-cpu-moe (-ncmoe)`, `--override-tensor (-ot)`, `--moe-cache-mib`, `--moe-cache-cpu-share`,
  `--load-mode` (используем mlock), `-ctk/-ctv`, `--fit` (+ --fit-target/--fit-ctx), `--spec-type ngram-mod` (не используется по аудиту c35e6ae).
- Дополнительная сборка не потребовалась.
- moe-cache-tune.py: см. logs/audit4.txt (наличие в поставке).

## Конфигурация запуска (базовая, ТЗ №4)

`llama-server -m <MODEL> -ngl 99 -c 131072 -fa on -b 2048 -ub 2048 -ctk f16 -ctv f16 --parallel 1 --load-mode mlock --fit off --host 127.0.0.1 --port 8081 [--n-cpu-moe N] [--moe-cache-mib M] [--moe-cache-cpu-share F]`

`--fit off` задаётся явно во всех серийных прогонах, чтобы исключить автоматическое сокращение контекста
(поддержка --fit подтверждена отдельным пробным запуском Q4_0 с --fit on, n_ctx сохранён 131072).

## Данные и скрипты

- Каталог испытаний CT128: `/opt/ct128-lab/tz4/` (docs/, tasks/, answers/, logs/, results-*.jsonl, thermal.csv).
- Документы: reuse ТЗ №3 (NS32 32 570 / NS64 65 324 / NS124 124 087 / B32 32 577 / B64 65 278 / B124 124 692 ткн)
  + новые C8 (~8K) и C128 (~126.9K, заполнение окна 131072 с бюджетом 4096), seed 44711.
- Мониторинг 2 с → thermal.csv (phase-колонка: audit/fit, place-B*, moe-*, quality-*, ctx-*).
- Скрипты предыдущих ТЗ не изменялись; все скрипты ТЗ №4 — новые (scripts/).
