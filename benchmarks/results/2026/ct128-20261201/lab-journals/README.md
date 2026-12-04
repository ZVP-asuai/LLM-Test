# Рабочие журналы CT128 — 30.11, 01.12, 02.12.2026

Перенесены с CT128 04.12.2026 (программа GOLDEN BASELINE, этап 1: сохранить уже проведённые результаты). Это рабочие
заметки исполнителя того времени — числа как записаны, без пересчёта; сводки и решения — в
[журнале репозитория](../../../journal/2026/2026-12-01-ct128-gpu-lab.md) и в
[обзорах архива](../README.md). Сверка хешей с CT128 — `SHA256SUMS` в этом каталоге (все совпали).

| Файл | Что внутри |
|---|---|
| `journal-20261130.md` | 30.11: stock 0.1.69, rebase на v0.2.23, перенос четырёх патчей, выбор X4=0 / lookup16 / affinity-18 / KV 32768 / чанка 32768, QSA Long, MoE occupancy, параллель 2, функциональная квалификация, серия phase2 (adapt, HC_REGION, worker scaling, aux, L2, shared stream, graph priority) |
| `journal-20261201.md` | 01.12: CUDA 13.5 matched, таблица DP4A DFlash2 SM86, route-cache, CPU-пул (mode 7), phase4 prefill, route-shadow, QSA TP1, публикация, QSA Band / Wide Top-K |
| `resume-20261201-qsa-tp1.json` | итог QSA TP1 (tiles, TF32 preconvert) |
| `resume-20261202-qsa-band-wide-micro.json` | QSA Band / Wide Top-K — микро-повтор |
| `resume-20261202-qsa-wide-model.json` | QSA Wide Top-K — полная модель B/A |
| `MASTER-PLAN-20261130.md` | мастер-план лаборатории от 30.11 (исторический документ) |

Журнал 02.12 (Bonsai 2.5, NInfer, DSpine) лежит вместе с результатами:
[ct128-20261202/bonsai-2.5](../../ct128-20261202/bonsai-2.5/README.md). Сырые промпты, ответы и секреты в журналах
отсутствуют (проверено поиском 04.12).
