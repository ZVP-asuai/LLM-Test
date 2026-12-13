# Откат (ТЗ №5)

## Исходная и финальная конфигурации

Исходная (CTRL) и окончательная конфигурации различаются только параметрами этапов B/C/D/E
(см. final-config.env). Движок и модель не менялись (b13171 / QAD-Q4_0, /mnt/models —
read-only), /opt/ct128-lab/llamacpp не пересобирался — откат движка не требуется.

## Откат к CTRL (исходная конфигурация ТЗ №4/№5)

```bash
/opt/ct128-lab/llamacpp/llama-server \
  -m /mnt/models/LFM2.5-24B-A2B-GGUF/LFM2.5-24B-A2B-QAD-Q4_0.gguf \
  -ngl 99 -c 131072 -fa on -b 2048 -ub 2048 -ctk f16 -ctv f16 \
  --parallel 1 --load-mode mlock --fit off --host 127.0.0.1 --port 8081
```

или `bash /opt/ct128-lab/tz5/scripts/start5.sh` без переопределений LC_* (дефолты = CTRL).

## Откат с принятых оптимизаций (если финал ≠ CTRL)

1. Остановить сервер: `pkill -f 'llama-serve[r]'` (только собственные процессы llama-server).
2. Запустить CTRL-команду выше (или `FINAL_*` из rollback-варианта final-config.env).
3. Параметры кэширования (`--cache-ram`, `--ctx-checkpoints`, `--checkpoint-min-step`,
   `--cache-idle-slots`) в CTRL явно не задаются — работают дефолты движка b13171
   (8192 МиБ / 32 / 8192 ткн / on); если требуется полностью исходное поведение сервера —
   добавить `--cache-ram 0` (отключает RAM prompt cache).

## Что НЕ менялось (целостность)

- Production-контейнеры, Proxmox, драйверы, PCIe, IOMMU, hookscript — не затронуты.
- Power Limit 300.00 Вт — проверяется после испытаний (nvidia-smi -q -d POWER).
- Скрипты и результаты ТЗ №2/№3/№4 (`/opt/ct128-lab/lab`, `tz2/`, `tz3/`, `tz4/`) — только
  чтение; документы замеров (prompt-*.txt) и ключи игл не изменялись.
- Модельный склад /mnt/models — read-only, без изменений.
