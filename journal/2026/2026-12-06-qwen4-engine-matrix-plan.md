# Qwen4-35B-A3B: расширенная матрица движков и оптимизаций

Дата: 2026-12-06  
Статус: план испытаний; новые GPU-прогоны в рамках этого документа ещё не выполнены.  
Ветка: `qwen4-engine-matrix-20261206` (основную ветку main не изменять).

## 1. Границы серии

Исследуется только базовая модель **Qwen4-35B-A3B**: 35B параметров всего, около 3B активных на токен. Другие семейства моделей и fine-tune-варианты (OpenUncensored, Heretic и т. п.) в эту серию не включать, чтобы не смешивать качество модели с эффектом движка.

- Единственная лаборатория: CT128.
- Единственная карта в серии: RTX 3090 24 GB.
- Power Limit оставить 300 W; не повышать.
- Температурный предел: 70 °C.
- Исходные сведения CT128: 24 vCPU, 200 GiB RAM, драйвер 620.70.06, CUDA 13.0/13.5. Перед каждым новым этапом сверять фактическое состояние.
- CT130, CT131 и CT132 не подключать, не менять, не останавливать и не перезапускать.
- Не подключаться к Proxmox HOST удалённо. Команды для CT128 выполняет владелец с HOST через `pct exec 128 -- ...`.
- Не менять HOST, драйвер, hookscript, PCIe, системные библиотеки и конфигурацию LXC без отдельного согласования.
- Не хранить веса, секреты, токены и полные дампы окружения в GitHub. Хранить версии, контрольные суммы, конфиги, команды, журналы и результаты.

## 2. Что уже проверено

Первая контрольная серия 06.12.2026 уже записана в main:

- llama.cpp b12977: ggml-org Q4_K_M, отдельный MTP sidecar Q8_0, контекст 262144, Flash Attention, fit, parallel=1.
- Strata q4_lite 0.1.75.1: Balanced.strata + PLE-Q4 + MTP.strata + Vision.strata, KV INT8, настроенный контекст 524288.
- Seppia 0.5.0: ggml-org Q4_K_M, BF16 mmproj, SealKV2, PLE в host RAM, CUDA Graphs выключены, speculative draft выключен.

Результат pass 1: llama.cpp 11/12 после исправления ошибочного expected value; Strata 9/12; Seppia 9/12. Предварительные скорости и телеметрия сохранены в journal/results main.

**Ограничение сравнения:** эти три прогона не являются полностью одинаковым A/B. Strata использует собственный Balanced-пакет, llama.cpp и Seppia — GGUF Q4_K_M; у Seppia были выключены CUDA Graphs и speculative decoding. Эти цифры — контроль работоспособности и ориентир, а не итоговый рейтинг.

### Исправления тестовой методики в этой ветке

До запуска следующей сравнительной батареи подготовлена версия harness v2. Изменения сохранены отдельно от исторических pass 1:

1. Создан `scripts/lab-20261206/tasks-v2.json`: logic-puzzle ожидает **Вадим**, а не Олег.
2. Скрытые word_max теперь явно указаны в заданиях ru-formal, tech-uzo и ai-fear; у instr-complex validator согласован с лимитом prompt.
3. ru-summarize получил max_tokens=2048; reasoning_effort не снижен.
4. Исправлена опечатка в ru-translate.
5. Исторический `tasks.json` не перезаписывался; v2 ещё не запускался на CT128.
6. В `summarize.py` исправлено формирование списка задач: `tasks = sorted(rows)`. Исправление сохранено в этой ветке, запуск скрипта ещё требуется.
7. `run-ladder.py` — отдельный needle/retrieval-тест с max_tokens=64, а не полный benchmark. Текущие default sizes (8K, 32K, 64K, 128K, 256K, 384K, 512K) нужно согласовать с контекстной матрицей лаборатории; фактические токены, usage и cache hit/reuse требуется писать явно. Повторный запрос не считать настоящим cold start без перезапуска сервера/сброса соответствующего кэша.
8. Function calling и tool-use требуют отдельного harness: текущий run-battery.py не передаёт tools и не проверяет tool-call циклы.

## 3. Кандидаты на испытание

### Приоритет A — прямые реализации Qwen4 и/или результаты RTX 3090

