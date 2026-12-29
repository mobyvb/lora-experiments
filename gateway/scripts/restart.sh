#!/bin/bash
# Restart the radio bridge, workflow worker and coordinator board, then show
# their state. Add --all to restart the Temporal dev server too.
set -euo pipefail
units=(mesh-workflow-worker mesh-radio-bridge mesh-coordinator-board)
[ "${1:-}" = --all ] && units=(temporal-dev "${units[@]}")
sudo systemctl restart "${units[@]}" || true
sleep 2
systemctl is-active "${units[@]}" | paste -d' ' <(printf '%s\n' "${units[@]}") -
