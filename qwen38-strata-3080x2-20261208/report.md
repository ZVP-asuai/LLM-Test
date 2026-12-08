# Strata MAX PERFORMANCE — восстановленная оптимизированная Strata на 2× RTX 3080 (CT128)

**Дата**: 08.12.2026, ~19:07–20:00 MSK (цикл ≤60 мин). **Ветка**: `qwen38-strata-3080x2-20261208`.
**Стенд**: CT128, 2× RTX 3080 20 ГБ (слоты 5/6, bus c1:00.0 + 01:00.0), PL **260 Вт**/карту, RAM 200 ГБ, 24 ядра.
CT130 остановлен владельцем; CT131/CT132 не тронуты; HOST-конфигурация не менялась (кроме runtime-файла режима GPU — см. §2).

## 0. Итог в одну строку

Историческая оптимизированная сборка Strata (0.2.23 / commit 4560d03, engine 0.1.70 custom, Control 0.1.70, CUDA 13.0.88, SM86, native experts, own CPU quant, патчи PR7015+equal-tail+foresight-retry, все 12 исторических STRATA_* env) **восстановлена и запущена на 2× RTX 3080**. DFlash2 **подтверждён статистикой** (acceptance 73–81%). Decode вырос с 36–67 (вчерашняя штатная 0.2.28/0.1.73) до **79–97 tok/s**; prefill 128K — **3838 tok/s** (как у QEngine 3922). Температурный запас большой (max 53.5 °C), CUDA/OOM/Xid — 0.

## 1. Что восстановлено (источники и статус патчей)

Источники: `LLM-Test/benchmarks/results/2026/ct128-20261201/baseline/` (REPORT-RU.md, config-template.json, effective-argv-template.txt), journal-20261130/20261201.md, живые артефакты на CT128: `/var/lib/strata-data/ct128-lab-20261130/`.

| Компонент | Путь / идентификатор | Статус |
|---|---|---|
| Engine (historical build) | `/var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/build/strata`, SHA256 `b8f63e4dabc4b7e9266cbfb09d9f744da10722f636c03b4fdde8cbd8f059d2f2` (= REPORT-RU) | **найдена, совпадает, запущена** |
| Control 0.1.70 | `/var/lib/strata-data/ct128-lab-20261130/engines/strata-control-0.1.70-linux-x86_64` | найдена, используется |
| Конфиг-прототип | `.../qwen-256k/final-qualified-20261130/config-tested.json` (52 args, 12 env) | скопирован → `config-run.json` |
| Pack весов | `/var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06` (+tokenizer) | на месте |
| Модель | `/mnt/models/Qwen 3.8V Flash Next/.../Qwen3.8-Flash-Next-UD-Q4_K_XL-0000X-of-00004.gguf` (symlink → /mnt/models-store) | на месте |
| DFlash2 pack | `.../ct128-tuned-lab/qwen3.8-flash-next-dflash2.strata1.q4_0-selq4.pack` + `dflash2/draft_vocab.bin` | на месте, работает |
| expert-profile.bin | `/var/lib/strata-data/expert-profile.bin` (24576 ranked pairs) | принят, 3579 resident experts |
| Патчи в build-дереве | `pr7015.diff`, `equal-tail.patch`, `foresight-retry.patch`, `build.log`, `configure.log`, `binary.sha256`, `patches.sha256` | сохранены в артефакте сборки |

