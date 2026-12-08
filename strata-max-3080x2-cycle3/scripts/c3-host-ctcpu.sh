declare -A P
for i in $(seq 1 44); do
  line="T $(date +%T) load=$(cut -d" " -f1-3 /proc/loadavg) |"
  for d in /sys/fs/cgroup/lxc.payload.*; do id=${d##*.}; a=$(awk '/^usage_usec/{print $2}' $d/cpu.stat 2>/dev/null); p=${P[$id]:-}
    if [ -n "$p" ] && [ -n "$a" ]; then line="$line CT$id=$(( (a-p)/50000 ))%"; fi; P[$id]=$a; done
  echo "$line"
  [ $((i % 6)) -eq 0 ] && top -b -n 2 -d 1 -w 160 | awk '/^top -/{n++} n==2' | sed -n '8,15p' | awk '{printf "   top: %s %s %s\n",$1,$9,$12}'
  sleep 5
done
