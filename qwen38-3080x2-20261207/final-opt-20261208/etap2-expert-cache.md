# Этап 2 — Expert Cache: исследование и эксперименты

Дата: 2026-12-08. Приоритетный этап ТЗ. Контекст: 2×RTX 3080, TP, KV8 в VRAM, seqs=1, ctx 262144,
архив экспертов 19.5 ГБ/карта в host RAM (37.5% групп resident, 62.5% host-backed).

## Инвентаризация FLASH_EC_* (исходники + docs/advanced.md)

| Переменная | Дефолт | Назначение | Применимость к нам |
|---|---|---|---|
| `FLASH_EC_VERIFY` | 0 | Debug: checksum resident-слотов и staging-кольца против host-групп | Не speed-knob; integrity-чек (опц. на финале) |
| `FLASH_EC_MARGIN` | 256 (строк) | Внутренний запас | Защитный, не трогать |
| `FLASH_EC_MARGIN_MB` | 256/карта | VRAM под CUDA graphs + lazy-аллокации | Защитный (ТЗ: не speed-knob) |
| `FLASH_EC_RESERVE` | 0 | Резерв | Не активен по умолчанию |
| `FLASH_EC_SCAN_FULL` | 0 | 1 = старые полные списки выбора (debug) | **0 = fast single-pass уже включён — оптимально** |
| `FLASH_EC_RECLAIM_S/_FAST_S/_ABOVE_S/_ABOVE_MIN/_MAIN_S` | auto/2/0.5/… | Eviction idle-диалогов в host-архив под давлением | **Неактивно при seqs=1** (нет idle-диалогов); релевантно для multitenant (Этап 6) |
| `FLASH_SS_LEND` | 1 | Свободный слот даёт recurrent-state память EC (~69 МБ/слот/карта) | **Неактивно при MAX_SEQS=1** (свободных слотов нет); при seqs=2+ — работает |
| `FLASH_EC_PRIOR` | `<model>/expert_prior.bin` | Файл приоритета экспертов | Файл присутствует в модели — используется движком по умолчанию |
| `FLASH_CTX_FIT` | 1 | Fit при старте: снизить max-ctx под все-experts-on-card | Не срабатывал: ctx 262144 обслужен с host-backed экспертами (см. логи: context served 262144) |
| `FLASH_VRAM_ADAPT` / `QE_VRAM_ADAPT` | 1 | Пул KV сжимается при внешнем заборе VRAM | Защитный; в CT128 внешних потребителей нет |
| `FLASH_PIN_VRAM_MB_PER_GB` | 2 | VRAM на 1 ГБ registered host memory (page tables) | Служебный |
| `FLASH_PF_STAGE_SKIP` | 1 | Prefill: staging только host-backed групп без live-копии | Уже включён (identical weights) |
| `FLASH_PF_STAGE_XMB` | 1024 | Ring staging host-backed групп при prefill | Stage 3 (старое ТЗ): нейтрален |
| `FLASH_KV_CACHE_BLOCKS` | 16384 | Только для FLASH_KV=ram | Нерелевантно (KV=vram) |
| `FLASH_CKPT_TAIL_SNAP` | off | Checkpoints на старте сообщений (off: >10 ГБ host-backed/карта) | Многодиалоговый serving; вне рамок бенчмарка — задокументировано |

## Факты из серверных логов (измерено сегодня)

- `[flash] expert budget`: GPU0 22973 / GPU1 23037 групп resident из 61440; host-backed 38467/38403 (19.50/19.47 ГБ).
- `VRAM pressure: resident expert groups in 392 chunks per card (movable)` — механизм вытеснения при внешнем заборе VRAM активен.
- `[sched]`: prefill-батчи «bound by host-backed expert copies» — expert-копии ограничивают prefill-проходы.
- Stage 9 (старое ТЗ, та же конфигурация): H2D = 66% времени copy; expert-streaming = scheduled работа EC, не idle.

## Выводы

1. **Для single-conversation (seqs=1) дефолты EC оптимальны**: fast-scan включён, reclaim/lend неактивны по
   конструкции (нет idle-диалогов/свободных слотов), защитные параметры не являются speed-knobs (ТЗ).
2. **Единственный измеренный рычаг — число resident experts** (освобождение VRAM): проверен через KV4
   (+1594/+1614 групп, +6.9%) → prefill +1.4-3.8% (механизм подтверждён), но decode −12..−23% на ≤128K
   (acceptance −5..−8 п.п.) → **отклонён** (подробно: `etap4-kv-cache.md`).
3. EC_VERIFY integrity-чек — опционально на финальной конфигурации (блок Этапы 8-9).
4. `FLASH_CKPT_TAIL_SNAP=1` — кандидат для многодиалогового serving (checkpoints на старте сообщений),
   не тестировался (вне рамок однодиалоговых бенчмарков ТЗ); задокументировано как идея.

## Решение

**EC без изменений — дефолты приняты.** Альтернатив (KV4-рычаг, EC_MARGIN_MB reduction, SCAN_FULL=1, RECLAIM-тюнинг)
отклонены: без измеренного выигрыша выше шума / защитные / нерелевантные для seqs=1.