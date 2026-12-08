D=/root/strata-research-20261208; cd $D
date +%T; wc -l c4-host-sampler.out
python3 c4-analyze.py C5 2>&1 | tee c4-analysis-C5.txt | cut -c1-175
echo "== PCIe history per instance (us -> frac) and pool state"
for t in BASE MTP2 BASE2 AUX PREF BASE3 BASE4 MTP2B; do echo "$t: $(grep -a 'the CPU pool takes' c4-log-C5-$t.txt 2>/dev/null | sed -E 's/.*takes ([0-9]+) us per missed expert \(([0-9.]+) GB\/s.*pcie_frac ([0-9.]+) \(was ([0-9.]+).*/\1us\/\2GB\/s>f\3(was \4)/' | tr '\n' ' ')"; done
