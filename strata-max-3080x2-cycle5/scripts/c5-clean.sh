D=/root/strata-research-20261208
echo "NOW $(date +%T)"
echo "-- stray server details"
for p in $(pgrep -f "serve.serve[r] --engine strata"); do
  echo "pid=$p unit=$(cat /proc/$p/cgroup 2>/dev/null | tr '\n' ' ' | cut -c1-160)"
  echo "   args: $(tr '\0' ' ' < /proc/$p/cmdline | cut -c1-420)"
done
echo "-- listeners"; ss -ltnp 2>/dev/null | grep -E ":808[0-9]" | cut -c1-200
echo "-- kill test leftovers (not the prod unit)"
pkill -f "c5-arm-launch.s[h]" 2>/dev/null; pkill -f "c5-arm-stop.s[h]" 2>/dev/null; pkill -f "c5-armed-host.s[h]" 2>/dev/null
pkill -f "stageQ5n.p[y]" 2>/dev/null
kill "$(cat $D/.wd5-ARM 2>/dev/null)" 2>/dev/null; rm -f $D/.wd5-ARM
for p in $(pgrep -f "serve.serve[r] --engine strata"); do
  if tr '\0' ' ' < /proc/$p/cmdline | grep -q -- "--port 8083"; then echo "kill test server pid $p"; kill "$p"; fi
done
systemctl stop strata-c2 2>/dev/null; sleep 4
for p in $(pgrep -f "serve.serve[r] --engine strata"); do
  if tr '\0' ' ' < /proc/$p/cmdline | grep -q -- "--port 8083"; then echo "kill -9 test server pid $p"; kill -9 "$p"; fi
done
sleep 2
echo "-- after"; ss -ltnp 2>/dev/null | grep -E ":808[0-9]" | cut -c1-200
systemctl is-active strata-c2 strata-restored 2>&1 | tr '\n' ' '; echo
curl -s -o /dev/null -w "api8080=%{http_code} api8083=" http://127.0.0.1:8080/v1/models; curl -s -m 3 -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8083/v1/models
nvidia-smi --query-gpu=index,memory.used,temperature.gpu --format=csv,noheader
ps -eo pid,comm,args | grep -E "serve.serve[r]|c5-ar[m]|parC[2]" | cut -c1-160
