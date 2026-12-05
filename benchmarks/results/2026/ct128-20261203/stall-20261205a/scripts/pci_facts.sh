#!/bin/bash
# pci_facts.sh — GPU LAB (только чтение): состав PCI-устройств NVIDIA, шины, ширина/скорость линии (текущие и максимум),
# корневые порты, что видит модуль ядра в контейнере, узлы устройств. Диагностика после перезапуска CT128 05.12.
echo "[pci devices: class 03xx, vendor 10de]"
for d in /sys/bus/pci/devices/*; do
  [ -f "$d/class" ] || continue
  c=$(cat "$d/class" 2>/dev/null)
  case "$c" in 0x03*) ;; *) continue;; esac
  v=$(cat "$d/vendor" 2>/dev/null)
  [ "$v" = "0x10de" ] || continue
  echo "$d class=$c cur_speed=$(cat $d/current_link_speed 2>/dev/null) cur_width=$(cat $d/current_link_width 2>/dev/null) max_speed=$(cat $d/max_link_speed 2>/dev/null) max_width=$(cat $d/max_link_width 2>/dev/null) numa=$(cat $d/numa_node 2>/dev/null)"
done
echo "[pci bridges (class 0604) on buses 80, c0, 00]"
for d in /sys/bus/pci/devices/*; do
  [ -f "$d/class" ] || continue
  c=$(cat "$d/class" 2>/dev/null)
  [ "$c" = "0x060400" ] || continue
  b=$(basename "$d")
  case "$b" in 0000:80:*|0000:c0:*|0000:00:01.*) echo "$b cur=$(cat $d/current_link_speed 2>/dev/null)/$(cat $d/current_link_width 2>/dev/null) max=$(cat $d/max_link_speed 2>/dev/null)/$(cat $d/max_link_width 2>/dev/null) numa=$(cat $d/numa_node 2>/dev/null)";; esac
done
echo "[/proc/driver/nvidia/gpus]"
for g in /proc/driver/nvidia/gpus/*; do
  echo "$(basename "$g"): $(grep -m1 'Model:' "$g/information" | cut -c1-60) | $(grep -m1 'Bus Location' "$g/information")"
done
echo "[/dev/nvidia*]"
ls -la /dev/nvidia* 2>/dev/null | awk '{print $5, $6, $10}'
echo "[nvidia-smi pci]"
nvidia-smi --query-gpu=uuid,pci.bus_id,pcie.link.gen.current,pcie.link.gen.max,pcie.link.width.current,pcie.link.width.max --format=csv,noheader
echo "[container uptime]"
uptime
cat /proc/uptime