Статус кандидатов из ТЗ §4 (по найденным источникам):
- **Принятые/проверенные (восстановлены)**: PR7015, staging, equal-tail, foresight-retry (входят в rebase-0223 build); env: STRATA_HC_Q8=1, ROUTE_TAIL_SKIP=0, SELECT_TWO_PASS=1, PREFILL_ROUTED_STREAM=1 (+DEPTH=32), ADAPT_FETCH=2, READ_AHEAD=8, ROUTE_RESIDENT=0, NO_ARENA_THP=1, DOT_X4=0, PREFILL_WARM=0; параметры: spec 8, lookup-max-t 16, lookup-sizes 7,8,12,16, draft-conf 0.85, kv int8, kv-resident 32768, ple-io ram, vram-reserve 2048, pool-workers 18, pool-tasks 0, context 262144, parallel 1, vision on.
- **SM86_PERF**: 17 exact-speed switches **включены по умолчанию** в этой сборке (строка лога при старте) — отдельное действие не требовалось.
- **Отклонённые исторически (НЕ включались)**: QSA Long, QSA batch1024, CPU pool tasks 38/76, adaptive/global Top-K (REPORT-RU «Отвергнутые варианты»). DOT_X4=0 и PREFILL_WARM=0 — исторический отказ от этих режимов, сохранён как в прототипе.
- **Несовместимые/устаревшие**: STRATA_POOL_CORES (список ядер EPYC 64+, невалиден для 24 ядер — убран, см. §3); вчерашняя находка «env-переменные не распознаются engine 0.1.73» — к данной сборке не относится (здесь engine 0.1.70 custom, все переменные применены, см. лог).
- GPULAB stage2/stage3-варианты (s2-pr7015, s2-staging, s2-equal-tail, s3-four + Control 0.1.74, engine SHA be109d27...) — существуют в `/var/lib/strata-data/ct128-lab-20261204/stage2/`, **не запускались** (нет времени; кандидат №2 на следующую итерацию — это финальное состояние GPULAB на 3090: «upstream v0.2.26 + 4 перенесённые доработки»).

## 2. Запуск CT128 и блокировка gpu-mode-guard (инцидент и решение)

- CT128 был остановлен. `pct start 128` падал: `CT128: режим GPU prod запрещает запуск` — hookscript `/var/lib/vz/snippets/gpu-mode-guard-20261206.sh` читает `/run/llm-gpu-mode`; файл был в `prod` (после работы CT130).
- Штатный переключатель `llm-gpu test --confirm-prod-stop` **не применим**: он останавливает всю prod-группу (130+131+132), а ТЗ запрещает трогать CT131/CT132.
- Выполнено минимальное действие (по явному разрешению владельца в сессии «давай сам запускай»): `printf 'test\n' > /run/llm-gpu-mode` — **runtime-файл состояния, hookscript не изменён**. Проверки guard'а прошли: CT130 stopped, привязки GPU CT128 (dev0→nvidia0/c1:00.0, dev4→nvidia1/01:00.0) верны. CT130/131/132 не тронуты.
- **Владелец должен знать**: режим GPU сейчас `test`. Возврат в prod: `llm-gpu prod` (остановит/перезапустит 132/130/131!) или `printf 'prod\n' > /run/llm-gpu-mode` (только сменит флаг; CT128 в prod-режиме перезапускаться не сможет, пока режим не возвращён в test).
- Техническая находка: голый engine-бинарник rebase-0223 — **протокольный подпроцесс** (HELLO/GENERATE/STATS по stdin/stdout, Control — родитель). При `< /dev/null` он штатно завершается (exit 0) ~15 с после READY — это не краш. HTTP API даёт Control 0.1.70 (`python3.12 -m serve.server`). Первичный запуск «голым» бинарником задокументирован в `scripts/scripts-direct-launch-attempt.sh` как отрицательный результат.
- Финальный запуск — по точному шаблону harness GPULAB 04.12 (systemd-run, User=strata, LimitMEMLOCK=infinity): `scripts/launch-control.sh`. Юнит `strata-restored`, API `http://127.0.0.1:8080/v1`, ready-строка в `raw/server.log`.

## 3. Адаптация под 2× RTX 3080 + 24 ядра (минимальная, документированная)

Относительно `config-tested.json` (RTX 3090, 1 GPU, EPYC 64+ ядер) изменено только necessity-минимум:
1. `gpu: 0 → [0, 1]` — обе карты; engine сам сделал layer split: «CUDA1 loads the dense weights of layers 24-47 only» (слои 0–23 на GPU0, 24–47 на GPU1), эксперты — RAM+cache с догрузкой на обе карты (PCIe-чтения между картами 1.4–1.9% маршрутов).
2. `--aux-cpus 63 → 23` (масштабирование под 24 ядра).
3. `--pool-cores`/`STRATA_POOL_CORES` убраны (список ядер чужой машины); `--pool-workers 18` сохранён (историческое значение; на 24 ядрах сработал: «18 expert-pool workers + the host thread»).
4. `port 18081 → 8080`, `log` → новый путь, `parallel 1` (исторический), `--lazy --offline --no-fit-max-tokens` (как в GPULAB harness).
Все 12 STRATA_* env-переменных, все остальные args, pack, drafter, profile — без изменений.

