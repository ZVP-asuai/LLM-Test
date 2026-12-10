#!/bin/bash
# q4_engine.sh -- запускает внутри CT128 одну версию QEngine с профилем CT131 (KV4, 384K, xhigh, Vision,
# FLASH_MAX_SEQS=1) и больше ничем: окружение выписано целиком, чтобы в замер не попала случайная переменная.
# Запускается дочерним процессом q4_bench.py через systemd-run (юнит q4-engine), в переднем плане.
# Журнал ведёт сам сервер (QE_LOG_FILE): results/engine-<версия>-<время>.log; какой движок сейчас активен —
# в results/current-engine.json (пишется до загрузки модели, чтобы неудачный старт тоже был виден).
#
#   q4_engine.sh start <174|210> [KEY=VALUE ...]   загрузить модель и служить на 0.0.0.0:8085
#   q4_engine.sh stop                              systemctl stop q4-engine.service
#   q4_engine.sh status                            текущий движок, юнит, карта по UUID, /v1/models
#
# KEY=VALUE после версии добавляются к окружению поверх профиля (например FLASH_DYN_SLOTS=1).
set -u
LAB=/root/q4lab
RES=$LAB/results
PORT=8085
UUID=GPU-c09aac19-fd84-407a-8c4c-064b2b6eb6f2      # RTX 3090 первого слота; never an index
CUR=$RES/current-engine.json

die() { echo "q4_engine: $*" >&2; exit 2; }

[ -f "$LAB/env.sh" ] || die "нет $LAB/env.sh (нужны Q4_DIR_174, Q4_DIR_210, Q4_MODEL, Q4_LIBPATH)"
# shellcheck disable=SC1091
. "$LAB/env.sh"

cmd=${1:-status}
shift || true
case $cmd in
  start)
    eng=${1:-}
    [ -n "$eng" ] || die "usage: q4_engine.sh start <174|210> [KEY=VALUE ...]"
    shift || true
    dirvar=Q4_DIR_$eng
    dir=${!dirvar:-}
    [ -n "$dir" ] && [ -d "$dir" ] || die "нет дерева движка $eng ($dirvar=$dir)"
    cd "$dir" || die "не войти в $dir"
    [ -f server/run.sh ] || die "в $dir нет server/run.sh"
    envargs=(); cliargs=()
    for kv in "$@"; do
      case $kv in
        -*) cliargs+=("$kv") ;;                      # an app.py CLI flag (--flag or --flag=value), passed through to run.sh
        [A-Za-z_]*=*) envargs+=("$kv") ;;
        *) die "аргумент '$kv' не является KEY=VALUE и не начинается с '-'" ;;
      esac
      case $kv in
        *'"'*|*'\'*) die "значение '$kv' содержит кавычку — JSON окружения сломается" ;;
      esac
    done
    mkdir -p "$RES"
    ts=$(date +%Y%m%d-%H%M%S)
    log=$RES/engine-$eng-$ts.log
    : > "$log" || die "не записать $log"
    extra=$(printf '%s\n' "$@" | sed -n -e 's/^\([A-Za-z_][A-Za-z0-9_]*\)=\(.*\)$/"\1":"\2",/p' -e 's/^\(-[A-Za-z0-9_=-][^"]*\)$/"\1":"",/p' | tr -d '\n')
    git_head=$(git rev-parse HEAD 2>/dev/null || echo unknown)
    dirty=$(git status --porcelain 2>/dev/null | wc -l)
    printf '{"engine":"%s","dir":"%s","log":"%s","port":%s,"started":"%s","git":"%s","dirty":%s,"extra":{%s}}\n' \
      "$eng" "$dir" "$log" "$PORT" "$(date -Is)" "$git_head" "$dirty" "${extra%,}" > "$CUR.tmp" \
      && mv "$CUR.tmp" "$CUR" || die "не записать $CUR"
    [ -n "${Q4_MODEL:-}" ] || die "Q4_MODEL не задан"
    [ -d "$Q4_MODEL" ] || die "нет каталога модели $Q4_MODEL (проверь монтирование хранилища)"
    echo "q4_engine: $eng (git $git_head, изменённых файлов: $dirty) model=$Q4_MODEL log=$log extra: $*"
    # Профиль CT131 выписан целиком. QE_LOG_MB=1024 — чтобы журнал батарей не проворачивался до конца замера.
    # QE_STATS_LOG не отключается: строки [stats] нужны парсеру q4_bench.py (prefill/eval/SpecDecoding).
    exec env -i HOME=/root USER=root LANG=C.UTF-8 TERM=dumb \
      PATH=/usr/local/cuda/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
      PYTHONUNBUFFERED=1 \
      LD_LIBRARY_PATH="${Q4_LIBPATH:-/opt/nvidia-host:/usr/local/lib}" \
      QE_DEVICES=0 FLASH_KV_BITS=4 FLASH_MAX_SEQS=1 QE_REASONING_EFFORT=xhigh \
      QE_LOG_FILE="$log" QE_LOG_MB=1024 \
      ${envargs[@]+"${envargs[@]}"} \
      bash server/run.sh "$PORT" --host 0.0.0.0 --model "$Q4_MODEL" --vision 1 --max-ctx 384K ${cliargs[@]+"${cliargs[@]}"}
    ;;
  stop)
    systemctl stop q4-engine.service 2>/dev/null || true
    ;;
  status)
    [ -f "$CUR" ] && cat "$CUR"
    systemctl is-active q4-engine.service 2>/dev/null || true
    nvidia-smi -i "$UUID" --query-gpu=name,uuid,pci.bus_id,power.limit,temperature.gpu,memory.used \
      --format=csv,noheader 2>&1
    curl -fsS -m 5 "http://127.0.0.1:$PORT/v1/models" 2>&1 || echo "на $PORT никто не отвечает"
    ;;
  *)
    die "неизвестная команда $cmd"
    ;;
esac
