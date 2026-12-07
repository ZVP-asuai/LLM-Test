# Stage 9 — CUDA-профилирование (Nsight Systems): bottleneck-анализ production-кандидата

Дата: 2026-12-08, окно 00:10–00:16 (CT128). Сборка: pr56 (v1.7.4 + PR#56, build 3fe0a6b-dirty).
Конфигурация: production-кандидат — FLASH_NGRAM=q6, FLASH_PFB_ALIAS=0, FLASH_PFB_BIG=8192 (own tails),
FLASH_MAX_SEQS=1, KV vram8 (FP8), spec defaults (CONF=1, K=3, lookup on), tp, ctx 262144.

## 0. TL;DR

- **Доминирующего kernel нет**: топ-1 kernel — 9.6% времени. Вычисление распределено: MoE+роутинг ≈35%,
  hybrid-attention/DeltaNet ≈22%, TP-коммуникации ≈18%, spin-wait ≈10%.
- **Kernel-residency 94%** (150.3 s kernel-времени на 159.7 GPU·s окна = 2 карты × ~80 s);
  без spin-wait kernels — 85% productive. GPU не простаивает.
- **H2D = 66% времени copy-движков** (54.5 s) — это стриминг весов экспертов из host-архива 48 GB
  (Expert Cache работает как задумано: модель 39 GB на 2×20 GB) + host-staged TP-обмены.
- **Host-side launch overhead минимален**: cudaLaunchKernel med 4.76 µs (1.74 млн вызовов за окно).
- **Вывод: software-fixable bottleneck не найден → own patches НЕ оправданы** (ТЗ: «own patches only after
  bottleneck»). Оставшиеся издержки (~10% spin-wait, host-staged comm) — следствие железа 2×3080 без P2P
  (Stage 8: лучшего comm-пути на этом железе нет) и архитектуры MoE. Движок хорошо оптимизирован;
  выигрыши уже изъяты в Stage 3–8 (own-tails PFB +192k prefill, q6 −12 GB RSS, spec +53–60% decode, seqs1).

## 1. Методология (важные находки по инструментарию)

- **nsys 2026.5.2 не поддерживает `--pid` attach** (первая попытка `nsys profile --pid <PID>` молча fall'илась;
  отчёт не создавался). Рабочая схема — **session workflow**:
  `nsys launch --session-new=NAME --trace=cuda --cuda-graph-trace=node app` → `nsys start --session=NAME -o OUT`
  → workload → `nsys stop --session=NAME` (сервер продолжает жить).
- **`--trace=` передаётся в `launch`, не в `start`** (у `start` в 2026.5.2 нет этого опции).
- **Сборка gated по start/stop, не по launch**: проверено эмпирически (OSRT-span отчёта == окно start→stop,
  не время жизни процесса). Загрузка модели (39 GB) в трей не попала.
- **QEngine использует CUDA graphs** (`cudaGraphLaunch` в `glm_step.cu`/`capi.cpp`) → нужен
  `--cuda-graph-trace=node` (default 'graph' прячет node-активность; драйвер 620.70.06 поддерживает node).
- Итог: трей 168 MB (`results/s9-trace.nsys-rep` на CT128, в git не коммитится), 2 131 614 kernel-инстансов,
  317 470 memcpy, окно ~80 s wall (2 карты).

## 2. Workload и согласованность с предыдущими stages

Окно коллекции: warmup 8k (до start, не в трей) + 32k×2 (maxtok 64) + 8k×2 (maxtok 256) + 192k×1 (maxtok 32).

| Probe | prompt_tokens | prefill tok/s | decode tok/s | TTFT s |
|---|---|---|---|---|
| 32k-r1 | 32849 | 3937 | 77 (40 tok) | 8.34 |
| 32k-r2 | 32849 | 3888 | 80 (40 tok) | 8.45 |
| 8k-r1 | 8270 | 3283 | 97 (203 tok) | 2.52 |
| 8k-r2 | 8270 | 3524 | 119 (203 tok) | 2.35 |
| 192k-r1 | 196689 | 3728 | 45 (15 tok) | 52.76 |

Prefill-числа согласуются с regime own-tails (Stage 3/4: 192k ~3700–3810, 32k ~3900–4000). Decode-числа здесь
не являются speed-заявлением (малые max_tokens + acceptance-лотерея nonce); скорость замерялась в Stage 1–8.

## 3. Kernel-анализ (cuda_gpu_kern_sum, полная таблица: `results/s9/kern_sum.csv`, 143 kernels)

Топ по времени (доля kernel-времени окна):

| Kernel | % | Instances | Avg | Что это |
|---|---|---|---|---|
| k_moe_gu_q | 9.6 | 14036 | 1.03 ms | MoE gate/up (quant) |
| xs_sum_kernel | 9.0 | 52224 | 258 µs | TP-сумма между картами (decode collectives, host-staged) |
| k_hcu_pf2 | 7.0 | 54564 | 192 µs | hybrid conv unit, prefill |
| **k_qpf_qwait** | **6.9** | 13176 | 785 µs (med 3.3 µs, **max 18.2 s**) | spin-wait очереди prefill/обмена |
| k_rows_qm | 6.2 | 55456 | 169 µs | MoE row-gather |
| k_qsa_dec | 6.1 | 11412 | 809 µs | attention decode |
| k_moe_dn_q | 5.9 | 14036 | 637 µs | MoE down (quant) |
| k_hcd_pf2 | 4.0 | 54564 | 111 µs | hybrid conv delta, prefill |
| k_rows_qt | 3.8 | 66096 | 86 µs | MoE row transpose |
| dn_chunk_prep | 2.9 | 39528 | 111 µs | DeltaNet chunk prep |
| **xs_wait_kernel** | **2.7** | 104448 | 39 µs (med 6.8 µs, max 18.7 s) | spin-wait межкартового обмена |
| ce_pack_kernel | 2.5 | 52224 | 71 µs | pack collective-обмена |
| k_idx_send16 | 2.4 | 17664 | 204 µs | отправка expert-индексов между картами |

Категории (топ-25 ≈ 84% kernel-времени, остальное — длинный хвост из 118 kernels):

| Категория | Доля | Состав |
|---|---|---|
| MoE + роутинг | ≈35% | k_moe_gu_q/dn_q/gu, k_rows_qm/qt, k_moe_sum, k_idx_score_mma/select/local |
| Hybrid attention / DeltaNet | ≈22% | k_qsa_dec, k_hcu_pf2, k_hcd_pf2, dn_chunk_prep/scanv |
| TP-коммуникации | ≈18% | xs_sum, ce_pack, k_idx_send16, k_xpull, k_xh_to_x, k_x_to_r8 |
| Spin-wait | ≈10% | k_qpf_qwait + xs_wait_kernel |

Про spin-wait: медианы крошечные (3.3 µs / 6.8 µs — нормальный spin), но редкие длинные инстансы (max 18.2 s /
18.7 s) раздувают сумму. Они приходятся на 192k-пробу: bulk-загрузка архива экспертов (H2D max 12.4 s — один
крупный transfer) + межкартовая синхронизация при длинном prefill. Это запланированная работа Expert Cache
(48 GB host-архив, on-demand загрузка), а не простой GPU.

## 4. Memory-анализ (cuda_gpu_mem_time_sum)

| Операция | Время | Доля | Count | Med | Max |
|---|---|---|---|---|---|
| Host-to-Device | 54.45 s | 66.0% | 71689 | 195 µs | 12.4 s |
| Device-to-Host | 14.00 s | 17.0% | 122922 | 114 µs | 5.7 s |
| Peer-to-Peer (через host, нет P2P) | 13.54 s | 16.4% | 122539 | 119 µs | 2.6 s |
| memset | 0.55 s | 0.7% | 118048 | 3.6 µs | — |

Итого memcpy 82.0 s на copy-движках (перекрываются с compute). H2D-домината = стриминг экспертов +
host-staged prefill-обмены; D2H/P2P = decode collectives через pinned host memory (Stage 8: единственный
доступный путь на 2×3080 без P2P).

## 5. Host API (cuda_api_sum)

| API | Время | Доля | Calls | Med |
|---|---|---|---|---|
| cudaLaunchKernel | 118.8 s | 78.9% | 1 742 232 | 4.76 µs |
| cudaStreamSynchronize | 20.35 s | 13.5% | 701 | 18.4 ms |
| cudaMemsetAsync | 6.54 s | 4.3% | 118048 | 9.2 µs |
| cudaMemcpyAsync | 2.64 s | 1.8% | 316931 | 5.5 µs |

1.74 млн launch за ~80 s (~21.8K/s) при медиане 4.76 µs — host не является узким местом.
701 synchronize (avg 29 ms) — границы проб/prefill-чанков, ожидаемо.

## 6. Баланс GPU-времени окна

- Окно: ~80 s wall × 2 карты = **159.7 GPU·s**.
- Kernel-сумма: **150.3 s → residency 94.1%**.
- За вычетом spin-wait (14.4 s): **135.8 s productive → 85.1%**.
- Вывод: GPU загружен плотно; «дыры» — это spin-wait (TP-sync + expert streaming), а не idle от host.

## 7. Bottleneck-вердикт и решение по own patches

1. **Доминирующего kernel нет** (топ 9.6%) — вычисление распределено, оптимизация отдельного ядра не дала бы
   значимого выигрыша.
2. **~10% spin-wait** — следствие TP на 2 картах без P2P и on-demand стриминга экспертов. Stage 8 доказал:
   лучшего comm-пути на этом железе нет (все опции сходятся в host-staged); Stage 4 — Expert Cache уже
   настроен (EC_MARGIN/VRAM_ADAPT — safeguards, не speed-knobs).
3. **MoE+роутинг ≈35%** — архитектура модели; Expert Cache (Stage 4/6) уже решает вопрос резидентности
   экспертов на 2×20 GB.
4. **Launch/sync overhead минимален** — host не bottleneck.

**Решение: own patches НЕ оправданы.** ТЗ требует патчи только после обнаружения bottleneck; обнаруженные
издержки — аппаратно-архитектурные (нет P2P на consumer-картах, MoE-архитектура, 39 GB модели на 2×20 GB),
а не дефекты софта, который можно исправить патчем. Движок хорошо оптимизирован под эту конфигурацию.

## 8. Measurement-integrity замечания

- Первая попытка (`run-s9-profile.sh`, `nsys profile --pid`) — невалидна: nsys 2026.5.2 не поддерживает
  attach к PID; дала ложный S9_DONE без трейса. Заменена на session workflow (`run-s9-profile2.sh`).
- `run-s9-profile2.sh`: относительный путь `$SUM` после `cd $PR56` → tee в summary fall'ился, но GNU tee
  продолжил писать в stdout — весь вывод сохранён в `results/s9v2-run.log`. В локальной копии скрипта путь
  исправлен на абсолютный.
- Температурный режим: пик 57.5 °C (до stop-фазы), watchdog14 не срабатывал; limit 68 °C соблюдён.

## 9. Артефакты

- `results/s9/kern_sum.csv` (143 kernels), `results/s9/mem_time.csv`, `results/s9/api_sum.csv` — в git.
- `results/s9-trace.nsys-rep` (168 MB) + `s9-trace.sqlite` (удалён после экспорта) — только на CT128.
- `scripts/run-s9-profile2.sh` — воспроизводимо (session workflow, cool-62, watchdog14).
- Лог окна: `/root/qe-lab/results/s9v2-run.log` (CT128).

## 10. Рекомендация

Production-конфигурация **без изменений** (pr56 + q6 + own-tails PFB + seqs1 + KV vram8 + spec defaults).
Stage 9 закрыт: bottleneck не найден, own patches не нужны. Далее — Stage 10 (quality gate).