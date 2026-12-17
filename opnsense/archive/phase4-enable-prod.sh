#!/usr/bin/env bash
# Enable remote OPNsense production WireGuard (K3sWGprod) AFTER PVE K3sWG is down.
#
# Prereq:
#   - Phase 4 prep done (disabled K3sWGprod, SNAT, port forwards, firewall rules)
#   - Proxmox console / noVNC open for rollback + OPNsense UI if .2 drops
#   - PVE: wg-quick down K3sWG already completed (or do it in this script with CONFIRM_CUTOVER)
#   - opnsense/generated-phase4-prod.env present (keys)
#   - UI reachable: REMOTE_OPNSENSE_URL (default http://10.100.100.2)
#
# Usage:
#   CONFIRM_PVE_DOWN=yes CONFIRM_ENABLE_PROD=yes ./opnsense/phase4-enable-prod.sh
#
# Note: OPNsense requires unique peer public keys. Enabling prod attaches a peer to home
# (GHUv…) which conflicts with Phase-3 peer home-k3swg. This script re-PSK/reassigns that
# peer object to prod (Phase-3 .2 tunnel to home will stop; .2 UI may still work only via
# noVNC/LAN until you restore a test peer later).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
# Preserve CLI overrides — sourcing .env must not clobber REMOTE_OPNSENSE_URL
# (after PVE WG down the tunnel URL in .env is dead; use http://10.100.100.2).
_URL_OVERRIDE="${REMOTE_OPNSENSE_URL:-}"
_CONFIRM_PVE_DOWN="${CONFIRM_PVE_DOWN:-}"
_CONFIRM_ENABLE_PROD="${CONFIRM_ENABLE_PROD:-}"
set -a
# shellcheck disable=SC1091
source "$ROOT/.env"
# shellcheck disable=SC1091
source "$ROOT/generated-phase4-prod.env"
set +a
CONFIRM_PVE_DOWN="${_CONFIRM_PVE_DOWN:-${CONFIRM_PVE_DOWN:-}}"
CONFIRM_ENABLE_PROD="${_CONFIRM_ENABLE_PROD:-${CONFIRM_ENABLE_PROD:-}}"

BASE="${_URL_OVERRIDE:-${REMOTE_OPNSENSE_URL:-http://10.100.100.2}}"
BASE="${BASE%/}"
# If override empty but default .env still points at dead PVE tunnel, force .2
if [[ "$BASE" == *"10.19.94.72"* ]] || [[ "$BASE" == *"8445"* ]]; then
  echo "NOTE: refusing dead PVE UI tunnel ($BASE); using http://10.100.100.2"
  BASE="http://10.100.100.2"
fi
USER="${REMOTE_OPNSENSE_USER:-root}"
PASS="${REMOTE_OPNSENSE_PASSWORD:-}"
[[ -n "$PASS" ]] || { echo "REMOTE_OPNSENSE_PASSWORD empty"; exit 1; }
[[ -n "${REMOTE_WG_PROD_PRIVKEY:-}" && -n "${REMOTE_WG_PROD_PSK:-}" ]] || {
  echo "generated-phase4-prod.env missing keys"; exit 1;
}

if [[ "${CONFIRM_PVE_DOWN:-}" != "yes" ]]; then
  echo "Refuse: set CONFIRM_PVE_DOWN=yes after PVE K3sWG is down (same private key conflict)."
  exit 1
fi
if [[ "${CONFIRM_ENABLE_PROD:-}" != "yes" ]]; then
  echo "Refuse: set CONFIRM_ENABLE_PROD=yes to enable K3sWGprod."
  exit 1
fi

# Safety: .3 must NOT answer (PVE WG down)
if ping -c1 -W2 10.100.100.3 >/dev/null 2>&1; then
  echo "ABORT: 10.100.100.3 still pings — PVE K3sWG likely still up. Do not enable prod."
  exit 2
fi

CJ=$(mktemp); LOGIN_HTML=$(mktemp); PAGE=$(mktemp)
trap 'rm -f "$CJ" "$LOGIN_HTML" "$PAGE"' EXIT

echo "==> Login $BASE"
curl -sS -c "$CJ" -b "$CJ" "$BASE/" -o "$LOGIN_HTML"
BODY=$(LOGIN_HTML="$LOGIN_HTML" U="$USER" P="$PASS" python3 - <<'PY'
import urllib.parse, os, re
html=open(os.environ["LOGIN_HTML"]).read()
m=re.search(r'name="([^"]+)" value="([^"]+)"[^>]*autocomplete="new-password"', html)
assert m, "login CSRF missing"
print(urllib.parse.urlencode({m.group(1):m.group(2),"usernamefld":os.environ["U"],"passwordfld":os.environ["P"],"login":"1"}))
PY
)
curl -sS -c "$CJ" -b "$CJ" -H "Referer: ${BASE}/" -X POST "$BASE/index.php" \
  -H "Content-Type: application/x-www-form-urlencoded" --data-binary "$BODY" -o /dev/null
curl -sS -c "$CJ" -b "$CJ" "$BASE/ui/wireguard/general" -o "$PAGE"
CSRF=$(grep -oE 'X-CSRFToken", "[^"]+"' "$PAGE" | head -1 | sed 's/.*"\(.*\)"/\1/')
[[ -n "$CSRF" ]] || { echo "No CSRF"; exit 1; }

