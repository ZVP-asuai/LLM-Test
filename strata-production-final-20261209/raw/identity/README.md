# Этап 2. Идентичность модели — исходные данные

Вывод команд в лаборатории CT128 (09.12.2026, только чтение), сведения о файлах репозиториев Hugging Face (открытое
API, только JSON) и карточки репозиториев (текст README). Никакой модели не скачивалось.

| Файл | Что в нём |
|---|---|
| `hf-compare.out` | сравнение SHA256 пяти локальных файлов с опубликованными суммами (`oid` указателей LFS) четырёх репозиториев: `huihui-ai/Huihui-Qwen3.8-Flash-Next-abliterated-v2-GGUF`, `ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-GGUF`, `unsloth/Qwen3.8-Flash-Next-GGUF`, `SC117/Qwen3.8-Flash-Next-GSQ-RCO-abliterated-GGUF` |
| `raw-id.out` | точка монтирования тома, каталог модели и его окружение, владелец и права, размеры и SHA256 пяти файлов, метаданные GGUF (частей и mmproj), строковой скан на пометки `ablit`/`gsq-rco`/`heretic`/`uncensor`, файлы пакета модели |
| `raw-id2.out` | верхний уровень хранилища моделей, `Opisanie.md` владельца, каталоги M06, пакеты приложения, суммы `dense.bin`, запись установки, кэш Hugging Face, запись создания пакета `ablm06` |
| `raw-probe.out` | сведения о сервере: параметры бюджета мышления, приём изображений, комплектный Python, слой MTP, документ-наполнитель |
| `raw-probe2.out` | уровни усилия мышления в коде сервера, журналы сборки слоя MTP (`fetch.log`, `inventory.log`, `pack-q4_0.log`, `rt-q4_0.log`, отчёт `mtp-q4_0.gguf.report.json`) |
| `huihui-ai_Huihui-Qwen3.8-Flash-Next-abliterated-v2-GGUF.md` | карточка издателя abliterated-варианта v2 |
| `ISTA-DASLab_Qwen3.8-Flash-Next-GSQ-RCO-GGUF.md` | карточка происхождения mmproj |
| `hfcmp.js` | сценарий сравнения сумм (запускался на рабочей станции; результат — `hf-compare.out`) |

Вывод и оговорки — [`../../REPORT.md`](../../REPORT.md), раздел 2.
