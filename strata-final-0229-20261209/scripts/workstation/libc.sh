# libc.sh — справочно (только чтение): версии системных библиотек CT128, запуск встроенного Python и движка комплекта
F=/var/lib/strata-data/final-20261209
echo "NOW $(date '+%F %T')"
echo "glibc: $(ldd --version 2>/dev/null | head -n 1)"
echo "os: $(. /etc/os-release && echo "$PRETTY_NAME")"
PYB="$F/terminal/0.1.78/python/bin/python3.12"; ENG="$F/engine/0.1.73-linux-x86_64-cuda-cuda13/strata"
if v=$("$PYB" -c 'import sys, ssl, sqlite3; print(sys.version.split()[0])' 2>&1) && [ -n "$v" ]; then echo "OK    встроенный Python комплекта запускается: $v"; else echo "FAIL  встроенный Python комплекта не запускается: $v"; fi
if e=$("$ENG" --version 2>&1) && [ -n "$e" ]; then echo "OK    движок комплекта запускается: $e"; else echo "FAIL  движок комплекта не запускается: $e"; fi
echo "--- что движок и Python требуют от системы (NEEDED)"
for f in "$ENG" "$F/terminal/0.1.78/python/bin/python3.12" "$F/terminal/0.1.78/python/lib/python3.12/lib-dynload/_ssl.cpython-312-x86_64-linux-gnu.so"; do
  [ -e "$f" ] && { echo "$f"; readelf -d "$f" 2>/dev/null | grep -E "NEEDED|GLIBC_[0-9]" | sed 's/^/    /' | sort -u | head -n 14; }
done
echo "--- libcuda"
ls -la /opt/nvidia-host/libcuda.so* 2>&1 | head -n 5
echo "--- самое новое требование GLIBC во всём комплекте"
find "$F/engine/0.1.73-linux-x86_64-cuda-cuda13" "$F/terminal/0.1.78/python" -type f \( -name '*.so*' -o -name 'strata*' -o -name 'python3.12' \) 2>/dev/null | while read -r f; do readelf -d "$f" 2>/dev/null | grep -o 'GLIBC_[0-9.]*'; done | sort -t. -k2,2n -k3,3n -u | tail -n 4
echo "LIBC_END $(date '+%F %T')"
