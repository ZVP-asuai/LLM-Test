# Перенос LFM2.5 (llama.cpp b13171) из CT128 в CT133 — ТЗ №6

Дата: 2026-12-13. Ветка: `lfm25-ct133-production` (от `b7e8027`).
Основание: ТЗ №6 §5–§8. Разрешения: перенос движка и удаление старого — владелец (в тексте ТЗ №6);
операции на Proxmox HOST — **только из консоли владельца** (§7).

> **СТАТУС: ВЫПОЛНЕНО 13.12.2026.** Этап E выполнен агентом по явному разрешению владельца
> («Выполни все сам» — снята оговорка §7 «из консоли владельца»). Отклонения от плана:
> 1. **hookscript CT128 (фаза D):** файл `/etc/pve/lxc/128.conf` хранит ключи в URL-кодировке
>    (`#hookscript%3A local%3Asnippets/...`), sed из фазы D не сработал бы — применено
>    `s/^#hookscript%3A/hookscript:/` + раскодирование значения; валидировано `pct config 128`.
> 2. **CUDA-runtime (Этап D):** RUNPATH libggml-cuda.so = только `$ORIGIN` — в чистом контейнере
>    cudart из подкаталога поставки не резолвится (первый старт прошёл на CPU). Фикс:
>    `/etc/ld.so.conf.d/llamacpp-cudart.conf` + ldconfig → VRAM 18960 МиБ (веса на GPU).
> 3. **PL-инцидент (Этап G):** ~05:56 UTC `power.limit` был 260 Вт (источник не установлен —
>    из unprivileged LXC установка невозможна, журналы чисты); восстановлено до 300 Вт
>    с HOST (`nvidia-smi -i 0000:01:00.0 -pl 300`), стабильно при наблюдении 90+ с.
> 4. **Stash `/root/tz6-engine-ct128.tgz`** (679 МБ) удалён с HOST после сверки SHA256
>    (`1d78043c…`); бэкап старой конфигурации CT133 `/root/tz6-ct133-backup-20261213.tgz`
>    (`e6a9b082…`) СОХРАНЁН вне CT133 (§5, §10).

## 0. Сверка инструкции возврата GPU (RETURN-GPU-CT133.md, ветка lfm25-engines-20261212)

| Пункт инструкции | Состояние 13.12.2026 | Вердикт |
|---|---|---|
| Карта слота 6: PCIe 0000:01:00.0, UUID GPU-367a0837-21e4-64b8-d522-5cc3cf7297b2 | подтверждено изнутри CT128 (`/proc/driver/nvidia/gpus/*/information`) | совпадает |
| Device Minor карты | **3** (на 12.12 был 3) → `/dev/nvidia3` | совпадает; перед `pct set 133` ПЕРЕПРОВЕРИТЬ по формуле из шага 1 |
| CT128 `dev0: path=/dev/nvidia3,mode=0666` | да; `hookscript:` у CT128 закомментирован | совпадает |
| CT133 без dev0–dev3, остановлен | да (`pct config 133` без dev-строк, `pct status 133`: stopped) | совпадает |
| Бэкапы HOST `/root/gpu-move-20261212/{ct128,ct133}.conf.bak` | на месте | совпадает |
| CT127 работает, hookscript CT133 требует остановленных CT127+CT128 (оговорка п.2) | CT127: running | шаг 0 ниже обязателен |
| Power Limit | 300.00 Вт (установлен владельцем 12.12, заводской 320) | после старта CT133 проверить `power.limit`; если сбился — владелец: `nvidia-smi -pm 1 && nvidia-smi -pl 300` на HOST |

Инструкция применяется НЕ вслепую: Minor и UUID перепроверяются в шаге 1 (§7 ТЗ №6).

## 1. ПАКЕТ КОМАНД ДЛЯ КОНСОЛИ ВЛАДЕЛЬЦА (Proxmox HOST, Этап E + старт CT133)

Выполняется ПОСЛЕ сообщения «ТЗ №6: Этапы A–B завершены, push подтверждён» (отправлено 13.12).
Порядок важен: комплект движка снимается с CT128, ПОКА он работает; старт CT133 hookscript
разрешает только при остановленных CT127+CT128.

