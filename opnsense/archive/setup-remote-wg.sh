#!/usr/bin/env bash
# Configure remote OPNsense Phase-3 WireGuard (10.100.100.2) via web session + CSRF API.
# Prereq: UI tunnel REMOTE_OPNSENSE_URL (e.g. http://10.19.94.72:8445)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1091
source "$ROOT/.env"

BASE="${REMOTE_OPNSENSE_URL%/}"
USER="${REMOTE_OPNSENSE_USER:-root}"
PASS="${REMOTE_OPNSENSE_PASSWORD:-}"
[[ -n "$PASS" ]] || { echo "REMOTE_OPNSENSE_PASSWORD empty"; exit 1; }

CJ=$(mktemp); LOGIN_HTML=$(mktemp); DASH=$(mktemp)
trap 'rm -f "$CJ" "$LOGIN_HTML" "$DASH"' EXIT
HOST_HDR="${BASE#http://}"; HOST_HDR="${HOST_HDR#https://}"

login() {
  echo "==> Login ${USER}@${BASE}"
  curl -sS -c "$CJ" -b "$CJ" -H "Host: $HOST_HDR" -H "Referer: ${BASE}/" "$BASE/" -o "$LOGIN_HTML"
  BODY=$(LOGIN_HTML="$LOGIN_HTML" U="$USER" P="$PASS" python3 - <<'PY'
import urllib.parse, os, re
html=open(os.environ["LOGIN_HTML"]).read()
m=re.search(r'name="([^"]+)" value="([^"]+)"[^>]*autocomplete="new-password"', html)
assert m, "CSRF missing on login page"
print(urllib.parse.urlencode({m.group(1):m.group(2),"usernamefld":os.environ["U"],"passwordfld":os.environ["P"],"login":"1"}))
PY
)
  curl -sS -c "$CJ" -b "$CJ" -H "Host: $HOST_HDR" -H "Referer: ${BASE}/" \
    -X POST "$BASE/index.php" -H "Content-Type: application/x-www-form-urlencoded" \
    --data-binary "$BODY" -o /dev/null -w "login=%{http_code}\n"
  curl -sS -c "$CJ" -b "$CJ" -H "Host: $HOST_HDR" "$BASE/ui/wireguard/general" -o "$DASH"
  CSRF=$(grep -oE 'X-CSRFToken", "[^"]+"' "$DASH" | head -1 | sed 's/.*"\(.*\)"/\1/')
  [[ -n "$CSRF" ]] || { echo "No CSRF after login"; exit 1; }
  export CSRF
  echo "csrf_ok"
}

H() { echo -c "$CJ" -b "$CJ" -H "Host: $HOST_HDR" -H "Referer: ${BASE}/ui/wireguard/general" -H "X-CSRFToken: $CSRF"; }
api_get() { curl -sS $(H) "$BASE$1"; }
api_post() { local p=$1; shift; curl -sS $(H) -H "Content-Type: application/json" -X POST "$BASE$p" "$@"; }

login

echo "==> Keys"
KP=$(api_get /api/wireguard/server/keyPair)
PRIV=$(python3 -c 'import json,sys;print(json.load(sys.stdin)["privkey"])' <<<"$KP")
PUB=$(python3 -c 'import json,sys;print(json.load(sys.stdin)["pubkey"])' <<<"$KP")
PSK=$(api_get /api/wireguard/client/psk | python3 -c 'import json,sys;print(json.load(sys.stdin)["psk"])')
echo "remote_pubkey=$PUB"

echo "==> Clear old WG objects"
for uuid in $(api_get /api/wireguard/server/searchServer | python3 -c 'import json,sys;print(" ".join(r["uuid"] for r in json.load(sys.stdin).get("rows",[])))'); do
  api_post "/api/wireguard/server/delServer/$uuid" -d '' >/dev/null || true
done
for uuid in $(api_get /api/wireguard/client/searchClient | python3 -c 'import json,sys;print(" ".join(r["uuid"] for r in json.load(sys.stdin).get("rows",[])))'); do
  api_post "/api/wireguard/client/delClient/$uuid" -d '' >/dev/null || true
done

