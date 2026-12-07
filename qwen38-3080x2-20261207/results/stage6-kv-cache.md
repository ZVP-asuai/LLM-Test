# Stage 6 — KV-cache: FLASH_KV vram/ram × FLASH_KV_BITS 8/4

Дата: 2026-12-07, окно 22:46–23:00 (CT128). Сборка: pr56 (PR#56 + 1.7.4), FLASH_NGRAM=q6, FLASH_MAX_SEQS=1, tp, ctx 262144. Base = s5-q6 (vram8, тот же протокол).

## 0. TL;DR

- **Placement (vram→ram) численно нейтрален**: text-diff ram8 vs base = **EXACT MATCH ×3**; vram4 ≡ ram4 text EXACT ×3. Меняет только биты.
- **KV=ram при ctx 262144 НЕ экономит VRAM**: free −0.31 GiB (indexer 416 MB + block cache 886 MB/карту > освобождённого пула ~1 GB), resident experts −692 (23155 vs 23847), host RAM +13.5 GB (ram8) / +7.5 GB (ram4).
- **KV=ram цена/выгода**: prefill −22-27% на 8k/32k (TTFT +29-36%), 192k prefill ≡, decode нейтрален на ≤32K и **+7-10% на 192k** (96.0/98.7 vs 89.7). Смысл — пул 1.00M позиций (>256K через YaRN, много диалогов), не скорость при 256K.
- **KV_BITS=4 в VRAM**: resident **+1604 групп (+6.7%)** (25451 vs 23847), скорость ≡…+5.6% (192k pf 2954 vs 2881, dec 94.7 vs 89.7, TTFT −2.5%), KV 576 vs 1040 B/layer/token. **Качество: KL 4.95e-2 против FP8 (docs; ≈2× run-to-run шум 2.52e-2), MTP acceptance −3%** — текст расходится с base в начале reasoning (char 40/96/46). Вердикт — за батареей Stage 10.
- **Рекомендация single-conversation ≤256K**: оставить `FLASH_KV=vram`; `KV_BITS=4` — кандидат при прохождении Stage 10 (+6.7% expert cache, +1-5% скорость). Ram-режим — только для >256K/конкурентных сессий.

## 1. Механизм из docs (advanced.md)

| Параметр | Default | Смысл |
|---|---|---|
| `FLASH_KV` | vram | `ram`: пул KV в host RAM (pin при старте, `FLASH_KV_RAM_LAZY=0`); VRAM: indexer keys 416 MB + block cache (16384×4 позиций = 65536, до 886 MB/карту под длинным контекстом, ~3 MB idle); несовместим с pp (откат на tp, Stage 2) |
| `FLASH_KV_BITS` | 8 | `4`: Hadamard-rotated, группы 32 с fp16 scales; 576 vs 1040 B/layer/token; KL vs FP8 4.95e-2 (FP8 run-to-run 2.52e-2); MTP acceptance −3%; «keep FP8 for maximum reach» |
| `--max-ctx` >262144 | — | YaRN scaling; Flash-Next требует `FLASH_KV=ram` |
| `FLASH_KV_RAM_LAZY` | 0 | `1`: pin слэбами 443 MB по мере роста (не тестировали — single-conversation пул всё равно full) |

## 2. Конфигурации и стартовые параметры

| Config | KV | BITS | resident (GPU0) | free GiB | KV host RAM | KV VRAM/карту | RSS |
|---|---|---|---|---|---|---|---|
| s5-q6 (base) | vram | 8 | 23847 | 12.81 | — | пул 262144 | 127.1 GB |
| s6-ram8 | ram | 8 | 23155 | 12.50 | 13.5 GB (1.00M токенов) | 416+886 MB | 140.3 GB |
| s6-vram4 | vram | 4 | **25451** | 13.55 | — | пул ×0.5 | 125.6 GB |
| s6-ram4 | ram | 4 | 24868 | 13.28 | 7.5 GB (1.00M токенов) | 416+491 MB | — |

## 3. Пробы (8k×2 maxtok256, 32k×2 maxtok256, 192k×1 maxtok64; cool 62 перед каждым)

| Probe | base vram8 | ram8 | vram4 | ram4 |
|---|---|---|---|---|
| 8k r2 pf | 3464 | 2684 (−22.5%) | 3470 | 2704 (−22.0%) |
| 8k r2 dec | 117.1 | 122.5 (+4.6%) | 115.6 | 110.7 |
| 8k TTFT r2 | 2.39 | 3.08 (+29%) | 2.38 | 3.06 |
| 32k pf r1/r2 | 4002/3918 | 2931/2890 (−26.7%) | 4041/3978 (+1%) | 2936/2908 (−26%) |
| 32k dec r1/r2 | 122.5/128.0 | 120.5/132.2 | 127.4/132.2 (+4%) | 124.2/126.1 |
| 32k TTFT | 8.21/8.38 | 11.21/11.37 (+36%) | 8.13/8.26 | 11.19/11.30 |
| 192k pf | 2881 | 2829 (−1.8%) | **2954 (+2.5%)** | 2860 |
| 192k dec | 89.7 | 96.0 (+7.0%) | 94.7 (+5.6%) | **98.7 (+10.0%)** |
| 192k TTFT | 68.27 | 69.53 | **66.58 (−2.5%)** | 68.78 |

Наблюдения:
1. **Ram-режим: системные −22-27% prefill на 8k/32k** (TTFT +29-36%), но 192k prefill ≡. Гипотеза механизма: на коротких/средних промптах prefill быстрый (3400-4000 tok/s), фиксированные host-издержки на chunk (запись KV в RAM-пул + indexer) дают заметную долю; на 192k prefill доминируется compute (2881 tok/s, fallback-батчи) и издержки растворяются в общем времени chunks. Точный механизм не установлен — зафиксировано эмпирически.
2. **Ram-режим: decode +7-10% на 192k** — block cache (65536 позиций) покрывает hot-окно attention; на ≤32K decode нейтрален (всё в кэше).
3. **vram4: равномерно +1…+5.6%** — механизм ясен: +1604 resident expert groups (+6.7%) → меньше host-chunks на шаг.
4. Cold r1 во всех конфигах pf 2623-2651 (ram) / 3459-3470 (vram) — graph warmup, как прежде.

## 4. Text-diff (greedy temp0 maxtok256, q_ru/q_code/q_reason)

| Сравнение | Результат |
|---|---|
| ram8 vs base (vram8) | **EXACT MATCH ×3** |
| vram4 vs ram4 | **EXACT MATCH ×3** |
| vram4 vs base | DIFFER ×3 (divergence char 40/96/46 — начало reasoning) |
| ram4 vs base | DIFFER ×3 |

Вывод: **placement (vram↔ram) битово нейтрален; bits (8→4) меняет вывод** (KL 4.95e-2 — ранние tie-flips, как у q6). Тексты coherent, оба completes 256 токенов; качество оценивает Stage 10.

## 5. Выводы и рекомендации

1. **Single-conversation ≤256K (наш кейс): `FLASH_KV=vram`** — ram-режим при том же ctx даёт −22-27% prefill на ≤32K и не экономит VRAM; его decode-выигрыш на 192k (+7-10%) не окупается (TTFT доминирует: 192k total 69.0 base vs 69.4 ram4 — паритет).
2. **`FLASH_KV_BITS=4` — кандидат на adoption**: +6.7% expert cache, +1-5% скорость, −0.5 GB KV VRAM…но KL 4.95e-2 (≈2× шум) и MTP acceptance −3%. **Решение — после quality battery Stage 10** (TZ: «don't accept if speed up but quality down»).
3. **>256K контекст (512K/1M, YaRN)**: возможен только с `FLASH_KV=ram` — если понадобится, ram4 (7.5 GB host) предпочтительнее ram8 (13.5 GB) при вердикте Stage 10 по битам.
4. **Конкурентные сессии**: ram-пул 1.00M позиций на всех — больше headroom, чем vram-пул 262144/диалог; но prefill-цена та же.
5. Взаимодействие с Stage 3 (a0b8 own-tails): не тестировали (ram+vram4 × PFB) — кандидат при смене production-конфига.

## 6. Артефакты

- CT128: /root/qe-lab/results/s6-{summary.txt,ram8.jsonl,vram4.jsonl,ram4.jsonl}, s6-text-{ram8,vram4,ram4}/; run-s6-kv.sh, temp-watchdog10.sh
- Local: results/s6/ (13 файлов), scripts/run-s6-kv.sh
- Серверы s6-ram8/vram4/ram4 остановлены после прогона (GPU free)