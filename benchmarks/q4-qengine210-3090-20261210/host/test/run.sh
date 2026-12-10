#!/bin/bash
# Local dry-run of q4-host.sh with stubs. usage: run.sh <q4-host.sh> <section>
S="$1"; N="$2"
source "$S" --help >/dev/null 2>&1
eval "$(declare -f hook_opposite | sed '1s/^hook_opposite/hook_opposite_real/')"   # the stubs wrap the real rule reader
source "$(dirname "$0")/stubs.sh"
reset
echo "== section $N"
case $N in
  0) chk "hook rule read through pct config + snippets dir" "$(hook_opposite)" "131"; echo 130 > "$T/hook"; chk "changed rule" "$(hook_opposite)" "130"
     echo '131 130' > "$T/hook"; chk "two containers" "$(hook_opposite)" "131 130";;
  1) mapfile -t A < <(ct128_dev_args "$CONFCUR" /dev/nvidia3)
     chk "current CT128 config (dev0 absent)" "$(printf '%s ' "${A[@]}")" "--dev0 path=/dev/nvidia3,mode=0666 "
     printf '%s\n' 'dev0: path=/dev/nvidia3,mode=0666' 'dev1: path=/dev/nvidiactl,mode=0666' 'dev4: path=/dev/nvidia7,mode=0666' 'dev5: /dev/nvidia5' > "$T/b.conf"
     mapfile -t A < <(ct128_dev_args "$T/b.conf" /dev/nvidia3); printf '%s\n' "${A[@]}" | sort > "$T/o1"
     printf '%s\n' --dev0 'path=/dev/nvidia3,mode=0666' --delete dev4 --delete dev5 | sort > "$T/e1"
     chk "lab config with dev4/dev5" "$(diff "$T/o1" "$T/e1" >/dev/null && echo same)" "same"
     printf '%s\n' 'dev0: /dev/nvidiactl' 'dev1: /dev/nvidia-uvm,mode=0666' 'dev2: path=/dev/nvidia12,mode=0666' > "$T/c.conf"
     mapfile -t A < <(ct128_dev_args "$T/c.conf" /dev/nvidia3); printf '%s\n' "${A[@]}" | sort > "$T/o2"
     printf '%s\n' --dev0 'path=/dev/nvidia3,mode=0666' --delete dev2 --dev4 '/dev/nvidiactl' | sort > "$T/e2"
     chk "dev0 holds a control node" "$(diff "$T/o2" "$T/e2" >/dev/null && echo same)" "same";;
  2) f="$T/hook.sh"
     printf '%s\n' '# comment 128:test) opposite=(999)' '  127:test) opposite=(130 131 132);;' '  128:test) opposite=(130);;' '  130:prod|131:prod|132:prod) opposite=(127 128);;' > "$f"
     rx() { sed -n 's/^[[:space:]]*[^#]*128:test[^)]*)[[:space:]]*opposite=(\([^)]*\)).*/\1/p' "$f" | head -1 | tr -d '"\047'; }
     chk "rule with one container" "$(rx)" "130"
     echo '  128:test) opposite=(131);;' > "$f"; chk "rule 131" "$(rx)" "131"
     echo '  128:test) opposite=("131");;' > "$f"; chk "quoted" "$(rx)" "131"
     echo '  128:test) opposite=(131 130);;' > "$f"; chk "two containers" "$(rx)" "131 130"
     echo '  *) echo no;;' > "$f"; chk "no rule" "$(rx)" "";;
  3) echo 130 > "$T/hook"; ( cmd_to_lab ) >/dev/null 2>&1; chk "exit code" "$?" "1"; chk "CT131 untouched" "$(st 131)" "running"
     chk "no pct set/shutdown" "$(wc -l < "$T/set.log")" "0"; chk "mode" "$(modev)" "prod"; chk "config unchanged" "$(cmp -s "$CONFCUR" "$T/128.orig" && echo same)" "same";;
  4) ( cmd_to_lab ) >/dev/null 2>&1; chk "exit code" "$?" "0"; chk "CT131 stopped" "$(st 131)" "stopped"; chk "mode" "$(modev)" "test"
     chk "pct set dev0" "$(grep '^pct set 128' "$T/set.log")" "pct set 128 --dev0 path=/dev/nvidia3,mode=0666"
     grep -q 'could not check active API connections' "$LOG" && ok "ss unavailable -> warning only" || bad "ss warning missing"
     chk "control nodes kept" "$(grep -c '^dev[123]:' "$CONFCUR")" "3";;
  5) echo 1 > "$T/refuse"; ( cmd_to_lab ) >/dev/null 2>&1; chk "exit code" "$?" "1"; chk "mode back" "$(modev)" "prod"
     chk "CT131 stopped" "$(st 131)" "stopped"; chk "dev lines as before" "$(cmp -s "$CONFCUR" "$T/128.orig" && echo same)" "same"
     grep -q 'was not started' "$LOG" && ok "report line" || bad "report line";;
  6) echo 0 > "$T/ssrc"; ( cmd_to_lab ) >/dev/null 2>&1; chk "exit code" "$?" "0"
     chk "connections reported" "$(grep -c '2 API connection(s)' "$LOG")" "2"; chk "went on" "$(st 131)" "stopped";;
  7) ( cmd_to_lab ) >/dev/null 2>&1; : > "$T/exec.log"; echo 300 > "$T/pl"; ( cmd_sweep matrix1 ) >/dev/null 2>&1; rc=$?
     chk "exit code" "$rc" "0"; chk "PL back" "$(plv)" "300"; chk "PL sequence" "$(pls)" "250 260 270 280 290 300 310 320 300 "
     chk "battery calls" "$(grep -c 'bash /root/q4lab/battery.sh' "$T/exec.log")" "8"
     chk "last battery args" "$(bat | tail -1)" "320 matrix1"
     chk "battery end lines" "$(grep -c 'BATTERY end' "$LOG")" "8";;
  8) setst 128 running; echo 290 > "$T/pl"; ( cmd_sweep ab300 ) >/dev/null 2>&1; chk "exit code" "$?" "2"
     chk "PL back" "$(plv)" "300"; chk "no battery" "$(grep -c 'bash /root/q4lab/battery.sh' "$T/exec.log")" "0";;
  9) setst 128 running; ( cmd_sweep ab300 ) >/dev/null 2>&1; chk "exit code" "$?" "0"
     chk "only the final 300 W" "$(grep -- '-pl' "$T/exec.log" | paste -sd ' ')" "-pl 300"
     chk "battery args" "$(bat)" "300 ab300";;
  10) setst 128 running; echo 10 > "$T/batrc"; ( cmd_sweep matrix2 ) >/dev/null 2>&1; chk "exit code" "$?" "10"
     chk "PL back" "$(plv)" "300"; chk "one battery" "$(grep -c 'bash /root/q4lab/battery.sh' "$T/exec.log")" "1"; chk "PL sequence" "$(pls)" "320 300 ";;
  11) setst 128 running; ( cmd_sweep ab300 matrix1 matrix2 ) >/dev/null 2>&1; rc=$?
     chk "exit code" "$rc" "0"; chk "batteries" "$(grep -c 'bash /root/q4lab/battery.sh' "$T/exec.log")" "17"; chk "PL calls" "$(grep -c -- '-pl' "$T/exec.log")" "17"
     chk "first" "$(bat | head -1)" "300 ab300"
     chk "last" "$(bat | tail -1)" "250 matrix2";;
  12) setst 128 running; sweep_levels() { LV=(240 300 370); }; ( cmd_sweep x ) >/dev/null 2>&1; chk "exit code" "$?" "0"
     chk "batteries" "$(bat | tr '\n' ';')" "240 x;300 x;"; chk "PL set only in range" "$(grep -- '-pl' "$T/exec.log" | sort -u | tr '\n' ' ')" "-pl 240 -pl 300 "
     chk "SKIP logged for 370" "$(grep -c 'SKIP 370 W' "$LOG")" "1";;
  13) ( cmd_to_lab ) >/dev/null 2>&1; setst 128 running; ( cmd_lab_off ) >/dev/null 2>&1; chk "exit code" "$?" "0"
     chk "CT128 stopped" "$(st 128)" "stopped"; chk "mode" "$(modev)" "prod"; chk "dev lines as before" "$(cmp -s "$CONFCUR" "$T/128.orig" && echo same)" "same"
     chk "CT131 not started" "$(st 131)" "stopped";;
  14) setst 128 running; ( cmd_pl 99 ) >/dev/null 2>&1; chk "below hardware minimum refused" "$?" "1"
     ( cmd_pl 400 ) >/dev/null 2>&1; chk "above hardware maximum refused" "$?" "1"
     ( cmd_pl 280 ) >/dev/null 2>&1; chk "in range" "$?" "0"; chk "set" "$(plv)" "280"
     nvidia-smi_real() { declare -f nvidia-smi | sed '1s/.*/nvidia-smi_q ()/; s/^nvidia-smi ()//' ; }
     eval "$(declare -f nvidia-smi | sed '1s/^nvidia-smi/nvidia_smi_q/')"
     nvidia-smi() { case "$*" in *query-compute-apps=pid*) echo 4242;; *) nvidia_smi_q "$@";; esac; }
     echo 300 > "$T/pl"; ( cmd_pl 290 ) >/dev/null 2>&1; chk "foreign process on the 3090 -> refused" "$?" "1"; chk "PL unchanged" "$(plv)" "300";;
  15) setst 128 running; echo "280 300" > "$T/log/ctl-levels"; ( cmd_sweep ctl ) >/dev/null 2>&1; chk "exit code" "$?" "0"
     chk "batteries" "$(bat | tr '\n' ';')" "280 ctl;300 ctl;"; chk "PL sequence" "$(pls)" "280 300 300 ";;
  16) setst 128 running; ( cmd_sweep pl4 ) >/dev/null 2>&1; chk "exit code" "$?" "0"
     chk "PL sequence" "$(pls)" "250 275 290 300 300 "
     chk "batteries" "$(bat | tr '\n' ';')" "250 pl4;275 pl4;290 pl4;300 pl4;";;
  17) setst 128 running; echo 1 > "$T/noready"; ( cmd_sweep pl4 ) >/dev/null 2>&1; chk "no READY -> rc 2" "$?" "2"
     chk "no battery ran" "$(grep -c 'bash /root/q4lab/battery.sh' "$T/exec.log")" "0"
     chk "PL unchanged" "$(plv)" "300"
     grep -q "waiting for CT128:/root/q4lab/READY" "$LOG" && ok "waiting reported" || bad "waiting not logged";;
  18) setst 128 running; ( cmd_sweep abfast ) >/dev/null 2>&1; chk "exit code" "$?" "0"
     chk "battery args" "$(bat)" "300 abfast"; chk "no per-level PL change, only the final restore" "$(grep -- '-pl' "$T/exec.log" | paste -sd ' ')" "-pl 300";;
esac
echo "section $N: pass=$pass fail=$fail"
[ $fail -eq 0 ]
