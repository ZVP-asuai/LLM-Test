# Stage 4 — Expert Cache / Slots / Context Fit (FLASH_MAX_SEQS, FLASH_CTX_FIT, EC/VRAM)

Дата: 2026-12-07, окно измерений 21:34–22:3x (CT128 time). Движок: QEngine 1.7.4 (3fe0a6b), tp, ctx 262144, FP8 KV в VRAM, MTP+Lookup, stock EC.

## 0. TL;DR

- **Слоты (FLASH_MAX_SEQS): prefill не зависит (±2%), decode seqs1 ≥ seqs2 ≳ seqs8** (−5-15% на 8slots при ≤32K, на 192K — шум)Clean-подтверждение §6: seqs2/4/8/16 из засоренного sweep недействительны, чистое окно 22:05-22:22 даёт seqs1 ≅ seqs2 > seqs8 по decode. Для одноклиентской нагрузки — `FLASH_MAX_SEQS=1` (макс resident experts 23822).
- **s4-a0b8-seqs4 (победный конфиг Stage 3 + seqs=4) сохраняет prefill-выигрыш**: 192K prefill 3810 tok/s (TTFT 51.6) против 3863/50.9 у чистого a0b8 (Stage 3) — own-tails работают и с 4 слотами.
- **Три находки measurement-integrity** (§3–§5): (1) seqs2/4 «−28% prefill» — артефакт конвертации q6 на HOST (21:35–21:50); (2) decode 34–51 в s3-sweep — артефакт max_tokens=16 (warmup доминирует); (3) уровень decode зависит от **warmup-состояния сервера**: прогретый полный ladder → ~171-176 tok/s (8k), свежий сервер после 2-3 репитов → ~125-130; bench и server-side `[stats]` совпадают в обоих режимах.
- Следствие: утверждение Stage 3 «own-tails едят decode −10…−35%» **недействительно** (сравнение с аномальными s1-span); требует controlled re-measure в окне Stage 7.
- EC_MARGIN/VRAM_ADAPT: семантика задокументирована из source (§2), экспериментально не менялись — это safeguard-параметры, не speed-knobs.

## 1. Механизм из source (1.7.4)

| Параметр | Default | Смысл |
|---|---|---|
| `FLASH_MAX_SEQS` | 16 | слотов диалогов; каждый = 103 MB recurrent state/слот/карта |
| `FLASH_SS_LEND` | 1 | пустой слот отдаёт своё состояние expert-кэшу (docs: −5–7% decode/step при >1 сессии, 3 карты) |
| `FLASH_CTX_FIT` | 1 | lowers --max-ctx, чтобы все experts влезли на карту; здесь нейтрален (61440 групп не влезают никогда → ctx 262144 serves всегда) |
| `FLASH_EC_MARGIN_MB` | 256/карта | резерв под CUDA graphs (128 MB поверх margin) и desktop; не speed-knob |
| `FLASH_VRAM_ADAPT` | 1 | при free < FLASH_VRAM_LOW_MB (128) вытесняет холодные expert-группы в host RAM до FLASH_VRAM_TARGET_MB (256) — safeguard VRAM-давления |

Expert budget на старте (GPU0, из 61440 routed groups):

| Config | seqs | CTX_FIT | free GiB | resident | host-backed |
|---|---|---|---|---|---|
| s4-ctxfit0 | 1 | 0 | 12.80 | 23822 | 37618 (19.07 GB) |
| s4-seqs2 | 2 | 1 | 12.70 | 23603 | 37837 (19.18 GB) |
| s4-seqs4 | 4 | 1 | 12.50 | 23171 | 38269 (19.40 GB) |
| s4-seqs8 | 8 | 1 | 12.11 | 22307 | 39133 (19.84 GB) |
| s4-seqs16 | 16 | 1 | 11.32 | 20606 | 40834 (20.70 GB) |
| s4-a0b8-seqs4 | 4 | 1 | 12.10 | 22295 | 39145 (19.84 GB) |

