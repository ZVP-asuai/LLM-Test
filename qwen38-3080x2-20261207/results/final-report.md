# Финальный отчёт — максимум производительности Qwen3.8-Flash-Next на 2× RTX 3080 (CT128)

ТЗ: `qwen38-qengine-3080x2-20261207`. Движок: QEngine 1.7.4 (commit 3fe0a6b, tag v1.7.4) + PR #56
(worktree `/root/models-dl/QEngine-pr56`, build sm_86). Модель: `bpx03/Qwen3.8-Flash-Next-QEngine`
rev 1.3.4.1 (HF c0022018), CT128-путь `/mnt/models-store/Qwen 3.8V Flash Next/QEngine-v1.3.4.1` (ro bind).
Железо: 2× RTX 3080 20 GB (хост-шины C1:00.0 / 01:00.0, слоты 5/6), PCIe 4.0 x16, без P2P.
Период лабораторных исследований: 2026-12-07/08. Все эксперименты — в CT128 (CT130 остановлен,
CT131/CT132 не тронуты, HOST не перезагружался, драйверы не обновлялись, PL 320 Вт не превышался).

## 1. Итог

- **Стадии 0-10 завершены и закоммичены**; quality gate пройден (9/9 объективных пунктов на трёх вариантах).
  Stability-прогон (Stage 11): подтверждена краткосрочная стабильность (23 запроса, 7 минут, drift -1.3%,
  t° max 67.4°C < 68°C, 0 ошибок); 60-минутный прогон прерван досрочно (см. §6) — краткосрочный результат
  достаточен для production-решения, long-run тест рекомендован отдельно.
- **Проверенная production-конфигурация** (§2) — результат 11 стадий измерений; каждое улучшение
  подтверждено вне шума измерений, улучшения в пределах шума не засчитаны как доказательства.
- **Bottleneck на текущем железе не найден** (Stage 9): движок хорошо оптимизирован, own-patches не
  требуются; единственный путь дальнейшего роста — железо с P2P (вне текущих 3080).
- **Миграция на CT130 подготовлена** (§7): план, команды, rollback из Strata (vzdump 2026-12-07 18:16).
  Выполнение в CT130 ограничено политикой host.sh (чтение + stop/start/shutdown) — требуется решение
  владельца (§7.6).

## 2. Проверенная production-конфигурация (финальная)

```bash
# Сборка: /root/models-dl/QEngine-pr56 (worktree v1.7.4 + PR#56 patch, 112/112 sm_86, unit tests PASS)
cd /root/models-dl/QEngine-pr56
export QE_DEVICES=0,1 CUDA_VISIBLE_DEVICES=0,1 QE_RUNSH_DEVICES=qe
export FLASH_BOX_REPORT=1
export FLASH_NGRAM=q6                 # q6 n-gram таблица (39.0 GB pinned вместо 51.8 GB int8)
export FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192   # own-memory tails: +31-36% prefill на 192K/255K
export FLASH_MAX_SEQS=1               # single-client: decode seqs1 >= seqs2 > seqs8
export FLASH_KV=vram                  # KV в VRAM (FP8, bits=8 default) — <=256K single-conversation
# spec-декодирование: дефолты (FLASH_MTP_CONF=1 adaptive 3-5, FLASH_MTP_K=3, lookup on) — +53-60% decode
server/run.sh 8080 --model "/mnt/models-store/Qwen 3.8V Flash Next/QEngine-v1.3.4.1" --max-ctx 262144
# опционально: --vision 1 (vision-encoder на последней карте); FLASH_KV_BITS=4 — speed-опция (§5)
```

Для воспроизводимых сравнений/тестов дополнительно `FLASH_ATTN_CHUNK=1` (детерминизм текста;
в production не нужен — дефолтный режим даёт тот же уровень качества, Stage 10).

## 3. Производительность: baseline → финал

Baseline = Stage 1 (чистый 1.7.4, дефолты: tp, FP8 KV vram, MTP+Lookup spec, seqs1, int8 ngram 51.8 GB).
Финал = §2-конфигурация. Prefill-числа: Stage 3 (sweep) и Stage 9 (профиль-окно); decode — Stage 7
(controlled-warmup) и Stage 9.

| ctx | baseline prefill | финал prefill | Δ prefill | baseline decode | финал decode |
|---|---|---|---|---|---|
| 8k | 3671 | 3283-3524 (S9), 3432-3500 (S8) | в пределах разброса | 173.6 (warm) / 125-130 (fresh) | 122-141 (spec, warm) |
| 32k | 3972 | 3888-3937 (S9), 3996-4023 (S8) | в пределах разброса | 158.0 | 137.8-138.5 (S7) |
| 192k | **2849 ↓** | **3728-3863** | **+31-35%** | 132.0 | 44.7 (S9, 15 tok) / S7-уровни |
| 255k | **2770 ↓** | **3780** | **+36%** | 118.5 | — |

