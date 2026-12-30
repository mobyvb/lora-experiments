#!/usr/bin/env bash
# Replace /opt/mesh/roster.csv with the repo's demo roster (old one kept as .bak) and restart the services.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
[ "$(id -u)" = 0 ] || exec sudo "$0" "$@"
[ -f /opt/mesh/roster.csv ] && cp /opt/mesh/roster.csv /opt/mesh/roster.csv.bak
install -m 0644 -o mesh -g mesh "$here/config/demo-roster.csv" /opt/mesh/roster.csv
echo "roster installed:"; cut -d, -f1,2,4 /opt/mesh/roster.csv
exec "$here/scripts/restart.sh"
