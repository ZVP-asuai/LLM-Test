exec > >(sed -u -E 's/((STRATA_)?API_?KEY|TOKEN|PASSWORD|SECRET)=[^ "]*/\1=***/Ig; s/(Bearer)[[:space:]]+[A-Za-z0-9._~+\/=-]+/\1 ***/g') 2>&1
date '+%F %T'
systemctl list-units --all --no-legend --plain 'strata*' 'qwen*' 2>/dev/null | cut -c1-110
systemctl list-unit-files --no-legend --plain 'strata*' 'qwen*' 2>/dev/null | cut -c1-110
ss -Hltnp 'sport = :8080' 2>/dev/null | cut -c1-160
nvidia-smi --query-gpu=index,name,memory.used,memory.total,temperature.gpu,power.draw --format=csv,noheader
df -h /var/lib/strata-data | tail -n 1
ls -la /var/lib/strata-data/final-20261209/ct130/ | cut -c1-120
ls /etc/strata 2>&1 | head -n 5
ls -la /var/lib/strata-data/final-20261209/ct130/state 2>&1 | head -n 12
command -v setsid nohup
