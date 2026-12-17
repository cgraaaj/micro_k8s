#!/usr/bin/env python3
"""OPNsense API helper for migration scripts."""
import json, re, ssl, urllib.parse, urllib.request, http.cookiejar

def make_opener(https=False):
    cj = http.cookiejar.CookieJar()
    handlers = [urllib.request.HTTPCookieProcessor(cj)]
    if https:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        handlers.insert(0, urllib.request.HTTPSHandler(context=ctx))
    return urllib.request.build_opener(*handlers), cj

def login(base, user, password, https=False):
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
    for ui in ("/ui/firewall/filter", "/ui/wireguard/general"):
        page = op.open(base + ui, timeout=60).read().decode(errors="replace")
        csrf = re.search(r'X-CSRFToken", "([^"]+)"', page)
        if csrf:
            return op, csrf.group(1)
    raise RuntimeError("CSRF not found")

def api(op, base, csrf, method, path, payload=None, referer="/ui/firewall/filter"):
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(
        base + path, data=data, method=method,
        headers={"X-CSRFToken": csrf, "Content-Type": "application/json", "Referer": base + referer},
    )
    out = op.open(req, timeout=120).read().decode(errors="replace")
    if out.lstrip().startswith("<!"):
        raise RuntimeError(f"HTML response on {path}: {out[:200]}")
    return json.loads(out or "{}")

def apply_filter(op, base, csrf):
    for path in ("/api/firewall/filter/apply", "/api/firewall/filter/reconfigure"):
        try:
            return api(op, base, csrf, "POST", path, {})
        except Exception:
            pass
    return {}

def wg_reconfigure(op, base, csrf):
    api(op, base, csrf, "POST", "/api/wireguard/service/reconfigure", {}, referer="/ui/wireguard/general")
