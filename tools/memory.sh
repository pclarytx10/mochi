#!/bin/sh
# Show or erase what Mochi remembers for a device.  Usage: ./memory.sh <name> [clear]
set -eu
keys="$(dirname "$0")/../private/device-keys.tsv"
# MOCHI_SSH: ssh name of the server host. MOCHI_IN: optional prefix to enter a VM or container, e.g. "lxc exec my-container --".
: "${MOCHI_SSH:?set MOCHI_SSH to the server host}"
name="${1:?usage: memory.sh <name> [clear]}"
mac=$(awk -v n="$name" '$1 == n { print $2 }' "$keys")
[ -n "$mac" ] || { echo "No device called '$name' in device-keys.tsv" >&2; exit 1; }
dir="${MOCHI_DIR:-/opt/xiaozhi}/data/memory/$(printf '%s' "$mac" | tr 'A-F:' 'a-f-')"
if [ "${2:-}" = clear ]; then
  ssh "$MOCHI_SSH" "${MOCHI_IN:-} rm -rf '$dir'"
  echo "Erased the memory for $name."
else
  ssh "$MOCHI_SSH" "${MOCHI_IN:-} sh -c 'for f in USER.md MEMORY.md; do echo \"--- \$f\"; cat \"$dir/\$f\" 2>/dev/null || echo \"(nothing yet)\"; echo; done'"
fi