api() {
  local method=$1 path=$2; shift 2
  curl -sS -c "$CJ" -b "$CJ" -H "Referer: ${BASE}/ui/wireguard/general" \
    -H "X-CSRFToken: $CSRF" -H "Content-Type: application/json" \
    -X "$method" "$BASE$path" "$@"
}

SRV="${REMOTE_WG_PROD_SERVER_UUID}"
echo "==> Find Phase-3 peer (home-k3swg) to reuse pubkey slot"
PEER_UUID=$(api POST /api/wireguard/client/searchClient -d '{}' | python3 -c '
import json,sys
rows=json.load(sys.stdin).get("rows",[])
for r in rows:
  if r.get("name")=="home-k3swg" or "GHUv/PI6mTNx4BmzpXGNp8FihOZs70+tCP9pul91ZDE=" in (r.get("pubkey") or ""):
    print(r["uuid"]); break
')
if [[ -z "$PEER_UUID" ]]; then
  echo "==> Creating prod peer home-k3swg-prod"
  PEER_RES=$(api POST /api/wireguard/client/addClient -d "$(python3 - <<PY
import json,os
print(json.dumps({"client":{
  "enabled":"1","name":"home-k3swg-prod",
  "pubkey":os.environ["HOME_WG_INSTANCE_PUBKEY"],
  "psk":os.environ["REMOTE_WG_PROD_PSK"],
  "tunneladdress":"10.100.100.1/32,10.19.94.0/24,10.67.13.0/24",
  "serveraddress":os.environ["HOME_WG_PUBLIC_ENDPOINT"],
  "serverport":os.environ["HOME_WG_LISTEN_PORT"],
  "keepalive":"25","servers":os.environ["REMOTE_WG_PROD_SERVER_UUID"]
}}))
PY
)")
  echo "$PEER_RES"
  PEER_UUID=$(python3 -c 'import json,sys;print(json.load(sys.stdin).get("uuid",""))' <<<"$PEER_RES")
else
  echo "==> Reassigning peer $PEER_UUID → K3sWGprod with PVE PSK (Phase-3 tunnel stops)"
  api POST "/api/wireguard/client/setClient/$PEER_UUID" -d "$(python3 - <<PY
import json,os
print(json.dumps({"client":{
  "enabled":"1","name":"home-k3swg-prod",
  "pubkey":os.environ["HOME_WG_INSTANCE_PUBKEY"],
  "psk":os.environ["REMOTE_WG_PROD_PSK"],
  "tunneladdress":"10.100.100.1/32,10.19.94.0/24,10.67.13.0/24",
  "serveraddress":os.environ["HOME_WG_PUBLIC_ENDPOINT"],
  "serverport":os.environ["HOME_WG_LISTEN_PORT"],
  "keepalive":"25","servers":os.environ["REMOTE_WG_PROD_SERVER_UUID"]
}}))
PY
)" | python3 -m json.tool
fi
[[ -n "$PEER_UUID" ]] || { echo "peer uuid missing"; exit 1; }

echo "==> Enable K3sWGprod $SRV"
export PEER_UUID
api POST "/api/wireguard/server/setServer/$SRV" -d "$(python3 - <<'PY'
import json,os
print(json.dumps({"server":{
  "enabled":"1","name":"K3sWGprod",
  "pubkey":os.environ["REMOTE_WG_PROD_PUBKEY"],
  "privkey":os.environ["REMOTE_WG_PROD_PRIVKEY"],
  "port":os.environ.get("REMOTE_WG_PROD_PORT","51822"),
  "mtu":"1280",
  "tunneladdress":os.environ.get("REMOTE_WG_PROD_ADDRS","10.100.100.3/32,10.100.100.4/32"),
  "disableroutes":"0","peers":os.environ["PEER_UUID"]
}}))
PY
)" | python3 -m json.tool

# Optionally leave K3sWGtest enabled for local .2 address; peer is gone so home→.2 dies.
api POST /api/wireguard/general/set -d '{"general":{"enabled":"1"}}' >/dev/null
api POST /api/wireguard/service/reconfigure -d '{}' | python3 -m json.tool
api POST /api/wireguard/service/restart -d '{}' >/dev/null || true

echo "==> Assign wg1 if present (legacy interfaces_assign.php — manual if this fails)"
sleep 2
curl -sS -c "$CJ" -b "$CJ" "$BASE/interfaces_assign.php" -o "$PAGE"
if grep -q 'wg1' "$PAGE"; then
  echo "wg1 visible on assign page — complete Enable+Apply in UI if not auto-assigned:"
  echo "  Interfaces → Assignments → assign wg1 as e.g. opt2 / K3sWGprod → Enable → Apply"
else
  echo "wg1 not listed yet; check VPN → WireGuard → Status and Assignments in UI."
fi

echo "==> Status"
api GET /api/wireguard/service/show | python3 -m json.tool | head -80
echo
echo "Next: ping 10.100.100.3 / .4 ; kubectl get node enigma"
echo "FAIL → PVE console: /root/wg-enigma-backup-20260812-021016/ROLLBACK.sh"
echo "       and disable K3sWGprod on OPNsense."
