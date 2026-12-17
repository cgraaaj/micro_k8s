#!/usr/bin/env python3
"""Read-only OPNsense state dump (home + remote peers, routes, NAT)."""
import json, os, re, ssl, sys, urllib.parse, urllib.request, http.cookiejar

def make_opener(https=False):
    cj = http.cookiejar.CookieJar()
    handlers = [urllib.request.HTTPCookieProcessor(cj)]
    if https:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        handlers.insert(0, urllib.request.HTTPSHandler(context=ctx))
    return urllib.request.build_opener(*handlers), cj

def login(base, user, password, https=False, ui_path="/ui/firewall/filter"):
    op, _ = make_opener(https)
    html = op.open(base + "/", timeout=60).read().decode(errors="replace")
    m = re.search(r'name="([^"]+)" value="([^"]+)"[^>]*autocomplete="new-password"', html)
    if not m:
        m = re.search(r'name="([^"]+)"\s+value="([^"]+)"', html)
    body = urllib.parse.urlencode({
        m.group(1): m.group(2), "usernamefld": user, "passwordfld": password, "login": "1",
    }).encode()
    op.open(urllib.request.Request(
        base + "/index.php", data=body,
        headers={"Referer": base + "/", "Content-Type": "application/x-www-form-urlencoded"},
    ), timeout=60)
    page = op.open(base + ui_path, timeout=60).read().decode(errors="replace")
    csrf = re.search(r'X-CSRFToken", "([^"]+)"', page)
    if not csrf:
        page = op.open(base + "/ui/wireguard/general", timeout=60).read().decode(errors="replace")
        csrf = re.search(r'X-CSRFToken", "([^"]+)"', page)
    return op, csrf.group(1)

def api(op, base, csrf, method, path, payload=None, referer="/ui/firewall/filter"):
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(
        base + path, data=data, method=method,
        headers={"X-CSRFToken": csrf, "Content-Type": "application/json", "Referer": base + referer},
    )
    out = op.open(req, timeout=90).read().decode(errors="replace")
    if out.lstrip().startswith("<!"):
        return {"_error": "html", "_preview": out[:200]}
    return json.loads(out or "{}")

def dump(label, base, user, password, https=False):
    print(f"\n{'='*60}\n{label} ({base})\n{'='*60}")
    try:
        op, csrf = login(base, user, password, https)
    except Exception as e:
        print(f"LOGIN_FAIL: {e}")
        return
  # WG
    for path in (
        "/api/wireguard/server/searchServer",
        "/api/wireguard/client/searchClient",
        "/api/wireguard/service/show",
    ):
        try:
            r = api(op, base, csrf, "GET", path, referer="/ui/wireguard/general")
            print(f"\n--- {path} ---")
            if "rows" in r:
                for row in r.get("rows", []):
                    print(json.dumps({k: row.get(k) for k in (
                        "uuid", "name", "enabled", "tunneladdress", "port", "pubkey",
                        "tunneladdress", "serveraddress", "serverport", "keepalive",
                    ) if row.get(k)}, indent=2))
            else:
                print(json.dumps(r, indent=2)[:3000])
        except Exception as e:
            print(f"ERR {path}: {e}")

    # Gateways
    try:
        r = api(op, base, csrf, "GET", "/api/routes/gateway/searchItem")
        print("\n--- gateways ---")
        for row in r.get("rows", []):
            print(json.dumps({k: row.get(k) for k in (
                "uuid", "name", "interface", "gateway", "ipprotocol", "disabled", "far",
            ) if row.get(k) is not None}, indent=2))
    except Exception as e:
        print(f"ERR gateways: {e}")

    # Static routes
    try:
        r = api(op, base, csrf, "GET", "/api/routes/route/searchItem")
        print("\n--- static routes ---")
        for row in r.get("rows", []):
            if any(x in str(row.get("network", "")) for x in ("10.19.94", "10.67.13", "10.100.100")):
                print(json.dumps({k: row.get(k) for k in (
                    "uuid", "network", "gateway", "descr", "disabled",
                ) if row.get(k) is not None}, indent=2))
    except Exception as e:
        print(f"ERR routes: {e}")

    # NAT outbound
    try:
        r = api(op, base, csrf, "GET", "/api/firewall/source_nat/searchRule")
        print("\n--- outbound NAT (filtered) ---")
        for row in r.get("rows", []):
            s = json.dumps(row)
            if any(x in s for x in ("192.168.0.210", "10.100.100.4", "WireGuard", "K3sWG", "wg")):
                print(json.dumps({k: row.get(k) for k in (
                    "uuid", "interface", "source_net", "destination_net",
                    "target", "descr", "enabled",
                ) if row.get(k) is not None}, indent=2))
    except Exception as e:
        print(f"ERR nat: {e}")

    # Firewall rules
    try:
        r = api(op, base, csrf, "POST", "/api/firewall/filter/searchRule", {})
        print("\n--- firewall rules (K3sWG / OOB / Phase) ---")
        for row in r.get("rows", []):
            d = str(row.get("descr") or row.get("description") or "")
            iface = str(row.get("interface") or row.get("categories") or "")
            if any(x in d.lower() + iface.lower() for x in ("k3swg", "oob", "phase", "wg allow", "enigma", "10.19.94")):
                print(json.dumps({k: row.get(k) for k in (
                    "uuid", "interface", "descr", "description", "enabled",
                    "source_net", "destination_net", "protocol",
                ) if row.get(k) is not None}, indent=2))
        print(f"total_fw_rules={len(r.get('rows', []))}")
    except Exception as e:
        print(f"ERR fw: {e}")

    # Interfaces
    try:
        r = api(op, base, csrf, "GET", "/api/core/interfaces/searchItem")
        print("\n--- interfaces (wg/opt) ---")
        for row in r.get("rows", []):
            if any(x in str(row.get("device", "")) + str(row.get("descr", "")).lower() for x in ("wg", "k3s")):
                print(json.dumps({k: row.get(k) for k in (
                    "uuid", "device", "descr", "enabled", "if", "ipaddr",
                ) if row.get(k) is not None}, indent=2))
    except Exception as e:
        print(f"ERR ifaces: {e}")

def main():
    root = os.path.dirname(os.path.abspath(__file__))
    env = {}
    with open(os.path.join(root, ".env")) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k] = v.strip().strip('"').strip("'")
    dump("HOME", env["HOME_OPNSENSE_URL"].rstrip("/"),
         env.get("HOME_OPNSENSE_USER", "root"), env["HOME_OPNSENSE_PASSWORD"], https=True)
    dump("REMOTE", env["REMOTE_OPNSENSE_URL"].rstrip("/"),
         env.get("REMOTE_OPNSENSE_USER", "root"), env["REMOTE_OPNSENSE_PASSWORD"], https=False)

if __name__ == "__main__":
    main()
