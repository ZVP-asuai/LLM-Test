# Stage 0 — Hardware baseline CT128 · Qwen3.8-Flash-Next на 2× RTX 3080

- **Дата:** 2026-12-07 (MSK)
- **Стенд:** Proxmox HOST «AI» (192.168.1.5), контейнер **CT128** (LAB, test-режим GPU).
- **Production не тронут:** CT131 (3090, управляющая модель Qwen4-35B-A3B) и CT132 работают; CT130 остановлен после полного vzdump (2026-12-07 18:16). HOST не перезагружался, драйверы не обновлялись, IOMMU/PCIe/BIOS не менялись.
- **Модель:** `bpx03/Qwen3.8-Flash-Next-QEngine`, revision **1.3.4.1**, HF commit `c002201804c49f746e5b21484c60bf4bfffcfb67`. Путь на HOST: `/mnt/ai-models/models/Qwen 3.8V Flash Next/QEngine-v1.3.4.1/`; в CT128: `/mnt/models-store/...` (ro bind). 67 файлов, ~129 GB, SHA256 LFS-файлов сверяется при загрузке.

## 1. GPU (passthrough в CT128)

| nvidia-smi idx | UUID | PCI Bus ID | Физ. слот | Память | SM | CC | Power cap |
|---|---|---|---|---|---|---|---|
| 0 | `GPU-367a0837-21e4-64b8-d522-5cc3cf7297b2` | `0000:01:00.0` | **слот 6** | 20480 MiB | 68 | 8.6 (sm_86) | 320 Вт |
| 1 | `GPU-b7699725-1a85-e056-dfc3-74c6495187b6` | `0000:C1:00.0` | **слот 5** | 20480 MiB | 68 | 8.6 (sm_86) | 320 Вт |

- Обе — NVIDIA GeForce RTX 3080 (GA102), 20 ГБ.
- Драйвер: **620.70.06** (KMD 620.70.06, CUDA UMD **13.5**). Power Limit **320 Вт** — штатный, не поднимать (ТЗ).
- Идентификация только по UUID / PCI Bus ID (миноры `/dev/nvidiaN` меняются между загрузками хоста; гард и `gpu-lab-slots-bind` сверяют по PCI-адресу).
- В `lspci` CT128 также видны 81:00.0 (слот 7) и 82:00.0 (слот 1 / 3090), но device-узров `/dev/nvidia*` для них в CT128 нет — CUDA их не использует; слот 7 (81:00.0) исключён гардом.

## 2. PCIe под нагрузкой — ключевая проверка (слот 6)

Метод: `bwtest` (CUDA, непрерывные H2D-копии 256 МБ на CUDA dev0) + параллельный опрос `nvidia-smi` 1 Гц (`pcie.link.gen.current`, `width`, power, temp, clocks, util).

| Состояние | Link Gen | Width | Power | Temp | SM clock | Mem clock | Util |
|---|---|---|---|---|---|---|---|
| Idle (обе карты) | **Gen1** | x16 | 27–32 Вт | 24–25 °C | 210 МГц | 405 МГц | 0 % |
| **Нагрузка, слот 6 (01:00.0, CUDA dev0)** | **Gen4** | **x16** | ~130 Вт (DMA) | 24–29 °C | 1980–1995 МГц | 9251 МГц | 100 % |

- **Подтверждено: PCIe слота 6 под нагрузкой = Gen4 x16** (idle-даунклок до Gen1 — нормальный power-management, не дефект). Это соответствует записи в журнале 06.12 («под нагрузкой PCIe Gen4, в простое Gen1 — норма»).
- Power ~130 Вт — это нагрузка только DMA-копий; под реальным инференсом (compute) потребление будет выше, в пределах лимита 320 Вт.
- Температуры на холодную (24–29 °C) далеко от лимита 70 °C; под инференсом вырастут — контролирую по Все доступным датчикам, остановка при 68–70 °C.
- Слот 5 (C1:00.0) в момент замера был idle/Gen1 — загрузка шла только на dev0.

## 3. Пропускная способность PCIe (CUDA `bwtest`, 256 МБ × 20 итераций, cudaEvent)