| Кандидат | Модель/квантование | Что проверять | Статус |
|---|---|---|---|
| llama.cpp b12977 + патчи | UD-IQ4_XS, UD-Q4_K_XL, Q4_K_M | базовый контроль, MTP, DFlash2, QSA, KV, expert cache | Уже установлен; pass 1 выполнен |
| Seppia 0.5.0 | UD-IQ4_XS с MTP внутри GGUF | CUDA Graphs on/off, native MTP, DFlash2, hybrid, SealKV2 и BF16 KV | Уже установлен; pass 1 без drafts и без graphs |
| Strata q4_lite | Balanced q4_lite + PLE | baseline, PLE placement, KV INT8, chunking, MTP | Уже установлен; pass 1 выполнен |
| NInfer | UD-IQ4_XS и специальный UD-Q4_K_M | MTP, DFlash2, host experts, PLE, QSA, длинный контекст | Высокий приоритет; есть опубликованные тесты RTX 3090 |
| QEngine 1.7.3+ | A-KF: 4-bit non-uniform experts + INT8 dense; A/B — только после A-KF | один GPU 24 GB, MTP, DFlash2, prompt lookup, 256K/1M | Высокий приоритет; отдельный checkpoint |
| FreeToken Qwen4 port | Unsloth UD-IQ4_XS | MTP, DFlash2 learned inputs, draft acceptance, Vision, 128K–188K | Высокий приоритет; опубликованы тесты RTX 3090 |
| decodrs | UD-IQ4_XS; NVFP4 — отдельный эксперимент | собственные SM86 PTX kernels, DFlash2, точность logits/greedy | Высокий экспериментальный приоритет; качество Qwen4 помечено авторами provisional |
| PolyStrata | UD-Q4_K_XL и UD-IQ4_XS | MTP, DFlash2, BasinKV, QSA, expert cache | Высокий приоритет; Qwen4 поддерживается, RTX 3090 требуется проверить |
| RustingStrata | UD-IQ4_XS или UD-Q4_K_XL, если loader принимает формат | собственный Rust/CUDA forward, CPU/GPU experts, MTP | Эксперимент; опубликованный Qwen4 benchmark сделан на RTX 3060 с Q5_K_M |
| vLLM single-RTX-3090 recipe | GPTQ W4A16, FP8 KV, MTP | проверить сборку, CUDA/driver, TTFT/decode, лимит контекста и Vision | Эксперимент; опубликованный рецепт ограничен примерно 106K и text-only |

### Приоритет B — патчи и интеграции

| Проект | Назначение | План |
|---|---|---|
| alchemistkiv/qwen4-3090-lab | QSA Row Lists, MMA prefill, decode fusions, MTP fixes, DFlash2, mapped sparse KV | Переносить патчи по одному на отдельную сборку llama.cpp; сначала UD-IQ4_XS |
| winjw7/llama.cpp Qwen4 DFlash2 | Альтернативный DFlash2 port/fix для Qwen4 | Сверить diff с upstream и alchemistkiv; собирать только если есть уникальные изменения |
| BasinKV | Sparse KV offload и асинхронный prefetch; интеграции llama.cpp/SGLang/vLLM | Сначала llama.cpp на одном GPU; затем SGLang, только если подтверждена SM86-совместимость |
| Tandem.cpp | CPU/GPU expert cache и вычисление части MoE misses на CPU | Ограниченная проверка совместимости Qwen4 и сборки SM86; не считать поддержку доказанной |
| SGLang + BasinKV | Альтернативный serving с QSA/MTP | Только после проверки конкретного Qwen4 backend и памяти на одной RTX 3090 |

### Вспомогательные и неподтверждённые варианты

- rooflab — инструмент аппаратного профилирования, не отдельный inference engine. Использовать только если потребуется дополнительный GPU/kernel profiling.
- Для ранее упомянутого «SoA-MMA v2» не найден надёжный первоисточник, подтверждающий конкретные заявленные числа. Не считать его подтверждённой технологией и не переносить неподтверждённые значения в рейтинг. Вместо этого испытать реально доступные патчи QSA Row Lists, MMA prefill, chunked row union и decode fusions из alchemistkiv/qwen4-3090-lab.

## 4. Квантования

Сравнивать только варианты одной базовой Qwen4-35B-A3B:

