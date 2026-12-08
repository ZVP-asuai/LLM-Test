# qwen38-strata-3080x2-20261208

Ускоренная оптимизация Strata (Qwen3.8-Flash-Next UD-Q4_K_XL) на 2× RTX 3080 20 ГБ, CT128. 08.12.2026, цикл ≤60 мин.

- **report.md** — полный отчёт: восстановление исторической сборки (0.2.23/4560d03, engine 0.1.70 custom, Control 0.1.70), инцидент gpu-mode-guard, результаты 8K/32K/128K (cold nonce + warm), подтверждение DFlash2 (73–81% acceptance), сводная таблица против исторической 3090 / штатной 0.1.73 / QEngine, ответы на 9 вопросов ТЗ, что осталось непроверенным, воспроизведение и откат.
- **raw/** — probes.jsonl, probes-r2.jsonl, server.log (метрики движка), telemetry.csv (81 отсчёт 2 с), config-run.json, chain.log, build-hashes.txt.
- **scripts/** — launch-control.sh (systemd-run запуск), bench-chain.sh (бенч-цепочка), scripts-direct-launch-attempt.sh (отрицательный результат: голый engine-протокол).

Ключевые числа (PL 260 Вт, cold): prefill 8K ~2000 / 32K ~3283 / 128K 3838 tok/s; decode 79–97 tok/s; TTFT 4.1/10.0/34.2 с; max 53.5 °C; 0 CUDA/OOM/Xid.
## Фаза 2 (доработка, 19:34–20:0x MSK)

- **Исправления аудита v1**: сумма DFlash2 826/1099=75.2% (не 750/1080); suffix 566/662=85.5% (не 92–93%); finish_reason проб; эхо-подтверждение 5/11 STRATA_* env.
- **Новое**: 255K cold (3753.6 tok/s, finish=stop, запас 684 ток.), Parallel-2 (agg decode 166.9, оба stop), качество 8/8 (код прогнан 9 assert'ами), s3-four A/B (SHA be109d27 сверен — без прироста, 128K decode −15–17%), soak 5 мин (28 итераций, 0 ошибок, max 60.75 °C, guard 68 не срабатывал).
- **Файлы**: raw/server-phase2.log, raw/s3four-server.log, raw/phase2-* (probes/quality/telemetry/soak/answers), scripts/phaseA.sh, phaseB.sh, quality.py, soak.sh (v2 float-safe), launch-s3four.sh. Отчёт: report.md (v2) + report.html.

## Фаза 3 (final verification, 20:03–21:00 MSK)

- **final-verification/** — Stage A: метрика параллелизма исправлена на interval-correct (агрегат 2×8K = 49.1 tok/s, а не 166.9 — та сумма скоростей при последовательной генерации); Stage B: матрица контекстов 8K–255K ×2 (cold nonce) + recovery после 255K; Stage C: качество 8/8 (два ранее обрезанных пункта закрыты бюджетом 4096, код — изолированные assert PASS) + needle 64K/192K PASS, 255K — FAIL по физическому бюджету (факты верны внутри reasoning); D1: CPU-пул/потоки/STRATA_* (5/11 рантайм-подтверждены); D2: деградации после 255K нет; D3: KV q4_0 — без выигрыша, оставлен int8; D4: s3-four carry-over (без прироста).
- Восстановление: :8080 — оригинальный конфиг, API 200, probe decode 82.6 tok/s, посторонних процессов нет.
- Данные: raw/ (parA, stageB, stageC, d3, server.log), scripts/ (parN.py, stageC.py, needle255.py, d3-kvq4.sh, kvq.py), CHECKSUMS.sha256. Отчёт: final-verification/report.md.
