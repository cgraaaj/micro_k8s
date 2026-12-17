#!/bin/bash
# Phase 3 helper — generate OPNsense test peer material for 10.100.100.5
# Run on a trusted admin machine. Does NOT touch production 10.100.100.3.
set -euo pipefail
OUT=${1:-./opnsense-wg-test-peer}
mkdir -p "$OUT"
umask 077
wg genkey | tee "$OUT/private.key" | wg pubkey > "$OUT/public.key"
echo "Generated keys in $OUT"
echo
cat <<EOF
=== OPNsense (fw-dada) — Phase 3 test instance ===
- Interface address: 10.100.100.5/32  (or /28)
- Listen port: pick unused (e.g. 51821)
- Peer (home): paste home K3sWG public key
- AllowedIPs toward home: 10.19.94.0/24, 10.67.13.0/24, 10.100.100.1/32

=== Home OPNsense — add SECOND peer (keep production peer for .3) ===
- Public key: $(cat "$OUT/public.key")
- AllowedIPs: 10.100.100.5/32
- Endpoint: <remote-public-ip>:<test-listen-port>
- Keep existing peer for 10.100.100.3 unchanged

=== Verify ===
ping -c2 10.100.100.3
ping -c2 10.100.100.5

=== Rollback ===
Disable OPNsense test WG + delete home second peer. Production path untouched.
EOF
