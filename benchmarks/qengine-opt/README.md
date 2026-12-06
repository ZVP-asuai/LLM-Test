# CT128-QE-QWEN4-OPT-v1 — оптимизация QEngine + Qwen4-35B-A3B (одна RTX 3090)

Направление после LC128K. Цель — максимальный баланс качества, скорости и
энергопотребления. Основное квантование **A-KF** (чекпойнт 44 GiB,
/root/models-dl/qengine-akf, QEngine 1.7.3); **UD-IQ4_XS (llama-b12977) — только
контроль качества** на тех же задачах. Стенд CT128, одна GPU, ≤70 °C
(watchdog раннера), Power Limit не трогается. Reasoning **xhigh** (валидные
значения Qwen4-шаблона в QEngine: xhigh/high/low/off). temp 0, top_p 1.
Модель — офлайн, без инструментов/интернета; Z-Code получает только результаты.
Правила: один фактор за конфигурацию, 2 повтора на задачу, ≤15 мин на проблему,
не превращать в бесконечную оптимизацию.

## Инструментарий
Тот же проверенный стек LC128K (watchdog температуры, телеметрия 2 Гц,
resume по ok+sha256, finish_reason, ответ = видимый content):
`tools/lc-runner.py` + `lc_scorer.py` (+ score_code) + `lc_summarize.py`,
корень `/root/qeopt` (engines.json, tasks.json, prompts/, results/).
Промты lc01/lc06 — переиспользованы из корпуса LC128K v1.2 (ровно 131072
токена с шаблоном); 262K-зонд — расширенный корпус (input 261120).

## Ядро задач (все конфигурации)
| id | контекст | max_tokens | scoring |
|---|---|---|---|
| lc01-multi-needle | 131 072 | 1024 | exact_json_fields |
| lc06-engineering-report | 131 072 | 8192 | engineering_report_rubric (xhigh может удлинить ответ; пороги слов не менялись) |
| code-small | ~1 КБ | 4096 | structural+pytest: код-блок есть, тесты модели проходят (stdlib, self-check) |

Контроль качества: ctrl-llama (UD-IQ4_XS, xhigh) на том же ядре — один прогон;
качество A-KF сравнивается с ним и между конфигурациями (rubric/pytest).
«Не ухудшай качество ради скорости»: конфигурация не принимается, если lc01/lc06
не проходят или rubric ниже базы.

## Лестница конфигураций (один фактор)
1. **qe0-base** — штатный A-KF: нативный MTP + DFlash2-auto (drafter
   `<dir>/dflash2/model.safetensors` присутствует — авто-переключение по
   приёмистости на беседу; Russian→MTP, code→DFlash2).
2. **qe1-mtp** — `FLASH_DFLASH=0` (только MTP head) vs base → эффект DFlash2/auto.
3. **qe2-dflash-priority** — вынужденный DFlash2 там, где авто выбирает MTP
   (Russian): сравнение приёмистости (server.log) и E2E; фиксация «auto —
   правильно» или иной находки.
4. **qe3-kv4** — `FLASH_KV_BITS=4` (KV 4-bit вместо FP8): decode/E2E/энергия +
   качество-гейт; VRAM-бонус для 262K.
5. **qe4-experts-ram** — `FLASH_CTX_FIT=0` (часть экспертов в host RAM): быстрый
   зонд lc01×2 (ожидаем минус скорость, плюс VRAM).
6. **qe5-parallel** — без смены конфига: 2 и 3 одновременных lc01 (сквозная
   пропускная способность, E2E каждого, энергия на запрос, качество одного).
7. **qe6-int6** — чекпойнт A-INT6 (2 карты по докам; на одной — эксперты в host
   RAM ~−40%): прогон ядра; решение «ресурсы позволяют» по факту E2E/энергии и
   качества (KL 0.041 vs 0.072). Скачать только если остаток диска позволит
   (/mnt/models-store, 285 G свободно).
8. **qe7-vision-fc** — `--vision 1`: локальное изображение (TTFT编码, внятность
   описания, регресс lc01×2); FC: tools round-trip (корректный tool_call JSON,
   аргументы по числам из промпта), без интернета у модели.
9. **qe8-full-ctx** — полный рабочий контекст 262 144: input 261 120 токенов
   (256K-корпус), lc01×2; старт с `FLASH_MAX_SEQS=1` при нехватке KV-пула
   (задокументировать); finish_reason без усечения.

## Регистрация
Логи конфигураций: `/root/qeopt/logs-$ID.log`; результаты:
`results/$ID/` (raw.jsonl, run.json с env/флагами в conditions, scores.json,
telemetry.csv, server.log). Итоговый A/B-отчёт:
`benchmarks/results/2026/ct128-20261206/qengine-opt/REPORT-RU.md` + summary.json.
Итоговый профиль — блок «Optimal profile» в отчёте (флаги+env, ожидания по
метрикам, оговорки).
