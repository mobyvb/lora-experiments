#!/bin/bash
# Run once on the mini PC while online: sudo ./setup.sh   (from gateway/)
# Run from a checkout of the repo (it installs workflows/ and coordinator-board/).
# Restarts the mesh-* services so new code is picked up. Idempotent. Does not create the udev rule (needs the T3 plugged in:
# see make-udev-rule.sh).
set -euo pipefail
TEMPORAL_VERSION=${TEMPORAL_VERSION:-1.10.2}
here=$(cd "$(dirname "$0")/.." && pwd)
repo=$(cd "$here/.." && pwd)

apt-get update
apt-get install -y python3-venv python3-pip avahi-daemon ufw curl ca-certificates
# brltty claims CP210x/CH34x serial chips; ModemManager probes them.
apt-get remove -y brltty || true
systemctl disable --now ModemManager 2>/dev/null || true

id mesh &>/dev/null || useradd --system --create-home --home-dir /opt/mesh --shell /usr/sbin/nologin -G dialout mesh
install -d -o mesh -g mesh /opt/mesh/bin /opt/mesh/wheelhouse
install -d /etc/mesh

if ! /usr/local/bin/temporal --version 2>/dev/null | grep -q "$TEMPORAL_VERSION"; then
  tmp=$(mktemp -d)
  curl -fsSL "https://github.com/temporalio/cli/releases/download/v${TEMPORAL_VERSION}/temporal_cli_${TEMPORAL_VERSION}_linux_amd64.tar.gz" | tar -xz -C "$tmp"
  install -m 0755 "$tmp/temporal" /usr/local/bin/temporal
  rm -rf "$tmp"
fi

# Python env: build wheels (with dependencies) into the wheelhouse, then
# install from it, so the box can be rebuilt offline. Re-run to pick up code.
[ -x /opt/mesh/venv/bin/python ] || sudo -u mesh python3 -m venv /opt/mesh/venv
# Build from a private copy so setuptools can write build/ without touching the checkout.
src=$(mktemp -d); cp -r "$repo/workflows" "$repo/bridge" "$repo/coordinator-board" "$src/"; chown -R mesh:mesh "$src"
pipw() { sudo -u mesh /opt/mesh/venv/bin/pip wheel -q -w /opt/mesh/wheelhouse --find-links /opt/mesh/wheelhouse "$@"; }
pipw "$src/workflows"   # meshbridge depends on meshflows, so build it first
pipw "$src/bridge" "$src/coordinator-board"
rm -rf "$src"
pipi() { sudo -u mesh /opt/mesh/venv/bin/pip install -q --no-index --find-links /opt/mesh/wheelhouse "$@"; }
pipi --upgrade meshflows meshbridge coordinator-board   # third-party dependencies
# Same version number every build, so pip would skip these without a forced reinstall.
pipi --force-reinstall --no-deps meshflows meshbridge coordinator-board

# Launchers: radio-bridge, workflow-worker (below) and the coordinator board; roster/state live under /opt/mesh.
rm -rf /opt/mesh/coordinator-board
cp -r "$repo/coordinator-board" /opt/mesh/coordinator-board
chown -R mesh:mesh /opt/mesh/coordinator-board
install -m 0755 -o mesh -g mesh "$repo/coordinator-board/bin/coordinator-board" /opt/mesh/bin/coordinator-board

# Demo roster (two Cardputers); edit it for your own nodes. A roster in the old column format is kept as .bak.
if [ -f /opt/mesh/roster.csv ] && ! head -1 /opt/mesh/roster.csv | grep -q '^node,role,'; then
  mv /opt/mesh/roster.csv /opt/mesh/roster.csv.bak
fi
[ -f /opt/mesh/roster.csv ] || install -m 0644 -o mesh -g mesh "$here/config/demo-roster.csv" /opt/mesh/roster.csv

[ -f /etc/mesh/mesh.env ] || install -m 0644 "$here/config/mesh.env" /etc/mesh/mesh.env
install -m 0755 -o mesh -g mesh "$repo/bridge/bin/radio-bridge" "$repo/workflows/bin/workflow-worker" /opt/mesh/bin/
install -m 0644 "$here"/config/*.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable temporal-dev.service mesh-workflow-worker.service mesh-radio-bridge.service mesh-coordinator-board.service
systemctl restart temporal-dev.service mesh-workflow-worker.service mesh-radio-bridge.service mesh-coordinator-board.service || true
"$here/scripts/search-attributes.sh" || true

cat <<MSG
Done. Next: sudo ufw allow from <LAN CIDR> to any port 22,7233,8080,8233 proto tcp && sudo ufw enable
Then plug in the T3 and run scripts/make-udev-rule.sh /dev/ttyUSB0 t3-gw1  (or ttyACM0)
MSG
