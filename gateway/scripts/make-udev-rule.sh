#!/bin/bash
# Usage: sudo make-udev-rule.sh /dev/ttyACM0 t3-gw1 [--by-serial]
# Writes /etc/udev/rules.d/99-meshtastic-<name>.rules pinned to the USB port,
# or with --by-serial to the board serial (follows the board to any port).
set -euo pipefail
dev=${1:?tty device, e.g. /dev/ttyUSB0}; name=${2:?symlink name, e.g. t3-gw1}
props=$(udevadm info -q property -n "$dev")
get() { echo "$props" | sed -n "s/^$1=//p"; }
vid=$(get ID_VENDOR_ID); pid=$(get ID_MODEL_ID); path=$(get ID_PATH); ser=$(get ID_SERIAL_SHORT)
echo "vendor:product=$vid:$pid  serial=${ser:-none}  path=$path"
by=${3:-}
if [ "$by" = --by-serial ]; then
  [ -n "$ser" ] || { echo "no ID_SERIAL_SHORT for $dev"; exit 1; }
  match="ENV{ID_SERIAL_SHORT}==\"$ser\""
else
  match="ENV{ID_PATH}==\"$path\""
fi
[ -n "$path" ] || { echo "no ID_PATH for $dev"; exit 1; }
out=/etc/udev/rules.d/99-meshtastic-$name.rules
cat > "$out" <<RULE
SUBSYSTEM=="tty", ENV{ID_VENDOR_ID}=="$vid", ENV{ID_MODEL_ID}=="$pid", $match, SYMLINK+="$name", GROUP="dialout", MODE="0660", ENV{ID_MM_DEVICE_IGNORE}="1"
RULE
udevadm control --reload
udevadm trigger --subsystem-match=tty
sleep 1; ls -l "/dev/$name"
echo "Wrote $out. Without --by-serial the name follows the physical port: replug into the same port."
