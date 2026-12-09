# Этап 9 (подготовка). Инвентаризация CT128 — исходные данные и план очистки

Инвентаризация выполнена 09.12.2026 22:25–22:27 MSK, только чтение (`ct128-inventory.sh`), ничего не удалялось.
Очистка CT128 выполняется **только** после подтверждённого запуска CT130 и проверки production API (задание, этап 9).

| Файл | Что в нём |
|---|---|
| `inventory.txt` | диски; размеры всех каталогов `/var/lib/strata-data` и `final-20261209`; домашний каталог root; `/opt`, `/usr/local/bin`, `/tmp`; юниты; пути из окончательной конфигурации; SHA256 файлов окончательной конфигурации; прочие движки |
| `inventory2.txt` | крупный `/root/models-dl` (состав, файлы больше 512 МиБ), `/opt/nvidia`, `/opt/seppia-050`, `/root/src`, `/root/.local/share/strata`; какие библиотеки CUDA использует окончательный движок |

## Состояние

Диск CT128: 246 ГБ, занято 227 ГБ (98 %), свободно 6.3 ГБ. Из них окончательная конфигурация занимает ≈3.9 ГБ
(Control 347 МиБ, движок 931 МиБ, пакет 1 427 МиБ, слой MTP 1 461 МиБ, профиль 1 МиБ). Всё остальное — эксперименты
предыдущих циклов: старые сборки, исходники, загрузки моделей внутрь корневой ФС, временные каталоги прогонов.

## Что остаётся (окончательная конфигурация, проверена в этапах 3–4)

| Путь | SHA256 |
|---|---|
| `/etc/systemd/system/strata-final.service` | `5967e5cacd8f05614df9607067d5f08116021b6d9fc98d7249e43a9fc01432fb` |
| `final-20261209/config-final.json` | `8848fc9ba1d90f444ac5395b64122894d4d300d8a686020132574a55759aa731` |
| `final-20261209/engine/0.1.73-linux-x86_64-cuda-cuda13` (`strata`, `strata-vision`, `strata-split-2-sm86`, библиотеки) | `56be46b0…`, `734cbb55…`, `50363924…` |
| `final-20261209/terminal/0.1.78`, `home`, `logs`, `bin/final-ready.py`, `bin/final-rollback.sh`, `README.txt`, `config-ct130.json`, `ct130/`, `prompts/` | суммы — в `components/SHA256SUMS.bundle` и `CHECKSUMS.sha256` |
| `packs/unsloth-ud-q4_k_xl-ablm06` | `dense.bin` `f5317405…` |
| `expert-profile.bin` | `8f59b4aa…` |
| `ct128-lab-20261201/mtp-qwen38/rt-q4_0` | `experts.bin` `cb101ab3…`, `dense.bin` `c724dc0b…` |

Эти пути — ровно те, на которые ссылается `config-final.json` (`inventory.txt`, раздел 6), плюс смонтированное
хранилище модели `/mnt/models-store` (только чтение, не удаляется), `/opt/nvidia-host` (библиотеки драйвера),
системные файлы и журналы, SSH-ключи и мониторинг (`/usr/local/bin/node_exporter`, `node` — не относятся к Strata).

## Что предлагается удалить (перечень для `--dry` сценария очистки)

