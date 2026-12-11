#!/bin/bash
# run-p2phost.sh — обёртка для A/B-теста P2P: форсирует коммуникационный путь
# через host RAM (FLASH_COMM=host, QE_DECODE_COMM=host) вместо auto (P2P/CE).
# Q4_EXTRA отличается от auto-профиля => server_start перезапустит движок с host-Comm.
set -u
export Q4_UUID="GPU-af8d5c12-56b0-619b-6a48-f7e2d33057c9"
export Q4_EXTRA='{"FLASH_PAR":"tp","QE_DEVICES":"0,1","FLASH_COMM":"host","QE_DECODE_COMM":"host"}'
cd /root/q4lab || exit 2
exec python3 -u q4_bench.py "$@"