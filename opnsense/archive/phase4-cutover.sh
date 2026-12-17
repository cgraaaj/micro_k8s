#!/bin/bash
# Phase 4 cutover helpers — RUN ONLY with Proxmox console open.
# Default: dry-run. Real flip: ./scripts/phase4-flip.sh with CONFIRM_* env vars.
set -euo pipefail
MODE=${1:-dry-run}
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

echo "Mode: $MODE"
echo "Living doc: $ROOT/docs/opnsense-wg-gateway-migration.md §11"
echo "PVE backup: /root/wg-enigma-backup-20260812-021016/"

if [[ "$MODE" != "--execute" ]]; then
  cat <<'EOF'
Dry-run / checklist:

PREP (done on PVE 2026-08-12):
- .4 VIP restored on K3sWG + PostUp harden
- Backup + ROLLBACK.sh + FLIP-DOWN-PVE-WG.sh

YOU on home OPNsense:
- venkey-k3s AllowedIPs = 10.100.100.3/32 + 10.100.100.4/32 (not overlapping .2)

YOU on remote OPNsense (UI http://10.19.94.72:8445/ or http://10.100.100.2/):
- See migration doc §11.2–11.3 (NAT/VIP/firewall + prod instance with PVE private key)
- Do NOT enable prod instance with PVE key while PVE K3sWG is still up

FLIP (console open):
  CONFIRM_CONSOLE=yes CONFIRM_OPNSENSE_READY=yes CONFIRM_CUTOVER=yes \
    ./scripts/phase4-flip.sh

Keys on PVE (not in git):
  cat /root/wg-enigma-backup-20260812-021016/pve-k3swg.private.key
  cat /root/wg-enigma-backup-20260812-021016/pve-k3swg.preshared.key
EOF
  exit 0
fi

exec env CONFIRM_CUTOVER="${CONFIRM_CUTOVER:-}" CONFIRM_CONSOLE="${CONFIRM_CONSOLE:-}" \
  CONFIRM_OPNSENSE_READY="${CONFIRM_OPNSENSE_READY:-}" \
  "$ROOT/scripts/phase4-flip.sh"
