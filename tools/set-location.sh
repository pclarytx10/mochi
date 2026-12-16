#!/usr/bin/env bash
# Sets the home city the weather tool uses for one device. Takes effect at once.
# Usage: ./set-location.sh                      list devices and cities
#        ./set-location.sh <name> "City, ST"    set a device's city
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
keys="$here/../private/device-keys.tsv"
: "${MOCHI_SSH:?set MOCHI_SSH to the server host}"   # MOCHI_IN: optional, e.g. "lxc exec my-container --"
name=${1:-} city=${2:-} mac=""
if [[ -n $name ]]; then
  [[ -n $city ]] || { echo 'usage: set-location.sh <name> "City, ST"' >&2; exit 1; }
  mac=$(awk -v n="$name" '$1 == n {print $2; exit}' "$keys")
  [[ -n $mac ]] || { echo "no device called '$name' in device-keys.tsv" >&2; exit 1; }
fi
payload=$(python3 -c 'import base64,json,sys; print(base64.b64encode(json.dumps(sys.argv[1:4]).encode()).decode())' "$name" "$mac" "$city")
ssh "$MOCHI_SSH" "${MOCHI_IN:-} docker exec -i -w /opt/xiaozhi-esp32-server xiaozhi-esp32-server python - $payload" <<'PY'
import asyncio, base64, json, os, sys, yaml
from plugins_func.functions.local_weather import DEVICES_FILE, find_city

name, mac, city = json.loads(base64.b64decode(sys.argv[1]))
data = {}
if os.path.exists(DEVICES_FILE):
    data = yaml.safe_load(open(DEVICES_FILE, encoding="utf-8")) or {}
devices = data.get("devices") or {}
if name:
    found = asyncio.run(find_city(city))
    if not found:
        sys.exit(f"No US city called '{city}' was found; nothing changed.")
    devices[mac] = {"name": name, "city": found[2]}
    with open(DEVICES_FILE + ".new", "w", encoding="utf-8") as handle:
        yaml.safe_dump({"devices": devices}, handle, allow_unicode=True)
    os.replace(DEVICES_FILE + ".new", DEVICES_FILE)
    print(f"{name}: weather now uses {found[2]}.")
else:
    for mac, entry in devices.items():
        print(f"{entry.get('name')}\t{mac}\t{entry.get('city')}")
    if not devices:
        print("No locations set yet.")
PY
