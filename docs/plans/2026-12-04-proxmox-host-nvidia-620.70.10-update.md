# HOST-АГЕНТ: обновление NVIDIA 620.70.06 → 620.70.10 на Proxmox HOST для LLM CT128 GPU LAB

Запрошено владельцем 2026-12-04. План испытаний: https://github.com/ZVP-asuai/LLM-Test/blob/gpu-lab-20261203/docs/plans/2026-12-03-gpu-lab-test-plan.md. Снимок CT128 от 03.12: https://github.com/ZVP-asuai/LLM-Test/blob/gpu-lab-20261203/inventory/ct128-20261203-snapshot.md.

## Что известно агенту CT128 (изнутри контейнера, 03.12)

- Модуль ядра (KMD): NVIDIA UNIX Open Kernel Module 620.70.06, Release Build (root@AI) 2026-11-20 12:01:58 MSK, gcc 14.2.0 (Debian 14.2.0-19) — собран на HOST вручную. GPU Firmware 620.70.06. Ядро 7.0.14-30-pve.
- Пользовательская часть драйвера попадает в CT128 через bind-mount (ro): на HOST `/opt/nvidia-libs/620.70.06` → в контейнере `/opt/nvidia-host`. Внутри: `libcuda.so.620.70.06`, `libnvidia-ml.so`, `libnvidia-nvvm.so`, `libnvidia-ptxjitcompiler.so.1`, `nvidia-smi`; в CT128 `/usr/local/lib/libcuda.so.1` → `/opt/nvidia-host/libcuda.so.1`.
- В CT128 проброшены `/dev/nvidia0` (`C1:00.0`), `/dev/nvidia2` (`82:00.0`), `/dev/nvidia3` (`01:00.0`); `/dev/nvidia1` (`81:00.0`) не проброшен.
- CT128: `pct status 128` → stopped (04.12, 11:25 MSK), autostart выключен. Причина остановки агенту CT128 неизвестна.
- Скриншот владельца (Origin: NVIDIA, 8 пакетов): `libcuda1`, `libnvcuvid1`, `libnvidia-nvdrm1`, `libnvidia-glcore`, `libnvidia-imbex1`, `libnvoptix1`, `libnvxcrtl0`, `xserver-xorg-video-nvidia`; установлено 620.70.06-1 (на скриншоте `libcuda1` уже 620.70.10-1), доступно 620.70.10-1. Проверь, в каком из этих двух состояний HOST.
- Если скриншот сделан на HOST, система уже наполовину обновлена: системная `libcuda.so.1` — 620.70.10 при модуле ядра 620.70.06. На CT128 это не влияет (он берёт библиотеки только из `/opt/nvidia-libs/620.70.06`). Но контейнеры и процессы, которые берут `libcuda` из системных путей HOST, сейчас работают на старой копии файла и после своего перезапуска или перезагрузки HOST получат расхождение версий — CUDA в них не инициализируется. Владельцу до ответов по A2 и A5 такие контейнеры и HOST не перезапускать.

## Главное

Модуль ядра и пользовательские библиотеки драйвера обязаны быть одной версии. Одних восьми пакетов недостаточно: с `libcuda` 620.70.10 и модулем 620.70.06 CUDA не инициализируется (NVML: «Driver/library version mismatch», в журнале ядра «NVRM: API mismatch»). Для открытых модулей нужен ещё GSP firmware своей версии.

Обновление = 8 пакетов + пересборка модулей ядра 620.70.10 + firmware 620.70.10 + каталог `/opt/nvidia-libs/620.70.10/` + переключение bind-mount CT128.

## Границы

- Меняется только драйвер NVIDIA в объёме, перечисленном выше. Без `apt upgrade` / `full-upgrade` целиком, без обновления ядра и Proxmox, без BAR1 / P2P-патчей / `RegistryDwords` / IOMMU / ACS / Power Limit / BIOS.
- CT130 и CT132 — production: не входить и не переконфигурировать. Если они держат GPU или библиотеки драйвера, их остановка — только после отдельного «да» владельца. Список из шага A5 передай владельцу до остановки чего-либо.
- Не публиковать секреты, токены, серийные номера, MAC. Устройство `81:00.0` (слот 7) не использовать, PCI reset не делать.
- CT128 запускать только если владелец прямо разрешил.

