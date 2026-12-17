#!/usr/bin/env python3
"""
Phase 4 cutover — run on pve-dada (LAN to OPNsense).

  set -a; source /tmp/phase4-flip.env; set +a
  nohup python3 -u phase4_flip_pve.py >/tmp/phase4-flip.out 2>&1 &

Design (from failed flips):
  - Force login + HTML detection on every API call (never trust a bare CSRF)
  - Preflight API must succeed BEFORE wg-quick down
  - Disable static home routes before peer move (opt1 blackhole)
  - Enable K3sWGprod only after PVE K3sWG is down
  - Assign wg1 via if_add + add_x (not Save); enable opt + Apply changes
  - Only then move K3sWG_GW / re-enable static routes
  - Success requires: assigned iface + gateway move + recent handshake
    (handshake alone is NOT enough — that caused prior lockouts)
  - Auto-rollback: disable prod, restore test peer, wg-quick up K3sWG
"""
from __future__ import annotations

import http.cookiejar
import json
import os
import re
import subprocess
import sys
import time
import traceback
import urllib.parse
import urllib.request
from pathlib import Path

LOG = Path(os.environ.get("PHASE4_LOG", "/tmp/phase4-flip.log"))
STATUS = Path(os.environ.get("PHASE4_STATUS", "/tmp/phase4-flip.status"))
BASE = os.environ.get("REMOTE_OPNSENSE_LAN_URL", "http://192.168.0.254").rstrip("/")
BACKUP = "/root/wg-enigma-backup-20260812-021016"
GW_UUID = os.environ.get("REMOTE_K3SWG_GW_UUID", "18b6c42d-dba1-46d1-bd77-aacc2d1d6519")
ROUTE_HOME = os.environ.get("REMOTE_ROUTE_HOME_UUID", "7382ab8d-287c-4e0c-80a3-fc6a2e9a7e85")
ROUTE_OFF = os.environ.get("REMOTE_ROUTE_OFFICE_UUID", "410967ca-8870-4820-a2f9-1f315bc46f83")


def log(msg: str) -> None:
    line = time.strftime("%H:%M:%S") + " " + str(msg)
    print(line, flush=True)
    with LOG.open("a") as f:
        f.write(line + "\n")


def require_env(*keys: str) -> None:
    missing = [k for k in keys if not os.environ.get(k)]
    if missing:
        raise SystemExit("missing env: " + ", ".join(missing))


require_env(
    "REMOTE_OPNSENSE_PASSWORD",
    "REMOTE_WG_PROD_SERVER_UUID",
    "REMOTE_WG_SERVER_UUID",
    "REMOTE_WG_PEER_UUID",
    "REMOTE_WG_PROD_PUBKEY",
    "REMOTE_WG_PROD_PRIVKEY",
    "REMOTE_WG_PROD_PSK",
    "REMOTE_WG_PUBKEY",
    "REMOTE_WG_PRIVKEY",
    "REMOTE_WG_PSK",
    "HOME_WG_INSTANCE_PUBKEY",
    "HOME_WG_PUBLIC_ENDPOINT",
    "HOME_WG_LISTEN_PORT",
)

PASS = os.environ["REMOTE_OPNSENSE_PASSWORD"]
SRV_PROD = os.environ["REMOTE_WG_PROD_SERVER_UUID"]
SRV_TEST = os.environ["REMOTE_WG_SERVER_UUID"]
PEER = os.environ["REMOTE_WG_PEER_UUID"]