1. **UD-IQ4_XS** — основной общий baseline для движков, которые поддерживают этот GGUF. Важен для сравнения скорости.
2. **UD-Q4_K_XL** — основной кандидат на качество среди Q4; около 36.2 GB полного набора, ориентировочная нижняя граница RAM 32 GB. Проверить частичное размещение экспертов на GPU и CPU.
3. **ggml-org Q4_K_M** — текущий контроль, уже использован в pass 1.
4. **Strata Balanced q4_lite** — отдельный движковый пакет; сравнивать как самостоятельную конфигурацию, не называть идентичным GGUF-квантом.
5. **QEngine A-KF** — 4-bit non-uniform experts + INT8 dense; отдельный высококачественный Q4-кандидат.
6. **NInfer UD-Q4_K_M** — смешанная схема Q4/Q5/Q8 с отдельной таблицей PLE.
7. **GPTQ W4A16** — только для vLLM recipe.
8. **NVFP4** — отдельный 4-bit floating-point эксперимент, не смешивать в рейтинге с integer Q4 без отдельной пометки.

Основная цель качества: UD-Q4_K_XL и QEngine A-KF. Основная скоростная точка сравнения: UD-IQ4_XS. Q4_K_M сохраняется как контроль.

## 5. Параметры, подлежащие A/B-проверке

Менять только один фактор за раз; затем проверять совместное действие лучших значений.

- Speculative decoding: без draft; native MTP; MTP K=1/2/3, если параметр поддерживается; DFlash2 с несколькими draft lengths; hybrid MTP+DFlash2; prompt lookup/N-gram.
- Draft quality: acceptance rate, accepted tokens/round и качество ответа по категориям (код, математика, русский текст, reasoning).
- KV: BF16, FP8, Q8_0/INT8, SealKV2, mapped sparse KV, BasinKV. Низкобитные KV принимать только после retrieval/quality gates.
- PLE/N-gram: GPU vs pinned RAM/host mmap; IQ4_NL vs Q8_0; учитывать RAM и PCIe.
- MoE expert cache: 8/10/12/14/16 GiB, mmap vs eager, CPU share/offload, prefetch и lazy mode — только если движок имеет соответствующие параметры.
- CUDA Graphs: on/off там, где поддерживаются.
- Prefill: chunk, batch, microbatch, QSA row lists, MMA path, Flash Attention и фактический PCIe transfer.
- Decode: fused kernels, MTP verification, draft buffer и MTP sub-vocabulary.
- Sampling и reasoning не менять ради искусственного ускорения. Для сравнения фиксировать одинаковые параметры.

Power Limit остаётся 300 W. Undervolting, изменение частот и драйвера в эту серию не входят.

## 6. Контекст и методика

Обязательные точки по текущему регламенту лаборатории:

- 32 768 — быстрый A/B и контроль.
- 131 072 — основная точка оптимизации.
- 262 144 — прежняя целевая точка для прямого сравнения с историческими результатами.
- 362 000 — верхняя рабочая цель, если движок и конфигурация проходят её штатно.
- 512K/1M — только отдельный exploratory этап после прохождения 362K; не выдавать настроенное окно за проверенное.

Для каждого теста фиксировать реальное число токенов prompt, шаблона, reasoning и ответа. На длинном контексте выполнять retrieval/needle в начале, середине и конце. Отдельно проверять новый запрос без reuse и повторный запрос с cache reuse.

Основная нагрузка: один активный запрос, concurrency=1. Cold start, warm run и cache reuse не смешивать. Для итоговых конфигураций — не менее трёх повторов и медиана.

### Качество

Сохранить существующий baseline suite, исправить валидаторы и расширить его проверками:

- русский язык и технические ответы;
- reasoning xhigh на задачах, где он нужен;
- математика с проверяемым числовым результатом;
- Python-код с фактическим выполнением тестов;
- сложные инструкции и форматирование;
- function calling: один вызов, цепочка вызовов, обработка результата;
- Vision: OCR и чтение схем;
- retrieval в начале/середине/конце длинного контекста.

Не сокращать reasoning/output budget. Ошибка validator не должна засчитываться как ошибка модели.

### Метрики

TTFT engine, TTFT первого видимого текста, prefill tok/s с числом фактических токенов, decode tok/s, end-to-end, VRAM baseline/peak/residual, RAM/RSS, GPU utilization/частоты/мощность/температура, PCIe link под нагрузкой, draft acceptance, quality verdict, OOM/CUDA errors.

