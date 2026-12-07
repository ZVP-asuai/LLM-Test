# Инструкция отката — CT131 (QEngine 1.7.4 + Qwen4 A-KF)

Все исходные объекты сохранены: образ vzdump, архив Strata-стека внутри CT131,
копии конфигов pct, бэкап provider_config в Z-Code. Модель НЕ изменялась:
исходная копия A-KF (CT128:/root/models-dl/qengine-akf) не удалена и не
модифицирована; в бою используется отдельная копия
/mnt/ai-models/models/qengine-akf (93 файла, SHA == лабораторный манифест).

## 1. Частичный откат: только Z-Code (без сервера)
- На машине Z-Code (WIN-TEST-AI, 192.168.1.206): восстановить `~/.zcode/v2/provider_config.json` из
  `provider_config.json.bak-before-ct131-20261207` (или удалить провайдер
  `ct131-qengine` и его providerModelRule). Hot-reload, перезапуск не нужен.
- На VM500 (Z-Code владельца): удалить/не добавлять профиль `ct131-qengine`.

## 2. Откат сервиса CT131 в standby (без касания GPU)
Внутри CT131 (`pct exec 131 -- bash`):
```
systemctl disable --now qengine-qwen4-akf ct131-model-ingress   # ingress — по желанию
mv /opt/archive-20261208/strata-qwen4 /opt/
mv /opt/archive-20261208/etc-strata-qwen4 /etc/strata-qwen4
mv /opt/archive-20261208/qwen4-35b-a3b.service /etc/systemd/system/
mv /opt/archive-20261208/qwen4-35b-a3b.service.d /etc/systemd/system/
systemctl enable --now qwen4-35b-a3b
```
Сервер QEngine останавливается (`systemctl stop qengine-qwen4-akf`), порты 8085
освобождаются; qetop/логtee завершаются с родителем.

## 3. Возврат RTX 3090 в лабораторию (из консоли хоста root@AI)
Штатный путь — собственный инструмент владельца (конфиг-режимы GPU):
```
llm-gpu test --confirm-prod-stop
```
- переводит хост в test-режим, останавливает прод-группу (132/130/131),
  выполняет gpu-lab-slots-bind (CT128 dev0 = слот 1 = 0000:82:00.0 = UUID
  GPU-c09aac19-fd84-407a-8c4c-064b2b6eb6f2), запускает лабораторную группу.
- Ручная альтернатива (если llm-gpu недоступен): `pct stop 131` (после
  останова прод-группы), `pct set 128 -dev0 pci=0000:82:00.0`, `pct start 128`.
- ВНИМАНИЕ: в prod-режиме CT128 не запускается вообще (защита hookscript
  gpu-mode-guard-20261206) — это норма, а не поломка.

## 4. Полный откат CT131 к состоянию до деплоя
Образ: vzdump CT131 от 2026-12-07/08 (storage HDD-BACKUP, compress zstd),
снят до изменений. На хосте: `pct destroy 131` + восстановление из образа
(или `vzdump --restore` в новый id с последующим swap). Конфиг до деплоя —
`inventory/pct-config-131.pre-deploy.txt` (сравнение).

## 5. Что НЕ нужно откатывать
- Веса Qwen4 A-KF (не менялись), dflash2 (часть копии).
- Драйверы/CUDA/PCIe/IOMMU/BIOS/hookscript хоста (не менялись).
- CT130 и CT132 (не затрагивались).
- curl и python-зависимости CT131 (добавлены, безвредны).
