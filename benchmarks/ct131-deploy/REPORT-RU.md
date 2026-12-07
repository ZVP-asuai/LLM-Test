# REPORT-RU — Развёртывание QEngine 1.7.4 + Qwen4 A-KF в CT131 и подключение Z-Code

Дата: 2026-12-07 (UTC на CT131). Исполнитель: Z-Code (WIN-TEST-AI, 192.168.1.206).
База методики и набора тестов: `ed45338` (итог аудита CT128: 1.7.4 = база серии,
13/13 критериев). Каталог: `benchmarks/ct131-deploy/`, результаты:
`benchmarks/results/2026/ct131-20261207/`.

## 1. Итог (вердикт)

**CT131 принят в эксплуатацию** как основной production-контейнер модели
Qwen4 A-KF на QEngine 1.7.4. Все 18 критериев завершения ТЗ выполнены
(раздел 8). Скорость, токены и поведение движка идентичны верифицированной
лабораторной сборке CT128 (расхождения ≤ ±4 %, токены побитово).
60-минутный контрольный тест стабильности — PASS (1722/1722 запросов,
t°max 60.8 °C, без CUDA/OOM/утечек).

## 2. Целевая конфигурация CT131

| Параметр | Значение | Подтверждение |
|---|---|---|
| GPU | RTX 3090 24 GB, слот 1, bus **0000:82:00.0**, UUID **GPU-c09aac19-fd84-407a-8c4c-064b2b6eb6f2** | nvidia-smi внутри CT131; идентификация по UUID/bus, не по /dev/nvidiaN |
| Движок | QEngine 1.7.4, build **3fe0a6b** (бинарники верифицированной сборки CT128, sha256-реестр CT128) | `QEngine 1.7.4 (build 3fe0a6b)` в логе; /opt/QEngine-174 |
| Модель | Qwen4 35B A3B A-KF, копия /mnt/ai-models/models/qengine-akf → mp `/mnt/models-akf`, 44 ГБ | SHA 93 файлов == лабораторный манифест; повторной закачки/квантования не было; исходник CT128 не тронут |
| KV-cache | **4 бит** (576 вместо 1040 B/токен) | строка старта `[flash] FLASH_KV_BITS=4` |
| Контекст | **393 216 (384K) реально**: KV pool 393216, served 393216 | лог старта + /v1/models max_model_len; факт. прогон prompt_tokens=384 025 (load60) |
| Reasoning | xhigh по умолчанию (QE_REASONING_EFFORT=xhigh) | env в логе старта; dym smoke/тесты |
| Параллелизм | FLASH_MAX_SEQS=1 (очередь) | env + поведение probe-запросов (await за основным, без deadlock) |
| Vision | включён (--vision 1, encoder на cuda:0) | лог старта |
| API | OpenAI-compatible, 0.0.0.0:8085, модель `qwen4-35b-a3b-qengine` | /v1/models с LAN |
| ingress | nft ct131_model_ingress: доверены 192.168.1.2 (VM500), .135, .206 → 8085/8100, иначе drop | /etc/qengine/ingress.nft |
| Служба | qengine-qwen4-akf.service: автозапуск, Restart=on-failure/15 c, рестарт проверен kill -9 (новый PID, /models 200 за ~90 c), экземпляр единственный | systemctl + тест 07.12 |

Хост: переключение штатным инструментом владельца `llm-gpu prod` (CT131 dev0
= 3090 по UUID; CT128 dev0 удалён `pct set 128 -delete dev0`). CT130/CT132 не
затронуты; драйверы/CUDA/PCIe/IOMMU/BIOS/hookscript хоста не менялись.

## 3. Что установлено / добавлено / удалено

- Установлено: /opt/QEngine-174 (дерево сборки), closure: libcudart.so.13.5.37
  → /usr/local/lib, libcuda.so.1 через mp /opt/nvidia-host; python-зависимости
  скопированы из CT128 (5.5 ГБ, тот же набор); curl (после apt-get update);
  /etc/ld.so.conf.d/z-nvidia-host.conf (nvidia-ml для не-интерактивных сред).
- Добавлено: служба qengine-qwen4-akf, ct131-model-ingress drop-in, mount
  mp2 /mnt/models-akf, тестовый стенд /root/ct131-test (tasks/prompts/tools,
  набор ed45338), симлинк /root/lab-20261206 → /root/ct131-test (путь lc-runner).