PROD_SERVER = dict(
    enabled="1",
    name="K3sWGprod",
    pubkey=os.environ["REMOTE_WG_PROD_PUBKEY"],
    privkey=os.environ["REMOTE_WG_PROD_PRIVKEY"],
    port=os.environ.get("REMOTE_WG_PROD_PORT", "51822"),
    mtu="1280",
    tunneladdress=os.environ.get("REMOTE_WG_PROD_ADDRS", "10.100.100.3/32,10.100.100.4/32"),
    disableroutes="0",
    peers=PEER,
)
PROD_OFF = dict(PROD_SERVER, enabled="0")
TEST_BARE = dict(
    enabled="1",
    name="K3sWGtest",
    pubkey=os.environ["REMOTE_WG_PUBKEY"],
    privkey=os.environ["REMOTE_WG_PRIVKEY"],
    port="51821",
    mtu="1280",
    tunneladdress="10.100.100.2/28",
    disableroutes="0",
    peers="",
)
TEST_PEER = dict(TEST_BARE, peers=PEER)
CLIENT_PROD = dict(
    enabled="1",
    name="home-k3swg-prod",
    pubkey=os.environ["HOME_WG_INSTANCE_PUBKEY"],
    psk=os.environ["REMOTE_WG_PROD_PSK"],
    tunneladdress="10.100.100.1/32,10.19.94.0/24,10.67.13.0/24",
    serveraddress=os.environ["HOME_WG_PUBLIC_ENDPOINT"],
    serverport=str(os.environ["HOME_WG_LISTEN_PORT"]),
    keepalive="25",
    servers=SRV_PROD,
)
CLIENT_TEST = dict(
    enabled="1",
    name="home-k3swg",
    pubkey=os.environ["HOME_WG_INSTANCE_PUBKEY"],
    psk=os.environ["REMOTE_WG_PSK"],
    tunneladdress="10.100.100.1/32,10.19.94.0/24,10.67.13.0/24",
    serveraddress=os.environ["HOME_WG_PUBLIC_ENDPOINT"],
    serverport=str(os.environ["HOME_WG_LISTEN_PORT"]),
    keepalive="25",
    servers=SRV_TEST,
)

cj = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def fetch(url: str, data=None, headers=None, method=None, timeout=45) -> bytes:
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    with opener.open(req, timeout=timeout) as r:
        return r.read()


def sh(cmd: str) -> int:
    log("$ " + cmd)
    p = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if p.stdout.strip():
        log(p.stdout.strip()[:1200])
    if p.stderr.strip():
        log("stderr: " + p.stderr.strip()[:500])
    return p.returncode


def parse_hidden(html: str):
    fields = {}
    for name, val in re.findall(
        r'<input[^>]*type="hidden"[^>]*name="([^"]+)"[^>]*value="([^"]*)"', html
    ):
        fields[name] = val
    for name, val in re.findall(
        r'<input[^>]*name="([^"]+)"[^>]*type="hidden"[^>]*value="([^"]*)"', html
    ):
        fields[name] = val
    return fields


