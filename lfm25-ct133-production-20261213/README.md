# ТЗ №6 — окончательная приёмка и перенос LFM2.5 в CT133 (2026-12-13) — ВЫПОЛНЕНО

Ветка `lfm25-ct133-production` от `b7e8027` (финал ТЗ №5). Статус: **этапы A–H завершены,
CT133 в продакшне, API `http://192.168.1.133:8082/v1` запущен и проверен**.

- `report-RU.md` — итоговый отчёт (§11): приёмка, перенос, результаты G, сравнительная
  таблица CT128/CT133, инцидент PL, аварийное восстановление
- `accept-ct128.md` — Этап A: приёмка окончательной конфигурации на CT128 (331 с из 900; все 7 пунктов §3 PASS)
- `audit-ct133.md` — Этап C: аудит CT133 (обе части; старый движок отсутствовал, aux-сервисы не тронуты)
- `MIGRATE-CT133.md` — сверка RETURN-GPU-CT133.md + пакет Этапа E + СТАТУС ВЫПОЛНЕНИЯ с отклонениями
  (URL-кодирование hookscript, ldconfig-фикс cudart, PL-инцидент 260→300)
- `deploy/` — установлено на CT133: `etc/systemd/system/llamacpp@.service` (шаблон,
  экземпляр `llamacpp@lfm25`), `llamacpp-mon.service`, `etc/llamacpp/{lfm25.env,start-llamacpp.sh}`,
  `etc/sudoers.d/91-engine-agent-llamacpp`, `etc/ld.so.conf.d/llamacpp-cudart.conf`,
  `opt/llamacpp/bin/{wait-health.sh,mon-llamacpp.sh}`
- `scripts/` — исправленные скрипты приёмки (mon6: hotspot/memory отдельно; start6/stop6: PID без pkill)
- `data/` — результаты приёмки CT128 (speed/cache/quality/raw/thermal, ответы, журналы)
- `data-g133/` — результаты приёмки CT133 (Этап G: speed/cache/quality/raw/thermal, ответы, журналы)
- `rollback-ct133.md` — порядок отката (служба, старый движок, GPU)
- `SHA256SUMS.txt` — контрольные суммы всех файлов каталога

Утверждённая конфигурация (§2, не менялась): LFM2.5-24B-A2B QAD Q4_0, llama.cpp b13171/88405c1af,
контекст 131072, batch/ubatch 4096, KV F16/F16, cache-ram 8192, ctx-checkpoints 32, cms 8192,
idle-slots on, FA on, offload 0, parallel 1, PL 300 Вт, Tmax 70 °C.
Движок SHA256 `d45a47b24d10ce26808e3251bb7cff0b6dae4270e5c47ec885e6fca09f715010`,
модель SHA256 `d1c03f73ecaf61017d70419eec9e5dc0b05d50ae26c23d522829b934fbabf8a5`
(общий склад /mnt/models, без дублирования). Отклонение производительности CT133 от CT128:
prefill ≤1.4 %, decode ≤3.0 % (допуск §9 — 5 %).
