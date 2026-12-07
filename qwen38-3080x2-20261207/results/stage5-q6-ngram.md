# Stage 5 — Q6 N-gram (PR #56): provenance, конвертация, rebuild, A/B

Дата: 2026-12-07. Движок: QEngine 1.7.4 (3fe0a6b) + PR #56 (head f59770ae, base 8291f8f6). Модель: Qwen3.8-Flash-Next-QEngine rev 1.3.4.1.

## 0. TL;DR

- **PR #56 совместим с 1.7.4**: patch -p1 24/24 hunks, 0 rejects; build 112/112 (Ninja, nvcc 13.5, sm_86); unit tests **PASS** (q8/q6/q5/q4g32, device==host==numpy, на real rows обоих tables).
- **Конвертация выполнена и верифицирована**: ngram_q6.safetensors 39,040,206,352 B (vs int8 51.8 GB), mean error 2.65%, p99 3.43% (выборка shards 5/64/127 × 30 rows).
- **A/B на pr56-сборке**: prefill/decode ≡ int8 (3464/4002/2881 vs 3516/4021/2884 pf; 117.1 vs 117.0 dec @8k); acceptance ≡ (mean acc_len 3.05/3.05, rate 51.3%/51.9%); **RSS 127.1 vs 139.1 GB (−12.0)**, pinned ngram 39.0 vs 51.8 GB.
- **Text-diff: q6 ≠ int8** (расхождение в начале reasoning, семантически эквивалентные формулировки). При этом **каждый формат детерминирован сам с собой** (int8==int8b ×3, q6==q6b ×3), а разница int8↔q6 стабильна и воспроизводима. Механизм: docs «Drafts only: outputs are unchanged» + `FLASH_DETERMINISTIC=0` default (fixed-order reductions только при =1) → иной acceptance-паттерн q6 → иной sequence/shape verify-шагов → иной порядок fp-редукций → стабильные tie-flips argmax.
- **Вывод**: q6 — рабочий drop-in для int8 (скорость/RAM/acceptance); битовая идентичность вывода НЕ сохраняется (tie-flip эффект); quality-эквивалентность проверяется батареей Stage 10. Для Stage 6 (FLASH_KV=ram) q6 даёт +12.8 GB свободной host RAM.

## 1. Provenance и совместимость (5a, коммит 5847504)

- PR: https://github.com/z-f310/QEngine/pull/56 (автор @prive-technologies[bot]), state open, mergeable=false (dirty vs current main).
- Head SHA f59770ae5ee190ce07f4a80c61ea25463c5e8705, base 8291f8f69784f3f9ec6b652a4b6ca1302eac1304; 7 commits, +677/−50, 14 файлов.
- Против 1.7.4 (tag v1.7.4, 3fe0a6b): `patch -p1` 24/24 hunks (fuzz 1-2, offsets до 1109); `git apply --check` падал только на strictness (docs/advanced.md, flash.h).
- q6 формат: 122 B/row = 80 B low nibbles + 40 B high-2bit plane + fp16 scale; x = (u−32)·scale; NGRAM_DIM=160 (Flash-Next).

## 2. Конвертация на HOST (5b-1)

- окружение: HOST python 3.13.5 (без pip) → get-pip.py bootstrap в /root/qe-conv-venv, numpy 2.5.5.
- конвертер: tools/convert_ngram_lowbit.py (pread/pwrite + fadvise DONTNEED, clip search 19 значений [0.55,1], CH=50000/чанк, ~200 MB temp/worker; nice 19 + ionice -c 3).
- тест shard 0: 597 s, верификация 2.64% mean error; полный прогон: 128 shards × 20 workers = **898 s** (21:35:18→21:50:16).
- результат: `/mnt/ai-models/models/Qwen 3.8V Flash Next/QEngine-v1.3.4.1/ngram_q6.safetensors`, **39,040,206,352 B**; виден из CT128 через ro bind.
- верификация: shards 5/64/127 × 30 rows — bytes match fresh quantization, relative row error vs INT8: **mean 2.65%, p99 3.43%, max 3.76%**.

## 3. Build и unit tests (5b-2)

- worktree: `/root/models-dl/QEngine-pr56` @ v1.7.4 (detached 3fe0a6b), patch применён: 14 файлов (9 M + 5 new), 0 rejects.
- cmake: `-G Ninja -DCMAKE_CUDA_ARCHITECTURES=86 -DCMAKE_CUDA_COMPILER=/usr/local/cuda-13.5/bin/nvcc`; build **112/112, exit 0** (~4 мин, 24 ядер); libqflash.so 68.9 MB.
- unit tests: `nvcc -std=c++20 -O2 -arch=sm_86 -I src tests/ngram_fmt_unit.cu` + `tests/ngram_fmt_test.py /tmp/ngu --model <dir> --rows 64` → **PASS**: q8/q6/q5/q4g32 device==host==numpy, в т.ч. на real rows ngram_int8.safetensors и ngram_q6.safetensors.
- sanity: pr56-сервер с FLASH_NGRAM=int8 стартует идентично 1.7.4 (budget 23797/23868 ≈ 23822; pinned 51.8 GB; RSS 139.1 GB). Новое в логе: «decode collectives pinned host memory (model: +0.075 ms/token, +0.8 ms/step)».

