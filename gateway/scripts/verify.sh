#!/bin/bash
# Quick health check; run on the mini PC (no sudo needed).
ok() { printf '  ok   %s\n' "$1"; }; bad() { printf '  FAIL %s\n' "$1"; rc=1; }; rc=0
for u in temporal-dev mesh-workflow-worker mesh-radio-bridge mesh-coordinator-board; do
  systemctl is-active --quiet $u && ok "$u active" || bad "$u not active"
  systemctl is-enabled --quiet $u && ok "$u enabled" || bad "$u not enabled"
done
[ -e /dev/t3-gw1 ] && ok "/dev/t3-gw1 -> $(readlink -f /dev/t3-gw1)" || bad "/dev/t3-gw1 missing"
temporal operator cluster health --address 127.0.0.1:7233 >/dev/null 2>&1 && ok "frontend healthy" || bad "frontend unhealthy"
curl -fs -o /dev/null http://127.0.0.1:8233/ && ok "web UI on :8233" || bad "web UI down"
ls -l /var/lib/temporal/dev.db 2>/dev/null && ok "db file present" || bad "db file missing"
exit $rc