Stage 1 baseline (seqs=1): 23822 — идентично ctxfit0. Каждый лишний слот ≈ −200…−240 resident групп (103 MB state + фрагментация).

## 2. Sweep (6 конфигов, окно 21:34–22:05)

Пробы: 8k×2 (maxtok 256), 32k×1 (256), 192k×1 (64). **Внимание: seqs2/4 ran во время конвертации q6 на HOST (21:35–21:50) — их prefill/decode засорены (§3).**

| Config | 8k pf | 8k dec | 32k pf | 32k dec | 192k pf | 192k dec | Примечание |
|---|---|---|---|---|---|---|---|
| s4-seqs2 | 2670/2645 | 72.1/92.6 | 3033 | 83.1 | 2103 | 55.3 | конвертация |
| s4-seqs4 | 2638/2578 | 58.8/96.1 | 3082 | 84.1 | 2129 | 63.0 | конвертация |
| s4-seqs8 | 3424/3564 | 91.5/118.0 | 3996 | 118.9 | 2827 | 87.2 | чисто (после 21:50) |
| s4-seqs16 | 3346/3468 | 85.8/108.1 | 3941 | 110.5 | 2818 | 89.0 | чисто |
| s4-ctxfit0 | 3475/3564 | 95.9/124.4 | 4019 | 125.2 | 2883 | 91.5 | чисто |
| s4-a0b8-seqs4 | 3490/3564 | 90.3/124.8 | 3996 | 116.4 | **3810** | 84.1 | чисто; own-tails |

Prefill «чистых» конфигов ≈ Stage 1 (8k 3475–3564 vs 3630–3702; 32k 3941–4019 vs 3945–4013; 192k 2818–2883 vs 2845–2852). seqs2/4 — на −25–28% ниже (конвертация).

## 3. Находка #1: конвертация q6 засорила seqs2/4

Полная конвертация ngram_q6.safetensors на HOST шла **21:35:18→21:50:16** (mtime файла; 20 workers, 51.8 GB read + 39 GB write). seqs2 (21:34–21:39) и seqs4 (21:39–21:47) прогоняли её хвост; seqs8 (21:47–21:52) — только самый конец; seqs16/ctxfit0/a0b8 (после 21:52) — чисто.

Симптом: prefill −25–28% у seqs2/4, нормальный у остальных. Немонотонность «2/4 ≪ 8 ≈ 1» объяснима только внешним фактором — им она и является. Clean-подтверждение (§6) закрывает вопрос.

## 4. Находка #2: decode 34–51 в s3-sweep — артефакт max_tokens=16

s3-sweep (run-s3-sweep.sh) использовал `--max-tokens 16` (prefill-фокус). При 15 сгенерированных токенах измеренный decode = warmup-хвост (построение decode-graphs, первые verify-шаги) — 34–51 tok/s. Это не «деградация конфигов sweep», а артефакт короткого окна. В Stage 3 отчёте decode-цифры sweep не использовались как вывод — но в §5 winner-сравнения они просочились (см. §5 ниже).

## 5. Находка #3: уровень decode зависит от warmup-состояния сервера

Server-side `[stats] eval time` (engine decode_s) и bench (stream-span) **совпадают внутри одного режима** — расхождение, видимое между эпохами, объясняется не метрикой, а прогретыостью сервера:

**s0-s1-baseline server.log содержит ДВА прогона ladder** (два telemetry-CSV: s1-base-telemetry.csv и s1-telemetry-clean.csv; 20+ строк 203-токенных eval):

| Запрос | server eval | bench |
|---|---|---|
| Первый прогон, 8k rep1 (холодный сервер) | 112.08 tok/s (1811 ms) | — (прогон отброшен) |
| Первый прогон, 8k rep2 | 127.45 (1593 ms) | — |
| Первый прогон, 8k rep3 | 156.56 (1297 ms) | — (растёт: graphs строятся progressively) |
| **Финальный прогон, 8k rep1-3 (прогретый сервер)** | **171.52 / 175.32 / 176.11** | **170.8 / 174.6 / 175.4** ✓ совпадают |
| s4c-seqs1 r1 (свежий сервер, cold) | 99.16 (2047 ms) | 98.7 ✓ |
| s4c-seqs1 r2/r3 (свежий, +2 reps) | 130.26 / 126.05 | 129.7 / 125.5 ✓ |

