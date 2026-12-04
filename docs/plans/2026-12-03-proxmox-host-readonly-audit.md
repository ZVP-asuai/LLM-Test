# HOST-АГЕНТ: read-only аудит Proxmox для LLM CT128 GPU LAB

> **Исполнен агентом GPU LAB 04.12.2026 — результат в `inventory/host-20261204-audit.md`.** Отдельный HOST-агент не требуется: с 04.12.2026 агент GPU LAB сам читает и (по процедуре `docs/operations.md`) меняет HOST. Документ сохранён как история.

Выполни только сбор фактического состояния Proxmox HOST для подготовки плана испытаний из https://github.com/ZVP-asuai/LLM-Test/blob/main/docs/plans/2026-12-03-gpu-lab-test-plan.md.

## Важно
- Только READ-ONLY. Ничего не устанавливать, не обновлять, не удалять и не изменять.
- Не менять BIOS/UEFI, kernel cmdline, GRUB, initramfs, модprobe, NVIDIA driver, GSP firmware, IOMMU, ACS, PCIe, BAR1, Power Limit, частоты, вентиляторы и службы.
- Не перезагружать HOST.
- Не подключаться и не выполнять команды внутри CT130/CT132.
- Не останавливать и не перезапускать контейнеры.
- Слот 7 / RTX 5060 Ti не использовать в тестах. Не выполнять физическое отключение или PCI reset.
- Не публиковать секреты, токены, серийные номера, MAC и приватные данные.

## Собрать и вернуть

1. Версии Proxmox, Linux kernel, bootloader, текущая kernel cmdline, Secure Boot status.
2. NVIDIA driver version, тип kernel modules (proprietary/open), module parameters, GSP firmware version/status, CUDA userspace version.
3. Список всех NVIDIA GPU: model, PCI ID, subsystem ID, VBIOS, VRAM, UUID, PCI BDF; сопоставить BDF с физическими слотами 1/5/6/7.
4. PCIe tree и для каждой GPU: LnkCap, LnkSta, negotiated Gen/width, NUMA node, BAR0/BAR1 regions и размеры, Resizable BAR capability/control, доступные 64-bit MMIO resources.
5. NVIDIA topology matrix, CUDA P2P capability/atomics status, если это можно запросить без тестовой нагрузки.
6. IOMMU mode (Translated/Pass-through), IOMMU groups, ACS capability/control на мостах, наличие PCIe switches, AER/Xid/DMAR ошибки с текущей загрузки.
7. CPU model/topology, NUMA nodes, governor/frequency policy, RAM total/speed/channels/NUMA distribution, HugePages/THP.
8. Power Limit/current clocks/temperature sensors для GPU 1/5/6; только чтение. Отдельно отметить недоступные датчики.
9. Состояние CT128 и его device mapping: показать только pct config 128 и pct status 128; не входить в контейнеры. Установить, какие GPU devices реально проброшены в CT128 и соответствуют ли они слотам 1/5/6.
10. Подтвердить, что слот 7 исключён из CT128 и не участвует в тестах.

Сохрани полный локальный отчёт для владельца и верни краткую сводку плюс таблицы GPU/PCIe/BAR1/IOMMU/NUMA. Если какой-либо параметр невозможно определить без изменения системы, пометь NOT AVAILABLE — не пытайся получать его изменяющими командами.