| Группа | Объекты | Объём, МиБ |
|---|---|---|
| A. Прежние циклы лаборатории | `/var/lib/strata-data/`: `ct128-lab-20261130` (54 086), `ct128-lab-20261204` (4 771), `strata-research-20261208` (920), `ab-20261124` (851), `dflash2` (823), `strata-q4-lite-0.1.75.1-cuda13.tar.gz` (607), `ct128-tuned-lab` (324), `qwen-routetrace-CKENEM` (75), ≈205 временных каталогов `longctx-*`, `qwen-*` и прочие мелкие (≈300); `ct128-lab-20261201` — целиком (10 972), кроме `mtp-qwen38/rt-q4_0` | ≈74 000 |
| B. Старые версии Strata в `/opt` | `strata-latest` (6 783), `strata-0210` (2 901), `strata-0221` (2 525), `strata` (1 493), `strata-ab-0212` (1 478), `strata-0228` (1 339), `strata-ab-0215` (1 317), `strata-ab-0216` (1 183), `strata-ab-0167p` (648), `strata-ab-basalt8gram-*`, `strata-ab-gdnselect-*`, `strata-ab-lookup7015-*` (по 79) | ≈19 000 |
| C. Другие движки (в окончательной конфигурации не используются) | `/opt/llamacpp` (677), `/opt/llamacpp-prism` (142), `/opt/llamacpp-prism-src` (223), `/opt/llamacpp-b12977` (291), `/opt/cudart-b12977` (582), `/opt/bench` (18), `/opt/seppia-050` (1 191; назначение не установлено — см. вопросы) | ≈3 100 |
| D. Загрузки, исходники, сборки, кэши в `/root` | `models-dl` (98 593: `qengine-akf` 44 767, `UD-Q4_K_XL` — Qwen4-35B-A3B, 35 422, `qwen4-freetoken-mtp` 8 087, `freetoken-models` 4 045, `ninfer` 1 616, `llama-patch-builds` 995, сборки QEngine/PolyStrata/decodrs/llama.cpp), `src` (4 235), `.local/share/strata` (3 442 — данные приложения с прежней версией 0.1.76), `.cache/pip` (2 994), `dl-strata-0221` (1 413), `qe-lab` (900), `ab-20261124` (182), `strata-q36-install` (97), `lab-*`, `strata-*research*`, `ct128-*`, `qefinal`, `qeopt` и ≈100 сценариев и журналов экспериментов; `.local/bin/strata`, `.local/bin/rustingstrata`, `.cache/rusting_strata`, `.config/strata` | ≈127 000 |
| E. Внутри `final-20261209` | `dl` (373: AppImage и архив Control — установщики), `dflash2` (325), `tests`, `pf`, `backup`, `bin/*` кроме `final-ready.py` и `final-rollback.sh`, промежуточные `config-{df2,mtp,mtpr,prev,rollback}.json`, `strata-final.service.copy`, `LAB_CLOCK*` | ≈700 |
| F. Прежние юниты | `strata@.service`, `strata@.service.bak-20261105-visionB`, `test-strata-0215.service`, их копии в `/root` | — |
| G. Временные файлы | `/tmp/*` (каталоги `strata-vision-*`, списки, журнал-заглушка), `/var/tmp/ceb-owner-r4-*` | ≈200 |
| H. Инструменты разработки | `/opt/nvidia/nsight-systems` (1 215 — профилировщик; окончательный движок им не пользуется, его библиотеки CUDA лежат рядом с ним), `/root/.cache/{uv, matplotlib, puppeteer, huggingface}`, `/root/.local/bin/{uv, uvx}` | ≈1 230 |

Результаты исследований, необходимых для истории, за предыдущие циклы опубликованы на GitHub (`LLM-Test`, каталоги
циклов); удаления выполняются по перечню `--dry`, опубликованному до удаления.

## Вопросы владельцу (до очистки CT128)

1. **QEngine в CT128.** Установленного движка нет: нет службы и исполняемого файла в PATH; есть экспериментальные
   исходники, сборки и лаборатория (`/root/models-dl/QEngine*`, `/root/models-dl/qengine-akf`, `/root/qe-lab`,
   `/root/qefinal`, `/root/qeopt`, `/root/.cache/qengine`, `/root/.local/state/qengine`). По правилу задания QEngine
   сохраняется, только если он установлен и испытан; в окончательную конфигурацию он не входит. Предложение: удалить
   из CT128 вместе с группами C–D. Данные QEngine на хранилище моделей (`/mnt/models-store/qengine-int6`,
   `qengine-akf`) не трогаются в любом случае. **Нужно слово владельца: удалить или сохранить.**
2. **`/root/models-dl` (96 ГБ).** Модели, загруженные внутрь корневой ФС CT128 в ходе экспериментов: Qwen4-35B-A3B
   UD-Q4_K_XL (35 ГБ; такая же модель есть на хранилище — `Qwen4-35B-A3B`), safetensors `qengine-akf` (44 ГБ; такие же
   на хранилище), наборы FreeToken/MTP, ninfer. Предложение: удалить (дубликаты моделей и неиспользуемые загрузки
   внутри rootfs). Исходная модель на примонтированном диске не затрагивается. **Нужно подтверждение.**

Сценарий очистки `scripts/ct128-cleanup.sh` пишется по этому перечню после ответов на вопросы 1–2; порядок тот же,
что для CT130: `--dry` (перечень публикуется) → `--yes`; после очистки юнит `strata-final` перезапускается, чтобы
доказать, что оставшегося набора достаточно для запуска.
