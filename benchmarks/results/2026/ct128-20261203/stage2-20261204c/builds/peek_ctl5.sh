#!/bin/bash
# peek_ctl5.sh — Control 0.1.74: встроенный endpoint генерации (ignore_eos, n_predict, cache_prompt): путь запроса и вид ответа
cd /var/lib/strata-data/ct128-lab-20261204/stage2/ctl/strata-control-0.1.74-linux-x86_64 || exit 2
grep -n -E 'self\.path == "/[a-z/]*generate|path == "/api/|/api/generate|/api/tokenize|/v1/internal|startswith\("/api/' serve/server.py | cut -c1-160 | head -n 30
echo "--- server.py 8795-8845"
sed -n '8795,8845p' serve/server.py
