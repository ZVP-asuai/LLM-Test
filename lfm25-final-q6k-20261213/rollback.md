# Откат (ТЗ №4)

## Откат к конфигурации ТЗ №3 (QAD Q4_0, CTRL, всё на GPU)

Запуск (обёртка ТЗ №2, не изменялась):

```
cd /opt/ct128-lab && LC_B=2048 LC_UB=2048 LC_KV=f16 bash lab/start-llamacpp.sh f16
```

эквивалентно:

```
/opt/ct128-lab/llamacpp/llama-server \
  -m /mnt/models/LFM2.5-24B-A2B-GGUF/LFM2.5-24B-A2B-QAD-Q4_0.gguf \
  -ngl 99 -c 131072 -fa on -b 2048 -ub 2048 -ctk f16 -ctv f16 \
  --parallel 1 --load-mode mlock --host 127.0.0.1 --port 8081
```

(спекуляция выключена по умолчанию; NGRAM-MOD в production не продвигался — аудит c35e6ae)

## Откат с финальной конфигурации ТЗ №4

1. Остановить сервер: `pkill -f 'llama-serve[r]'`
2. Запустить команду выше (QAD Q4_0 полностью на GPU, без n-cpu-moe / moe-cache).
3. Файл Q6_K `/opt/ct128-lab/models-q6k/LFM2.5-24B-A2B-Q6_K.gguf` можно удалить, если решение — не использовать Q6_K
   (19.7 ГиБ на локальном диске CT128; /mnt/models не затрагивался).
4. Изменений Proxmox/PCIe/IOMMU/драйверов/hookscript/Power Limit нет — на стороне хоста откат не требуется.

## Что НЕ менялось (проверка целостности)

- Power Limit 300.00 Вт, драйвер 620.70.06, карта/слот 6 — не менялись (см. environment.md).
- Скрипты ТЗ №2/№3 (`/opt/ct128-lab/lab/*`, `/opt/ct128-lab/tz2/`, `/opt/ct128-lab/tz3/`) — не изменялись.
- Модельный склад /mnt/models — read-only, без изменений.
