#!/usr/bin/env python3
"""Add remote LAN + inbound k3s rules (Option A). Run after option_a_phase1.py if needed."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from opnsense_api import apply_filter, login, api  # noqa: E402


def load_env():
    env = {}
    with open(ROOT / ".env") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k] = v.strip().strip('"').strip("'")
    return env


def flat_rule(iface="opt1", protocol="any", source_net="any", destination_net="any", descr="", destination_port=""):
    r = {
        "enabled": "1", "action": "pass", "quick": "1",
        "interface": iface, "direction": "in", "ipprotocol": "inet",
        "protocol": protocol, "source_net": source_net, "destination_net": destination_net,
        "descr": descr,
    }
    if destination_port:
        r["destination_port"] = destination_port
    return r


def main():
    env = load_env()
    base = env["REMOTE_OPNSENSE_URL"].rstrip("/")
    op, csrf = login(base, env.get("REMOTE_OPNSENSE_USER", "root"), env["REMOTE_OPNSENSE_PASSWORD"], https=False)
    rules = [
        flat_rule(iface="lan", source_net="enigma_lan", destination_net="10.19.94.0/24", descr="OptionA LAN enigma to home"),
        flat_rule(iface="lan", source_net="enigma_lan", destination_net="10.67.13.0/24", descr="OptionA LAN enigma to office"),
    ]
    for port, proto in [(6443, "TCP"), (2379, "TCP"), (2380, "TCP"), (10250, "TCP"), (8472, "UDP")]:
        rules.append(flat_rule(
            iface="lan", source_net="10.19.94.0/24", destination_net="enigma_lan",
            destination_port=str(port), protocol=proto, descr=f"OptionA LAN to enigma {port}",
        ))
    for rule in rules:
        res = api(op, base, csrf, "POST", "/api/firewall/filter/addRule", {"rule": rule})
        print(rule["descr"], res.get("result"))
    apply_filter(op, base, csrf)


if __name__ == "__main__":
    main()
