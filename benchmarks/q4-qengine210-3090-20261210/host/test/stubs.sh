#!/bin/bash
# Stubs for a local dry-run of q4-host.sh (sourced after it). All state lives in files, so the tested
# functions may run in a subshell (die() exits it) and the checks run in the parent.
T=/tmp/q4t/w; mkdir -p "$T"
pass=0; fail=0
ok()  { pass=$((pass+1)); echo "  ok   $1"; }
bad() { fail=$((fail+1)); echo "  FAIL $1"; }
chk() { if [ "$2" = "$3" ]; then ok "$1"; else bad "$1: got [$2] expected [$3]"; fi; }
CONFCUR="$T/128.conf"; PVECONF="$T"; VZDIR="$T/vz"
hook_opposite() { printf '  # 128:test) opposite=(999)\n  127:test) opposite=(130 131 132);;\n  128:test) opposite=(%s);;\n  130:prod|131:prod|132:prod) opposite=(127 128);;\n' "$(cat "$T/hook")" > "$VZDIR/snippets/gpu-mode-guard.sh"; hook_opposite_real; }
st()   { awk -v k="$1" '$1==k{print $2}' "$T/st"; }
setst() { sed -i "s/^$1 .*/$1 $2/" "$T/st"; }
plv()  { cat "$T/pl"; }
modev() { cat "$T/mode"; }
pls()  { grep -o 'PL_SET [0-9]*' "$T/log/host.log" | awk '{print $2}' | tr '\n' ' '; }
reset() {
  rm -rf "$T"; mkdir -p "$T/log" "$T/vz/snippets"; LOGDIR="$T/log"; LOG="$LOGDIR/host.log"
  printf '%s\n' 128=stopped 130=running 131=running 132=running | tr '=' ' ' > "$T/st"
  echo 300 > "$T/pl"; echo prod > "$T/mode"; echo 131 > "$T/hook"; : > "$T/set.log"; : > "$T/exec.log"
  echo 0 > "$T/refuse"; echo 0 > "$T/batrc"; echo 1 > "$T/ssrc"; echo 0 > "$T/noready"
  printf '%s\n' 'arch: amd64' 'cores: 24' 'dev1: path=/dev/nvidiactl,mode=0666' 'dev2: path=/dev/nvidia-uvm,mode=0666' 'dev3: path=/dev/nvidia-uvm-tools,mode=0666' 'hookscript: local:snippets/gpu-mode-guard.sh' 'mp0: /a,mp=/b' > "$CONFCUR"
  cp "$CONFCUR" "$T/128.orig"
}
apply() {   # apply <ct> --devN v | --delete devN ...
  local f="$T/$1.conf" a v k; shift
  while [ $# -gt 0 ]; do
    a=$1; shift
    case "$a" in
      --delete) k=$1; shift; sed -i "/^$k: /d" "$f";;
      --dev*)   k=${a#--}; v=$1; shift; sed -i "/^$k: /d" "$f"; printf '%s: %s\n' "$k" "$v" >> "$f";;
    esac
  done
}
pct() {
  case "$1" in
    status)   echo "status: $(st "$2")";;
    list)     awk '{print " " $1, $2}' "$T/st";;
    config)   if [ "$2" = 128 ]; then cat "$CONFCUR"; else echo "dev0: path=/dev/nvidia3,mode=0666"; fi;;
    set)      { shift; echo "pct set $*"; } >> "$T/set.log"; c=$1; shift; apply "$c" "$@";;
    exec)     echo "pct exec $*" >> "$T/exec.log"
              case "$*" in
                *test\ -x*) return 0;;
                *READY*) [ "$(cat "$T/noready" 2>/dev/null)" = 1 ] && return 1; return 0;;
                */STOP) return 1;;
                *ss\ -Htn*) [ "$(cat "$T/ssrc")" = 0 ] || return 1; echo "0 0"; echo "1 1"; return 0;;
                *battery.sh*) echo "battery out $*"; return "$(cat "$T/batrc")";;
                *) return 0;;
              esac;;
    shutdown) setst "$2" stopped; echo "pct shutdown $2" >> "$T/set.log";;
    start)    [ "$(cat "$T/refuse")" = 0 ] && setst 128 running;
  esac
}
nvidia-smi() {
  local f="" out="" q
  while [ $# -gt 0 ]; do
    case "$1" in
      --query-gpu=*) f=${1#--query-gpu=};;
      -pl) echo "$2" > "$T/pl"; echo "-pl $2" >> "$T/exec.log"; shift;;
    esac
    shift
  done
  [ -z "$f" ] && return 0
  IFS=, read -ra A <<< "$f"
  for q in "${A[@]}"; do
    case "$q" in
      power.limit) out+="$(plv) ";; power.max_limit) out+="350 ";; power.min_limit) out+="100 ";;
      temperature.gpu) out+="45 ";; power.draw) out+="20 ";; *) out+="x ";;
    esac
  done
  echo "${out% }"
}
sleep() { :; }
id() { if [ "$1" = -u ]; then echo 0; else command id "$@"; fi; }     # Git Bash is not root; the real host is
bat() { grep 'bash /root/q4lab/battery.sh' "$T/exec.log" | sed 's/.*battery.sh //'; }   # battery calls only (not the -x pre-check)
mode_get() { modev; }
mode_set() { echo "$1" > "$T/mode"; return 0; }
gpu_node() { echo /dev/nvidia3; return 0; }