- «Удалено» = перемещено в архив (не удалено вслепую): Strata-стек в
  /opt/archive-20261208 (opt/strata-qwen4, etc-strata-qwen4, unit+drop-in),
  снят с автозапуска. Массовых apt purge/docker prune не было.
- engine-agent.service: оставлен как есть (env-файл отсутствует → неактивен
  по замыслу).

## 4. Z-Code

- Провайдер `ct131-qengine` «CT131 — Qwen4 A-KF — QEngine 1.7.4»:
  http://192.168.1.131:8085/v1, ключ-заглушка, contextWindow 393216;
  добавлен точечно (существующие ct130-local/bifrost-ct135 не тронуты),
  hot-reload без рестарта. Резерв: provider_config.json.bak-before-ct131-20261207.
- Проверено из Z-Code (7 пунктов ТЗ): подключение (ListModels), выбор модели,
  генерация (RU-ответ), streaming (deltas=20, ttft 0.14 c), reasoning
  (xhigh>0, off=0), длинный запрос (сессия с файлом 300 КБ — верный ответ «5728»,
  inventory/zcode-control-load60.md), tools/FC (tool_calls=1), ошибок нет.
- Замечание: VM500 (vm500-win, 192.168.1.2) на момент работ остановлен;
  nft его уже разрешает. При включении достаточно добавить тот же сниппет
  провайдера в её provider_config (файл+резервная копия — как на 206).

## 5. Э9 — контрольные прогоны 8K–384K (база сравнения CT128 qf-final)

Сводка (полные таблицы: `ladder-compare-vs-ct128.txt`, сырьё `results-ladder-*`):

| Окно | TTFT 131/128 | prefill t/s | decode t/s | Δ худшее | t°max | VRAM max | Энергия 131/128, Дж |
|---|---|---|---|---|---|---|---|
| 8K | 0.5/0.5 c | 9095/8956 | 357/360 | +1.6 % | 60.3 | 23882 | 18064/17754 |
| 32K | 2.7/2.7 c | 8809/8701 | 306/306 | +1.2 % | 61.8 | 23908 | 27409/27438 |
| 64K | 6.6/6.5 c | 8551/8634 | 279/290 | -3.8 % | 62.2 | 23914 | 26977/26621 |
| 128K | 14.8/14.8 c | 8215/8226 | 288/292 | -1.3 % | 62.5 | 23908 | 56035/56187 |
| 256K | 33.8/33.9 c | 7488/7457 | 262/263 | -0.2 % | 61.6 | 23920 | 101075/101297 |
| 384K | 56/56 c | 6864/6862 | 227/227 | 0 % | 61.3 | 23870 | 112051/112076 |

Токены задач идентичны побитово (temp=0, тот же набор). Все окна EXIT=0,
сервер после батареи перезапущен systemd, повторного прогона 8K (телеметрия)
— тоже OK.

## 6. Э10 — 60-минутный контрольный тест (редизайн ТЗ вместо 8 ч)

Скрипт `scripts/ct131-load60.py`, артефакты `ct131-20261207/load60/`
(requests.jsonl 1722 строки, telemetry.jsonl 239 отсчётов по 15 c,
post_gpu.jsonl, errors.jsonl, summary.json, diag-*).

- Фазы 0–4 по ТЗ: подготовка/32K-контроль; повторные 32/64/128K (729) —
  повторные запросы шли по прогретому кэшу контекста (1.3 с на 128K), холодный
  ход той же длины подтверждён ladder Э9; тяжёлая: 1×256K (TTFT 37.2 c,
  prompt 252 953) и 2×384K подряд (**prompt_tokens = 384 025 — контекст
  384K подтверждён фактически**; холодный TTFT 61.8 c, повторный 1.4 c с
  кэшем 384 024); стабильность: 989×128K; контроль: API+RU+xhigh и живая
  Z-Code-сессия оператора.
- Очередь при MAX_SEQS=1: 1722/1722 probe-запросов дождались и получили ответ
  (задержку за основным, без таймаутов).
- Мониторинг каждые 15 c: t°, VRAM, RAM, util, power, CPU%, живость API
  (обычно 1 мс), состояние юнита. Hotspot/Memory-Junction: у GeForce RTX 3090
  сенсор temperature.memory отсутствует (N/A) — зафиксировано как недоступный.
