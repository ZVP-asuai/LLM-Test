# libc2.sh — справочно (только чтение): самые новые версии GLIBC, которые требуют двоичные файлы комплекта
F=/var/lib/strata-data/final-20261209
echo "NOW $(date '+%F %T')"
for f in "$F/engine/0.1.73-linux-x86_64-cuda-cuda13/strata" "$F/engine/0.1.73-linux-x86_64-cuda-cuda13/strata-split-2-sm86" \
         "$F/engine/0.1.73-linux-x86_64-cuda-cuda13/strata-vision" "$F/terminal/0.1.78/python/bin/python3.12"; do
  top=$(readelf -V "$f" 2>/dev/null | grep -o 'GLIBC_[0-9.]*' | sort -t. -k2,2n -k3,3n -u | tail -n 1)
  cxx=$(readelf -V "$f" 2>/dev/null | grep -o 'GLIBCXX_[0-9.]*' | sort -t. -k2,2n -k3,3n -u | tail -n 1)
  echo "$f"
  echo "    needs at most: $top ${cxx:+; $cxx}  (GNU_RELRO/ABI: $(readelf -V "$f" 2>/dev/null | grep -c 'GNU C Library'))"
done
echo "--- то же по всем общим библиотекам Python (максимум)"
find "$F/terminal/0.1.78/python" -type f -name '*.so' 2>/dev/null | while read -r f; do readelf -V "$f" 2>/dev/null | grep -o 'GLIBC_[0-9.]*'; done | sort -t. -k2,2n -k3,3n -u | tail -n 3
echo "--- версии системных библиотек в CT128"
ls -la /lib/x86_64-linux-gnu/libstdc++.so.6 /lib/x86_64-linux-gnu/libgcc_s.so.1 2>&1 | cut -c1-200
strings -n 8 /lib/x86_64-linux-gnu/libstdc++.so.6 2>/dev/null | grep -o 'GLIBCXX_3\.4\.[0-9]*' | sort -t. -k3,3n -u | tail -n 1
echo "LIBC2_END $(date '+%F %T')"
