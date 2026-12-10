#!/bin/bash
# q4-host.sh -- Qwen4-35B-A3B A-KF / QEngine on the RTX 3090 of PCIe slot 1. Helper for the Proxmox HOST (root@AI).
#
# Scope: container CT128 (lab) and CT131 (the container that owns the 3090 now).
# This script never stops, starts or reconfigures CT130 or CT132.
# Changing actions are logged to LOGDIR/host.log; "snapshot" and "status" only print.
#
#   bash /root/q4-host.sh snapshot        read-only: GPU mode, container states, CT128/CT131 device lines,
#                                        the 3090 by bus and UUID, power limits, hookscript rules
#   bash /root/q4-host.sh to-lab          stop CT131 cleanly, pass the RTX 3090 to CT128 (dev0), start CT128
#   bash /root/q4-host.sh status          mode, container states, Power Limit, temperature, sweep progress
#   bash /root/q4-host.sh pl-read         Power Limit of the 3090: current, default, hardware min and max
#   bash /root/q4-host.sh pl <watts>      set the Power Limit (by UUID) and read it back; the range is checked
#   bash /root/q4-host.sh start <sweep> [<sweep> ...]
#                                        detached, one after another: abfast | ab300 | pl4 | matrix1 | matrix2 | ctl
#                                        (abfast = A/B of the engines at 300 W, pl4 = 250/275/290/300 W, ctl = the
#                                        leader levels the agent writes to /root/q4lab/ctl-levels; each level sets
#                                        the Power Limit, runs the battery inside CT128, 300 W goes back at the end;
#                                        the first battery waits for /root/q4lab/READY, so start may be issued right
#                                        after to-lab without waiting for the agent -- READY_TIMEOUT, 90 min default)
#   bash /root/q4-host.sh sweep-stop      ask the running battery to stop at the next safe point
#   bash /root/q4-host.sh restore-pl      Power Limit back to 300 W
#   bash /root/q4-host.sh lab-off         stop CT128, GPU mode back to prod, CT128 device lines as before;
#                                        CT131 is NOT started
#
# The batteries live in CT128:  /root/q4lab/battery.sh <pl_watts> <sweep>
set -u

UUID=GPU-c09aac19-fd84-407a-8c4c-064b2b6eb6f2     # RTX 3090 24 GB, PCIe slot 1 (identified by UUID, never by index)
BUS=0000:82:00.0
INFO=/proc/driver/nvidia/gpus/$BUS/information
LAB=128
OWNER=131
PL0=300
LOGDIR=/root/q4-3090-20261210
LOG=$LOGDIR/host.log
CTLAB=/root/q4lab
PVECONF=/etc/pve/lxc                                  # pct configuration files
VZDIR=/var/lib/vz                                      # hookscript "local:snippets/<file>" lives in $VZDIR/snippets/
LV=() MN="" MX=""

out()  { if [ "$#" -gt 0 ]; then printf '%s\n' "$*"; fi; }
outlines() { local l; while IFS= read -r l; do out "$l"; done; }   # `cmd | outlines` — out() alone drops piped stdin
say()  { printf '%s %s\n' "$(date -Is)" "$*"; if [ -d "$LOGDIR" ]; then printf '%s %s\n' "$(date -Is)" "$*" >> "$LOG"; fi; }
die()  { say "ERROR: $*"; exit 1; }
lines() { while IFS= read -r l; do [ -n "$l" ] && say "$l"; done; }

ct_state() { pct status "$1" 2>/dev/null | awk '{print $2}'; }
q() { nvidia-smi -i "$UUID" --query-gpu="$1" --format=csv,noheader,nounits 2>/dev/null | sed 's/, */,/g; s/\.00//g'; }
pl_cur() { q power.limit; }
pl_max() { q power.max_limit; }
pl_min() { q power.min_limit; }

# The card in slot 1 must be the RTX 3090 with the known UUID; prints its /dev/nvidiaN node.
gpu_node() {
  [ -r "$INFO" ] || { echo "no GPU at $BUS" >&2; return 1; }
  grep -q "GPU UUID:[[:space:]]*$UUID" "$INFO" || { echo "the card at $BUS is not the RTX 3090 $UUID" >&2; return 1; }
  local m
  m=$(sed -n 's/^Device Minor:[[:space:]]*//p' "$INFO")
  [[ "$m" =~ ^[0-9]+$ ]] && [ -c "/dev/nvidia$m" ] || { echo "bad device minor '$m' for $BUS" >&2; return 1; }
  echo "/dev/nvidia$m"
}

