# Stage 7 — Speculative decoding: MTP/Lookup, K-sweep, own-tails re-measure

Дата: 2026-12-07, окно 23:04–23:41 (CT128). Сборка: pr56 (PR#56+1.7.4), FLASH_NGRAM=q6, FLASH_MAX_SEQS=1, KV vram8, tp, ctx 262144.

## 0. TL;DR

- **Spec decoding даёт +53-60% decode** на 8k (base 123-141 vs nospec 80-88 tok/s), +42-68% на 32k (128-151 vs 90.5).
- **Главный драйвер — lookup drafts, не MTP**: acceptance lookup 77% vs MTP 16-17% (nolookup AL=1.5 ≈ nospec по скорости). MTP-only не даёт ускорения на этом стеке.
- **K/CONF sweep — в пределах шума**: k1/k2/k3/k4/k5 и CONF=0/1 не имеют надёжного победителя (разброс ±15% между репитами). **Дефолты (FLASH_MTP_CONF=1 adaptive 3-5, K=3, lookup on) — оставить.**
- **Own-tails decode cost ≈ 0** (controlled warmup, §3): a0b8 8k avg 122.2 vs def 114.4 (+7%, в разбросе), 32k ≡ (138.5 vs 137.8). **Ректрация Stage 3 «decode −10…−35% от own-tails» окончательно подтверждена как артефакт warmup/окна.**
- **Документированное поведение движка** (advanced.md:1345): «At temperature 0, two runs can differ where two tokens are nearly tied…» — tie-flips при temp 0 между конфигами с разным acceptance = не баг. Для воспроизводимых текстовых сравнений: `FLASH_ATTN_CHUNK=1` или `FLASH_DETERMINISTIC=1 FLASH_LOOKUP=0`.
- **nospec-конфиг валиден**: MTP_K=0 + FLASH_LOOKUP=0 → строк SpecDecoding нет (drafts выключены), decode 80-90 = чистый autoregressive baseline.

## 1. Механизм из docs

| Параметр | Default | Смысл |
|---|---|---|
| `FLASH_MTP_CONF` | 1 | Adaptive число MTP-черновиков/шаг: KMIN 3 → KMAX 5 по confidence (top-1 prob product ≥ TAU 0.60); «greedy text can differ at near-ties, because the verify width changes»; off в pp; K>5 cap 5, K<3 выключает |
| `FLASH_MTP_K` | 3 | Фикс. число черновиков при CONF=0 |
| `FLASH_LOOKUP` | 1 | Lookup drafts: копирование из ранних частей диалога при повторе токенов |
| `FLASH_DETERMINISTIC` | 0 | 1: fixed-order reductions (медленнее); вместе с LOOKUP=0 для воспроизводимости |
| `FLASH_ATTN_CHUNK=1` | — | Тот же текст независимо от состояния карты (для сравнений/репродукции) |

## 2. Sweep (8 конфигов, 23:04–23:33)

Пробы: 8k×3 (maxtok 256), 32k×1 (256); SpecDecoding stats из server.log.

| Config | env | 8k dec r1/r2/r3 | 32k dec | AL (acc length) | MTP/lookup acceptance |
|---|---|---|---|---|---|
| base | (defaults) | 91.5/123.2/140.9 | 128.1 | 3.01-3.37 | MTP 37%, lookup 77% |
| conf0k3 | CONF=0 | 96.2/129.2/121.0 | 147.9 | 2.81-3.42 | — |
| k1 | CONF=0 K=1 | 95.5/130.2/140.9 | 146.6 | 2.49-2.62 | MTP 60%, lookup 77% |
| k2 | CONF=0 K=2 | 98.2/113.8/130.2 | 133.3 | 2.69-3.01 | — |
| k4 | CONF=0 K=4 | 83.4/116.9/131.6 | 151.3 | 2.73-3.37 | — |
| k5 | CONF=0 K=5 | 97.8/114.6/128.7 | 131.2 | 3.01-3.31 | — |
| nolookup | CONF=1 LOOKUP=0 | 58.1/78.1/84.7 | 81.7 | **1.51-1.54** | MTP **17%**, 131 steps |
| nospec | K=0 LOOKUP=0 | 67.8/80.4/88.2 | 90.5 | — (нет drafts) | — |

Prefill во всех конфигах ≡ (3298-3624 на 8k, 4007-4043 на 32k) — spec не влияет на prefill, как и ожидалось.

Анализ:
1. **Spec vs nospec**: base/nospec 8k = 123-141/80-88 → **+53-60%**; 32k = 128-151/90.5 → +42-68%.
2. **Lookup — основной драйвер**: nolookup (MTP-only) AL=1.5, скорость ≈ nospec (78-85 vs 80-88). MTP acceptance 17% (совпадает с Stage 2 pp-наблюдением «MTP-only acceptance ~17%»). Lookup 77% — почти 4.5× выше.
3. **K-sweep в шуме**: разброс r2/r3 ±15% внутри конфига (97-144) перекрывает межконфигные различия; 32k — один репит. Надёжного победителя среди K=1..5 / CONF=0..1 нет. Дефолты (CONF=1 adaptive) дадут K 3-5 по confidence — разумный компромисс.
4. **Источник разброса**: каждый репит — новый nonce-промпт → другое продолжение → другая draftability (acceptance) → разный decode tok/s. Это же объясняет «плато 125-144» вместо s1-«171-176»: не только warmup, но и acceptance-лотерея репитов.

## 3. Controlled-warmup re-measure own-tails (23:34–23:41)

Протокол (одинаковый для обоих конфигов): fresh server → warmup 3×8k + 3×32k (maxtok 64, discard) → measure 8k×3 (256) + 32k×2 (256); cool 62 перед каждым.

| Config | 8k dec r1/r2/r3 (avg) | 32k dec r1/r2 (avg) | server eval (последние) |
|---|---|---|---|
| s7w-def (default) | 107.9/138.1/97.2 (**114.4**) | 144.1/131.4 (**137.8**) | 130.5/144.3/132.0 |
| s7w-a0b8 (own tails) | 108.9/121.5/136.3 (**122.2**) | 142.3/134.7 (**138.5**) | 137.0/142.6/135.3 |

- **8k: a0b8 +7% к def (в пределах разброса); 32k: ≡ (138.5 vs 137.8).**
- Server-side eval подтверждает bench (±5%).
- **Вывод: own-tails (FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192) НЕ имеет измеримой цены decode.** Цена ~880 static expert groups/карту не конвертируется в потерю скорости в этом протоколе. Ректрация Stage 3 окончательно корректна; победитель Stage 3 (a0b8) сохраняет и prefill-выигрыш (+35.6%/+36.5% на 192K/255K), и нейтральный decode.
- Warmup-гипотеза частично подтверждена: после 6 warmup-запросов decode 97-144 (vs fresh 83-98 r1), но уровень s1-final (~171-176) не воспроизведён — он требовал полной истории ladder (все shapes); к тому же acceptance-лотерея nonce-репитов вносит ±30% variance.

## 4. Рекомендации

1. **Spec decoding: оставить дефолты** (CONF=1, K=3, lookup on) — выигрыш +53-60% decode; K-вариации не дают надёжного улучшения.
2. **Lookup критичен**: не выключать (FLASH_LOOKUP=0 → скорость как без spec). В pp-режиме lookup выключен жёстко (Stage 2) — поэтому pp decode 0.30-0.40×.
3. **Own-tails (a0b8) безопасен для decode** — победитель Stage 3 остаётся победителем без оговорок о decode-цене.
4. **Воспроизводимые текстовые сравнения** (Stage 10): `FLASH_ATTN_CHUNK=1` (или FLASH_DETERMINISTIC=1 + FLASH_LOOKUP=0) — иначе tie-flips между прогонами (документированное поведение).
5. Acceptance-метрики для мониторинга: `[stats] SpecDecoding` (AL, rate, MTP/lookup breakdown) — ground truth качества drafts; AL ~3.0-3.4 в норме для этого стека.

## 5. Артефакты

- CT128: /root/qe-lab/results/s7-{summary.txt,*.jsonl ×8}, s7w-{summary.txt,def.jsonl,a0b8.jsonl}; run-s7-spec.sh, run-s7-warm.sh, temp-watchdog11.sh
- Local: results/s7/ (9 файлов), results/s7w/ (будет), scripts/{run-s7-spec.sh,run-s7-warm.sh}
- Серверы остановлены после прогонов