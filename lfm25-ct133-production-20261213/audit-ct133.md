# Аудит CT133 (Этап C ТЗ №6) — до любых изменений

Дата: 2026-12-13. Часть 1 — по `pct status/config` (чтение) до старта контейнера; часть 2 —
изнутри контейнера после старта владельцем (добавляется в этот же файл, раздел «Часть 2»).

## Часть 1 (выполнена 13.12, до изменений)

| Пункт §5 | Факт |
|---|---|
| Статус | **stopped** (с 12.12: GPU передан CT128 на испытания) |
| Ресурсы | cores 4, memory **24576 МиБ**, rootfs NVME-AI:vm-133-disk-0 **32G**, swap **0**, unprivileged 1, onboot 1 |
| GPU-устройства | **отсутствуют** (dev0–dev3 удалены 12.12; возврат — Этап E, владелец) |
| hookscript | `local:snippets/gpu-mode-guard-20261206.sh` (prod-режим: требует остановленных CT127 и CT128 на старт) |
| Монты | **mp0** `/mnt/ai-models/models → /mnt/models (ro)` — общий склад моделей, путь модели идентичен CT128: `/mnt/models/LFM2.5-24B-A2B-GGUF/LFM2.5-24B-A2B-QAD-Q4_0.gguf` (дублирование в rootfs не требуется, §6); **mp1** `/opt/nvidia-libs/620.70.06 → /opt/nvidia-host (ro)` — userspace NVIDIA; **mp2** `/mnt/pve/hdd2/aux-staging/pplx9b → /mnt/pplx9-staging (ro)` |
| Сеть | veth vmbr0, 192.168.1.133/24, gw 192.168.1.1 |
| Сервисы (по RETURN-GPU-CT133.md от 12.12) | pplx_embed_app **:8081**, OCR **:8090** — «без CUDA до возврата карты»; точное состояние — часть 2 |
| Бэкапы конфигураций | HOST `/root/gpu-move-20261212/{ct128,ct133}.conf.bak` — на месте (проверено 13.12) |

Ограничение: контейнер остановлен → инспекция rootfs (старый движок, службы, порты, RAM/диск)
возможна только после старта владельцем (host-операции — консоль владельца, §7 ТЗ №6).

## Часть 2 (выполнена 13.12 после старта CT133, `pct exec 133`)

| Пункт §5 | Факт |
|---|---|
| ОС / init | Ubuntu 24.04 LTS, systemd, unprivileged LXC |
| RAM | 24 576 МиБ; до установки: used 842 МиБ; с llama-server: RSS ~1.9 ГиБ (веса на GPU), system used ~7.3 ГиБ |
| Диск / | 32G, после установки 24G used, **5.8G свободно** |
| Установленные движки/модели | **Старый LLM-движок ОТСУТСТВУЕТ** (поиск по /opt, /usr/local, /srv: бинарников llama*/tensorfold* нет; юнитов strata@/llamacpp@/llama-vision/comfyui/speech-api нет; /etc/llamacpp нет). Движок, обслуживаемый ранее, был удалён ранее 13.12 |
| Действующие сервисы (НЕ тронуты) | aux-ocr (:8090, PaddleOCR-VL), aux-pplx-9b (:8081), aux-pplx-embed (:8080, ColBERT 0.6b, **держит 1426 МиБ VRAM**), engine-agent-ct133 (:8100, управление для Model Supervisor с CT135, bearer-токен, ufw: только с 192.168.1.135) |
| Модели в rootfs | /opt/aux-models: PaddleOCR-VL-1.8 (1.8G), pplx-embed-0.6b (2.3G), pplx-9b конфиг (22M) — принадлежат aux-сервисам, не старому движку (не удалялись) |
| NVIDIA userspace | /opt/nvidia-host (mp1): libcuda.so.620.70.06, libnvidia-ml, nvvm, ptxjitcompiler ✓ |
| Автозагрузка | aux-* + engine-agent enabled; + добавлены llamacpp@lfm25, llamacpp-mon (ТЗ №6) |
| Порты | 8080/8081/8090/8100 заняты действующими; **8082 свободен** → выбран для API (не в конфликтe; ufw 8080:8090 от .135 уже разрешал) |
| Firewall | ufw active: 22 от .5/.2; 8100 только от .135; **8080:8090 только от .135**; остальное default-deny → API 8082 доступен только супервизору (защита API §8) |
| sudoers | 90-engine-agent: agent управляет только aux-*; добавлен 91-engine-agent-llamacpp (точные команды для llamacpp@lfm25.service, visudo OK) |
| CRON | только e2scrub/sysstat, кастомного нет |
| Бэкап до изменений | HOST `/root/tz6-ct133-backup-20261213.tgz` (юниты aux-*+engine-agent, sudoers 90, /etc/engine-agent, aux env, app.py; SHA256 `e6a9b082…`) |

Замечания по ходу установки: (1) CUDA-бэкенд не поднимался, пока каталог cudart поставки
не зарегистрирован в ldconfig (`/etc/ld.so.conf.d/llamacpp-cudart.conf`); (2) mlock
ограничен потолком контейнера 8 МиБ (unprivileged LXC, нет CAP_SYS_RESOURCE) — флаг
`--load-mode mlock` установлен по §2, фактическая блокировка хост-буферов ограничена
политикой контейнера (веса на GPU, влияние минимально; поднять: `lxc.prlimit.memlock`
в конфиге CT133 — host-операция); (3) инцидент PL: ~08:56 МСК power.limit был 260 Вт
(источник не идентифицирован — из контейнера установка невозможна, журналы чисты),
восстановлен до 300 Вт с HOST ~09:00 МСК, стабилен.
