#!/usr/bin/env python3
"""Re-apply remote OPNsense outbound NAT fix (manual mode + LAN no-NAT for enigma)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from opnsense_api import login, api


def load_env():
    env = {}
    with open(ROOT / ".env") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k] = v.strip().strip('"').strip("'")
    return env


def main():
    env = load_env()
    base = env["REMOTE_OPNSENSE_URL"].rstrip("/")
    op, csrf = login(
        base, env.get("REMOTE_OPNSENSE_USER", "root"), env["REMOTE_OPNSENSE_PASSWORD"], https=False
    )
    rows = api(op, base, csrf, "GET", "/api/firewall/source_nat/searchRule", referer="/ui/firewall/nat/out").get(
        "rows", []
    )
    has_no_nat = any("no NAT home to enigma" in str(r.get("description", "")) for r in rows)
    if not has_no_nat:
        rule = {
            "enabled": "1",
            "nonat": "1",
            "sequence": "1",
            "interface": "lan",
            "ipprotocol": "inet",
            "protocol": "any",
            "source_net": "any",
            "destination_net": "192.168.0.210/32",
            "target": "lanip",
            "descr": "OptionA no NAT home to enigma on LAN",
        }
        res = api(
            op, base, csrf, "POST", "/api/firewall/source_nat/addRule", {"rule": rule}, referer="/ui/firewall/nat/out"
        )
        print("add no-NAT:", res)
    api(op, base, csrf, "POST", "/api/firewall/source_nat/set", {"snat": {"mode": "manual"}}, referer="/ui/firewall/nat/out")
    api(op, base, csrf, "POST", "/api/firewall/source_nat/apply", {}, referer="/ui/firewall/nat/out")
    print("remote outbound NAT: manual mode + no-NAT applied")


if __name__ == "__main__":
    main()
