# Миграция production на CT130: инструкция развёртывания QEngine pr56

**Для владельца.** Агенту политика `host.sh` запрещает `pct exec/mount 130` — шаги внутри CT130
выполняются владельцем (или агенту выдаётся разовый exec-доступ). План и обоснование —
`results/final-report.md` §7; verified-конфигурация — §2 того же отчёта.

## 0. Что уже готово (сделано агентом)

| Артефакт | Где | Проверка |
|---|---|---|
| Дистрибутив сборки pr56 (665 MB → 302 MB tar.gz) | CT128:`/root/qe-lab/dist/qengine-pr56-dist.tar.gz` | sha256 `ba487057adb091668f724b4b1d9ace6621a35e63b66222afa9f619a4d07fbd10` |
| Модель QEngine-v1.3.4.1 + ngram_q6.safetensors | общий склад `/mnt/ai-models/models/Qwen 3.8V Flash Next/QEngine-v1.3.4.1` (CT130 монтирует RW — **копировать не нужно**) | — |
| Strata backup CT130 | HOST:`/mnt/pve/hdd2/Backup/dump/vzdump-lxc-130-2026_12_07-18_14_56.tar.zst` (10.78 GB) | `pct restore` готов |
| Отчёты всех стадий + финальный конфиг | GitHub `ZVP-asuai/LLM-Test`, ветка `qwen38-qengine-3080x2-20261207` | commit `a578080` |

Состояние на момент подготовки: CT128 running (лабораторный сервер **остановлен**, GPU свободны),
CT130 stopped, CT127 stopped, CT131/CT132 running (не трогаются), `/run/llm-gpu-mode` = `test`.

## 1. Забрать дистрибутив на HOST (CT128 ещё работает)

```bash
# HOST:
pct exec 128 -- cat /root/qe-lab/dist/qengine-pr56-dist.tar.gz > /tmp/qengine-pr56-dist.tar.gz
sha256sum /tmp/qengine-pr56-dist.tar.gz
# ожидаемо: ba487057adb091668f724b4b1d9ace6621a35e63b66222afa9f619a4d07fbd10
```

## 2. Развернуть файлы в rootfs CT130 (CT130 ещё остановлен)

```bash
# HOST (CT130 stopped):
pct mount 130          # покажет mountpoint, напр. /mnt/pve/<storage>/.../130/root
tar xzf /tmp/qengine-pr56-dist.tar.gz -C <mountpoint>/root/
pct unmount 130        # в CT130 появится /root/QEngine-pr56
```

Альтернатива: `pct push 130 /tmp/qengine-pr56-dist.tar.gz /root/qengine-pr56-dist.tar.gz`
и распаковать внутри CT130 на этапе 4.

## 3. Cutover режима GPU (HOST)

```bash
pct stop 128                        # освобождает GPU C1:00.0 + 01:00.0 (лаборатория завершена)
echo prod > /run/llm-gpu-mode       # guard: CT130:prod требует остановленных CT127+CT128 — оба stopped ✓
pct start 130
```

Примечание: в режиме `prod` запуск CT128 будет отклонён guard-ом, пока CT130 не остановлен
(обратная операция — §6).

## 4. Внутри CT130: зависимости + service-unit

```bash
# внутри CT130:
cd /root/QEngine-pr56
python3 --version                  # tested на CT128: 3.12.3; requirements запинены под 3.12
pip install -r requirements.txt    # torch нужен только для --vision 1; без vision можно не ставить
                                   # (Requirements: fastapi, uvicorn, Jinja2, tokenizers, numpy,
                                   #  llguidance, nvidia-ml-py, rich, pillow, safetensors [, torch])
```

Service-unit `/etc/systemd/system/qwen38-qengine.service` (verified env из финального отчёта §2):

