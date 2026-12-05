# pci_facts3.sh — GPU LAB, GPULAB-003: факты о карте слота 7 из CT128 после перезапуска HOST 05.12 12:18 (только чтение)
for d in /proc/driver/nvidia/gpus/*; do echo "== $d"; grep -E '^(Model|GPU UUID|Bus Location|Device Minor|Video BIOS)' "$d/information"; done
echo "== sysfs path of 81:00.0"
readlink -f /sys/bus/pci/devices/0000:81:00.0 2>&1
ls -d /sys/bus/pci/devices/0000:80:01.1/0000:81:00.0 2>&1
echo "== current link of 81:00.0 (sysfs)"
cat /sys/bus/pci/devices/0000:81:00.0/current_link_speed /sys/bus/pci/devices/0000:81:00.0/current_link_width 2>&1
echo "== class/vendor/device"
cat /sys/bus/pci/devices/0000:81:00.0/class /sys/bus/pci/devices/0000:81:00.0/vendor /sys/bus/pci/devices/0000:81:00.0/device 2>&1
echo "== root ports of lab cards"
for b in 0000:82:00.0 0000:c1:00.0 0000:01:00.0; do echo "$b -> $(readlink -f /sys/bus/pci/devices/$b)"; done
echo "== host boot time (uptime -s): $(uptime -s)"