## A. Только чтение — вернуть владельцу до изменений

1. `hostname`, `pveversion`, `uname -r`, `uptime -s`, `pct status 128`. Была ли перезагрузка HOST 04.12 и почему остановлен CT128, если это видно в журнале (`journalctl -u 'pve-container@128*'`, `journalctl --since "2026-12-04 00:00" | grep -iE 'pct|vzdump|shutdown|reboot'`).
2. Пакеты: `dpkg -l | grep -iE 'nvidia|libcuda|libnv'`; `apt-cache policy` по восьми пакетам и по пакетам модуля ядра и firmware (`nvidia-kernel-*`, `nvidia-open-kernel-module*`, `nvidia-firmware*`, `nvidia-kernel-common`, `dkms`); какие репозитории NVIDIA подключены. `ls -l` системных `libcuda.so*` и `libnvidia-ml.so*`; `/var/log/apt/history.log` — когда и какой командой `libcuda1` стал 620.70.10-1.
3. KMD: `cat /proc/driver/nvidia/version`; для `nvidia`, `nvidia-uvm`, `nvidia-modeset`, `nvidia-drm` — `modinfo` (filename, version, vermagic, sig) и `dpkg -S <файл>`: управляется пакетом или собран вручную; `lsmod | grep nvidia`; параметры модулей (`/proc/driver/nvidia/params`, `/etc/modprobe.d/`); Secure Boot (`mokutil --sb-state`) и чем подписан действующий модуль.
4. GSP firmware: `ls -la /lib/firmware/nvidia/`, `dpkg -S` файлов 620.70.06 — откуда они взяты.
5. Потребители: `nvidia-smi` на HOST (список процессов), `fuser -v /dev/nvidia*`; для каждого процесса, держащего GPU, — какой путь `libcuda` у него отображён (`/proc/<pid>/maps`); `pct list`; для контейнеров с GPU — только `pct config <id> | grep -E '^(mp|dev)[0-9]+:'`, отметить все `mpN`, ссылающиеся на `/opt/nvidia-libs/620.70.06`, и все файловые bind-mount на системные `libcuda*` / `libnvidia*` (в том числе по имени `libcuda.so.1`): такие контейнеры после перезапуска получат ту версию, что лежит в системе сейчас; `qm list` и `hostpci`; работает ли на HOST дисплей-менеджер на драйвере NVIDIA.
6. Как собирался 620.70.06 20.11: каталог исходников или `.run`-файл, dkms, наличие заголовков текущего ядра. Как наполнен `/opt/nvidia-libs/620.70.06/`: `ls -la`, `sha256sum`, есть ли сценарий наполнения.
7. minor ↔ BDF: `/proc/driver/nvidia/gpus/*/information` (Model, PCI Bus Location, Device Minor). Показать hookscript `ct128-gpu-guard.sh` — зависит ли он от версий или путей.
8. Место на диске; есть ли старые `.deb` в `/var/cache/apt/archives/`.

## B. Подготовка — ничего не ломает

1. Откат: скачать восемь пакетов версии 620.70.06-1 (`apt-get download <пакет>=620.70.06-1`) в `/root/nvidia-rollback-620.70.06/deb/`; сохранить копии действующих `nvidia*.ko*` (пути из `modinfo -n`) в `/root/nvidia-rollback-620.70.06/kmod/`. `/lib/firmware/nvidia/620.70.06/` и `/opt/nvidia-libs/620.70.06/` не удалять.
2. Скачать восемь пакетов 620.70.10-1 (`apt-get download` или `apt-get install --download-only`) в `/root/nvidia-620.70.10/deb/`; сверить версии (`dpkg-deb -f <deb> Version`).
3. Исходники открытых модулей ровно 620.70.10 — тем же способом, что 20.11: из `.run`-пакета 620.70.10 (`--extract-only`, каталог `kernel-open`) либо официальные исходники NVIDIA. Записать sha256 архива.
4. Собрать модули под работающее ядро (`make modules -j N` в каталоге исходников; заголовки `pve-headers-$(uname -r)`). Проверить `modinfo` собранных `.ko`: version 620.70.10, vermagic = `uname -r`. Если Secure Boot включён — подписать тем же ключом, что и 20.11. Не устанавливать.
5. GSP firmware 620.70.10 положить в `/lib/firmware/nvidia/620.70.10/` тем же способом, что и 620.70.06.
6. Наполнить `/opt/nvidia-libs/620.70.10/` тем же набором файлов, что в `620.70.06`, из компонентов 620.70.10. `ldd` для `libcuda.so.1` и `nvidia-smi` — без «not found», зависимости NVIDIA разрешаются внутри каталога; sha256 файлов сверить с распакованными пакетами.