| Перенос | GB/s (прогон 1 / прогон 2) |
|---|---|
| H2D pinned | 24.33 / 24.68 |
| D2H pinned | 20.03 / 20.73 |
| H2D pageable | 16.43 / 16.11 |

Соответствует PCIe 4.0 x16 под нагрузкой (теоретически ~31.5 ГБ/с, практика ~24–26 ГБ/с для pinned H2D). Пинненные переноски — путь, который использует QEngine (copy engines / host-staged DMA).

## 4. P2P / copy-engine

- `cudaDeviceCanAccessPeer(0→1) = 0`, `(1→0) = 0` — **P2P недоступен** (стоковый драйвер GeForce без community-патча open-kernel-modules).
- Следствие: QEngine (1.7.4) без P2P гоняет tensor-parallel обмены через pinned host memory по DMA (copy engines); `FLASH_COMM=auto` выберет host/ce путь. Согласуется с ТЗ («P2P unavailable, PCIe copy-engine»).
- Топология `nvidia-smi topo -m`: GPU0↔GPU1 = **NODE** (PCIe + interconnect host bridges внутри одного NUMA-узла), без NVLink.

## 5. CPU / RAM / NUMA / cgroup / swap

- **CPU:** AMD EPYC 7452 32-Core, **1 NUMA-узел** (node0 = CPU 0–63). CT128: **24 vCPU** (cpuset `0,4,18-20,22,36,42-44,46-50,52-53,56,58-63`).
- **RAM:** 200 ГиБ total, ~199 ГиБ available (MemAvailable 209518745 kB), buff/cache минимальна.
- **Swap:** 8 ГиБ total, 0 использовано.
- **cgroup:** `memory.max = max` (лимит памяти контейнера не задан).
- **NUMA:** `GPU NUMA ID: N/A` (single node) — pinned-буферы QEngine интерлевируются по узлам (эффективно один).

## 6. Недоступные датчики (фиксирую честно, не выдумываю)

- `temperature.memory` (Memory Junction) — **датчик не отдаётся (N/A)**; подтверждено в замерах 06.12. Отмечен как недоступный.
- Fan 0 % (полупассивное охлаждение карт).
- Load average внутри LXC показывает хостовый — не метрика контейнера.

## 7. Окружение ПО

- **QEngine 1.7.4**, commit `3fe0a6b`, `/root/models-dl/QEngine-174`, сборка CUDA **13.5.37** (nvcc `/usr/local/cuda-13.5/bin/nvcc`), sm_86.
- Тулчейн в CT128: `/usr/local/cuda-13.0` (симлинк `cuda`) и `/usr/local/cuda-13.5`; драйверные либы из host-bind `/opt/nvidia-host` (620.70.06).
- Rootfs CT128: 246G total, занято 217G (**94 %**), свободно **17G** — существовало до начала задачи (веса льются на `/mnt/ai-models`, не в rootfs). Контролирую; кэш QEngine пишет в `~/.cache/qengine`.

## 8. QEngine `FLASH_BOX_REPORT` (сервер `s0-s1-baseline`, старт 2026-12-07 19:08 MSK)

Замер снят при старте QEngine-сервера с `FLASH_BOX_REPORT=1` (tp, ctx 262144, FLASH_MAX_SEQS=1). Полный лог: CT128`/root/qe-lab/s0-s1-baseline/server.log`.

### 8.1 `[box]` — build / драйвер / карты
- Build **3fe0a6b**, CUDA archs **86**, runtime **13050**, driver API **13050**, module loading **EAGER**, watchdog budget 20000 ms.
- Kernel driver: **NVRM 620.70.06** (NVIDIA UNIX Open Kernel Module for x86_64, Release Build Fri Dec 4 08:41:48 MSK 2026).
- **GPU0** RTX 3080 sm_86 (native), 68 SMs, 21.0 GB, bus `0000:01:00.0`, NUMA -1, **PCIe 16.0 GT/s x16 (max 16.0 GT/s x16)**, host→card **24.0 GB/s**.
- **GPU1** RTX 3080 sm_86 (native), 68 SMs, 21.0 GB, bus `0000:C1:00.0`, NUMA -1, **PCIe 16.0 GT/s x16 (max 16.0 GT/s x16)**, host→card **25.4 GB/s**.
- GPU0→GPU1: **peer access no** (perf rank 0, atomics 0), cudaMemcpyPeer (без peer access) **10.6 GB/s**; GPU1→GPU0: peer access no, cudaMemcpyPeer **11.1 GB/s**.
- Карты равны: **28.7 TFLOPS fp16-FMA**, **714 / 712 GB/s** пропускания памяти, 20.7/21.0 GB free; relative speed **1.00/1.00 (even)**.

