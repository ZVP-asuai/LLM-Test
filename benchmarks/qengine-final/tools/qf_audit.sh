#!/bin/bash
# qf_audit.sh — CT128-QE-AUDIT Этап I: паспорт исходного состояния (только чтение).
set -u
echo "QE-AUDIT-START $(date '+%F %T')"
echo "== 1. процессы (потребители GPU / серии)"
ps -eo pid,etime,pcpu,pmem,cmd --sort=start_time | grep -E 'app[.]py|lc-runner|chain[0-9]|qf_|llama-server' | grep -v grep
echo "== 2. статусы цепочек (tail + число EXIT=0)"
for f in /root/qefinal/logs-chain1.log /root/qefinal/logs-chain1b.log /root/qefinal/logs-chain2.log /root/qefinal/logs-chain2b.log; do
  echo "--- $f"; tail -3 "$f" 2>/dev/null; echo "exit0_count=$(grep -c '_EXIT=0' "$f" 2>/dev/null || echo 0)"
done
echo "== 3. слушающие порты 8081/8085"
ss -ltnp 2>/dev/null | grep -E ':8081|:8085' || echo "(none)"
echo "== 4. завершённые прогоны (строки raw / ok)"
for d in /root/qefinal/results-ladder-*K/* /root/qefinal/results-opt-*K/*; do
  [ -f "$d/raw.jsonl" ] || continue
  n=$(wc -l < "$d/raw.jsonl"); ok=$(grep -c '"status": "ok"' "$d/raw.jsonl" 2>/dev/null || echo 0)
  sc=$([ -f "$d/scores.json" ] && echo yes || echo no)
  echo "$d raw=$n ok=$ok scores=$sc"
done
ls -la /root/qefinal/verify.json /root/qefinal/probe-warm*.json /root/qefinal/qf-summary.json 2>/dev/null
echo "== 5. GPU (имя/драйвер/лимит)"
nvidia-smi --query-gpu=name,driver_version,memory.total,temperature.gpu,power.draw,power.limit --format=csv,noheader
nvidia-smi --query-compute-apps=pid,used_memory --format=csv,noheader
echo "== 6. версии тулчейна"
python3 --version; gcc --version | head -1
(which nvcc >/dev/null 2>&1 && nvcc --version | tail -1) || echo "nvcc: N/A"
head -1 /proc/driver/nvidia/version
echo "== 7. QEngine 1.7.3 (каталог, версия, git)"
QE=/root/models-dl/QEngine
cat "$QE/VERSION" 2>/dev/null || echo "(no VERSION file)"
git -C "$QE" rev-parse HEAD 2>/dev/null || echo "(not a git repo)"
git -C "$QE" status --porcelain 2>/dev/null | head -15
echo "-- версия из свежего server.log:"
SRV=$(ls -t /root/qefinal/results-*/*/server.log 2>/dev/null | head -1)
echo "server.log=$SRV"
[ -n "$SRV" ] && grep -m10 -iE 'qengine.*version|version.*qengine|1\.7\.[0-9]' "$SRV" || true
echo "== 8. модель A-KF: файлы, размер, sha256"
ls -la /root/models-dl/qengine-akf/
du -sh /root/models-dl/qengine-akf/
for f in /root/models-dl/qengine-akf/*; do
  [ -f "$f" ] && sha256sum "$f"
done
echo "== 9. DFlash2 drafter"
find /root/models-dl -maxdepth 2 -iname '*dflash*' ! -path '*/qengine-akf/*' 2>/dev/null | head -6
SRVE=$(ls -t /root/qefinal/results-*/*/server.log 2>/dev/null | head -1)
[ -n "$SRVE" ] && grep -m3 -iE 'drafter|dflash' "$SRVE" || true
echo "== 10. сохранение исходных настроек"
BK=/root/qefinal/audit-backup-20261207; mkdir -p "$BK"
cp -a /root/qefinal/engines.json /root/qefinal/tasks-final.json "$BK/" 2>/dev/null
cp -a /root/qefinal/tools "$BK/tools" 2>/dev/null
ls "$BK" | head
echo "QE-AUDIT-DONE $(date '+%F %T')"