mode_get() { cat /run/llm-gpu-mode 2>/dev/null || echo prod; }

# mode_set <prod|test>: same file and lock as the owner's llm-gpu tool.
mode_set() {
  exec 9>/run/llm-gpu.lock || return 1
  flock -n 9 || { exec 9>&-; return 1; }
  printf '%s\n' "$1" > /run/llm-gpu-mode.next && mv /run/llm-gpu-mode.next /run/llm-gpu-mode
  local rc=$?
  flock -u 9
  exec 9>&-
  return $rc
}

# Is PID $1 a process of CT128 (the parent chain is walked up to the init of the container)?
in_lab() {
  local p=$1 init i
  init=$(lxc-info -n "$LAB" -p 2>/dev/null | sed -n 's/^PID:[[:space:]]*//p')   # NB: lxc-info prints uppercase PID:, a lowercase pattern never matched and made every process look foreign
  [[ "$init" =~ ^[0-9]+$ ]] || return 1
  for i in $(seq 1 24); do
    [ "$p" = "$init" ] && return 0
    p=$(sed -n 's/^PPid:[[:space:]]*//p' "/proc/$p/status" 2>/dev/null)
    [[ "$p" =~ ^[0-9]+$ ]] && [ "$p" -gt 1 ] || return 1
  done
  return 1
}

# Processes on the 3090 that do not belong to CT128 (empty output: none).
foreign_apps() {
  local p
  for p in $(nvidia-smi -i "$UUID" --query-compute-apps=pid --format=csv,noheader,nounits 2>/dev/null); do
    in_lab "$p" || echo "$p($(cat "/proc/$p/comm" 2>/dev/null))"
  done
}

