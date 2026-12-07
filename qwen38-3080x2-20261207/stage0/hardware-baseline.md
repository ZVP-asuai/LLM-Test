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

## 8. [PENDING — заполняется при старте сервера] QEngine `FLASH_BOX_REPORT`

- При старте сервера с `FLASH_BOX_REPORT=1` зафиксировать: `[box]`-отчёт (build, CUDA archs, driver, per-card PCIe / NUMA / host rate, per-pair peer access и copy rate), строки `[comm]` (topology, P2P data check, prefill transfers, decode collectives), `[qflash] parallel mode`, `[qflash] cards`, `[settings]`.
- Power / temp / clocks **под реальной инференс-нагрузкой** (после запуска модели и прогона baseline).

---
*Источники: `nvidia-smi`, `lspci`, `nvidia-smi topo -m`, собственный CUDA-тест `bwtest.cu` (H2D/D2H/P2P), `/proc/meminfo`, `lscpu`, cgroup fs. Сырые файлы: CT128`/root/lab-stage0/` (bwtest.cu, bwtest_load.out, smi_load.csv).*