# HOST и CT127 — привязка GPU по слоту после замены карт (GPU LAB, 04.12.2026)

Почему и что произошло — в [inventory/host-20261204-gpu-swap.md](../../../../../inventory/host-20261204-gpu-swap.md). Здесь — файлы, установка, проверка и откат. Все действия выполнены 04.12.2026 по указанию владельца (18:09 MSK): «В 127 контейнере должна быть 3080 на 7 слоте, а все остальные 3 штуки у тебя в 128. Исправь, если это не так».

## Файлы

| Файл | Назначение | SHA-256 (первые 16) |
|---|---|---|
| [`gpu-lab-slots-bind.sh`](gpu-lab-slots-bind.sh) | привязка узлов GPU контейнеров CT127 и CT128 к текущим `/dev/nvidiaN` по слоту (PCI-адресу) | `eff55bd4` |
| [`gpu-lab-slots-bind.service`](gpu-lab-slots-bind.service) | юнит systemd: на каждой загрузке HOST до старта контейнеров | `b0df50a0` |

## Как работает сценарий

- Таблица «контейнер:узел → PCI-адрес слота»: CT128 `dev0` → `82:00.0` (RTX 3090), `dev4` → `C1:00.0` (слот 5), `dev5` → `01:00.0` (слот 6); CT127 `dev0` → `81:00.0` (слот 7). Слоты и корневые порты подтверждены аудитами HOST.
- Из `/proc/driver/nvidia/gpus/<bus>/information` берёт текущий minor и UUID карты в слоте; ждёт драйвер до 60 с.
- Работающий контейнер не трогает. Если текущий путь в `/etc/pve/lxc/<id>.conf` отличается — исправляет через `pct set <id> --devN path=/dev/nvidiaX,mode=…` (режим сохраняется), резервная копия — `/root/ct<id>-conf-backup-<время>-slots-bind.conf`.
- Карта в слоте не та, что ожидается (в слоте снова меняли карты) — предупреждение и код возврата 1, привязка всё равно по слоту.
- Режимы: `--dry-run` (ничего не меняет, печатает команду); `CT=<id> CONF=<копия.conf> … --dry-run` — проверка логики на копии, без `pct`.

Идентификатором карты в результатах остаётся UUID; номера minor к идентификации не используются.

## Установка (выполнено 04.12.2026 18:18)

```
install -m 0755 gpu-lab-slots-bind.sh /usr/local/sbin/gpu-lab-slots-bind.sh
install -m 0644 gpu-lab-slots-bind.service /etc/systemd/system/gpu-lab-slots-bind.service
systemctl daemon-reload && systemctl enable gpu-lab-slots-bind.service
```

Проверки (повторены 18:40 на временных копиях, без `pct`):

- Копия `128.conf` с путями от загрузки 08:20 → `CT128: dev0 /dev/nvidia2 -> /dev/nvidia1 (0000:82:00.0)`, `dev4` и `dev5` — «already»; команда: `pct set 128 --dev0 path=/dev/nvidia1,mode=0666` — ровно то, что было исправлено руками в 17:50, режим сохранён.
- Копия `127.conf` с путём от загрузки 08:20 → `CT127: dev0 /dev/nvidia1 -> /dev/nvidia2 (0000:81:00.0)` — то же, что исправлено в 18:10.
- Рабочие конфигурации → все четыре узла «already», код 0.
- Ручной запуск в 18:18 (`systemctl start`): оба контейнера работают — «config untouched», код 0; юнит включён (`enabled`). После выхода юнит неактивен — это нормально для `Type=oneshot`.

## Откат

```
systemctl disable --now gpu-lab-slots-bind.service
rm /etc/systemd/system/gpu-lab-slots-bind.service /usr/local/sbin/gpu-lab-slots-bind.sh
systemctl daemon-reload
```

Конфигурации контейнеров сценарий в рабочем режиме 04.12 не менял — откатывать в них нечего. Сами исправления контейнеров (17:50 CT128, 18:10 CT127) откатываются командами из таблицы в [инвентаризации](../../../../../inventory/host-20261204-gpu-swap.md).

## CT127: привязка на уровне служб

Резервные копии юнитов и drop-in'ов — внутри CT127, `/root/ct127-llama-backup-20261204-1820/`. Откат: удалить `90-gpu-slot7.conf` из каталогов `llama-server.service.d`, `ct127-gateway.service.d`, `ct127-unified.service.d`, `ct127-lfm-text.service.d`, `ct127-lfm-vision.service.d` (все — в `/etc/systemd/system/`), затем `systemctl daemon-reload` и перезапуск пяти служб.

## Ограничения

- Сценарий знает только четыре узла CT127/CT128. CT130 и CT132 (production) не затрагивает; их служба `gpu-lxc-minor-fix.service` владельца на этой загрузке завершилась с ошибкой из-за устаревшего UUID — вынесено владельцу.
- Внутри контейнера CT127 осталась привязка служб по UUID карты (drop-in'ы): она следует за картой, а не за слотом.