# Containers that the hookscript wants stopped before CT128 may start in mode test
# (the line "128:test ... opposite=(...)"); empty: no such line found, "?": the hookscript file is unreadable.
hook_opposite() {
  local hook f
  hook=$(pct config $LAB 2>/dev/null | sed -n 's/^hookscript:[[:space:]]*//p')
  [ -n "$hook" ] || { echo ""; return; }
  f=$VZDIR/${hook#*:}
  [ -r "$f" ] || { echo "?"; return; }
  sed -n 's/^[[:space:]]*[^#]*128:test[^)]*)[[:space:]]*opposite=(\([^)]*\)).*/\1/p' "$f" | head -1 | tr -d '"\047'
}

cmd_snapshot() {
  local g i b hook f
  out "--- SNAPSHOT (read-only) $(date -Is) ---"
  out "host: $(hostname) | $(pveversion 2>/dev/null) | nvidia $(q driver_version)"
  out "gpu mode: $(mode_get)"
  out "--- containers ---"
  pct list 2>/dev/null | outlines
  out "--- GPUs by PCI bus ---"
  for g in /proc/driver/nvidia/gpus/*; do
    i="$g/information"; b=$(basename "$g")
    out "$b | $(sed -n 's/^Model:[[:space:]]*//p' "$i") | $(sed -n 's/^GPU UUID:[[:space:]]*//p' "$i") | VBIOS $(sed -n 's/^Video BIOS:[[:space:]]*//p' "$i") | /dev/nvidia$(sed -n 's/^Device Minor:[[:space:]]*//p' "$i")"
  done
  out "--- RTX 3090 ($UUID) ---"
  nvidia-smi -i "$UUID" --query-gpu=index,name,uuid,pci.bus_id,pci.device_id,vbios_version,memory.total,power.limit,power.default_limit,power.min_limit,power.max_limit,power.draw,temperature.gpu,clocks.sm,clocks.mem,pcie.link.gen.current,pcie.link.gen.max,pcie.link.width.current,pcie.link.width.max --format=csv | outlines
  out "processes on it: $(nvidia-smi -i "$UUID" --query-compute-apps=pid,process_name,used_memory --format=csv,noheader 2>/dev/null | tr '\n' ';')"
  for g in $LAB $OWNER; do
    out "--- CT$g config (devices, mounts, hook) ---"
    pct config "$g" 2>/dev/null | grep -E '^(dev[0-9]*|mp[0-9]*|hookscript|onboot|cores|memory|unprivileged|status)' | outlines
  done
  hook=$(pct config $LAB 2>/dev/null | sed -n 's/^hookscript:[[:space:]]*//p')
  if [ -n "$hook" ]; then
    f=$VZDIR/${hook#*:}
    out "--- hookscript rules ($f) ---"
    if [ -r "$f" ]; then grep -nE 'opposite=|expected|\)\)|mode=|pre-start|pre-stop|post-stop' "$f" | cut -c1-200 | outlines; else out "(file not found)"; fi
  fi
  out "--- done ---"
}

cmd_pl_read() {
  echo "RTX 3090 $UUID: Power Limit now $(pl_cur) W | default $(q power.default_limit) W | hardware range $(pl_min)-$(pl_max) W | draw $(q power.draw) W | temp $(q temperature.gpu) C"
}

cmd_pl() {
  local w=$1 fo
  [[ "$w" =~ ^[0-9]+$ ]] || die "usage: pl <watts>"
  MN=$(pl_min); MX=$(pl_max)
  [ -n "$MN" ] && [ -n "$MX" ] || die "cannot read the hardware Power Limit range of $UUID"
  [ "$w" -ge "$MN" ] && [ "$w" -le "$MX" ] || die "$w W is outside the hardware range $MN-$MX W of this card (not forced)"
  # The owner's rule: the Power Limit is changed only when no other container or process uses the card.
  fo=$(foreign_apps)
  [ -z "$fo" ] || die "the 3090 is used by a process outside CT$LAB: $fo; Power Limit not changed"
  nvidia-smi -i "$UUID" -pl "$w" >/dev/null || die "nvidia-smi -pl $w failed"
  [ "$(pl_cur)" = "$w" ] || die "readback mismatch: asked $w W, the card reports $(pl_cur) W"
  say "PL_SET $w W (hardware range $MN-$MX W)"
}

cmd_restore_pl() { cmd_pl "$PL0"; }

# dev<name> <value> pairs of a pct configuration, one per line.
dev_lines() { sed -n 's/^\(dev[0-9]*\):[[:space:]]*\(.*\)$/\1 \2/p' "$1"; }

# CT128 gets the 3090 as dev0 and no other GPU node. dev0 may hold a control node now: it is moved, not lost.
ct128_dev_args() {   # ct128_dev_args <conf> <node>  -> prints pct set arguments, one per line
  local conf=$1 node=$2 k v u max=3
  declare -A DEV=()
  while read -r k v; do [ -n "$k" ] && DEV[$k]=$v; done < <(dev_lines "$conf")
  for k in "${!DEV[@]}"; do v=${k#dev}; [ "$v" -gt "$max" ] && max=$v; done
  for k in "${!DEV[@]}"; do
    v=${DEV[$k]}; u=${v#path=}; u=${u%%,*}
    case "$u" in
      /dev/nvidia[0-9]*) [ "$k" = dev0 ] || { echo "--delete"; echo "$k"; };;
      *) [ "$k" = dev0 ] && { max=$((max + 1)); echo "--dev$max"; echo "$v"; };;
    esac
  done
  echo "--dev0"; echo "path=$node,mode=0666"
}

# Puts the dev lines of CT128 back to those of the backup taken by to-lab.
ct128_dev_restore() {   # ct128_dev_restore <backup conf>
  local bak=$1 conf=$PVECONF/$LAB.conf k v n=0
  local -a args=()
  while read -r k v; do grep -qxF "$k: $v" "$conf" || { args+=("--$k" "$v"); n=$((n + 1)); } done < <(dev_lines "$bak")
  while read -r k v; do grep -qxF "$k: $v" "$bak" || { args+=("--delete" "$k"); n=$((n + 1)); } done < <(dev_lines "$conf")
  [ ${#args[@]} -gt 0 ] || return 0
  pct set $LAB "${args[@]}" || return 1
  say "CT$LAB: $n device line(s) put back to the state before to-lab"
}

cmd_to_lab() {
  [ "$(id -u)" = 0 ] || die "run as root on the Proxmox HOST"
  local node prev opp c busy rc i apps bak conf
  local -a args=()
  node=$(gpu_node) || die "the card in slot 1 ($BUS) is not the RTX 3090 $UUID"
  prev=$(mode_get)
  say "TO_LAB start: 3090=$node ($UUID), gpu mode=$prev, CT$LAB=$(ct_state $LAB), CT$OWNER=$(ct_state $OWNER)"
  [ "$(ct_state $LAB)" = stopped ] || die "CT$LAB is running; it must be stopped first"
  # The hookscript decides whether CT128 may start in mode test. Nothing is changed if it would refuse.
  opp=$(hook_opposite)
  case "$opp" in
    ''|'?') [ "$opp" = '?' ] && say "WARNING: the hookscript rule for CT$LAB could not be read; a refused start is handled below";;
    *)
      for c in $opp; do
        [ "$c" = "$OWNER" ] && continue
        [ "$(ct_state "$c")" = stopped ] || die "hookscript rule '128:test) opposite=($opp)': CT$LAB may start in mode test only with CT$c stopped. Nothing was changed: CT$c, CT132 and CT$OWNER run as before. The owner has to decide (HOST-COMMANDS-RU.md, step 3, variant B)"
      done;;
  esac
  if [ "$(ct_state $OWNER)" = running ]; then
    busy=unknown
    for i in $(seq 0 6); do
      busy=$(pct exec $OWNER -- ss -Htn state established '( sport = :8085 or sport = :8100 )' 2>/dev/null); rc=$?
      [ $rc -eq 0 ] || { busy=""; say "WARNING: could not check active API connections in CT$OWNER (ss rc=$rc)"; break; }
      [ -z "$busy" ] && break
      [ $i -eq 0 ] && say "CT$OWNER has $(printf '%s\n' "$busy" | grep -c .) API connection(s); waiting up to 60 s for them to drain"
      sleep 10
    done
    [ -z "$busy" ] || say "WARNING: $(printf '%s\n' "$busy" | grep -c .) API connection(s) still established in CT$OWNER; stopping it as ordered"
    say "stopping CT$OWNER (clean shutdown; its QEngine service stops with it)"
    pct shutdown $OWNER --timeout 180 || die "pct shutdown $OWNER failed: $(pct status $OWNER)"
    say "CT$OWNER=$(ct_state $OWNER)"
  fi
  [ "$(ct_state $OWNER)" = stopped ] || die "CT$OWNER is $(ct_state $OWNER), not stopped"
  apps=$(nvidia-smi -i "$UUID" --query-compute-apps=pid --format=csv,noheader 2>/dev/null | grep -c .)
  [ "$apps" = 0 ] || die "the 3090 still has $apps compute process(es): $(nvidia-smi -i "$UUID" --query-compute-apps=pid,process_name --format=csv,noheader | tr '\n' ';')"
  mkdir -p "$LOGDIR"
  conf=$PVECONF/$LAB.conf
  bak=$LOGDIR/ct128-conf-before-$(date +%Y%m%d-%H%M%S).conf
  cp -a "$conf" "$bak" || die "cannot back up $conf"
  say "CT$LAB config backup: $bak"
  mapfile -t args < <(ct128_dev_args "$conf" "$node")
  [ "${#args[@]}" -gt 2 ] && say "CT$LAB: dev0 gets the 3090, other GPU nodes are removed for this test (they stay in the backup)"
  pct set $LAB "${args[@]}" || die "pct set $LAB failed"
  pct config $LAB | grep -E '^dev' | lines
  mode_set test || die "cannot set the GPU mode to test (CT$LAB config was changed, CT$OWNER is stopped)"
  say "gpu mode=$(mode_get)"
  if ! pct start $LAB; then
    say "pct start $LAB FAILED (the hookscript decides whether CT$LAB may start in this mode)"
    [ "$prev" != test ] && mode_set "$prev" && say "gpu mode put back to $prev"
    ct128_dev_restore "$bak" || say "WARNING: could not put the device lines of CT$LAB back (backup: $bak)"
    die "CT$LAB was not started; CT$OWNER is stopped; CT130 and CT132 were not touched"
  fi
  sleep 8
  say "CT$LAB=$(ct_state $LAB), CT$OWNER=$(ct_state $OWNER), gpu mode=$(mode_get)"
  pct exec $LAB -- nvidia-smi --query-gpu=name,uuid,pci.bus_id,memory.total,power.limit --format=csv,noheader | lines
  say "TO_LAB done"
}

run_battery() {   # run_battery <pl> <sweep>
  say "BATTERY start: pl=$1 W, sweep=$2"
  pct exec $LAB -- bash $CTLAB/battery.sh "$1" "$2" 2>&1 | tee -a "$LOGDIR/battery-$2.log"
  local rc=${PIPESTATUS[0]}
  say "BATTERY end: pl=$1 W, sweep=$2, rc=$rc, temp=$(q temperature.gpu) C"
  return $rc
}

sweep_levels() {   # sweep_levels <name> -> LV=(...)
  LV=()
  case $1 in
    ab300|abfast) ;;
    pl4)     LV=(250 275 290 300);;
    matrix1) LV=(250 260 270 280 290 300 310 320);;
    matrix2) LV=(320 310 300 290 280 270 260 250);;
    ctl)     read -r -a LV < <(pct exec $LAB -- cat $CTLAB/ctl-levels 2>/dev/null)     # the agent chooses the leaders
             if [ ${#LV[@]} -eq 0 ] && [ -r "$LOGDIR/ctl-levels" ]; then read -r -a LV < "$LOGDIR/ctl-levels"; fi;;
    *) die "unknown sweep '$1' (abfast | ab300 | pl4 | matrix1 | matrix2 | ctl)";;
  esac
}