```bash
# --- Фаза A: снять комплект с работающего CT128 в HOST /root ---
pct exec 128 -- tar czf - -C /opt/ct128-lab llamacpp tz6-kit > /root/tz6-engine-ct128.tgz
ls -la /root/tz6-engine-ct128.tgz

# --- Фаза B: остановки (оговорка п.2 RETURN-документа: hookscript CT133 требует CT127+CT128) ---
pct status 127                       # зафиксировать; если running — pct stop 127
pct stop 128

# --- Фаза C: Device Minor — ПЕРЕПРОВЕРКА (§7 ТЗ №6: не применять вслепую) ---
MINOR=$(sed -n 's/^Device Minor:[[:space:]]*//p' /proc/driver/nvidia/gpus/0000:01:00.0/information)
echo "Minor=$MINOR UUID=$(grep GPU-UUID /proc/driver/nvidia/gpus/0000:01:00.0/information)"
# Ожидается: Minor=3, UUID GPU-367a0837-21e4-64b8-d522-5cc3cf7297b2

# --- Фаза D: GPU-устройства → CT133 (как в бэкапе /root/gpu-move-20261212/ct133.conf.bak) ---
pct set 133 --dev0 path=/dev/nvidia${MINOR},mode=0666
pct set 133 --dev1 path=/dev/nvidiactl,mode=0666
pct set 133 --dev2 path=/dev/nvidia-uvm,mode=0666
pct set 133 --dev3 path=/dev/nvidia-uvm-tools,mode=0666
pct set 128 --delete dev0
sed -i 's/^#hookscript:/hookscript:/' /etc/pve/lxc/128.conf

# --- Фаза E: старт CT133 и проверка карты ---
pct start 133
pct exec 133 -- nvidia-smi --query-gpu=index,uuid,name,pci.bus_id,memory.total,power.limit --format=csv
# Ожидается: одна карта, UUID 367a0837..., 01:00.0, 20480 MiB.
# Если power.limit != 300.00: nvidia-smi -pm 1 && nvidia-smi -pl 300  (PL 300 Вт — параметр ТЗ)

# --- Фаза F: вернуть CT127, если останавливался ---
# pct start 127
```

После фазы E дальнейшая работа выполняется агентом через `pct exec 133` без host-операций:
распаковка комплекта из `/root/tz6-engine-ct128.tgz` в CT133, аудит, systemd, испытания, очистка.

## 2. Этап C — аудит CT133 (двухчастный)

Часть 1 (выполнена 13.12 до изменений, `pct status/config` — чтение):
- статус: **stopped**; конфиг: cores 4, memory **24576 MiB**, rootfs NVME-AI 32G, swap **0**, onboot 1;
- **mp0** `/mnt/ai-models/models → /mnt/models (ro)` — общий склад моделей УЖЕ смонтирован,
  путь модели совпадает с CT128: `/mnt/models/LFM2.5-24B-A2B-GGUF/LFM2.5-24B-A2B-QAD-Q4_0.gguf` —
  дублирование в rootfs не требуется (§6);
- **mp1** `/opt/nvidia-libs/620.70.06 → /opt/nvidia-host (ro)` — userspace-библиотеки драйвера;
- **mp2** `/mnt/pve/hdd2/aux-staging/pplx9b → /mnt/pplx9-staging (ro)`;
- hookscript `gpu-mode-guard-20261206.sh` активен; net0 192.168.1.133/24.

Часть 2 (после старта CT133, `pct exec 133`, только чтение): службы/процессы, автозагрузка,
порты (8081 pplx_embed_app, 8090 OCR — из RETURN-документа), старый движок и его файлы,
NVIDIA-библиотеки, RAM/диск → `audit-ct133.md`.

## 3. Этап D — перенос движка (после старта CT133)

Источник в CT128: `/opt/ct128-lab/llamacpp` (llama-server + libggml*/libllama* + cudart; ldd —
только системные libstdc++/libgcc/libc/libssl/libcrypto/libm/libgomp, остальные — из каталога,
размещение плоское — переносится как есть в `/opt/llamacpp`). Канал: комплект снимается
владельцем в `/root/tz6-engine-ct128.tgz` (фаза A пакета §1), распаковка в CT133 —
`tar xzf - -C /opt` из этого файла (владелец или агент через host.sh --stdin — по выбору
владельца; состояние HOST команда не меняет). Контроль: `sha256sum /opt/llamacpp/llama-server`
в CT133 = `d45a47b2…` (§6), тест-комплект → `/opt/tz6-kit` (испытания §9), затем ldd, права,
CUDA-совместимость. Модель — из mp0 `/mnt/models/...` (общий склад, не дублируется).

## 4. Этап F — systemd (выполнено: юнит-шаблон `llamacpp@lfm25`, порт 8082)

Файлы в `deploy/`: `etc/systemd/system/llamacpp@.service` (ШАБЛОН — имя экземпляра `lfm25`
входит в whitelist engine-agent `^llamacpp@[A-Za-z0-9_.-]+\.service$`, управление супервизором
через :8100), `llamacpp-mon.service`, `etc/llamacpp/{lfm25.env,start-llamacpp.sh}`,
`etc/sudoers.d/91-engine-agent-llamacpp`, `etc/ld.so.conf.d/llamacpp-cudart.conf`,
`opt/llamacpp/bin/{wait-health.sh,mon-llamacpp.sh}`.
Готовность — через API (wait-health.sh); Restart=on-failure; журнал — journald.
Порт: **8082** (аудит: 8080/8081 pplx-embed, 8090 OCR, 8100 engine-agent заняты; ufw
8080:8090 от 192.168.1.135 уже разрешал, доп. правило не требуется).

## 5. Откат

- Конфигурация CT133: бэкап старого состояния снят ДО изменений (§5) и хранится ВНЕ CT133
  (HOST `/root/tz6-ct133-backup-20261213.tgz`, SHA256 `e6a9b082…`); откат = восстановление
  каталогов + отключение новых юнитов (`systemctl disable --now llamacpp@lfm25 llamacpp-mon`).
- GPU: обратный возврат в CT128 — те же шаги §1 в обратную сторону (бэкапы уже на HOST).
- Служба llama.cpp: `rollback-ct133.md` (конфигурация запуска — CTRL ТЗ №4).
