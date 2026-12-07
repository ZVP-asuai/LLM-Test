# PR #56 — Q6 N-gram table (FLASH_NGRAM=q6) · provenance

- **PR:** https://github.com/bpx03/QEngine/pull/56 — «Flash-Next: 6-bit n-gram table (FLASH_NGRAM=q6), 12.8 GB less pinned host RAM at INT8 quality»
- **Автор:** lh2892 · **Ветка:** `lh2892:flash-ngram-lowbit` → `bpx03:main`
- **Состояние на 2026-12-07:** open; `mergeable: false (dirty)` — конфликты с текущим main; 7 commits, +677/−50, 14 файлов
- **Head SHA:** `f59770ae5ee190ce07f4a80c61ea25463c5e8705` · **Base (merge-base) SHA:** `8291f8f69784f3f9ec6b652a4b6ca1302eac1304`
- **Извлечение:** `pr56.diff` — полный diff (1004 строк, GitHub .diff endpoint, 2026-12-07); `new-files/` — 5 новых файлов PR (строки без `+`), построчно совпадают со статистикой PR: convert_ngram_lowbit.py 211, ngram_fmt.h 156, flash_kl_compare.py 58, ngram_fmt_unit.cu 75, ngram_fmt_test.py 64.

## Формат q6 (ngram_fmt.h)
Ряд Flash-Next: 160 значений. q6 = **122 B/ряд**: 80 B low-nibbles (значение i: байт i/2, low-nibble для чётных i),
40 B high-2-bit plane (значение i: байт i/4, биты 2*(i%4)), fp16 scale в конце; `x = (u − 32) * scale`.
Сравнение с INT8 (162 B/ряд): таблица 51.8 → **39.0 GB** pinned host RAM.
Ошибка строк vs INT8 (160K выборок, данные автора PR): q6 mean **2.7 %** L2, q5 5.5 %, q4g32 9.1 %.

## Совместимость с QEngine 1.7.4 (предварительно)
- PR базируется на main (~1.7.2+); наш движок — 1.7.4 (tag v1.7.4, commit 3fe0a6b).
- Контекст hunks совпадает по содержимому, но смещён по строкам (напр. загрузка n-gram таблицы: в PR ~3561, в 1.7.4 ~4275) — `git apply` применит с offset; `mergeable=dirty` относится к current main, не к v1.7.4.
- Полный конфликт-чек (`git apply --check` / `patch --dry-run` на дереве 1.7.4) — после Stage 3 sweep (не нагружать стенд).
- `src/flash/ngram_fmt.h` — новый файл (конфликтов быть не должно); правки: flash.cu (3+/3−), flash.h (14+/11−), flash_batch.cuh (1+/1−), flash_capi.cpp (23+/11−), flash_kernels.cuh (7+/14−), flash_main.cpp (15+/5−).

## План применения (Stage 5)
1. Worktree 1.7.4 + apply diff (конфликт-чек), rebuild sm_86.
2. Unit-тесты: `tests/ngram_fmt_unit.cu`, `tests/ngram_fmt_test.py`.
3. Конвертация INT8→q6: `tools/convert_ngram_lowbit.py --format q6` — **на HOST** (в CT128 все mont-точки ro, root-disk 17 GB < 39 GB), venv+numpy, `nice -n 19 ionice -c 3`, вывод в каталог модели на /mnt/ai-models; `--verify` выборочно.
4. Сервер CT128 с `FLASH_NGRAM=q6` → сравнение INT8 vs q6: RAM (51.8→39.0 GB), decode/prefill скорость, KL (tools/flash_kl_compare.py).
5. Если несовместимо — не форсировать (ТЗ Stage 5), зафиксировать причину.
