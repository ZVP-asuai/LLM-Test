# Strata MAX — автономный цикл 2: CT128, 2× RTX 3080, Qwen3.8 Flash Next UD-Q4_K_XL

**Итог цикла: ни одна оптимизация не доказана по правилу ТЗ; прод оставлен на исходной конфигурации.** Подробности — в отчёте.

- **Отчёт:** [report.md](report.md) — итог, таблицы, методика, воспроизведение и откат.
- `configs/` — `config-run.json` (прод, совпадает с исходным), `config-run.pre-c2.json` (до цикла), `config-run.aux-c2.json` (проверявшийся вариант AUX).
- `raw/ct128/data/` — исходные данные с CT128 без правок: `c2-probes-R*.jsonl` (пробы раундов R2–R7), `c2-adopt.jsonl` (прод с AUX), `c2-analysis-all.txt` (сводка), `chain-R*.console`, `c2-run-*.log`, `server-c2-R*.log`, `c2-prodlog-full.log` и `c2-prodlog-extract.log` (лог Control за время цикла), `c2-temp*.log` (температура GPU), `c2-vram-*.txt`, `stageq2/` и `stageq2-console.log` (батарея качества), `adopt-c2.console`, `c2-notes.txt`.
- `raw/ct128/raw-configs/` — `c2-*.json`: конфиги каждого варианта (прод ± одно изменение); `upstream/` — `SHA256SUMS` релиза v0.2.25 и журнал загрузки.
- `raw/ct128/prod/` — конфиги прода: до цикла, проверявшийся AUX, до прошлого цикла.
- `raw/ct128/build/` — исходная сборка: `binary.sha256`, `patches.sha256`, 4 патча, `build.log`, `ldd.txt`.
- `scripts/` — скрипты, которыми получены данные: `chain-cycle2*.sh` (цепочка экземпляров и батареи), `parC2.py`, `table-c2.py`, `analyze-c2.py`, `stageQ2.py`, `adopt-c2*.sh`, `wd-ext-cycle2*.sh` (тепловой предохранитель), аудиты и скрипты выгрузки.
- `CHECKSUMS.sha256`.

Базой сравнения служит исходная сборка Engine 0.1.70 custom (SHA256 `b8f63e4d…d2f2`) с прод-конфигом на начало цикла, а не стандартная Strata.
