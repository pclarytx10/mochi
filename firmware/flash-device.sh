#!/usr/bin/env bash
# Flashes one device with its own access key and Wi-Fi networks. It asks for extra
# networks after adding the default from wifi-default.txt.
# Usage: ./flash-device.sh <name> [--no-default] [--no-prompt]
# BUILD=<firmware source>/build says where the built files are.
# Set PORT=/dev/cu.usbmodemXXX if more than one board is plugged in.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
name=${1:?usage: flash-device.sh <name> [--no-default] [--no-prompt]}
shift
[[ $name =~ ^[A-Za-z0-9_-]+$ ]] || { echo "name: letters, numbers, - and _ only" >&2; exit 1; }
build=${BUILD:?set BUILD to the firmware build folder}
port=${PORT:-$(ls /dev/cu.usbmodem* /dev/ttyACM* 2>/dev/null | head -1)}
esptool=${ESPTOOL:-$(command -v esptool || command -v esptool.py)}
private="$here/../private"   # not committed
mkdir -p "$private"
umask 077
keys="$private/device-keys.tsv"   # name, MAC, key: keep this file private
touch "$keys"
mac=$("$esptool" --port "$port" --no-stub read-mac | awk '/^MAC:/ {print $2; exit}')
[[ -n $mac ]] || { echo "could not read the device's MAC" >&2; exit 1; }
key=$(awk -v m="$mac" '$2 == m {print $3}' "$keys")
if [[ -z $key ]]; then
  key=$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')
  printf '%s %s %s\n' "$name" "$mac" "$key" >> "$keys"
fi
image=$(mktemp)
trap 'rm -f "$image"' EXIT
DEVICE_KEY="$key" python3 "$here/make-image.py" "$image" --defaults "$private/wifi-default.txt" "$@"
# 8MB for the e-paper board, 16MB for the RLCD board: taken from the build.
size=$(grep -o -- '--flash-size [0-9]*MB' "$build/flash_args" | awk '{print $2}')
"$esptool" --port "$port" --no-stub write-flash --flash-mode dio --flash-freq 80m --flash-size "${size:?no flash size in $build/flash_args}" \
  0x0 "$build/bootloader/bootloader.bin" 0x8000 "$build/partition_table/partition-table.bin" \
  0xd000 "$build/ota_data_initial.bin" 0x10000 "$image" \
  0x20000 "$build/xiaozhi.bin" 0x3c0000 "$build/generated_assets.bin"
echo "Flashed '$name' ($mac). Its key is in $keys."