class Session:
    def __init__(self):
        self.login()

    def login(self) -> None:
        cj.clear()
        html = fetch(BASE + "/").decode(errors="replace")
        lm = re.search(
            r'name="([^"]+)" value="([^"]+)"[^>]*autocomplete="new-password"', html
        )
        if not lm:
            raise RuntimeError("OPNsense login form missing")
        body = urllib.parse.urlencode(
            {
                lm.group(1): lm.group(2),
                "usernamefld": "root",
                "passwordfld": PASS,
                "login": "1",
            }
        ).encode()
        fetch(
            BASE + "/index.php",
            data=body,
            headers={
                "Referer": BASE + "/",
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
        page = fetch(BASE + "/ui/wireguard/general").decode(errors="replace")
        if 'autocomplete="new-password"' in page or "usernamefld" in page:
            raise RuntimeError("OPNsense login failed")
        m = re.search(r'X-CSRFToken", "([^"]+)"', page)
        if not m:
            raise RuntimeError("CSRF missing after login")
        self.csrf = m.group(1)
        log("login ok")

    def api(self, method, path, payload=None, timeout=45):
        data = None if payload is None else json.dumps(payload).encode()
        headers = {
            "X-CSRFToken": self.csrf,
            "Content-Type": "application/json",
            "Referer": BASE + "/ui/wireguard/general",
        }
        out = fetch(BASE + path, data=data, headers=headers, method=method, timeout=timeout)
        text = out.decode(errors="replace")
        if text.lstrip().startswith("<!") or text.lstrip().startswith("<html"):
            log("session lost on %s — re-login" % path)
            self.login()
            headers["X-CSRFToken"] = self.csrf
            out = fetch(
                BASE + path, data=data, headers=headers, method=method, timeout=timeout
            )
            text = out.decode(errors="replace")
            if text.lstrip().startswith("<!") or text.lstrip().startswith("<html"):
                raise RuntimeError("API still HTML after re-login: " + path)
        return json.loads(text or "{}")

    def set_routes_disabled(self, disabled: bool) -> None:
        flag = "1" if disabled else "0"
        for uuid, net in ((ROUTE_HOME, "10.19.94.0/24"), (ROUTE_OFF, "10.67.13.0/24")):
            r = self.api(
                "POST",
                "/api/routes/routes/setRoute/" + uuid,
                {
                    "route": {
                        "disabled": flag,
                        "network": net,
                        "gateway": "K3sWG_GW",
                        "descr": "home net via K3sWG",
                    }
                },
            )
            log("setRoute %s disabled=%s -> %s" % (net, flag, r))
        self.api("POST", "/api/routes/routes/reconfigure", {})

    def move_gateway(self, iface: str) -> bool:
        log("move K3sWG_GW -> " + iface)
        r = self.api(
            "POST",
            "/api/routing/settings/setGateway/" + GW_UUID,
            {
                "gateway_item": {
                    "disabled": "0",
                    "name": "K3sWG_GW",
                    "descr": "home via WG far gateway",
                    "interface": iface,
                    "ipprotocol": "inet",
                    "gateway": "10.100.100.1",
                    "defaultgw": "0",
                    "fargw": "1",
                    "monitor_disable": "1",
                    "priority": "255",
                    "weight": "1",
                }
            },
        )
        log("setGateway: " + str(r))
        self.api("POST", "/api/routing/settings/reconfigure", {})
        return r.get("result") == "saved"

    def find_wg1_ident(self):
        info = self.api("GET", "/api/interfaces/overview/interfacesInfo")
        for r in info.get("rows", []):
            if r.get("device") == "wg1" and r.get("identifier"):
                log(
                    "found wg1 ident=%s en=%s addr=%s"
                    % (r.get("identifier"), r.get("enabled"), r.get("addr4"))
                )
                return r.get("identifier")
        html = fetch(BASE + "/interfaces_assign.php").decode(errors="replace")
        for name, block in re.findall(
            r'<select[^>]*name="([^"]+)"[^>]*>(.*?)</select>', html, re.S
        ):
            if name == "if_add":
                continue
            if re.search(r'<option[^>]*selected[^>]*value="wg1"', block) or re.search(
                r'<option[^>]*value="wg1"[^>]*selected', block
            ):
                log("found wg1 on assign page as " + name)
                return name
        return None

    def assign_and_enable_wg1(self):
        # Already assigned from prep? (opt2)
        ident = self.find_wg1_ident()
        if not ident:
            html = fetch(BASE + "/interfaces_assign.php").decode(errors="replace")
            log(
                "assign page: wg1=%s selects=%s"
                % ("wg1" in html, re.findall(r'<select[^>]*name="([^"]+)"', html))
            )
            if "wg1" not in html or "if_add" not in html:
                return None
            form = parse_hidden(html)
            for name, block in re.findall(
                r'<select[^>]*name="([^"]+)"[^>]*>(.*?)</select>', html, re.S
            ):
                if name == "if_add":
                    continue
                m = re.search(r'<option[^>]*selected[^>]*value="([^"]*)"', block)
                if not m:
                    m = re.search(r'<option[^>]*value="([^"]*)"[^>]*selected', block)
                if m:
                    form[name] = m.group(1)
            form["if_add"] = "wg1"
            form["new_entry_descr"] = "K3sWGprod"
            form["add_x"] = ""  # OPNsense "Add" button — not Submit/Save
            log("POST add_x if_add=wg1")
            resp = fetch(
                BASE + "/interfaces_assign.php",
                data=urllib.parse.urlencode(form).encode(),
                headers={
                    "Referer": BASE + "/interfaces_assign.php",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
            ).decode(errors="replace")
            # Save assignment table
            form2 = parse_hidden(resp)
            for name, block in re.findall(
                r'<select[^>]*name="([^"]+)"[^>]*>(.*?)</select>', resp, re.S
            ):
                if name == "if_add":
                    continue
                m = re.search(r'<option[^>]*selected[^>]*value="([^"]*)"', block)
                if not m:
                    m = re.search(r'<option[^>]*value="([^"]*)"[^>]*selected', block)
                if m:
                    form2[name] = m.group(1)
            form2["Submit"] = "yes"
            fetch(
                BASE + "/interfaces_assign.php",
                data=urllib.parse.urlencode(form2).encode(),
                headers={
                    "Referer": BASE + "/interfaces_assign.php",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
            )
            time.sleep(2)
            ident = self.find_wg1_ident()
        if not ident:
            return None

        url = BASE + "/interfaces.php?if=" + ident
        ihtml = fetch(url).decode(errors="replace")
        post = parse_hidden(ihtml)
        post["enable"] = "yes"
        dm = re.search(r'name="descr"[^>]*value="([^"]*)"', ihtml)
        post["descr"] = dm.group(1) if dm else "K3sWGprod"
        for name, block in re.findall(
            r'<select[^>]*name="([^"]+)"[^>]*>(.*?)</select>', ihtml, re.S
        ):
            m = re.search(r'<option[^>]*selected[^>]*value="([^"]*)"', block)
            if not m:
                m = re.search(r'<option[^>]*value="([^"]*)"[^>]*selected', block)
            if m:
                post[name] = m.group(1)
        for name, val in re.findall(
            r'<input[^>]*name="([^"]+)"[^>]*value="([^"]*)"', ihtml
        ):
            if name not in post and name != "enable":
                post[name] = val
        post["submit"] = "Save"
        resp = fetch(
            url,
            data=urllib.parse.urlencode(post).encode(),
            headers={
                "Referer": url,
                "Content-Type": "application/x-www-form-urlencoded",
            },
        ).decode(errors="replace")
        # Must Apply changes
        fields = parse_hidden(resp)
        if re.search(r'name="apply"', resp):
            fields["apply"] = "Apply changes"
            fields["if"] = ident
            fetch(
                url,
                data=urllib.parse.urlencode(fields).encode(),
                headers={
                    "Referer": url,
                    "Content-Type": "application/x-www-form-urlencoded",
                },
            )
            log("applied interface " + ident)
        log("enabled " + ident)
        return ident

    def wg_peer_ok(self) -> bool:
        show = self.api("GET", "/api/wireguard/service/show")
        now = time.time()
        for r in show.get("rows", []):
            if r.get("type") != "peer":
                continue
            ips = str(r.get("allowed-ips") or "")
            if "10.19.94.0/24" not in ips:
                continue
            hs = r.get("latest-handshake") or 0
            try:
                hs = int(hs)
            except Exception:
                hs = 0
            age = (now - hs) if hs > 0 else None
            log(
                "peer %s hs=%s age=%s rx=%s tx=%s"
                % (r.get("name"), hs, age, r.get("transfer-rx"), r.get("transfer-tx"))
            )
            if hs > 0 and age is not None and age < 180:
                return True
        return False

    def rollback(self) -> None:
        log("=== AUTO-ROLLBACK ===")
        try:
            self.login()
            self.api(
                "POST",
                "/api/wireguard/server/setServer/" + SRV_PROD,
                {"server": PROD_OFF},
            )
            self.api(
                "POST",
                "/api/wireguard/client/setClient/" + PEER,
                {"client": CLIENT_TEST},
            )
            self.api(
                "POST",
                "/api/wireguard/server/setServer/" + SRV_TEST,
                {"server": TEST_PEER},
            )
            try:
                self.api("POST", "/api/wireguard/service/reconfigure", {}, timeout=60)
            except Exception as e:
                log("rollback reconfigure: " + str(e))
            self.move_gateway("opt1")
            self.set_routes_disabled(False)
        except Exception as e:
            log("rollback opn error: " + str(e))
            log(traceback.format_exc())
        sh("wg-quick up K3sWG 2>/dev/null || systemctl start wg-quick@K3sWG || true")
        sh("wg show K3sWG | head -20")
        log("ROLLBACK_DONE")


def main() -> int:
    LOG.write_text("")
    STATUS.write_text("RUNNING\n")
    log("=== START phase4_flip_pve ===")
    s = Session()

    # Preflight: must get JSON before touching PVE WG
    probe = s.api("POST", "/api/wireguard/server/searchServer", {})
    rows = probe.get("rows") or []
    if not rows:
        raise RuntimeError("preflight searchServer empty/failed: " + str(probe))
    for r in rows:
        log("preflight SRV %s en=%s" % (r.get("name"), r.get("enabled")))
    log("preflight API ok")

    log("disable static routes (avoid opt1 blackhole after peer move)")
    s.set_routes_disabled(True)

    log("down PVE K3sWG")
    flip_down = BACKUP + "/FLIP-DOWN-PVE-WG.sh"
    if os.path.isfile(flip_down):
        sh("bash " + flip_down)
    else:
        sh("wg-quick down K3sWG || true")
    time.sleep(1)
    sh("wg show K3sWG 2>/dev/null || echo K3sWG_down_ok")

    log("enable prod + move peer")
    r1 = s.api(
        "POST", "/api/wireguard/client/setClient/" + PEER, {"client": CLIENT_PROD}
    )
    r2 = s.api(
        "POST", "/api/wireguard/server/setServer/" + SRV_PROD, {"server": PROD_SERVER}
    )
    r3 = s.api(
        "POST", "/api/wireguard/server/setServer/" + SRV_TEST, {"server": TEST_BARE}
    )
    log("setClient=%s setProd=%s setTest=%s" % (r1, r2, r3))
    if r2.get("result") != "saved":
        raise RuntimeError("failed to enable K3sWGprod: " + str(r2))
    s.api("POST", "/api/wireguard/general/set", {"general": {"enabled": "1"}})
    try:
        r = s.api("POST", "/api/wireguard/service/reconfigure", {}, timeout=50)
        log("reconfigure: " + str(r))
    except Exception as e:
        log("reconfigure err/timeout (continuing): " + str(e))

    time.sleep(5)
    ident = None
    for attempt in range(8):
        ident = s.assign_and_enable_wg1()
        if ident:
            break
        log("assign attempt %d failed; retry" % (attempt + 1))
        time.sleep(3)

    if not ident:
        log("FAIL: wg1 not assigned — rollback")
        s.rollback()
        STATUS.write_text("ROLLBACK\n")
        return 2

    if not s.move_gateway(ident):
        log("FAIL: gateway move to %s failed — rollback" % ident)
        s.rollback()
        STATUS.write_text("ROLLBACK\n")
        return 2
    s.set_routes_disabled(False)
    log("static routes re-enabled via " + ident)

    hs_ok = False
    for i in range(15):
        if s.wg_peer_ok():
            hs_ok = True
            break
        log("wait handshake try %d" % (i + 1))
        time.sleep(4)

    for r in s.api("POST", "/api/wireguard/server/searchServer", {}).get("rows", []):
        log("SRV %s en=%s if=%s" % (r.get("name"), r.get("enabled"), r.get("interface")))

    # Confirm iface shows .3
    addr_ok = False
    for r in s.api("GET", "/api/interfaces/overview/interfacesInfo").get("rows", []):
        if r.get("identifier") == ident:
            log(
                "prod iface %s device=%s addr=%s en=%s"
                % (ident, r.get("device"), r.get("addr4"), r.get("enabled"))
            )
            if "10.100.100.3" in str(r.get("addr4") or "") and r.get("enabled"):
                addr_ok = True

    if not hs_ok or not addr_ok:
        log(
            "FAIL: hs_ok=%s addr_ok=%s — rollback"
            % (hs_ok, addr_ok)
        )
        s.rollback()
        STATUS.write_text("ROLLBACK\n")
        return 2

    log("FLIP_OK_LOCAL assigned=%s" % ident)
    STATUS.write_text("FLIP_OK_LOCAL\n")
    Path("/tmp/phase4-flip.mode").write_text("assigned=%s\n" % ident)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        log(traceback.format_exc())
        try:
            Session().rollback()
        except Exception:
            log(traceback.format_exc())
            sh("wg-quick up K3sWG || true")
        STATUS.write_text("EXCEPTION_ROLLBACK\n")
        sys.exit(1)