wait_ready() {   # the agent writes $CTLAB/READY when the engine and the harness work. The owner may start the
                 # sweep right after to-lab without waiting for the agent: this is where the wait happens.
  local i=0 tmo=${READY_TIMEOUT:-5400}
  while ! pct exec $LAB -- test -f $CTLAB/READY 2>/dev/null; do
    [ $((i % 12)) -eq 0 ] && say "waiting for CT$LAB:$CTLAB/READY (the agent creates it when the stand works): ${i}0 s"
    sleep 10; i=$((i + 1))
    [ $i -gt $((tmo / 10)) ] && { say "READY not seen in $tmo s: this sweep does not start"; return 2; }
  done
  return 0
}

ctl_levels() {   # the leader levels are known only after the Power Limit sweep, so this file can appear late
  local i=0 tmo=${READY_TIMEOUT:-5400} out
  while :; do
    out=$(pct exec $LAB -- cat $CTLAB/ctl-levels 2>/dev/null || true)
    if [ -n "$out" ]; then read -r -a LV <<< "$out"; say "control levels from CT$LAB: ${LV[*]}"; return 0; fi
    [ $((i % 12)) -eq 0 ] && say "waiting for CT$LAB:$CTLAB/ctl-levels (the agent writes the leader Power Limits): ${i}0 s"
    sleep 10; i=$((i + 1))
    [ $i -gt $((tmo / 10)) ] && { say "$CTLAB/ctl-levels not written in $tmo s"; return 2; }
  done
}

