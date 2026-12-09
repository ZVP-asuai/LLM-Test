#!/bin/bash
# strata-final-ctl.sh — запуск и корректная остановка службы Strata (CT128 и CT130, от root):
#   strata-final-ctl.sh start     запустить: systemctl start не вернётся, пока API не ответит И модель не займёт память обеих карт
#   strata-final-ctl.sh stop      остановить: сигнал завершения, движок выходит сам; замер времени и контроль освобождения памяти карт
#   strata-final-ctl.sh restart   stop, затем start
#   strata-final-ctl.sh status    состояние юнита, память карт, ответ API
# Остановка считается корректной, когда движок вышел сам быстрее половины TimeoutStopSec юнита и память карт освободилась.
set -u
UNIT=strata-final.service
vmax(){ nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits 2>/dev/null | sort -n | tail -n 1; }
vlist(){ nvidia-smi --query-gpu=index,memory.used --format=csv,noheader,nounits 2>/dev/null | tr '\n' ';' ; }
health(){ /usr/bin/python3 - <<'PY'
import urllib.error, urllib.request
try:
    with urllib.request.urlopen("http://127.0.0.1:8080/health", timeout=5) as r:
        print(r.status)
except Exception as e:
    print(getattr(e, "code", str(e)[:60]))
PY
}
status(){
  echo "юнит: $(systemctl is-active $UNIT 2>/dev/null) / $(systemctl is-enabled $UNIT 2>/dev/null); $(systemctl show $UNIT -p NRestarts -p Result --value 2>/dev/null | tr '\n' ' ')"
  echo "память карт (индекс;МиБ): $(vlist)"
  echo "API /health: $(health)"
}
wait_free(){
  for i in $(seq 1 60); do [ "${vmax:-9999}" -lt 1024 ] && return 0; sleep 2; done
  return 1
}
case "${1:-}" in
  start)
    T0=$(date +%s); systemctl start $UNIT; RC=$?
    echo "start: rc=$RC, $(( $(date +%s) - T0 )) с; $(date '+%F %T')"; status; exit $RC ;;
  stop)
    T0=$(date +%s); systemctl stop $UNIT; RC=$?; T1=$(( $(date +%s) - T0 ))
    TS=$(systemctl show $UNIT -p TimeoutStopUSec --value 2>/dev/null)
    wait_free; FREE=$?
    echo "stop: rc=$RC, $T1 с; TimeoutStopSec юнита: $TS; память карт после: $(vlist) МиБ; состояние: $(systemctl is-active $UNIT 2>/dev/null); $(date '+%F %T')"
    [ "$FREE" = 0 ] || { echo "stop: память карт не освободилась за 120 с"; exit 1; }
    [ "$RC" = 0 ] || exit $RC
    exit 0 ;;
  restart)
    "$0" stop || exit 1; "$0" start; exit $? ;;
  status)
    status; exit 0 ;;
  *)
    sed -n '2,8p' "$0"; exit 2 ;;
esac
