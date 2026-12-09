# Инструкция восстановления

Порядок действий при сбое — от простого к тяжёлому. Всё, что выполняется на хосте Proxmox (`vzdump`, `pct …`), делает
владелец вручную из `root@AI:~#`.

## 1. Служба не отвечает или упала (CT130 и CT128)

```
systemctl status strata-final --no-pager | head -n 20
journalctl -u strata-final -n 50 --no-pager
tail -n 40 /var/lib/strata-data/final-20261209/logs/engine-ct130.log     # в CT128: logs/engine.log
bash /var/lib/strata-data/final-20261209/ct130/strata-final-ctl.sh status   # юнит, память карт, /health
```

- Юнит перезапускается сам при сбое (`Restart=on-failure`, пауза 10 с). `NRestarts` в выводе `status` показывает число
  перезапусков.
- Ручной перезапуск: `strata-final-ctl.sh restart`. Команда `start` не завершится, пока API не ответит **и** модель не
  займёт память на обеих картах, поэтому сервис не останется в состоянии «HTTP отвечает, модели нет».
- Если после сбоя память карт держит процесс, которого нет в юните: `nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv`
  — остановить этот процесс, затем `start`.

## 2. Повреждён юнит или конфигурация

Юнит и конфигурация лежат в комплекте. Повторная установка ничего не перезаписывает, кроме файла юнита:

```
pct exec 130 -- bash /var/lib/strata-data/final-20261209/ct130/ct130-apply.sh --dry    # смотрим, что не так
pct exec 130 -- bash /var/lib/strata-data/final-20261209/ct130/ct130-apply.sh --yes
```

`ct130-apply.sh` пересоздаёт юнит и печатает его `config-ct130.json sha256=…` — сверьте с
`b3b6efb62145dd291e06e611d111ba81248d653a82760e287749d15f88725e34`.

В CT128 юнит лежит в репозитории (`configs/strata-final.service`, sha256 `5967e5ca…`) и в
`/var/lib/strata-data/final-20261209/strata-final.service.copy`:
`install -m 644 …/strata-final.service.copy /etc/systemd/system/strata-final.service && systemctl daemon-reload`.

## 3. Повреждён комплект (не сходятся контрольные суммы)

```
cd /var/lib/strata-data && sha256sum -c final-20261209/ct130/SHA256SUMS.bundle | grep -v ': OK'
```

- Не совпадающие или отсутствующие файлы — доставить комплект заново (раздел A инструкции установки): архив
  `/root/strata-final-0229-bundle.tar` на хосте (сохранить его после установки) либо собрать заново в CT128
  (`make-bundle.sh`), пока лаборатория хранит компоненты. Повторная распаковка в `/var/lib/strata-data` безопасна:
  перезаписываются только файлы комплекта, журналы и `ct130/state` не трогаются.
- Модель: суммы пяти файлов — `components/model-sha256.txt`; `ct130-precheck.sh --full-sha` сверяет все части на месте
  (читается 112 ГБ, несколько минут).

## 4. Потерян контейнер CT130

Полное восстановление — из резервной копии, созданной перед переносом:

```
pvesm list HDD-BACKUP                      # найти архив vzdump-lxc-130-<дата>.tar.zst
pct stop 130 && pct destroy 130            # только по отдельному решению: контейнер заменяется
pct restore 130 HDD-BACKUP:backup/vzdump-lxc-130-<дата>.tar.zst --storage NVME-AI
pct config 130                             # сверить с /root/ct130-config-before-strata-final-0229.txt
llm-gpu status
```

Что нужно знать до восстановления:

- В архив попадает только rootfs контейнера. Содержимое примонтированных каталогов (хранилище моделей, библиотеки
  драйвера) в архиве нет — они остаются на месте.
- Настройки контейнера (память, ядра, точки монтирования, устройства, hookscript) восстанавливаются из архива, но
  hookscript-файл лежит на хосте — после восстановления сверить `pct config 130` с сохранённой копией и при необходимости
  вернуть строку `hookscript:` командой `pct set 130 --hookscript <путь>`.
- В архиве — состояние **до** переноса (прежний Strata 0.2.10). После восстановления установка новой конфигурации
  повторяется по инструкции установки (раздел A1, начиная с доставки комплекта).

## 5. Лаборатория CT128

- Служба не отвечает — как в разделах 1–2 (юнит `strata-final.service`, журнал `logs/engine.log`, `logs/server.log`).
- До очистки CT128: возврат к прежней проверенной конфигурации — `pct exec 128 -- bash /var/lib/strata-data/final-20261209/bin/final-rollback.sh`.
- После очистки CT128 в контейнере остаётся только окончательная конфигурация; всё удалённое сохранено в GitHub
  (теги `strata-final-0.2.29-20261209` и `strata-production-final-20261209`).

## 6. Ключ API

Если ключ `/etc/strata/strata.env` утерян — сервис не пройдёт предварительную проверку. Новый ключ создаёт владелец
(строка `STRATA_API_KEY=<значение>`, права root:600); клиенты должны получить его защищённым способом. В репозиторий
значение ключа не попадает никогда.
