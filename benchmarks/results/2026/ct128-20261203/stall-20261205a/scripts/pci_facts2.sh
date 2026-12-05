#!/bin/bash
# pci_facts2.sh — GPU LAB (только чтение): где в дереве PCI сидит каждая карта (родительский порт, физический слот),
# чтобы отличить перенумерацию шин после перезапуска HOST от перестановки карт.
for b in 0000:01:00.0 0000:81:00.0 0000:c1:00.0; do
  p=$(readlink -f /sys/bus/pci/devices/$b)
  parent=$(dirname "$p")
  echo "$b -> $p"
  echo "   родительский порт: $(basename "$parent") slot=$(cat $parent/slot 2>/dev/null || echo '-') class=$(cat $parent/class 2>/dev/null) cur=$(cat $parent/current_link_speed 2>/dev/null)/$(cat $parent/current_link_width 2>/dev/null) max=$(cat $parent/max_link_speed 2>/dev/null)/$(cat $parent/max_link_width 2>/dev/null)"
done
echo "[все downstream/root порты классов 0604 со слотом]"
for d in /sys/bus/pci/devices/*; do
  [ -f "$d/slot" ] || continue
  echo "$(basename $d) slot=$(cat $d/slot) class=$(cat $d/class) cur=$(cat $d/current_link_speed 2>/dev/null)/$(cat $d/current_link_width 2>/dev/null)"
done
