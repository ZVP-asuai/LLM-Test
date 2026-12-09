echo "== NOW $(date +%T)"
echo "== refs to prod start"
grep -rIl -E "strata-restored|config-run\.json" /etc/systemd/system /etc/rc.local /etc/cron* /root/*.sh /root/*.service 2>/dev/null | head -20
ls -la /root/*.sh /root/*.service 2>/dev/null | awk '{print $5,$6,$7,$8,$9}' | head -20
echo "== enabled units"; systemctl list-unit-files 2>/dev/null | grep -E "enabled" | grep -iE "strata|llm|qwen" 
echo "== strata@.service"; systemctl cat 'strata@.service' 2>/dev/null | cut -c1-300
echo "== rc.local"; cat /etc/rc.local 2>/dev/null | head -20
echo "== crontab"; crontab -l 2>/dev/null | head; ls /etc/cron.d 2>/dev/null
echo "== profile.d"; grep -rIl "strata" /etc/profile.d /etc/bash.bashrc /root/.bashrc /root/.profile 2>/dev/null
echo "== cmdline of prod unit history"; journalctl --no-pager -o short-iso _COMM=systemd-run 2>/dev/null | tail -3 | cut -c1-300
echo "== progress"; grep -aE "^=== |^--- |^API_|^STAGEQ5" /root/strata-research-20261208/chain-C9.console | cut -c1-160; tail -n 2 /root/strata-research-20261208/c5-q-C9-PIN.console 2>/dev/null | cut -c1-330
