#!/bin/bash
# Restart the radio bridge, workflow worker and coordinator board, then show
# their state. Add --all to restart the Temporal dev server too.
set -euo pipefail
units=(mesh-workflow-worker mesh-radio-bridge mesh-coordinator-board)
if [ "${1:-}" = --all ]; then
  sudo systemctl restart temporal-dev || true
  sleep 3
  "$(dirname "$0")/search-attributes.sh" || true
  units=(temporal-dev "${units[@]}")
fi
sudo systemctl restart "${units[@]}" || true
sleep 2
systemctl is-active "${units[@]}" | paste -d' ' <(printf '%s\n' "${units[@]}") -