- Итог: 3602 с, **1722/1722 OK, 0 CUDA/OOM, t°max 60.81 °C (порог 70),
  VRAM max 23 982 MiB без восходящего тренда, деградация total_s 0 %**
  (128K: 1.31→1.31 с первая/вторая половина).
- Критерии 1–8: все выполнены (summary.checks; c7 — по
  `inventory/zcode-control-load60.md`).

## 7. Инциденты и починки (ход работ)

1. lc-runner: жёсткий путь `/root/lab-20261206` → симлинк на /root/ct131-test.
2. Движок под runner: «Found no NVIDIA driver» — runner (systemd-run) не
   наследовал Environment= юнита → поле env.LD_LIBRARY_PATH в engines-131.json.
3. Телеметрия: telemetry.sh с CRLF («cannot execute: required file not
   found») → dos2unix; qf_tele.sh не был скопирован → дослан.
4. nvidia-smi в service-среде: реальный бинарь в /usr/local/bin не видел
   libnvidia-ml → /etc/ld.so.conf.d/z-nvidia-host.conf + ldconfig.
5. load60 v1: SSE-парсер падал на usage-чанке с пустым choices (исправлено),
   лог-сканер считал фатальными отладочные строки [qflash] (исправлено);
   тест перезапущен заново в пределах бюджета 10 мин.
6. Прочее: vzdump вместо snapshot (LVM без снимков); pct exec-фон умирает при
   закрытии ssh → systemd-run; apt-индекс устарел (404) → apt-get update.

## 8. Критерии завершения ТЗ CT131 (18)

1 CT131 очищен (Strata в архив, venv/серверы старые — только qengine) ✓
2 3090 в CT131 (UUID) ✓ 3 CT128 без 3090 (dev0 удалён) ✓
4 CT130/CT132 не затронуты ✓ 5 QEngine 1.7.4 проверен (build 3fe0a6b) ✓
6 Веса без изменений (SHA 93/93; исходник цел) ✓ 7 KV4 подтверждён логом ✓
8 384K работает (384 025 tok фактически) ✓ 9 xhigh работает ✓
10 API в LAN с доверенных ✓ 11 Z-Code видит/выбирает модель ✓
12 Генерация из Z-Code проверена (+ длинный запрос) ✓ 13 ≤70 °C (max 62.5) ✓
14 Без CUDA/OOM (ladder + 60 мин) ✓ 15 Функц. испытания (RU/code/stream/FC) ✓
16 Тест стабильности проведён (60 мин, PASS) ✓
17 GitHub сохранён (этот коммит + результаты + сырая телеметрия) ✓
18 Инструкция отката: `ROLLBACK.md` ✓

## 9. Ограничения и замечания

- В prod-режиме хоста CT128 не стартует вовсе (защита hookscript gpu-mode) —
  норма дизайна; лаборатория возвращается `llm-gpu test --confirm-prod-stop`.
- temperature.memory (Memory Junction) на GeForce недоступен — N/A.
- Часы CT131 в UTC (расхождение с хостом ~3 ч) — не влияет на метки тестов.
- Повторные одинаковые документы попадают в кэш контекста (ускорение);
  холодный путь измерен ladder и первыми тяжёлыми запросами load60.
- finish=length у коротких тестовых max_tokens — артефакт профиля теста.

## 10. Артефакты (перечень)

inventory: pct-config{,-post} 128/131, GPU-inventory, llm-gpu-скрипты,
pkglist, units-снапшот, smoke-131(+full), zcode-control-load60.md,
apt-логи; scripts: prepare/smoke/ladder/soak/load60/compare(.js)+
ct131-ladder.sh; config: unit-файл, engines-131.json;
results/ct131-20261207: raw ladder×6 (raw.jsonl, run.json, scores.json,
telemetry.csv, tele2.csv, server.log), qf-summary.json, ladder-main/summarize
логи, ladder-compare-vs-ct128.txt, load60/* (сырая телеметрия включена),
ct131-ladder.flag/ct131-load60.flag; docs: REPORT-RU.md (этот файл),
ROLLBACK.md, журнал journal/2026/2026-12-07-ct131-deploy.md.
Секретов в репозитории нет (bifrost-ключ остаётся локально в provider_config).