run_sweep() {   # run_sweep <name>; 10 = thermal stop, 3 = STOP file, 2 = the Power Limit could not be set
  local what=$1 rc=0 lvl
  wait_ready || return 2
  sweep_levels "$what"
  [ "$what" != ctl ] || [ ${#LV[@]} -gt 0 ] || { ctl_levels || return 2; }
  say "SWEEP $what start: levels=${LV[*]:-none (Power Limit unchanged at $PL0 W)}"
  if [ ${#LV[@]} -eq 0 ]; then
    [ "$(pl_cur)" = "$PL0" ] || { say "the card has Power Limit $(pl_cur) W, $what needs $PL0 W"; return 2; }
    run_battery "$PL0" "$what"; return $?
  fi
  for lvl in "${LV[@]}"; do
    if [ "$lvl" -gt "$MX" ] || [ "$lvl" -lt "$MN" ]; then say "SKIP $lvl W: outside the hardware range $MN-$MX W of this card (not forced)"; continue; fi
    cmd_pl "$lvl" || return 2
    run_battery "$lvl" "$what"; rc=$?
    [ $rc -ne 10 ] || { say "thermal stop: 70 C was reached, the sweep ends here"; break; }
    if pct exec $LAB -- test -f $CTLAB/STOP; then say "STOP file found in CT$LAB: the sweep ends here"; rc=3; break; fi
  done
  return $rc
}

cmd_sweep() {   # foreground; "start" runs it detached
  local rc=0 r s
  [ $# -gt 0 ] || die "usage: start <sweep> [<sweep> ...]"
  [ "$(ct_state $LAB)" = running ] || die "CT$LAB is not running"
  pct exec $LAB -- test -x $CTLAB/battery.sh || die "$CTLAB/battery.sh is missing in CT$LAB"
  MX=$(pl_max); MN=$(pl_min)
  [ -n "$MN" ] && [ -n "$MX" ] || die "cannot read the hardware Power Limit range of $UUID"
  for s in "$@"; do
    run_sweep "$s"; r=$?
    [ $r -eq 0 ] || rc=$r
    case $r in 0|1) ;; *) break;; esac
  done
  cmd_pl "$PL0" || say "WARNING: Power Limit is $(pl_cur) W, could not put back $PL0 W"
  say "SWEEP $* finished: rc=$rc, Power Limit $(pl_cur) W"
  return $rc
}

cmd_start() {
  local s name pid
  local -a SW=("$@")
  [ $# -gt 0 ] || die "usage: start <sweep> [<sweep> ...]"
  for s in "${SW[@]}"; do sweep_levels "$s"; done       # unknown names and a missing ctl file stop here, before detaching
  mkdir -p "$LOGDIR"
  if [ -r "$LOGDIR/sweep.pid" ]; then pid=$(cat "$LOGDIR/sweep.pid"); kill -0 "$pid" 2>/dev/null && die "a sweep is already running (pid $pid)"; fi
  [ "$(ct_state $LAB)" = running ] || die "CT$LAB is not running"
  pct exec $LAB -- test -x $CTLAB/battery.sh || die "$CTLAB/battery.sh is missing in CT$LAB"
  pct exec $LAB -- rm -f $CTLAB/STOP
  name=${SW[0]}; for s in "${SW[@]:1}"; do name="$name-$s"; done
  setsid nohup bash "$0" sweep "${SW[@]}" > "$LOGDIR/sweep-$name.console" 2>&1 < /dev/null &
  pid=$!
  echo "$pid" > "$LOGDIR/sweep.pid"
  say "sweep ${SW[*]} started detached: pid $pid, console $LOGDIR/sweep-$name.console (progress: bash $0 status)"
}

cmd_sweep_stop() {
  [ "$(ct_state $LAB)" = running ] || die "CT$LAB is not running"
  pct exec $LAB -- touch $CTLAB/STOP || die "cannot write $CTLAB/STOP"
  say "STOP requested: the battery ends at its next safe point, then the Power Limit goes back to $PL0 W"
}

cmd_status() {
  local pid
  say "gpu mode=$(mode_get) | CT$LAB=$(ct_state $LAB) | CT$OWNER=$(ct_state $OWNER)"
  cmd_pl_read
  say "3090 now: util $(q utilization.gpu) % | VRAM used $(q memory.used) MiB | SM clock $(q clocks.sm) MHz | Mem clock $(q clocks.mem) MHz"
  if [ -r "$LOGDIR/sweep.pid" ]; then
    pid=$(cat "$LOGDIR/sweep.pid")
    if kill -0 "$pid" 2>/dev/null; then say "sweep running: pid $pid"; else say "no sweep running (the last one, pid $pid, has exited)"; fi
  else
    say "no sweep was started yet"
  fi
  if [ -f "$LOG" ]; then say "--- last lines of host.log ---"; tail -n 12 "$LOG" | outlines; fi
  if [ "$(ct_state $LAB)" = running ] && pct exec $LAB -- test -f $CTLAB/results/battery.log; then
    say "--- last lines of CT$LAB:$CTLAB/results/battery.log ---"; pct exec $LAB -- tail -n 12 $CTLAB/results/battery.log | outlines
  fi
}

cmd_lab_off() {
  [ "$(id -u)" = 0 ] || die "run as root on the Proxmox HOST"
  local bak
  if [ "$(ct_state $LAB)" != stopped ]; then pct shutdown $LAB --timeout 180 || die "pct shutdown $LAB failed"; fi
  [ "$(ct_state $LAB)" = stopped ] || die "CT$LAB is $(ct_state $LAB)"
  mode_set prod || die "cannot set the GPU mode to prod"
  bak=$(ls -t "$LOGDIR"/ct128-conf-before-*.conf 2>/dev/null | head -1)
  if [ -n "$bak" ] && [ -r "$bak" ]; then
    ct128_dev_restore "$bak" || say "WARNING: could not put the device lines of CT$LAB back (backup: $bak)"
    pct config $LAB | grep -E '^dev' | lines
  fi
  say "LAB_OFF done: CT$LAB stopped, gpu mode=$(mode_get); CT$OWNER stays $(ct_state $OWNER); CT130 and CT132 were not touched by this script"
}

case "${1:-}" in
  snapshot)    cmd_snapshot;;
  to-lab)      cmd_to_lab;;
  status)      cmd_status;;
  pl-read)     cmd_pl_read;;
  pl)          cmd_pl "${2:-}";;
  restore-pl)  cmd_restore_pl;;
  start)       shift; cmd_start "$@";;
  sweep)       shift; cmd_sweep "$@";;
  sweep-stop)  cmd_sweep_stop;;
  lab-off)     cmd_lab_off;;
  ''|-h|--help) sed -n '2,/^set -u/p' "$0" | sed '$d';;
  *) echo "q4-host.sh: unknown command '$1'" >&2; exit 64;;
esac

