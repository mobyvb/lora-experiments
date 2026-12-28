#!/bin/bash
# Usage: sudo make-udev-rule.sh /dev/ttyUSB0 t3-gw1
# Writes /etc/udev/rules.d/99-meshtastic-<name>.rules pinned to the USB port.
set -euo pipefail
dev=${1:?tty device, e.g. /dev/ttyUSB0}; name=${2:?symlink name, e.g. t3-gw1}
props=$(udevadm info -q property -n "$dev")
get() { echo "$props" | sed -n "s/^$1=//p"; }
vid=$(get ID_VENDOR_ID); pid=$(get ID_MODEL_ID); path=$(get ID_PATH); ser=$(get ID_SERIAL_SHORT)
echo "vendor:product=$vid:$pid  serial=${ser:-none}  path=$path"
[ -n "$path" ] || { echo "no ID_PATH for $dev"; exit 1; }
out=/etc/udev/rules.d/99-meshtastic-$name.rules
cat > "$out" <<RULE
SUBSYSTEM=="tty", ENV{ID_VENDOR_ID}=="$vid", ENV{ID_MODEL_ID}=="$pid", ENV{ID_PATH}=="$path", SYMLINK+="$name", GROUP="dialout", MODE="0660", ENV{ID_MM_DEVICE_IGNORE}="1"
RULE
udevadm control --reload
udevadm trigger --subsystem-match=tty
sleep 1; ls -l "/dev/$name"
echo "Wrote $out. The name follows the physical port: replug into the same port."
