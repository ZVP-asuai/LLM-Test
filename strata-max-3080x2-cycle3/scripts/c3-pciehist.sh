# c3-pciehist.sh — все строки "PCIe share" за вечер (пул мкс/GB/s и пропускная способность линка) по экземплярам
LOG=/var/lib/strata-data/strata-restored-20261208/server.log
grep -n "the CPU pool takes" $LOG | sed -E 's/strata serve: PCIe share: the CPU pool takes //; s/ per missed expert \(/ us (/; s/ of expert bytes\), the link /) link /; s/ GB\/s -> pcie_frac / GB\/s frac /' | cut -c1-120
echo "=engine version marker lines"; grep -c "" $LOG; grep -E "Strata [0-9.]+|engine .*version|strata-engine-0.1.73" /var/lib/strata-research-20261208/server-c2-C3.log 2>/dev/null | head -n 3; grep -E "Strata [0-9.]+|engine .*version" /root/strata-research-20261208/server-c2-C3.log | cut -c1-200 | head -n 4
echo "=server-c2-C3.log (52 lines, cut)"; cut -c1-210 /root/strata-research-20261208/server-c2-C3.log | grep -v "^$" | head -n 52
