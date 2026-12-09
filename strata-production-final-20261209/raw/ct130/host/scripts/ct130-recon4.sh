exec > >(sed -u -E 's/((STRATA_)?API_?KEY|TOKEN|PASSWORD|SECRET)=[^ "]*/\1=***/Ig; s/(Bearer)[[:space:]]+[A-Za-z0-9._~+\/=-]+/\1 ***/g; s/(--?(api-?)?key[= ])[^ ]+/\1***/Ig') 2>&1
U=qwen-3.8v-flash-u-256k.service
echo "=== РАЗВЕДКА 3 CT130 $(date '+%F %T %Z')"
echo "--- состояние юнита $U:"; systemctl show "$U" -p Id,Description,ActiveState,SubState,UnitFileState,NRestarts,ExecMainPID,ExecMainStartTimestamp,Result,Restart 2>&1
echo "--- файл юнита (systemctl cat), секреты скрыты:"; systemctl cat "$U" 2>&1 | cut -c1-1500
echo "--- хвост командной строки после --port 8080:"; tr '\0' ' ' < /proc/332/cmdline | sed -n 's/.*--port 8080//p' | cut -c1-600
echo "--- поле no_key конфигурации: $(python3 -c "import json;print(json.load(open('/opt/strata-0221/.local/state/strata/launch/qwen-3.8v-flash-u-256k.json'))['no_key'])" 2>&1)"
echo "--- /v1/models без ключа:"; curl -s -m 10 http://127.0.0.1:8080/v1/models | cut -c1-700; echo
echo "--- /health без ключа:"; curl -s -m 10 -w ' [HTTP %{http_code}]' http://127.0.0.1:8080/health | cut -c1-900; echo
echo "--- /mnt/models:"; readlink -f /mnt/models 2>&1; ls -ld /mnt/models /mnt/models-store /mnt/models-store/models 2>&1
echo "--- юниты в системе (qwen|strata|llm|serve):"; systemctl list-unit-files 2>/dev/null | grep -i -E 'qwen|strata|llm|serve'
echo "--- journal юнита, последние строки:"; journalctl -u "$U" -n 12 --no-pager 2>&1 | cut -c1-300
echo "=== конец $(date '+%T')"
