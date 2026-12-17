#!/usr/bin/env python3
"""Option A Phase 1: remote FW rules + home peer overlap fix."""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from opnsense_api import apply_filter, login, api, wg_reconfigure

def load_env():
    env = {}
    with open(ROOT / ".env") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k] = v.strip().strip('"').strip("'")
    return env


def flat_rule(iface="opt1", protocol="any", source_net="any", destination_net="any", descr=""):
    return {
        "enabled": "1",
        "action": "pass",
        "quick": "1",
        "interface": iface,
        "direction": "in",
        "ipprotocol": "inet",
        "protocol": protocol,
        "source_net": source_net,
        "destination_net": destination_net,
        "descr": descr,
    }


def apply_remote_fw(env):
    base = env["REMOTE_OPNSENSE_URL"].rstrip("/")
    op, csrf = login(base, env.get("REMOTE_OPNSENSE_USER", "root"), env["REMOTE_OPNSENSE_PASSWORD"], https=False)

    rows = api(op, base, csrf, "POST", "/api/firewall/filter/searchRule", {}).get("rows", [])
    existing = {str(r.get("descr") or r.get("description") or "") for r in rows}
    print(f"remote existing rules: {len(rows)}")

    rules = [
        flat_rule(protocol="ICMP", destination_net="(self)", descr="WG allow ICMP to This Firewall"),
        flat_rule(protocol="ICMP", source_net="k3s_wg_net", destination_net="10.19.94.0/24", descr="OptionA allow ICMP K3sWG to home LAN"),
        flat_rule(source_net="k3s_vip4", destination_net="10.19.94.0/24", descr="OptionA allow VIP4 to home LAN"),
        flat_rule(source_net="enigma_lan", destination_net="10.19.94.0/24", descr="OptionA allow enigma LAN to home via WG"),
    ]

    for rule in rules:
        descr = rule.get("descr", "")
        if descr in existing:
            print(f"skip existing: {descr}")
            continue
        r = api(op, base, csrf, "POST", "/api/firewall/filter/addRule", {"rule": rule})
        print("addRule:", descr, r)

    apply_filter(op, base, csrf)
    print("remote filter applied")
    return op, csrf, base


def fix_home_peers(env):
    base = env["HOME_OPNSENSE_URL"].rstrip("/")
    op, csrf = login(base, env.get("HOME_OPNSENSE_USER", "root"), env["HOME_OPNSENSE_PASSWORD"], https=True)

    # Get peer UUIDs
    clients = api(op, base, csrf, "GET", "/api/wireguard/client/searchClient", referer="/ui/wireguard/general").get("rows", [])
    pve_uuid = "b8c6475d-5260-4b04-b15e-a1d23d9527ff"
    fe_uuid = "1f0a14df-224e-490b-a3b0-c4912548eab1"

    for row in clients:
        name = row.get("name")
        uuid = row.get("uuid")
        if name == "venky-k3s":
            pve_uuid = uuid
        elif name == "venky-fe-k3s":
            fe_uuid = uuid

    K3S_SRV = "672ce70f-eb3e-4c9b-987d-9a93a8827512"

    def set_peer(uuid, tunnel, label):
        c = api(op, base, csrf, "GET", f"/api/wireguard/client/getClient/{uuid}", referer="/ui/wireguard/general")["client"]
        payload = {
            "enabled": "1",
            "name": c["name"],
            "pubkey": c["pubkey"],
            "psk": c.get("psk", ""),
            "tunneladdress": tunnel,
            "keepalive": c.get("keepalive", "25"),
            "servers": K3S_SRV,
        }
        r = api(op, base, csrf, "POST", f"/api/wireguard/client/setClient/{uuid}", {"client": payload}, referer="/ui/wireguard/general")
        print(f"set {label}:", r)

    set_peer(pve_uuid, "10.100.100.3/32", "venky-k3s")
    set_peer(fe_uuid, "10.100.100.2/32,10.100.100.4/32", "venky-fe-k3s")

    api(op, base, csrf, "POST", "/api/wireguard/service/reconfigure", {}, referer="/ui/wireguard/general")
    api(op, base, csrf, "POST", "/api/wireguard/service/restart", {}, referer="/ui/wireguard/general")
    print("home WG reconfigured")


def main():
    env = load_env()
    apply_remote_fw(env)
    fix_home_peers(env)


if __name__ == "__main__":
    main()
