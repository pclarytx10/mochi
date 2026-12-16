#!/usr/bin/env python3
"""Builds a device's 4 KB provisioning image: its key, then its Wi-Fi networks."""
import argparse, getpass, os, sys

parser = argparse.ArgumentParser()
parser.add_argument("output")
parser.add_argument("--defaults", help="file of 'ssid<TAB>password' lines")
parser.add_argument("--no-default", action="store_true", help="leave out the default networks")
parser.add_argument("--no-prompt", action="store_true", help="do not ask for more networks")
args = parser.parse_args()

def check(ssid, password):
    if not 1 <= len(ssid.encode()) <= 32 or "\t" in ssid:
        return "network name must be 1 to 32 characters"
    if password and not 8 <= len(password.encode()) <= 63:
        return "password must be 8 to 63 characters (or empty for an open network)"
    if "\t" in password or "\n" in password or "\0" in password:
        return "password has a character that cannot be stored"

networks = {}
if args.defaults and not args.no_default and os.path.exists(args.defaults):
    for line in open(args.defaults, encoding="utf-8"):
        line = line.rstrip("\n")
        if line:
            ssid, _, password = line.partition("\t")
            if problem := check(ssid, password):
                sys.exit(f"{args.defaults}: {problem}")
            networks[ssid] = password
    print("Default network(s):", ", ".join(networks) or "none")

while not args.no_prompt and len(networks) < 10:
    ssid = input("Add a network (name, or Enter to finish): ")
    if not ssid:
        break
    password = getpass.getpass(f"Password for {ssid}: ")
    if problem := check(ssid, password):
        print(" ", problem)
        continue
    networks[ssid] = password

lines = [os.environ["DEVICE_KEY"]] + [f"{s}\t{p}" for s, p in networks.items()]
data = ("\n".join(lines)).encode() + b"\0"
if len(data) > 4096:
    sys.exit("too much data for the provisioning area")
with open(args.output, "wb") as out:
    out.write(data.ljust(4096, b"\0"))
print(f"{len(networks)} network(s) will be written to the device.")