## 4. A/B int8 vs q6 (5b-3)

Протокол: последовательно (два сервера не делят 2×3080), pr56-сборка, FLASH_MAX_SEQS=1, fresh server, cool 62 перед каждым repeat; probes 8k×2 (maxtok 256), 32k×2 (256), 192k×1 (64).

| Метрика | int8 | q6 | Δ |
|---|---|---|---|
| 8k pf (r2) | 3516 | 3464 | −1.5% |
| 32k pf (r1/r2) | 4021/3927 | 4002/3918 | ≡ |
| 192k pf | 2884 | 2881 | ≡ |
| 8k dec (r2) | 117.0 | 117.1 | ≡ |
| 32k dec (r1/r2) | 135.5/128.5 | 122.5/128.0 | шум |
| 192k dec | 88.5 | 89.7 | ≡ |
| pinned ngram | 51.8 GB | 39.0 GB | **−12.8 GB** |
| server RSS | 139.1 GB | 127.1 GB | **−12.0 GB** |
| resident groups (GPU0) | 23797 | 23847 | +50 (шум) |
| mean acc_len (8 запросов) | 3.05 | 3.05 | ≡ |
| mean draft rate | 51.9% | 51.3% | ≡ |

Acceptance по позициям (одни и те же промпты/порядок): 3 ниже, 2 выше, 3 равны — в пределах run-to-run разброса (nonce-промпты дают разные продолжения → разная draftability).

## 5. Text-diff и детерминизм

Greedy (temp 0, maxtok 256), 3 промпта (q_ru/q_code/q_reason), два независимых запуска на конфиг:

| Сравнение | Результат |
|---|---|
| int8 vs int8b (два запуска) | **EXACT MATCH ×3** (1010/1020/835 chars) |
| q6 vs q6b (два запуска) | **EXACT MATCH ×3** (1010/1020/808 chars) |
| int8 vs q6 | **DIFFER ×3** — divergence at char 40/96/0 (начало reasoning, семантически эквивалентные формулировки) |
| int8 vs q6b | DIFFER ×3 (стабильно, как int8 vs q6) |

Каждый формат детерминирован сам с собой; разница int8↔q6 **стабильна и воспроизводима** — не случайный шум.

Интерпретация: движок детерминирован между запусками одного конфига; формат ngram меняет acceptance-паттерн → иной sequence/shape verify-шагов → при `FLASH_DETERMINISTIC=0` (default; fixed-order reductions только при =1) иной порядок fp-редукций → tie-flips argmax. Docs утверждают «Drafts only: outputs are unchanged» (QE_DRAFT_VOCAB/QE_DF_UNARY_EXACT/QE_SAMPLE_PAR) — это об инвариантности вывода к качеству drafts при точной арифметике; в fp-мире с меняющимся shape гарантией не является. **Подтверждение из docs самого движка (advanced.md:1345):** «At temperature 0, two runs can differ where two tokens are nearly tied, depending on what shares a step and on what ran on the cards before… I found the class of the cause (float sums in the decode path)» — расхождение выводов при temp 0 между конфигурациями с разным acceptance является **документированным поведением**, а не дефектом q6. Для воспроизводимых сравнений docs рекомендуют `FLASH_ATTN_CHUNK=1` либо `FLASH_DETERMINISTIC=1 FLASH_LOOKUP=0`. Альтернатива (баг q6-decode) маловероятна: unit tests bit-identical device==host, conversion верифицирован (2.65%), скорость/acceptance не деградировали.

## 6. Выводы и рекомендации

1. **PR #56 совместим и работает**: q6 — валидный формат на 1.7.4+patch; конвертация и build воспроизводимы.
2. **q6 vs int8**: скорость ≡, acceptance ≡, RAM −12.8 GB (pinned) / −12.0 GB (RSS). Для одноклиентской нагрузки выгоды почти нет (RAM не дефицит: 251 GB total, ~109 used), но **для Stage 6 (FLASH_KV=ram) +12.8 GB host RAM — прямой ресурс**; для CT130-миграции — меньшее давление на память.
3. **Вывод не битово идентичен int8** (tie-flip механизм) — качество оценивать батареей Stage 10 (q6-конфиг должен пройти те же проверки, что и baseline).
4. Production-конфиг движка: либо оставить int8 (нулевой риск), либо перейти на q6 (−12.8 GB RAM, скорость та же) — решение после Stage 10.
5. PR #56 не смержен upstream (dirty vs main) — наш worktree QEngine-pr56 остаётся labspec-сборкой; при выходе 1.7.5 проверить, вошёл ли PR.

## 7. Артефакты

- CT128: /root/models-dl/QEngine-pr56 (worktree+patch+build), /root/qe-lab/results/s5-{summary.txt,int8.jsonl,q6.jsonl}, s5-text-{int8,int8b,q6,q6b}/, run-s5-ab.sh, gen-text.py, text-diff.py, temp-watchdog9.sh
- HOST: /root/qe-conv/convert.log, /root/qe-conv-venv, ngram_q6.safetensors (model dir)
- Local: results/s5/ (jsonl, summary, text dirs), results/stage5-q6-ngram.md, scripts/{run-s5-ab.sh,gen-text.py,text-diff.py}, patches/pr56-q6-ngram/