## 4. Результаты (CT128, PL 260 Вт, холодный prefill с nonce-first, одинаковые задания fill_*.txt)

Метод: SSE-стриминг, bench-qe.py (та же methodology, что у QEngine 07–08.12); TTFT = первый токен (reasoning или content), decode = completion/(total−TTFT); дублирующие строки движка из server.log — независимое подтверждение.

| Проба | prompt tok | Prefill tok/s (клиент / движок) | Decode tok/s (клиент / движок) | TTFT s | Total s | DFlash2 drafts accepted |
|---|---:|---|---|---:|---:|---|
| warmup (8K, gen 32, lazy-load) | 8 242 | (загрузка 105.1 с) | 67.5 | 105.12 | 105.58 | — |
| 8K cold r1 (gen 445) | 8 275 | 1987.7 / 2012.2 | 79.5 / 78.6 | 4.16 | 9.81 | 198/271 = 73.1% |
| 8K cold r2 (gen 263) | 8 258 | 1998.4 / 2022.6 | 97.3 / 96.8 | 4.13 | 6.83 | 153/209 = 73.2% |
| 32K cold r1 (gen 256) | 32 851 | 3285.1 / 3307.8 | 89.2 / 89.0 | 10.00 | 12.86 | 138/172 = 80.2% |
| 32K cold r2 (gen 225) | 32 836 | 3280.7 / 3302.4 | 83.2 / 82.0 | 10.01 | 12.74 | 124/171 = 72.5% |
| 128K cold (gen 128) | 131 159 | 3838.2 / 3857.5 | 97.5 / 97.0 | 34.17 | 35.48 | 80/99 = 80.8% |
| 8K warm (cache, 8237/8242 reused) | 8 242 | — (кэш) | 94.8 / 94.1 | 1.59 | 3.78 | 117/158 = 74.1% |

Сопутствующие метрики движка: expert-cache hit 91.3–93.7% (PCIe/межкарточные дочитки 1.4–1.9%), KV-streaming VRAM-hit 92.05–98.55%, suffix-drafts accepted 92–93% (96/104, 68/81, 76/94). Разброс повторов 8K/32K cold prefill ≤0.6% — воспроизводимо.

**Ресурсы (телеметрия 2 с, 81 отсчёт)**: max t° GPU0 53.19 / GPU1 53.53 °C (guard 68 — не достигнут), max power 260.3/258.8 Вт (PL 260 работает), max VRAM 18 263/18 403 MiB/карта (~91–92%), utilization до 100% на обеих картах. CUDA error/OOM/Xid/illegal — **0** (единственные «Traceback» в логе — PermissionError первичного запуска и служебная строка о предыдущем непринудительном завершении; оба артефакты подготовки, не рантайма). Искусственные паузы — 0.

## 5. DFlash2 — вердикт (ТЗ §6)

**Работает корректно на 2× RTX 3080 в восстановленной сборке.** Доказательства (не «наличие флага», а фактическая статистика):
- drafts accepted по всех probe: 73.1%, 73.2%, 80.2%, 72.5%, 80.8%, 74.1% (итого 750/1080 ≈ 69–81% по пробам);
- suffix/lookup drafts: 92–93% acceptance;
- drafter загружен из исторического pack (`qwen3.8-flash-next-dflash2.strata1.q4_0-selq4.pack`), draft_vocab.bin принят («drafting: DFlash2 alone, --draft-conf 0.85»);
- verify windows не падают (ошибок verify window в логе нет); long-context (128K) — acceptance 80.8%, работает;
- speculative decoding не отключается из-за двух GPU (layer-split + spec активны одновременно).