echo "==> Peer → home"
PEER_JSON=$(python3 - <<PY
import json
print(json.dumps({"client":{
  "enabled":"1","name":"${REMOTE_WG_PEER_NAME}",
  "pubkey":"${HOME_WG_INSTANCE_PUBKEY}","psk":"${PSK}",
  "tunneladdress":"${REMOTE_WG_ALLOWED_IPS}",
  "serveraddress":"${HOME_WG_PUBLIC_ENDPOINT}","serverport":"${HOME_WG_LISTEN_PORT}",
  "keepalive":"${REMOTE_WG_KEEPALIVE}"
}}))
PY
)
PEER_RES=$(api_post /api/wireguard/client/addClient -d "$PEER_JSON")
echo "$PEER_RES"
PEER_UUID=$(python3 -c 'import json,sys;print(json.load(sys.stdin).get("uuid",""))' <<<"$PEER_RES")
[[ -n "$PEER_UUID" ]] || exit 1

echo "==> Instance ${REMOTE_WG_ADDR}"
SRV_JSON=$(python3 - <<PY
import json
print(json.dumps({"server":{
  "enabled":"1","name":"${REMOTE_WG_INSTANCE_NAME}",
  "pubkey":"${PUB}","privkey":"${PRIV}",
  "port":"${REMOTE_WG_LISTEN_PORT}","mtu":"${REMOTE_WG_MTU}",
  "tunneladdress":"${REMOTE_WG_ADDR}","disableroutes":"0","peers":"${PEER_UUID}"
}}))
PY
)
SRV_RES=$(api_post /api/wireguard/server/addServer -d "$SRV_JSON")
echo "$SRV_RES"
SRV_UUID=$(python3 -c 'import json,sys;print(json.load(sys.stdin).get("uuid",""))' <<<"$SRV_RES")
[[ -n "$SRV_UUID" ]] || exit 1

api_post "/api/wireguard/client/setClient/$PEER_UUID" -d "$(python3 - <<PY
import json
print(json.dumps({"client":{
  "enabled":"1","name":"${REMOTE_WG_PEER_NAME}",
  "pubkey":"${HOME_WG_INSTANCE_PUBKEY}","psk":"${PSK}",
  "tunneladdress":"${REMOTE_WG_ALLOWED_IPS}",
  "serveraddress":"${HOME_WG_PUBLIC_ENDPOINT}","serverport":"${HOME_WG_LISTEN_PORT}",
  "keepalive":"${REMOTE_WG_KEEPALIVE}","servers":"${SRV_UUID}"
}}))
PY
)" >/dev/null

echo "==> Enable general + reconfigure"
api_post /api/wireguard/general/set -d '{"general":{"enabled":"1"}}' | python3 -m json.tool
api_post /api/wireguard/service/reconfigure -d '{}' | python3 -m json.tool
api_post /api/wireguard/service/restart -d '{}' | python3 -m json.tool || true
sleep 2
api_get /api/wireguard/service/show | python3 -m json.tool | head -70

umask 077
cat > "$ROOT/generated-remote-wg.env" <<EOF
REMOTE_WG_PRIVKEY=${PRIV}
REMOTE_WG_PUBKEY=${PUB}
REMOTE_WG_PSK=${PSK}
REMOTE_WG_SERVER_UUID=${SRV_UUID}
REMOTE_WG_PEER_UUID=${PEER_UUID}
EOF

cat <<EOF

Remote WG configured. Keys: $ROOT/generated-remote-wg.env

HOME OPNsense — peer ${HOME_WG_PEER_NAME_FE} on K3sWG:
  Public key:    ${PUB}
  Preshared key: ${PSK}
  Allowed IPs:   ${REMOTE_WG_ADDR}
  Endpoint:      empty

Also set ${HOME_WG_PEER_NAME_PVE} Allowed IPs to ${PVE_WG_ADDR} + ${ENIGMA_WG_ADDR} only.

Remote UI still: assign wg0, ICMP to This Firewall on WG, LAN GW ${REMOTE_SITE_GW}
Then: ping -c2 10.100.100.2 && ping -c2 10.100.100.3
EOF
