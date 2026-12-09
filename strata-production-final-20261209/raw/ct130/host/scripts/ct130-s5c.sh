set -u
exec > >(sed -u -E 's/((STRATA_)?API_?KEY|TOKEN|PASSWORD|SECRET)=[^ "]*/\1=***/Ig; s/(Bearer)[[:space:]]+[A-Za-z0-9._~+\/=-]+/\1 ***/g; s/(--?(api-?)?key[= ])[^ ]+/\1***/Ig') 2>&1
echo "=== РАЗВЕДКА 4 CT130: что ещё работает $(date '+%F %T %Z')"
echo "--- карты:"; nvidia-smi --query-gpu=index,uuid,name,memory.used,memory.total --format=csv,noheader
echo "--- включённые юниты:"; systemctl list-unit-files --state=enabled --no-legend --plain 2>/dev/null | awk '{print $1}' | grep -v -E '\.(target|timer)$' | tr '\n' ' ' | fold -w 200; echo
echo "--- включённые таймеры:"; systemctl list-unit-files --state=enabled --no-legend --plain 2>/dev/null | awk '{print $1}' | grep '\.timer$' | tr '\n' ' '; echo
echo "--- слушающие порты (адрес, процесс):"; ss -Hltnp 2>/dev/null | awk '{print $4, $6}' | sed -E 's/users:\(\("([^"]+)".*/\1/' | cut -c1-140 | sort -u | head -n 40
echo "--- docker:"; command -v docker >/dev/null 2>&1 && docker ps --format '{{.Names}} | {{.Image}} | {{.Ports}}' 2>&1 | cut -c1-200 || echo "нет docker"
echo "--- когда созданы прежние файлы:"; ls -ld --time-style=long-iso /opt/strata-* /usr/local/sbin/vram-reserve-apply.sh /etc/systemd/system/qwen-3.8v-flash-u-256k.service* 2>&1 | cut -c1-200
L=/var/lib/strata-data/prod-qwen-3.8v-flash-u-256k/engine.log
echo "--- журнал движка прежнего экземпляра: $(grep -a -c '' "$L" 2>/dev/null) строк, изменён $(stat -c %y "$L" 2>/dev/null | cut -c1-19)"
grep -a -n -i -E 'layer split|layers 0-|CUDA1|CUDA0|gpu 1|gpu 0|two gpus|one gpu|single gpu|VRAM' "$L" 2>/dev/null | tail -n 14 | cut -c1-230
echo "--- последние строки журнала движка:"; tail -n 6 "$L" 2>/dev/null | cut -c1-230
echo "--- vram-reserve-apply.sh (что делает):"; sed -n '1,30p' /usr/local/sbin/vram-reserve-apply.sh 2>&1 | cut -c1-200
echo "--- /var/lib/strata-data, размеры:"; du -sh /var/lib/strata-data/* 2>/dev/null | sort -rh | head -n 20
echo "=== конец $(date '+%T')"
