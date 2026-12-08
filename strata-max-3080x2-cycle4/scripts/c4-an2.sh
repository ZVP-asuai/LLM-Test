D=/root/strata-research-20261208; cd $D
date +%T; wc -l < c4-host-sampler.out
python3 c4-analyze.py C5 C6 C7 > c4-analysis.txt 2>&1
sed -n '/^C6-/,$p' c4-analysis.txt | cut -c1-175
echo "== C77 / PIN2 PCIe + placement"
for t in C6-PIN C6-BASE5 C6-C77 C7-PIN2; do echo "$t: $(grep -a 'the CPU pool takes' c4-log-$t.txt 2>/dev/null | sed -E 's/.*takes ([0-9]+) us per missed expert \(([0-9.]+) GB\/s.*pcie_frac ([0-9.]+) \(was ([0-9.]+).*/\1us\/\2GB\/s>f\3(was \4)/' | tr '\n' ' ') | $(grep -a 'pool workers on logical' c4-log-$t.txt | sed -E 's/.*processors ([0-9,]+), the host thread on ([0-9]+).*/workers \1 host \2/' | head -n 1)"; done
echo "== C77 version lines"; grep -aiE "strata\].*00:5[345].*(version|engine started)|control|BUNDLE" server-c2-C6.log | cut -c1-260 | head -n 5