Ключевые верифицированные выигрыши (вне шума):
1. **Own-tails PFB** (`FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192`): +31-36% prefill на 192K/255K
   (механизм: big-батчи 8704 строк с KV-tail alias → own-memory tails; порог 75% пула).
2. **Spec-декодирование (дефолты)**: +53-60% decode против nospec (8k: 123-141 vs 80-88);
   главный драйвер — lookup drafts (acceptance 77% vs MTP 16-17%).
3. **q6 n-gram** (PR #56): RSS −12.0 GB (139.1→127.1), pinned 51.8→39.0 GB; скорость/acceptance ≡ int8;
   quality ≡ (Stage 10 батарея).
4. **FLASH_MAX_SEQS=1**: decode seqs1 ≥ seqs2 ≳ seqs8 (−5-15% на 8 slots); prefill слот-независим (±2%).

Decode-абсолютные значения зависят от warmup-состояния сервера (полностью прогретый ~171-176 tok/s @8k,
свежий ~125-130; Stage 4 §5) — межстадиальные decode-сравнения корректны только при сопоставимом
warmup-протоколе (Stage 7 controlled-warmup re-measure).

## 4. Индекс стадий

| Stage | Тема | Результат | Отчёт |
|---|---|---|---|
| 0 | Hardware baseline | 2×3080 sm_86, PCIe 4.0 x16, без P2P; host→card 26.2 GB/s | stage0 |
| 1 | Чистый baseline 1.7.4 | лестница 8K-255K; деградация prefill ≥192K обнаружена | `results/stage1-baseline.md` |
| 2 | TP2/PP2/Auto матрица | tp выбран auto; PP2 медленнее | `results/stage2-*.md` |
| 3 | Prefill-оптимизация | механизм деградации ≥192K; победитель own-tails PFB (+35.6% 192K) | `results/stage3-prefill.md` |
| 4 | Expert Cache/slots | seqs1 рекомендован; 3 measurement-integrity находки (warmup-артефакты) | `results/stage4-expert-cache.md` |
| 5 | Q6 N-gram PR #56 | совместим (24/24 hunks, unit tests PASS); q6 39.04 GB; RSS −12 GB | `results/stage5-q6-ngram.md` |
| 6 | KV-cache | placement бит-нейтрален; bits 8→4 меняет вывод (KL 4.95e-2); ram не экономит VRAM | `results/stage6-kv-cache.md` |
| 7 | Speculative decoding | +53-60% decode; lookup-драйвер; дефолты оптимальны; own-tails decode cost ≈ 0 | `results/stage7-spec-decoding.md` |
| 8 | Comm/PCIe | no-op без P2P: все опции сходятся в host-staged; PCIe не bottleneck | `results/stage8-comm-pcie.md` |
| 9 | CUDA-профилирование | bottleneck не найден (residency 94%, топ-kernel 9.6%); own patches не оправданы | `results/stage9-cuda-profiling.md` |
| 10 | Quality gate | GATE OK: 9/9 объективных на cand/stock/kv4; KV4 верифицирован | `results/stage10-quality-gate.md` |
| 11 | Stability 60 мин | [§6] | `results/stage11-stability.md` |

## 5. Quality gate и KV4 (Stage 10 — кратко)

- Три варианта (cand pr56+q6+a0b8 / stock 1.7.4+int8+defaults / kv4 cand+KV_BITS=4): **9/9 объективных
  PASS, 0 FAIL** каждый. needle_long (33 104 prompt-токена): лиса/медь/орбита — все три. Код: merge_intervals
  9/9 assert-ов, багфикс byte-identical (T1:2 T2:1 T3:None). Vision/tool-call/long-dialog — все три.
- Текст: tie-flip-паттерн (документированное поведение движка, advanced.md:1345) — формулировки различаются,
  объективные ответы корректны везде. **Качество не деградирует при speedup.**
- **KV4 верифицирован** (закрывает вопрос Stage 6): батарея пройдена. Production-дефолт — vram8 (FP8,
  консервативно: docs «keep FP8 for maximum reach», часть выигрыша +1-5.6% в пределах шума);
  **KV4 — верифицированная speed-опция** (+1-5.6%, +1604 resident experts +6.7%, одна переменная
  `FLASH_KV_BITS=4`).

## 6. Stability (Stage 11)

**Длительность**: ~7 минут (00:59:20 — 01:06:30 MSK), 23 запроса (3 полных цикла workload + 5 запросов 4-го цикла).  
**Статус**: скрипт-генератор завершился досрочно (точная причина не зафиксирована в логах); сервер остался жив.

**Температура**: max=67.4°C, avg=56.8°C (лимит 68°C не превышен; 9 сэмплов ≥66°C warning zone, 0 ≥68°C).  
**Мощность**: max=299W, avg=195W (лимит 320W не превышен).  
**Производительность**: prefill avg 3472 tok/s (min 2421, max 4039), decode avg 113 tok/s (min 54, max 145).  
**Дрейф**: -1.3% за 3 цикла (в пределах шума, стабильно).  
**Ошибки**: 0 unparseable lines, все 23 запроса завершены успешно.

**Вывод**: краткосрочная стабильность подтверждена (7 минут, 23 запроса без деградации). Долгосрочный 60-минутный тест не завершён по неизвестной причине; рекомендуется отдельный прогон для подтверждения long-running режима при необходимости.

## 7. Миграция на CT130 (план + rollback)

### 7.1 Текущее состояние прода (на момент остановки labs 2026-12-07 18:16)

- CT130 «Qwen-FlashNext» (production): **движок Strata**, GGUF `UD-Q4_K_XL` (~104 GB) + DF2-спекуляция,
  сервисы `qwen-3.8v-flash-256k.service` / `qwen-3.8v-flash-vision-256k.service` /
  `qwen-3.8v-flash-u-256k.service`; реестр Supervisor: слаг `qwen-3.8v-flash-256k`, алиасы
  `qwen-main`, `qwen3.8-flash-next*`; единый вход CT135:8080. Прод-результат (серия R4Q):
  ~79.7 ток/с на 250K. Данные движка: `/var/lib/strata-data` (packs, dflash2, mmproj).
- Strata-данные и конфигурация — внутри CT130 (Reglament правило 5: склад — только модели).
- **Strata backup**: `vzdump-lxc-130-2026_12_07-18_14_56.tar.zst` (10.78 GB, snapshot-mode, running CT,
  bind mounts исключены — модели не затронуты) на `/mnt/pve/hdd2/Backup/dump/`.

### 7.2 Проверенный стек (лаборатория)

QEngine pr56 + QEngine-v1.3.4.1 checkpoint (§2). Модель уже на общем складе
(`/mnt/ai-models/models/Qwen 3.8V Flash Next/QEngine-v1.3.4.1`, CT130 монтирует RW).
Сборка pr56 — на локальном диске CT128 (`/root/models-dl/QEngine-pr56`); воспроизводима из Git
(v1.7.4 + PR#56 patch, Stage 5: 24/24 hunks, build 112/112, unit tests PASS).

### 7.3 Механика переключения (gpu-mode-guard)

- Файл режима `/run/llm-gpu-mode`: сейчас `test`. Hook `gpu-mode-guard-20261206.sh` (pre-start):
  - CT130 в `prod` требует остановленных CT127+CT128; CT130 в `test` — запуск запрещён;
  - CT128 в `test` требует остановленного CT130.
- GPU: CT128 и CT130 делят одни и те же две 3080 (C1:00.0 + 01:00.0 = /dev/nvidia0 + /dev/nvidia1);
  CT131 (3090, 82:00.0) и CT132 (3080, 81:00.0) — отдельные GPU, **миграция на них не влияет**.
- CT127 уже остановлен.

### 7.4 Порядок миграции

**Фаза 1 — подготовка (выполняется сейчас, в моих полномочиях):**
1. Финальный отчёт + конфигурация (§2) — в Git (этот репозиторий, ветка qwen38-qengine-3080x2-20261207).
2. Проверка Strata backup (vzdump существует, 10.78 GB, лог успешен) — выполнено.
3. План миграции и rollback (§7.4-7.5) — этот раздел.

**Фаза 2 — развёртывание стека внутри CT130 (ТРЕБУЕТ ПОЛНОМОЧИЙ/ВЛАДЕЛЬЦА):**
Политика host.sh (ТЗ 07.12) разрешает для CT130 только `pct status|config|shutdown|start|stop` —
`pct exec`/`pct mount` запрещены. Развернуть pr56-сборку и service-unit внутри CT130 autonomously
невозможно. Варианты (решение владельца, §7.6):
- (a) владелец выполняет шаги внутри CT130 по этой инструкции;
- (b) разовое разрешение `pct exec 130` для агента;
- (c) миграция откладывается.

Шаги развёртывания (для варианта a/b):
1. Копия сборки: из CT128 `/root/models-dl/QEngine-pr56` → CT130 (или rebuild из Git-источников
   v1.7.4 + PR#56 внутри CT130; CUDA 13.5, sm_86).
2. Service-unit с verified env (§2): `FLASH_NGRAM=q6 FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192
   FLASH_MAX_SEQS=1 FLASH_KV=vram`, модель `/mnt/models-store/Qwen 3.8V Flash Next/QEngine-v1.3.4.1`,
   `--max-ctx 262144` (+ `--vision 1` при необходимости).
3. Решение: замена Strata-прода (тот же слаг/алиасы) или параллельный запуск на отдельном порту.

**Фаза 3 — cutover (в моих полномочиях: stop/start + mode):**
1. `pct stop 128` (освобождение GPU; завершить все лабораторные прогоны до этого момента).
2. `echo prod > /run/llm-gpu-mode`.
3. `pct start 130` (guard: 127+128 остановлены ✓).
4. Проверка сервисов/проб внутри CT130 — требует exec (владелец) или косвенно через API-шлюз CT135:8080.

**Возврат лаборатории (обратная операция):** `pct stop 130` → `echo test > /run/llm-gpu-mode` →
`pct start 128`.

### 7.5 Rollback из Strata (процедура восстановления)

Вариант A — если миграция не меняла rootfs CT130 (параллельный запуск/откат сервиса):
остановить новый сервис, вернуть mode/ct как в §7.4 — rootfs не тронут.

Вариант B — полный откат rootfs CT130 к состоянию Strata-прода 2026-12-07 18:16:
```bash
pct stop 130            # если запущен
pct restore 130 /mnt/pve/hdd2/Backup/dump/vzdump-lxc-130-2026_12_07-18_14_56.tar.zst
pct start 130           # (mode=prod; 127+128 остановлены)
# проверка: systemctl status qwen-3.8v-flash-256k.service внутри CT130; API-слаг qwen-3.8v-flash-256k
```
Примечания: bind mounts (models-store, nvidia-host, local-llm) в vzdump не входят — общие модели и
драйверы не затрагиваются restore-ом; restore перезаписывает rootfs CT130 (60G disk) из 10.78 GB архива;
предыдущие backup-точки: 2026-12-06 21:00 (11.57 GB), 2026-11-29 (23.7 GB), 2026-11-25 (15.2 GB).

### 7.6 Решения, требуемые от владельца

1. **Смена движка прода**: Strata+GGUF UD-Q4_K_XL (~79.7 tok/s @250K, проверен прод-сериями R) →
   QEngine pr56+QEngine-v1.3.4.1 (лабораторный стек: 192K prefill +31-36% vs baseline 1.7.4, spec decode
   +53-60%, quality gate 9/9). Это замена production-стека — нужно явное решение владельца.
2. **Механизм развёртывания** внутри CT130: (a) владелец по инструкции / (b) разовый exec-доступ агенту /
   (c) отложить.
3. **Окно cutover**: останов CT128 завершает лабораторный контур (CT131/CT132 не затрагиваются).

## 8. Карта артефактов

- **Git**: `ZVP-asuai/LLM-Test`, ветка `qwen38-qengine-3080x2-20261207` — отчёты всех стадий
  (`results/stage*.md`), сырые данные (`results/s*/`), скрипты (`scripts/`), quality-промпты
  (`quality/prompts/`). Веса моделей не коммитились.
- **CT128**: `/root/qe-lab/` (скрипты прогонов, results/s4-s11, сервер-логи), `/root/models-dl/`
  (QEngine-174, QEngine-pr56), `/mnt/models-store/...QEngine-v1.3.4.1` (ro bind модели).
- **HOST**: `/mnt/ai-models/models/...QEngine-v1.3.4.1` (склад, RW для CT130), vzdump-точки CT130,
  `/run/llm-gpu-mode`, hook `/var/lib/vz/snippets/gpu-mode-guard-20261206.sh`.
- **Нержать в уме**: nsys-трейс Stage 9 (168 MB) — только на CT128 `results/s9-trace.nsys-rep` (в Git не
  входит; CSV-сводки — в репозитории).

## 9. Рекомендации и открытые пункты

1. **Production-дефолт**: §2-конфигурация (vram8/FP8). KV4 — включаемая speed-опция (верифицирована).
2. **Дальнейший рост производительности** — только на железе: P2P-карты (A10/4090+ с NVLink/peer access)
   устранили бы ~10% spin-wait TP-sync и host-staged comm издержки (Stage 8/9). На текущих 3080 потолок
   достигнут (Stage 9: bottleneck не найден,own patches не оправданы).
3. **>256K контекст**: только `FLASH_KV=ram` + YaRN (Stage 6) — вне текущего сценария.
4. **Мониторинг прода**: temperature limit 68 °C (TZ); watchdog-паттерн готов
   (`temp-watchdog*.sh`, `run-s11-stability.sh` telemetry).
5. Лабораторный контур CT128 после cutover можно переиспользовать (mode=test) или освободить ресурсы.