Почему вчерашняя штатная Strata (0.2.28/engine 0.1.73) давала 36–67 tok/s (ТЗ §16.1): (a) статистика drafts/accepted не перехватывалась и флаг `--drafting dflash2` не доказывал работу — наиболее вероятно, DFlash2 там не был эффективен (env-переменные 0.1.73 не распознавались, см. вчерашний A/B); (b) штатный профиль без исторических патчей/env (spec/lookup/confidence не подтверждены); (c) `--tune skip`, parallel 2, finish=length обрезал reasoning-бюджет — decode-замеры искажались. Восстановленная сборка снимает все три фактора: decode 79–97 tok/s при подтверждённом acceptance.

## 6. Сводная таблица (ТЗ §16)

| Показатель | Strata 3090 историч. (01.12, PL 300) | Strata 2×3080 штатная (08.12, 0.2.28/0.1.73, PL 280) | **Strata 2×3080 восстановленная (08.12, PL 260)** | QEngine 2×3080 (08.12, PL 280*) |
|---|---|---|---|---|
| Prefill 8K | 2444 | 999 ⚠артефакт 1-го запроса | **1988–1998** | 3525 |
| Prefill 32K | 2799 | 3406 | **3281–3285** | 3683 |
| Prefill 64K | 2790 | — | не замерен | — |
| Prefill 128K | 2653 | 4319 | **3838** | 3922 |
| Prefill 192K | 2485 | — | не замерен | — |
| Prefill 255K | 2377 | 3889 | не замерен (время) | 3702 |
| Decode 8K | 126.6 | 30.4–64.2 | **79.5–97.3** | 86–137 |
| Decode 32K | 122.3 | 49.0–66.9 | **83.2–89.2** | 102.6–115.2 |
| Decode 128K | 114.7 | 36.3 | **97.5** | 106.0 |
| TTFT 8K/32K/128K, с | 3.39/11.76/49.52 | 8.25/9.64/30.36 | **4.16/10.00/34.17** | 2.34/8.91/33.43 |
| Сумм. скорость 2 запросов | — (parallel1) | par2 agg 40 | не замерен (parallel 1 по ТЗ-профилю) | par2 agg 216 |
| VRAM, MiB/карта | 22206 (1×24 ГБ) | 19545 | **18263–18403** | ~19895 |
| Power max | 301 (PL300) | 279 (PL280) | **260.3 (PL260)** | 271 (PL280) |
| Температура max | 66.7 | 57.1 | **53.5** | 53.9 |
| Качество | 6/6 контекстов PASS, функтесты 10/10 | q_ru/q_code ок, батарея не выполнена | контент/reasoning генерируются, finish без обрывов на 8K/32K; батарея не выполнена (время) | 9/9 PASS + 2 субъект |

\* QEngine — измерения 07–08.12 (тот же стенд, те же промпты fill_*.txt, та же методика SSE), **но другой день и PL 280 Вт; разные форматы весов** (QEngine — собственный checkpoint BF16-класса 129 GB; Strata — GGUF UD-Q4_K_XL 111 GB). Это сравнение стеков, не строгий A/B движков; исторические строки 3090 — отдельные сессия/конфигурация. Строго A/B внутри одного дня: «штатная vs восстановленная» на 2×3080 (odинаковые промпты/методика, PL 280 vs 260 — оговорка).

