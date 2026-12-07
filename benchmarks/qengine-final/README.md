# CT128-QE-FINAL-v1 — финальная оптимизация QEngine+Qwen4 и лестница контекста 8K→512K

Продолжение CT128-QE-OPT-v1 (2026-12-07). Не начинаем заново: используем
`benchmarks/results/2026/ct128-20261207/qengine-opt/REPORT-RU.md`.

## Итоговая конфигурация (проверяем фактическое применение!)
QEngine 1.7.3 + Qwen4-35B-A3B **A-KF**, `FLASH_KV_BITS=4`, `FLASH_MAX_SEQS=1`,
MTP/DFlash2 auto, `--vision 1`, `--max-ctx 512K`, reasoning **xhigh** (в
payload!), temp 0 / top_p 1. Power Limit не трогаем, GPU ≤ 70 °C.

Исправляем два расхождения прошлой серии:
1. **xhigh**: runner подставлял `reasoning_effort` из конфига движка (дефолт
   `high`); значения из tasks.json никогда не уходили — паспорт честно
   показывал `high`. Теперь `reasoning_value: "xhigh"` в engines.json у всех
   движков + A/B-проверка `qf_verify.py` (один prompt, high vs xhigh, счёт
   reasoning-токенов tokenizer'ом) — xhigh должен давать заметно больше
   reasoning.
2. **256K без KV4**: qe8 стартовал без `FLASH_KV_BITS=4`; в этой серии все
   окна (включая 256K) идут на финальном профиле с KV4.

## Модель/движок и 384K/512K
`config.json` модели: `max_position_embeddings = 1 048 576`, rope_theta 1e7 —
512K **родной**, без RoPE-скейлинга. Документация QEngine: `--max-ctx 512K`
поддерживается на одной карте (часть экспертов в host RAM), выше 262 144
углы RoPE считаются в двойной точности (`FLASH_ROPE_ACC`). Скрытое усечение
контролируем по `usage.prompt_tokens == verified_tokens` и `finish_reason`.

## Матрица окон
Окна: 8K/16K/32K/64K/128K/192K/256K/384K/512K (8 192 … 524 288).
Входной корпус: T(W) = W − RESERVE, RESERVE = 9 216 (W ≥ 32K), 4 096 (8K),
8 192 (16K). Фиксируем отдельно: окно W, фактический вход (оркал-токенизатор
UD GGUF + SHA256), completion (usage), reasoning/visible (tokenizer.json +
библиотека tokenizers, CPU, вне измерительного окна).
Задания (2 повтора, seed различается по окну — иначе KV-префикс-кэш делает
следующие окна ложно «тёплыми»):
- `lc01-multi-needle` — точные факты по всей длине, включая последние 5%;
- `lc02-fault-search` — поиск неисправности, противоречия, причинность;
- `lc06-engineering-report` — развёрнутый отчёт, рубрика полноты/фактов;
- `code-small` — только на 32K/128K/256K/512K; скорится НЕЗависимыми
  тестами `qf_code_tests.py` (реализация спецификации normalize, ~20 assert)
  плюс самопроверка модели справочно.

## Этапы
1. `gen` — генерация 9 окон (оракул llama на CPU, `--n-gpu-layers 0`, чтобы
   не трогать VRAM и не шуметь в GPU-окнах).
2. `qf_verify.py` — паспорт конфигурации (строки запуска движка: контекст/KV/
   reasoning probe/vision) + high-vs-xhigh A/B на 32K.
3. `ladder` — qf-final по всем окнам (холодный контекст; кэш-просечки ловит
   `cached_tokens > 0` → пометка `warm_leak`, в холодный рейтинг не входит).
4. `opt` — на 32K/128K/Wmax: qf-mtp (FLASH_DFLASH=0) и qf-kvfp8 (без KV4)
   против авто+KV4 из ladder; один фактор за испытание, 2 повтора.
5. `warm` — на Wmax многошаговый диалог (4 реплики) ×2, фиксация cached.
6. `score/tokstats/summarize/report` — скоринг (рубрики/exact/код-тесты),
   токенизация reasoning/visible, сводка, REPORT-RU.md + интерактивный
   REPORT.html (SVG-графики метрик от размера окна).

## Метрика на каждое испытание
TTFT(engine), TTFT(visible), prefill t/s, decode t/s, total, reasoning/visible
токены, качество, VRAM/RAM, GPU/CPU утилизация, PCIe rx/tx, temp core/hotspot/
mem junction, avg/max power, энергия Дж/запрос, acceptance rate (последняя
строка SpecDecoding из лога движка в окне запроса), CUDA/OOM.

## Ограничения
Только CT128, одна RTX 3090. HOST/production не трогаем. >70 °C — стоп.
15 минут/одна целенаправленная попытка на проблему, иначе — фиксация и
движение дальше. Холодные испытания без KV-повторов; тёплый — отдельным
зондом. Модель офлайн, без инструментов/RAG/FC.

Результаты: `benchmarks/results/2026/ct128-20261208/qengine-final/`.