## C. Переключение — окно обслуживания, потребители GPU остановлены

1. Получить у владельца окно и список останавливаемых потребителей (из A5).
2. Остановить потребителей. CT130 и CT132 — только с отдельного «да». Дисплей-менеджер HOST, если держит модуль, — тоже с разрешения владельца. Убедиться, что `fuser -v /dev/nvidia*` пуст.
3. `apt-get install --only-upgrade --no-install-recommends` ровно этих восьми пакетов (уже установленный новой версии `libcuda1` apt оставит как есть). Если apt предлагает трогать что-то ещё — остановиться и доложить.
4. `rmmod nvidia_uvm nvidia_drm nvidia_modeset nvidia`. Не выгружается — не форсировать, доложить.
5. Установить модули 620.70.10 на места старых (пути из A3), `depmod -a`, `modprobe` с прежними параметрами (конфиги `modprobe.d` не менять).
6. Проверка на HOST: `/proc/driver/nvidia/version` = 620.70.10; `nvidia-smi` видит все GPU; в `journalctl -k` нет NVRM / Xid / AER; «Replays Since Reset» = 0; ширина линии каждой карты как до обновления; minor ↔ BDF как в A7. Если minor изменились — доложить до запуска CT128: в его конфиге прописаны `/dev/nvidia0`, `/dev/nvidia2`, `/dev/nvidia3`.
7. CT128 (остановлен): источник bind-mount заменить на `/opt/nvidia-libs/620.70.10` — тот же индекс `mpN`, те же опции (ro), точка `/opt/nvidia-host` без изменений. Другое в конфиге не менять. Контейнеры, ссылающиеся на `/opt/nvidia-libs/620.70.06`, переключить на `620.70.10` только с разрешения владельца: после перезагрузки модуля у них будет расхождение версий.
8. Запустить потребителей, которые работали до окна (по согласованию). CT128 — только с разрешения владельца. Дальше проверку изнутри ведёт агент CT128: `harness/after_driver_update.py`, затем VRAM smoke, проба PCIe, смоук движка и полный baseline.

## Откат

Остановить потребителей → `rmmod` → вернуть `.ko` из `/root/nvidia-rollback-620.70.06/kmod/` и установить старые восемь `.deb` (`dpkg -i`) → `depmod -a` → `modprobe` → вернуть `mpN` CT128 на `/opt/nvidia-libs/620.70.06` → запустить потребителей. Если модуль не выгружается или не загружается — перезагрузка HOST только с разрешения владельца.

## Вернуть владельцу

Сводку A до изменений; что сделано по шагам с временем; версии до и после (пакеты, KMD, firmware); sha256 архива исходников и файлов `/opt/nvidia-libs/620.70.10/`; строки `mpN` и `devN` из `pct config 128`; версия драйвера, firmware, ширина линии PCIe и minor ↔ BDF всех GPU после переключения; строки NVRM из `journalctl -k` с момента загрузки модуля; кто и когда остановлен и запущен; почему CT128 был остановлен 04.12; список контейнеров и процессов, берущих `libcuda` из системных путей, и когда `libcuda1` стал 620.70.10-1. Без секретов, MAC и серийных номеров. Всё, что не удалось определить без изменения системы, пометить NOT AVAILABLE.
