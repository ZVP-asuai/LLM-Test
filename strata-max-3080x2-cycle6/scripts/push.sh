#!/bin/bash
# push.sh — залить c6/*.py и c6/*.sh с рабочей станции в CT128:/root/strata-research-20261208/c6/ (единственный разрешённый путь).
cd "$(dirname "$0")/.." || exit 1
ls c6/*.py c6/*.sh | grep -v index.lst > c6/index.lst
tar -czf /tmp/c6-push.tgz -T c6/index.lst
bash tools/ct128.sh --stdin 'mkdir -p /root/strata-research-20261208/c6/data && tar -xzf - -C /root/strata-research-20261208/c6 --strip-components=1 --no-same-owner && ls -la /root/strata-research-20261208/c6/ | head -n 40 && df -h / | tail -n 1' < /tmp/c6-push.tgz
