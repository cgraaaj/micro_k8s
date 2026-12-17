# Archived OPNsense migration scripts

**Do not run** unless you are deliberately replaying or studying the 2026 migration.

The live design is documented in [docs/opnsense-wireguard.md](../../docs/opnsense-wireguard.md).

| File | Notes |
|------|--------|
| `option_a_phase1.py` | Initial remote firewall + hybrid peer overlap |
| `option_a_apply_lan_rules.py` | Remote LAN forward rules (enigma ↔ home) |
| `setup-remote-wg.sh` | First remote WG instance `.2` bootstrap |
| `phase4-enable-prod.sh` | **Abandoned** Path B: enable `K3sWGprod` on remote |
| `phase4_flip_pve.py` | **Abandoned** Path B: PVE flip + prod WG on OPNsense |
| `phase4-flip.sh` | **Abandoned** flip via `10.100.100.3` jump |
| `phase4-cutover.sh` | Dry-run checklist for abandoned flip |
| `gen-opnsense-test-peer.sh` | Generate test peer keys |

**What actually shipped (Option A):** remote OPNsense keeps `.2` + `.4`; PVE WG removed; inbound DNAT fixed via manual outbound NAT + `fix_inbound_nat.py`.
