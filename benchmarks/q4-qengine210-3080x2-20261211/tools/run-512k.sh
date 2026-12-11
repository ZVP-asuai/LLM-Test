#!/bin/bash
# run-512k.sh — профиль движка с --max-ctx=512K (полный, чтобы server_start battery
# переиспользовал/перезапустил движок с сохранением 512K, а не откатил на 384K).
set -u
export Q4_UUID="GPU-af8d5c12-56b0-619b-6a48-f7e2d33057c9"
export Q4_EXTRA='{"FLASH_PAR":"tp","QE_DEVICES":"0,1","FLASH_KV_BITS":"4","FLASH_MAX_SEQS":"1","--max-ctx=512K":""}'
cd /root/q4lab || exit 2
exec python3 -u q4_bench.py "$@"