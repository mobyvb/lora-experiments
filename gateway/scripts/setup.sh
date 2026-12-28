#!/bin/bash
# Run once on the mini PC while online: sudo ./setup.sh   (from gateway/)
# Idempotent. Does not create the udev rule (needs the T3 plugged in:
# see make-udev-rule.sh).
set -euo pipefail
TEMPORAL_VERSION=${TEMPORAL_VERSION:-1.10.2}
here=$(cd "$(dirname "$0")/.." && pwd)

apt-get update
apt-get install -y python3-venv python3-pip avahi-daemon ufw curl ca-certificates
# brltty claims CP210x serial chips; ModemManager probes them.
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

[ -f /etc/mesh/mesh.env ] || install -m 0644 "$here/config/mesh.env" /etc/mesh/mesh.env
for s in radio-bridge workflow-worker coordinator-board; do
  [ -e /opt/mesh/bin/$s ] || install -m 0755 -o mesh -g mesh "$here/config/stub-service.sh" /opt/mesh/bin/$s
done
install -m 0644 "$here"/config/*.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now temporal-dev.service mesh-workflow-worker.service mesh-radio-bridge.service mesh-coordinator-board.service

cat <<MSG
Done. Next: sudo ufw allow from <LAN CIDR> to any port 22,7233,8080,8233 proto tcp && sudo ufw enable
Then plug in the T3 and run scripts/make-udev-rule.sh /dev/ttyUSB0 t3-gw1
MSG
