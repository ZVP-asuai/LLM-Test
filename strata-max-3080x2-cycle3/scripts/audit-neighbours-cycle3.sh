# read-only (host): identify the neighbouring processes that were busy during the slow window
for p in 1464807 1472666 1472493 12980 930207 12641; do
  if [ -d /proc/$p ]; then echo "pid $p: cgroup=$(cat /proc/$p/cgroup 2>/dev/null | head -n 1 | cut -c1-80) | $(ps -o etime=,pcpu=,rss=,nlwp= -p $p 2>/dev/null) | $(tr '\0' ' ' < /proc/$p/cmdline 2>/dev/null | cut -c1-110)"; else echo "pid $p: gone"; fi
done
echo "== CT names"; pct list 2>/dev/null | awk '{print $1, $2, $3}' | grep -E "^(128|131|132|135|136|137|138|140|141|145|146|150|151|152) "
echo "== now top CPU (5 s)"; top -b -n 2 -d 5 -w 200 | awk '/^top -/{n++} n==2 && /^[ ]*[0-9]+/' | head -n 8 | awk '{printf "%s(%s)=%s%%; ", $12, $1, $9}'; echo
date +%T
