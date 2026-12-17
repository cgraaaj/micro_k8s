#!/bin/bash
# Phase 4 flip helper — PVE side + verification.
# Requires: Proxmox console open for rollback; OPNsense production WG+NAT ready to enable.
# Usage:
#   CONFIRM_CONSOLE=yes CONFIRM_OPNSENSE_READY=yes CONFIRM_CUTOVER=yes \
#     ./scripts/phase4-flip.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SSH=(ssh -i "${HOME}/.ssh/id_rsa_wk" -o StrictHostKeyChecking=no root@10.100.100.3)
BACKUP=/root/wg-enigma-backup-20260812-021016

echo "=== Phase 4 flip helper ==="
echo "Living doc: $ROOT/docs/opnsense-wg-gateway-migration.md §11"

if [[ "${CONFIRM_CONSOLE:-}" != "yes" ]]; then
  echo "Set CONFIRM_CONSOLE=yes (Proxmox noVNC/console open for ROLLBACK)."
  exit 1
fi
if [[ "${CONFIRM_OPNSENSE_READY:-}" != "yes" ]]; then
  echo "Set CONFIRM_OPNSENSE_READY=yes after remote OPNsense has:"
  echo "  - Prod instance ready (PVE private key, .3/.4, peer to home)"
  echo "  - DNAT/SNAT for .4 → 192.168.0.210"
  echo "  - UI reachable via http://10.100.100.2/ for enable-after-down"
  exit 1
fi
if [[ "${CONFIRM_CUTOVER:-}" != "yes" ]]; then
  echo "Set CONFIRM_CUTOVER=yes to execute wg-quick down on PVE."
  exit 1
fi

echo "=== Preflight ==="
ping -c1 -W3 10.100.100.2 >/dev/null
ping -c1 -W3 10.100.100.3 >/dev/null
ping -c1 -W3 10.100.100.4 >/dev/null
curl -sS -m5 -o /dev/null -w "opnsense_ui_via_.2=%{http_code}\n" http://10.100.100.2/
kubectl get node enigma -o wide --no-headers

echo "=== Down PVE K3sWG (production moves to OPNsense) ==="
"${SSH[@]}" "$BACKUP/FLIP-DOWN-PVE-WG.sh"

echo "=== NOW: On OPNsense UI (http://10.100.100.2/ or noVNC) enable K3sWGprod + Apply NAT/VIP ==="
echo "Waiting 45s for you/automation to enable..."
sleep 45

echo "=== Verify ==="
ok=1
ping -c3 -W5 10.100.100.3 || ok=0
ping -c3 -W5 10.100.100.4 || ok=0
kubectl get node enigma -o wide || ok=0

if [[ "$ok" -ne 1 ]]; then
  echo "FAILED. On PVE CONSOLE run: $BACKUP/ROLLBACK.sh"
  echo "Disable OPNsense production WG instance."
  exit 2
fi

echo "Phase 4 flip looks healthy. Soak, then Phase 5 cleanup (.2 test peer, PVE helpers)."
