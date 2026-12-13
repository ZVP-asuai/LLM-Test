# ТЗ №6 — окончательная приёмка и перенос LFM2.5 в CT133 (2026-12-13)

Ветка `lfm25-ct133-production` от `b7e8027` (финал ТЗ №5).

- `accept-ct128.md` — Этап A: приёмка окончательной конфигурации на CT128 (331 с из 900; все 7 пунктов §3 PASS)
- `audit-ct133.md` — Этап C: аудит CT133 (часть 1 до изменений; часть 2 — после старта)
- `MIGRATE-CT133.md` — сверка RETURN-GPU-CT133.md + пакет команд владельцу (Этап E) + план C/D/F
- `deploy/` — systemd-юниты (`llamacpp-lfm25.service`, `llamacpp-mon.service`), `/etc/llamacpp/*`,
  `wait-health.sh`, `mon-llamacpp.sh`
- `scripts/` — исправленные скрипты приёмки (mon6: hotspot/memory отдельно; start6/stop6: PID без pkill)
- `data/` — результаты приёмки CT128 (speed/cache/quality/raw/thermal, ответы, журналы)
- `rollback-ct133.md` — порядок отката (служба, старый движок, GPU)
- `report-RU.md` — итоговый отчёт (заполняется по завершении Этапов F–H)

Утверждённая конфигурация (§2, не менять): LFM2.5-24B-A2B QAD Q4_0, llama.cpp b13171/88405c1af,
131072, 4096/4096, KV F16/F16, cache-ram 8192, ctx-checkpoints 32, cms 8192, idle-slots on,
FA on, offload 0, parallel 1, PL 300 Вт, Tmax 70 °C.
Движок SHA256 `d45a47b2…`, модель SHA256 `d1c03f73…`.