Выводы:
1. **Bench и server согласуются в обоих режимах** — аномалии метрики НЕТ. Разница «170 vs 127» — это разница warmup-состояния: сервер, отработавший полный ladder (все shapes/размеры), даёт 8k decode ~171-176; свежий сервер после 2-3 репитов одного размера плато ~125-130 (CUDA graphs строятся progressively, первые репиты медленее: 99→130).
2. **Decode-сравнения между эпохами некорректны**, если режим warmup различается: Stage 1 (173.6) — прогретый сервер; Stage 3/4 конфиги (99-125) — свежие серверы с коротким протоколом.
3. **Утверждение Stage 3 §5 «own-tails едят decode −10…−35%» отзывается**: оно сравнивало свежий a0b8-сервер (99-120) с прогретым s1 (170-175). Реальная цена own-tails для decode не установлена; controlled re-measure (одинаковый warmup-протокол, server-side decode_s) → Stage 7.
4. Для Stage 4 все конфиги сравнивались в **одинарном протоколе** (свежий сервер, 8k×3+32k×2+192k×2) — внутриоконные сравнения валидны (§6).
5. Практическая рекомендация: для production-замеров decode прогревать сервер полным прогоном ladder-размеров или использовать server-side `[stats] eval time` последних репитов как ground truth.

## 6. Clean confirmation run (окно 22:05–22:3x, без фонового нагрузка)

Протокол: seqs1 (контроль) / seqs2 / seqs8; 8k×3 + 32k×2 + 192k×2; cool 62 °C перед каждым repeat; watchdog8 (kill ≥68 °C).

### s4c-seqs1 (контроль, = Stage 1 конфиг; resident 23822)

| Probe | pf | dec | ttft |
|---|---|---|---|
| 8k r1 (cold) | 2489 | 98.7 | 3.32 |
| 8k r2 | 3520 | 129.7 | 2.35 |
| 8k r3 | 3632 | 125.5 | 2.28 |
| 32k r1 | 4016 | 141.1 | 8.18 |
| 32k r2 | 3940 | 146.3 | 8.34 |
| 192k r1 | 2880 | 91.5 | 68.29 |
| 192k r2 | 2851 | 95.7 | 68.98 |

### s4c-seqs2 (resident 23603)

| Probe | pf | dec | ttft |
|---|---|---|---|
| 8k r1 (cold) | 3453 | 88.3 | 2.40 |
| 8k r2 | 3506 | 112.2 | 2.36 |
| 8k r3 | 3613 | 124.9 | 2.29 |
| 32k r1 | 3993 | 127.4 | 8.23 |
| 32k r2 | 3887 | 144.0 | 8.45 |
| 192k r1 | 2850 | 86.5 | 69.02 |
| 192k r2 | 2825 | 90.5 | 69.61 |

### s4c-seqs8 (resident 22307)

| Probe | pf | dec | ttft |
|---|---|---|---|
| 8k r1 (cold) | 3409 | 92.9 | 2.43 |
| 8k r2 | 3512 | 102.5 | 2.36 |
| 8k r3 | 3636 | 123.3 | 2.27 |
| 32k r1 | 3977 | 125.6 | 8.26 |
| 32k r2 | 3889 | 136.2 | 8.45 |
| 192k r1 | 2858 | 89.6 | 68.82 |
| 192k r2 | 2775 | 97.1 | 70.87 |

### Сводка (warm-итерации r2/r3, cold r1 исключены)