## 7. Регламент диагностики ошибок

Ошибка запуска не является основанием прекращать испытание. Для каждой ошибки:

1. Сохранить полный stdout/stderr, команду, версии, конфиг, состояние GPU и Run ID.
2. Классифицировать причину: CLI/config, model format, tokenizer/template, dependency/build, CUDA/SM86 kernel, VRAM/RAM, API/streaming, quality.
3. Искать первопричину в официальной документации, release notes, GitHub Issues/PR и обсуждениях разработчика. Сохранять URL и конкретный вывод.
4. Делать не более трёх обоснованных исправлений на одну проблему; одна переменная за попытку.
5. Лимит диагностики одной проблемы — 45 минут. Лимит первичной проверки сборки/совместимости одного движка — 90 минут.
6. Если причина не устранена в лимит, поставить статус BLOCKED с логами, источниками, проверенными гипотезами и следующим конкретным шагом; перейти к следующему кандидату. Не объявлять движок несовместимым без подтверждения документацией или кодом.
7. Любое исправление, требующее изменения HOST, драйвера, hookscript, PCIe, LXC или production, остановить и вынести владельцу на отдельное согласование.
8. После исправления повторить smoke, затем ту же батарею; не сравнивать результаты разных версий без явной маркировки.

## 8. Порядок испытаний

1. Проверить и исправить тестовый harness/validators; сохранить v1 и v2 отдельно.
2. Повторить контроль на общем UD-IQ4_XS: llama.cpp, Seppia, доступный Strata-профиль.
3. NInfer, QEngine A-KF, FreeToken, decodrs.
4. Отдельная сборка llama.cpp с патчами alchemistkiv: QSA row lists → MMA prefill/chunk union → decode fusions → DFlash2/mapped KV. Между патчами сохранять A/B.
5. PolyStrata и RustingStrata.
6. vLLM recipe; затем BasinKV/SGLang и Tandem.cpp при прохождении проверки совместимости.
7. Лучшие конфигурации — минимум три повтора, 131K и 362K; затем Vision/function-calling/retrieval suite.
8. Итоговый рейтинг строить по качеству, скорости, TTFT, длинному контексту, стабильности, температуре и энергопотреблению. Не выбирать победителя по одному decode tok/s.

## 9. Формат фиксации

На каждый Run ID сохранять:

- `run.json`: модель, точный файл/quant/hash, движок/commit/version, CUDA/runtime, параметры, контекст, sampling, reasoning, дата и Run ID.
- stdout/stderr и диагностические логи.
- JSONL с результатами заданий.
- CSV телеметрии с частотой не реже 1 Hz, если источник доступен.
- SHA256 конфигов, бинарников и патчей; веса в Git не загружать.
- журнал изменений и отката.
- сводку median/p95, HTML-отчёт и обновление dashboard.

Каждый этап фиксировать отдельным commit в этой ветке. Не перезаписывать pass 1; новые попытки — pass 2, pass 3 и т. д.

## 10. Источники для проверки

- NInfer: https://github.com/iamwavecut/ninfer-all
- QEngine: https://github.com/bpx03/QEngine
- Seppia: https://github.com/sfumato-ai/seppia
- FreeToken: https://github.com/UnsignedChad/qwen4-freetoken-mtp
- decodrs: https://github.com/lingster/decodrs
- PolyStrata: https://github.com/simplexai-labs/PolyStrata
- RustingStrata: https://github.com/RustingStudio/RustingStrata
- Qwen4 RTX 3090 patch set: https://github.com/alchemistkiv/qwen4-3090-lab
- DFlash2 llama.cpp fork: https://github.com/winjw7/llama.cpp
- vLLM RTX 3090 recipe: https://github.com/AgenttiX/agx-ai/tree/main/vllm-rtx3090-qwen4
- BasinKV: https://github.com/zellige-ai/basinkv
- Tandem.cpp: https://github.com/ewhacc/tandem.cpp
- Auxiliary GPU profiling: https://github.com/scientist42-lab/rooflab
- Community Qwen4 benchmark notes: https://github.com/lifeidle/Qwen4-35B-A3B-Benchmarks

All public benchmark numbers are hypotheses to reproduce, not expected results. Published RTX 3090 power limits and software versions differ; our measurements at PL=300 W are authoritative for this lab.
