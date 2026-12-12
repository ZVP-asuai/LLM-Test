# Возврат RTX 3080 (слот 6) из CT128 в CT133

Состояние на 12.12.2026 после испытаний: карта слота 6 (PCIe `0000:01:00.0`, UUID
`GPU-367a0837-21e4-64b8-d522-5cc3cf7297b2`) привязана к CT128 как `dev0: path=/dev/nvidia3,mode=0666`;
у CT128 временно закомментирована строка `hookscript:`; GPU-устройства из CT133 удалены.
Резервные копии конфигураций: HOST `/root/gpu-move-20261212/{ct133,ct128}.conf.bak`,
локально `Documents\CT128\evidence\gpu-move-20261212\`.

## Шаги (консоль Proxmox HOST)

```bash
# 0) Остановить CT128 (лаборатория; тесты завершены)
pct stop 128

# 1) Вернуть GPU-устройства в CT133 (конфиг из бэкапа /root/gpu-move-20261212/ct133.conf.bak):
#    dev0=/dev/nvidiaN, где N — ТЕКУЩИЙ Device Minor карты 0000:01:00.0 (проверить!):
MINOR=$(sed -n 's/^Device Minor:[[:space:]]*//p' /proc/driver/nvidia/gpus/0000:01:00.0/information)
echo "Минор карты слота 6: $MINOR"
pct set 133 --dev0 path=/dev/nvidia${MINOR},mode=0666
pct set 133 --dev1 path=/dev/nvidiactl,mode=0666
pct set 133 --dev2 path=/dev/nvidia-uvm,mode=0666
pct set 133 --dev3 path=/dev/nvidia-uvm-tools,mode=0666

# 2) Снять привязку карты с CT128 и вернуть строку hookscript
pct set 128 --delete dev0
sed -i 's/^#hookscript:/hookscript:/' /etc/pve/lxc/128.conf

# 3) Запустить CT133 и проверить карту
pct start 133
pct exec 133 -- nvidia-smi --query-gpu=index,uuid,name,pci.bus_id,memory.total --format=csv
# Ожидается: одна карта, UUID 367a0837-..., 01:00.0, 20480 MiB
```

## Важные оговорки

1. **Hookscript.** При возврате строки `hookscript:` в конфиг CT128 он снова начнёт блокировать
   его запуск в prod-режиме (и требовать привязки dev0/dev4 к картам CT130) — как и до испытаний.
   Это исходное состояние контейнера; вопрос о правках скрипта — отдельное решение владельца
   (сегодня по ТЗ скрипт не менялся, менялась только строка в конфиге).
2. **Старт CT133 под hookscript.** Скрипт для CT133 (prod) требует остановленных CT127 **и** CT128.
   Если CT127 работает на момент возврата — кратко остановить его, запустить CT133, затем CT127
   (порядок и окно — на усмотрение владельца). Либо временно закомментировать `hookscript:` у CT133
   на момент старта и вернуть после.
3. **Сервисы CT133.** `pplx_embed_app` (:8081) и OCR (:8090) после возврата карты должны снова
   увидеть GPU. Проверить: `pct exec 133 -- nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv`.
4. **Power Limit** карты не менялся в ходе испытаний (был заводской 320 Вт на 12.12.2026).
5. **Комплекты LFM2.5 остаются на складе** (`/mnt/ai-models/models/LFM2.5-24B-A2B-*`) — решение
   об удалении отдельно (регламент разд. 6: ревизия места).