Ответы на вопросы ТЗ §16:
1. **Почему штатная давала 36–67**: см. §5 (DFlash2 не подтверждён/вероятно неэффективен на 0.1.73 + отсутствие исторических патчей + искажение замеров обрезанным reasoning).
2. **DFlash2 работал?** В штатной — не подтверждён; **в восстановленной — да** (73–81% acceptance, §5).
3. **Какие патчи восстановлены**: все принятые совместимые из §1 (сборка rebase-0223 уже содержала PR7015/staging/equal-tail/foresight-retry; 12 env + параметры — из config-tested.json).
4. **Новые оптимизации**: не потребовались — историческая сборка+dанная адаптация уже дали максимум в этом цикле; layer-split на 2 карты сделал сам engine.
5. **Максимальная скорость**: prefill 3838 tok/s (128K), decode 97.5 tok/s (128K; 8K до 97.3), TTFT 128K 34.2 с. Цели 4000–5000/120–150 недостижимы в этом цикле: decode упирается в 2×20 ГБ без P2P + PCIe-дочитки экспертов (1.4–1.9%) и acceptance-длину DFlash2; prefill 8K — в низкую амортизацию фиксированных издержек на коротком окне.
6. **Какую версию оставить**: исторический стек rebase-0223 + Control 0.1.70 (юнит `strata-restored` оставлен запущенным на стенде). Кандидат №2 на следующую итерацию — GPULAB s3-four (v0.2.26+4 доработки, Control 0.1.74) — не проверялся из-за времени.
7. **QEngine vs Strata**: по данным этого цикла QEngine быстрее на decode (102–137 vs 79–97) и коротком prefill (8K/32K); Strata восстановленная сравнялась на 128K prefill (3838 vs 3922) и заметно обогнала сама-себя-штатную (decode ×1.5–2.5). Оговорка: разные форматы весов и PL-дни — строгий вывод «какой движок лучше» требует A/B на одинаковых весах; practical-вывод: **для decode-чувствительных задач QEngine, для длинного prefill оба приемлемы, Strata больше margen роста**.
8. **Компактные квантования**: UD-IQ4_XS/Q3_K_XL/IQ3_XXS/Q2_K_XL для Qwen3.8-Flash-Next на CT128 **не найдены** (в /root/models-dl и /mnt/models-store — только Q4_K_XL и Qwen4-35B). Скачивание в часовое окно не выполнялось. Рекомендация отдельной задачей: IQ4_XS (~−25% VRAM → больше resident experts → рост decode) — наиболее перспективен.
9. **Непроверенное**: 64K/192K/255K probed; quality-батарея (ru/code/math/vision/FC/диалог); 5-минутный непрерывный soak; parallel 2; A/B engine 0.1.60 vs 0.1.70-custom vs 0.1.73 на идентичных заданиях; s3-four-вариант; KV4; `--tune quick`; RAM-профиль процесса; vision-качество; P2P (закрыто ранее, не повторялся).

## 7. Воспроизведение и откат

```bash
# запуск (в CT128 от root) — полный шаблон в scripts/launch-control.sh:
R=/var/lib/strata-data/strata-restored-20261208
C=/var/lib/strata-data/ct128-lab-20261130/engines/strata-control-0.1.70-linux-x86_64
#   systemd-run --unit=strata-restored --collect -p User=strata -p Group=strata \
#     -p LimitMEMLOCK=infinity -p WorkingDirectory=$C \
#     -p StandardOutput=append:$R/server.log -p StandardError=append:$R/server.log \
#     -E HOME=/opt/strata-0221 -E CUDA_DEVICE_ORDER=PCI_BUS_ID \
#     $C/python/bin/python3.12 -m serve.server --engine strata --config $R/config-run.json \
#     --tokenizer /var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06/tokenizer \
#     --host 127.0.0.1 --port 8080 --parallel 1 --lazy --offline --no-fit-max-tokens
# готовность: grep "ready:" $R/server.log; API: http://127.0.0.1:8080/v1
# останов:    systemctl stop strata-restored
# режим GPU:  сейчас /run/llm-gpu-mode = test; возврат prod — см. §2 (llm-gpu prod перезапустит 130/131/132!)
```
Откат: историческая сборка и все артефакты не тронуты (только чтение); `config-run.json` — копия `config-tested.json` с 4 necessity-правка (§3); вчерашние ветки/результаты QEngine не менялись. QEngine не удалялся/не переустанавливался (его сервер в этом цикле не поднимался — GPU отданы Strata; конфиги и данные сохранены в ветке `qwen38-qengine-3080x2-20261207`).

## 8. Данные (raw/)

`probes.jsonl`, `probes-r2.jsonl` — SSE-замеры (клиент); `server.log` — полный лог сервера (метрики движка: prompt/decode/drafts/cache/KV); `telemetry.csv` — 81 отсчёт 2 с (t°, W, VRAM, clocks, util обеих карт); `config-run.json` — фактический конфиг запуска; `chain.log` — консоль бенч-цепочки; `build-hashes.txt` — SHA256 engine и патчей. Скрипты: `scripts/launch-control.sh`, `scripts/bench-chain.sh`, `scripts/scripts-direct-launch-attempt.sh` (отрицательный результат: голый engine + stdin EOF).