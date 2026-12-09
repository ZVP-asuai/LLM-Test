# c5-fin.sh — CT128 (stdin): финальное состояние цикла 5 после всех тестов (только чтение): тестовых процессов нет, прод работает
D=/root/strata-research-20261208
date
systemctl is-active strata-restored strata-c2 2>&1 | tr '\n' ' '; echo
curl -s -m 5 -o /dev/null -w "api8080=%{http_code}\n" http://127.0.0.1:8080/v1/models
systemctl cat strata-restored 2>/dev/null | grep -o -- "--config [^ ]*"
echo "-- test leftovers:"; ps -eo pid,comm,args | grep -E "serve.serve[r]|parC[2]|stageQ[5]|chain-cycle[5]|c5-ar[m]|c3-sample[r]|dmo[n]|nvidia-sm[i]" | cut -c1-200
ls $D/.wd5-* 2>/dev/null
nvidia-smi --query-gpu=index,memory.used,temperature.gpu,power.draw,power.limit --format=csv,noheader
sha256sum /var/lib/strata-data/strata-restored-20261208/config-run.json /var/lib/strata-data/strata-restored-20261208/config-run-pin.json 2>&1 | cut -c1-100