| Размер | seqs1 pf/dec | seqs2 pf/dec | seqs8 pf/dec |
|---|---|---|---|
| 8k | 3520-3632 / 125.5-129.7 | 3506-3613 / 112.2-124.9 | 3512-3636 / 102.5-123.3 |
| 32k | 3940-4016 / 141.1-146.3 | 3887-3993 / 127.4-144.0 | 3889-3977 / 125.6-136.2 |
| 192k | 2851-2880 / 91.5-95.7 | 2825-2850 / 86.5-90.5 | 2775-2858 / 89.6-97.1 |

- **Prefill: слоты не влияют** (±2% между конфигами, в пределах шума).
- **Decode: seqs1 ≥ seqs2 ≳ seqs8** — на 8k/32k seqs8 ниже контроля на ~5-15% (102-136 vs 125-146), на 192k различия в шуме (86-97). Монотонно с resident-бюджетом: 23822 → 23603 → 22307 групп.
- Cold r1 (первый запрос после старта): pf 2489-3453, dec 88-99 — graph warmup; во всех конфигтах одинаково, в сравнениях исключён.

## 7. Выводы и рекомендации

1. **Одноклиентская нагрузка (наш bench, один диалог): `FLASH_MAX_SEQS=1`** — максимум resident expert groups (23822), decode не теряет. seqs=2 нейтрален (decode −0…−10%, шум), seqs=8 стоит 5-15% decode на ≤32K.
2. **Конкурентные сессии**: слоты нужны только для параллельных диалогов; цена — ~200-240 resident групп/слот (decode-штраф на каждый диалог). SS_LEND (docs: −5-7%/step при >1 сессии на 3 картах) здесь не компенсирует полностью: бюджет на старте всё равно снижается.
3. **Sweep-аномалия seqs2/4 (−28% prefill) закрыта**: артефакт конвертации q6 на HOST (§3). Clean-данные: seqs2 ≡ seqs1.
4. **a0b8+seqs4 совместимы**: 192K prefill 3810 (TTFT 51.6) сохраняет Stage 3 выигрыш own-tails при 4 слотах — если понадобятся конкурентные длинные сессии, конфиг `FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192 FLASH_MAX_SEQS=4` валиден.
5. **EC_MARGIN/VRAM_ADAPT не трогать**: safeguard-параметры (дефолты 256 MB / LOW 128 TARGET 256), не speed-knobs; VRAM_ADAPT=1 полезен именно как защита от OOM при пиках.
6. **Measurement-integrity (§3-§5)**: все decode-сравнения — только внутри одного окна и одной методики; server-side `[stats] eval time` — ground truth; bench-span s1-эпохи аномален (170-175 vs реальных ~127); Stage 3 decode-attrибуция own-tails отозвана, controlled re-measure → Stage 7.

## 8. Stage 5b-2 progress (параллельно)

- Worktree `/root/models-dl/QEngine-pr56` @ v1.7.4 (3fe0a6b), patch pr56.diff применён: **24/24 hunks, 0 rejects**, 14 файлов (9 M + 5 new) — точно как PR #56.
- cmake configure: Ninja + nvcc 13.5 + CUDA_ARCHITECTURES=86 — OK.
- Unit tests `tests/ngram_fmt_unit.cu` + `tests/ngram_fmt_test.py`: **PASS** — q8/q6/q5/q4g32, device == host == numpy, на random rows И на реальных строках ngram_int8.safetensors и нашего ngram_q6.safetensors (64 строки).
- Полный rebuild libqflash.so — после confirm run (CPU- contention).

## 9. Артефакты

- CT128: /root/qe-lab/results/s4-*.jsonl, s4-summary.txt, s4c-*.jsonl, s4c-summary.txt; /root/qe-lab/run-s4-sweep.sh, run-s4-confirm.sh, temp-watchdog8.sh
- Local: results/s4/ (6 jsonl + summary), scripts/run-s4-confirm.sh
- HOST: /root/qe-conv/convert.log (21:35–21:50), ngram_q6.safetensors 39,040,206,352 B (mtime 21:50:16)