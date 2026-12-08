# Постоянные настройки стенда — на подпись владельца (08.12.2026)

Два элемента, подготовленных по плану закрытия (раздел 4C). **Агент их не устанавливал** — HOST и автозапуск вне полномочий агента; установка только владельцем. Обоснование — [итоговый документ](../2026-12-08-project-closeout-RU.md), разделы 6 и 8.

Зачем: сервер QEngine сейчас запущен вручную (вне systemd, автозапуска нет), а Power Limit 260 Вт выставлен вручную через `nvidia-smi -pl` и **после перезагрузки HOST возвращается к заводским 320 Вт** — при 320 Вт равновесие ≥ 69–70 °C (близко к пределу 70 °C). Постоянные настройки убирают оба риска.

## 1. `host-pl260.sh` + `host-pl260.service` — PL 260 Вт после загрузки HOST

**Что делает:** oneshot-юнит на HOST после загрузки вызывает скрипт; скрипт находит **только две RTX 3080** лаборатории (шины слотов 5 `C1:00.0` и 6 `01:00.0`, с проверкой имени «3080»), требует ровно 2 совпадения и выставляет PL 260 Вт. RTX 3090 (CT131, шина 82:00.0) и RTX 5060 Ti (CT127, слот 7) скрипт не трогает — при любом расхождении завершается с ошибкой, ничего не меняя.

**Установка (на Proxmox HOST):**

```bash
cp host-pl260.sh /usr/local/sbin/host-pl260.sh && chmod +x /usr/local/sbin/host-pl260.sh
cp host-pl260.service /etc/systemd/system/host-pl260.service
systemctl daemon-reload
systemctl enable host-pl260.service        # запуск после каждой загрузки
/usr/local/sbin/host-pl260.sh --dry-run    # проверка выбора карт (ничего не меняет)
/usr/local/sbin/host-pl260.sh              # применить PL 260 Вт сейчас (без ожидания перезагрузки)
# проверка:
nvidia-smi --query-gpu=index,name,power.limit --format=csv
```

**Откат:**

```bash
systemctl disable --now host-pl260.service
rm /etc/systemd/system/host-pl260.service /usr/local/sbin/host-pl260.sh
systemctl daemon-reload
# вернуть заводской PL 320 Вт (индексы — из вывода dry-run выше):
nvidia-smi -i <idx1> -pl 320 && nvidia-smi -i <idx2> -pl 320
# либо просто перезагрузить HOST — PL сбросится на заводской сам
```

## 2. `qengine-qwen38.service` — автозапуск сервера QEngine в CT128

**Что делает:** systemd-юнит сервера QEngine 1.7.4 (модель Qwen 3.8V Flash Next, 2 × RTX 3080, ctx 262144, `--vision 1`, API 127.0.0.1:8080) с текущими переменными окружения (`FLASH_KV=vram`, `FLASH_KV_BITS=8`, `FLASH_MAX_SEQS=1`, `FLASH_NGRAM=q6`, `FLASH_PFB_ALIAS=0`, `FLASH_PFB_BIG=8192`, `FLASH_BOX_REPORT=1`, `QE_DEVICES=0,1`). compose-строка воспроизводит текущий запущенный процесс один в один (`server/run.sh` сам добавляет `--devices 0,1` и `--host 127.0.0.1`). Образец — `qengine-qwen4-akf.service` в CT131.

**Установка (внутри CT128: `pct exec 128 -- bash` или shell контейнера):**

```bash
cp qengine-qwen38.service /etc/systemd/system/qengine-qwen38.service
systemctl daemon-reload
systemctl enable qengine-qwen38.service
# ВАЖНО: остановить ручной сервер, занимающий порт 8080 (pid 1089058 на 08.12 — проверить: ss -tlnp | grep 8080)
kill <pid>            # graceful; дождаться освобождения VRAM (nvidia-smi)
systemctl start qengine-qwen38
# проверка:
systemctl status qengine-qwen38
sleep 30 && curl -sS http://127.0.0.1:8080/health || curl -sS http://127.0.0.1:8080/v1/models
nvidia-smi --query-gpu=index,utilization.gpu,memory.used --format=csv
```

Загрузка модели занимает несколько минут (TimeoutStartSec=1800); юнит перезапускает сервер при падении (`Restart=on-failure`, интервал 15 с).

**Откат:**

```bash
systemctl disable --now qengine-qwen38
rm /etc/systemd/system/qengine-qwen38.service
systemctl daemon-reload
# вернуть ручной запуск (как было до юнита):
cd /root/models-dl/QEngine-pr56
QE_DEVICES=0,1 FLASH_KV=vram FLASH_KV_BITS=8 FLASH_MAX_SEQS=1 FLASH_NGRAM=q6 \
FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192 FLASH_BOX_REPORT=1 \
nohup server/run.sh 8080 --model "/mnt/models-store/Qwen 3.8V Flash Next/QEngine-v1.3.4.1" \
  --max-ctx 262144 --vision 1 > /root/.cache/qengine/logs/manual-$(date +%F).log 2>&1 &
```

## Примечания

- Скрипт и юнит PL не зависят от порядка индексации GPU на HOST (отбор по шине, не по индексу) — смена порядка после перезагрузки не ломает установку.
- Ручной сервер сопровождался `logtee.py` — это ротатор логов сервера (максимум 64 МБ на файл, 3 ротации, привязан к pid сервера: `python3 -I server/logtee.py /root/.cache/qengine/logs/qwen3.8-flash-next-qengine.log 64.0 3 <pid>`), не температурный контроль. В юнит он не включён; при ручном запуске можно поднять той же командой с новым pid сервера.
- После установки обоих элементов ближайшая перезагрузка HOST должна дать: PL 260 Вт на обеих 3080 + поднятый сервер QEngine в CT128. Проверка — команды выше.