### 8.2 `[comm]` — топология и пути обмена
- `topology: numa -1,-1 (1 node), PCIe x16,x16, P2P rank 0-1:none`.
- `decode collectives: pinned host memory (no peer access: every collective)` — все decode-коллективы идут через pinned host memory.
- `prefill transfers: host-staged (FLASH_COMM=auto, no peer access)` — prefill-обмены host-staged.
- `host -> card link: 24.7 GB/s (slowest card)` — согласуется с `bwtest` (§3: H2D pinned 24.3–24.7).

### 8.3 `[qflash]` — режим параллелизма и загрузка
- **parallel mode: tp** (auto: «no peer access, but TP not beaten by the margin over the mix»). Probe (8K prompt / 512 reply): prefill TP 1.96 s / B 2.07 s; c=1 TP 4.59 s (195 tok/s) / B 6.35 s (120 tok/s).
- Загрузка: weights 19.7/20.3 s на карту; **n-gram INT8 таблица 51.8 GB pinned** (17.3 s, overlapped); experts на host 19.07/19.03 GB; **готов за ~88 s**.
- Layout (tp): оба worker'а держат **layers 0–47 + head + MTP**; 1283/1282 expert groups per layer; KV period 1024 (каждая карта owns 512 periods); **19.74/19.75 GB на карте + 0.41/0.39 GiB free**.
- Expert budget: 12.80 GiB free → **23822/23892 из 61440** routed groups на устройстве, **37618/37548 host-backed** (эксперты «холодные» в RAM).
- Host RAM plan: MemTotal 214.7 GB, MemAvailable 212.6 GB, reserve 17.2 GB, server base 6.0 GB, engine buffers 1.3 GB; experts host **38.1 GB**, n-gram **51.8 GB pinned**; pinned at start **89.9 GB**; **KV archive 48.0 GB** + pinned prefixes 8.0 GB.

### 8.4 Контекст и serving-параметры (подтверждение 262144)
- `context: requested 262144 tokens, KV pool 262144 tokens, served 262144 tokens per conversation` — **262144 реально обслуживается**.
- `/v1/models`: `max_model_len 262144`, `max_num_seqs 1`, `max_prompt_tokens 262139`, `kv_pool_tokens 262144`, **`kv_cache: "vram"`** (KV в VRAM, FP8 по умолчанию `FLASH_KV_BITS=8`).
- Monitoring: `http://127.0.0.1:9393/` (qetop, /api/stats, /metrics).

### 8.5 Power / temp под реальной инференс-нагрузкой (smoke, 8242-token prompt)
- Во время prefill (util 100 %): **GPU0 280 Вт / 32.7 °C / 1980 МГц**, **GPU1 276 Вт / 33.2 °C / 1920 МГц**. В пределах лимитов (320 Вт / 70 °C), запас до 68 °C — большой.
- Server-side: prefill **3711 tok/s**, gen 40 @ 73.3 tok/s. **SpecDecoding (MTP+Lookup активны): mean acceptance length 2.79, accepted 45.84 tok/s, drafted 93.51 tok/s, acceptance rate 49.0 % (MTP 23/43, lookup 2/8, 14 steps).**
- Полная power/temp-кривая под лестницей Stage 1 — в `telemetry/` (результат Stage 1).

---
*Источники: `nvidia-smi`, `lspci`, `nvidia-smi topo -m`, собственный CUDA-тест `bwtest.cu` (H2D/D2H/P2P), `/proc/meminfo`, `lscpu`, cgroup fs, лог старта QEngine (`FLASH_BOX_REPORT=1`). Сырые файлы: CT128`/root/lab-stage0/` (bwtest.cu, bwtest_load.out, smi_load.csv), CT128`/root/qe-lab/s0-s1-baseline/server.log`.*