```ini
[Unit]
Description=QEngine pr56 — Qwen3.8-Flash-Next (2x RTX 3080, TP2, ctx 262144)
After=network.target

[Service]
Type=simple
WorkingDirectory=/root/QEngine-pr56
Environment=QE_DEVICES=0,1
Environment=CUDA_VISIBLE_DEVICES=0,1
Environment=QE_RUNSH_DEVICES=qe
Environment=FLASH_BOX_REPORT=1
Environment=FLASH_NGRAM=q6
Environment=FLASH_PFB_ALIAS=0
Environment=FLASH_PFB_BIG=8192
Environment=FLASH_MAX_SEQS=1
Environment=FLASH_KV=vram
ExecStart=/root/QEngine-pr56/server/run.sh 8080 --model "/mnt/models-store/Qwen 3.8V Flash Next/QEngine-v1.3.4.1" --max-ctx 262144
Restart=on-failure
RestartSec=10

[Install]
WantedBy=multi-user.target
```

**Перед стартом проверить:**
- путь к модели в CT130 (склад может монтироваться в другой точка — сверить `ls`);
- bind-адрес и порт: посмотреть, как был развёрнут Strata-прод
  (`systemctl cat qwen-3.8v-flash-256k.service`) — если шлюз CT135:8080 ходит по сети,
  в `ExecStart`/run.sh нужен `--host 0.0.0.0` вместо дефолтного; порт может потребоваться
  отличный от 8080, если старый сервис его держит;
- `--vision 1` добавлять только при установке torch (vision-encoder на последней карте).

## 5. Запуск и проверка

```bash
systemctl daemon-reload
systemctl enable --now qwen38-qengine
journalctl -u qwen38-qengine -f     # ждать READY / KV pool 262144 / [box] отчёт
```

Smoke-тесты (изнутри CT130 или через шлюз CT135):

```bash
curl -s http://127.0.0.1:8080/v1/models
curl -s http://127.0.0.1:8080/api/stats
curl -s http://127.0.0.1:8080/v1/chat/completions -H 'Content-Type: application/json' \
  -d '{"model":"qwen3.8-flash-next-qengine","messages":[{"role":"user","content":"Скажи OK"}],"max_tokens":16}'
```

Ожидаемые показатели (лаборатория, Stage 8-11): prefill 8K ~3100-3500 tok/s, 64K ~4000,
192K ~3850 (own-tails); decode fresh ~113-145 tok/s, прогретый ~170+; t° < 68 °C, power < 320 Вт.

**Решение о слуге (CT135:8080 registry):**
- *Замена Strata-прода*: отключить старые юниты `qwen-3.8v-flash-*.service`
  (`systemctl disable --now`), перерегистрировать слаг `qwen-3.8v-flash-256k` / алиасы
  `qwen-main`, `qwen3.8-flash-next*` на новый порт — потребители видят тот же вход.
- *Параллельный запуск*: новый сервис на отдельном порту/слагe; Strata-прод не трогать
  (но оба на одних GPU — по одному за раз, GPU делятся физически).

## 6. Rollback

**A. Откат нового сервиса (rootfs не менялся — только добавлен /root/QEngine-pr56 + юнит):**
```bash
# внутри CT130:
systemctl disable --now qwen38-qengine
systemctl enable --now qwen-3.8v-flash-256k.service   # Strata-прод снова активен
```

**B. Полный откат rootfs CT130 к состоянию Strata-прода 2026-12-07 18:16:**
```bash
# HOST:
pct stop 130
pct restore 130 /mnt/pve/hdd2/Backup/dump/vzdump-lxc-130-2026_12_07-18_14_56.tar.zst
pct start 130        # mode=prod; 127+128 остановлены ✓
# bind mounts (модели, драйверы) в vzdump не входят — склад не затрагивается
```

**Возврат лабораторного контура CT128 (обратная операция):**
```bash
# HOST:
pct stop 130
echo test > /run/llm-gpu-mode
pct start 128
```

## 7. Открытые решения владельца

1. Замена Strata-прода или параллельный запуск (§5).
2. Порт/bind-адрес и slug-регистрация в CT135 (§5).
3. Vision: ставить torch и включать `--vision 1` или ограничиться текстом (§4).
4. Кто выполняет шаги 4-5: владелец вручную или разовый `pct exec 130` агенту.