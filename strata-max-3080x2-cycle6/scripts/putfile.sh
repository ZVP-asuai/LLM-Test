#!/bin/bash
# putfile.sh <локальный файл> <имя в CT128:/root/strata-research-20261208/c6/data> — залить файл данных в лабораторный каталог.
bash "$(dirname "$0")/../tools/ct128.sh" --stdin "cat > /root/strata-research-20261208/c6/data/$2 && ls -la /root/strata-research-20261208/c6/data/$2" < "$1"
