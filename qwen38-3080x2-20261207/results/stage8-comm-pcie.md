# Stage 8 — Comm/PCIe: FLASH_COMM, QE_DECODE_COMM на 2×3080 без P2P

Дата: 2026-12-07/08, окно 23:42–00:00 (CT128). Сборка: pr56, q6, seqs=1, vram8, tp. Base-контроль в том же окне.

## 0. TL;DR

- **На этом железе все comm-опции сходятся в один путь**: prefill host-staged + decode collectives через pinned host memory. `FLASH_COMM=ce` → fallback на host-staged («no peer access»); `QE_DECODE_COMM=p2p` → **«ignored»** (явная строка лога); `QE_DECODE_COMM=host` ≡ auto.
- **Выигрыша нет и не может быть**: RTX 3080 (consumer) не поддерживает P2P/peer access; cudaMemcpyPeer 10.5-11.2 GB/s идёт через host staging. Auto уже выбирает лучший доступный путь.
- **Текст идентичен во всех конфигах** (EXACT ×3 ×3 промпта) — transport-выбор не влияет на вывод (подтверждает docs про FLASH_QPF_CE=1).
- Пробы ≡ между конфигами (8k pf 3432-3500, 32k 3996-4023, 192k 2877-2887; decode — шум acceptance-лотереи 84-138).
- **Итог: Stage 8 — no-op на этом железе, задокументировано. Comm-путь не является точкой роста для 2×3080 tp.**

## 1. Топология (box-отчёт, все конфиги)

- GPU0/GPU1: RTX 3080 sm_86, 68 SM, 21.0 GB, PCIe 4.0 x16 (16.0 GT/s, max x16), host→card 26.2 GB/s каждая.
- GPU0↔GPU1: peer access **no**, cudaMemcpyPeer 10.5/11.2 GB/s (через host), atomics 0, perf rank 0.
- NUMA: 1 node; P2P rank 0-1: **none**.

## 2. Конфигурации и comm-строки

| Config | env | decode collectives | prefill transfers |
|---|---|---|---|
| s8-base | (auto) | pinned host memory | host-staged (auto, no peer access) |
| s8-ce | FLASH_COMM=ce | pinned host memory | **host-staged (ce → fallback, no peer access)** |
| s8-dchost | QE_DECODE_COMM=host | pinned host memory | host-staged (auto) |
| s8-p2p | QE_DECODE_COMM=p2p | pinned host memory; **«p2p ignored»** | host-staged (auto) |

## 3. Пробы (8k×2 maxtok256, 32k×1, 192k×1 maxtok64)

| Probe | base | ce | dchost | p2p |
|---|---|---|---|---|
| 8k r2 pf | 3491 | 3460 | 3475 | 3500 |
| 8k r2 dec | 123.5 | 108.8 | 124.2 | 105.3 |
| 32k pf/dec | 4023/121.0 | 3996/122.7 | 4011/125.6 | 4012/137.9 |
| 192k pf/dec | 2887/89.7 | 2877/87.7 | 2879/90.2 | 2886/89.9 |
| 192k TTFT | 68.13 | 68.36 | 68.33 | 68.15 |

Prefill/TTFT идентичны во всех конфигурациях (путь один и тот же). Decode — разброс acceptance-лотереи (Stage 7 §2.4), не эффект comm.

## 4. Text-diff

ce/dchost/p2p vs base: **EXACT MATCH ×3 для каждого промпта** (9/9). Transport-выбор невидим в выводе.

## 5. Выводы

1. **Comm-путь исчерпан на этом железе**: единственная доступная конфигурация (host-staged) уже выбрана auto; альтернативы (ce, p2p) недоступны без P2P и игнорируются с явным логом.
2. **PCIe-пропускная способность не является bottleneck'ом для tp на 2 картах** в текущем режиме: host→card 26.2 GB/s на карту, expert fetch + collective exchanges укладываются (prefill 3400-4000 tok/s, decode 105-140 tok/s стабильны).
3. **Единственный путь улучшить comm — железо с P2P** (RTX A6000/4090+ с NVLink или server-class карты): не в рамках текущих 3080.
4. QE_DECODE_COMM=auto оставить (keeps host path; «remeasure» не нужен — путь один).

## 6. Артефакты

- CT128: /root/qe-lab/results/s8-{summary.txt,*.jsonl ×4, s8-text-*/}, run-s8-comm.sh, temp-watchdog12.sh
- Local: results/s8/ (будет pulled), scripts/run-s8-comm.sh
- Серверы остановлены после прогона