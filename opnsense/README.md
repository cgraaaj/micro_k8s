# OPNsense automation (home + remote)

**Canonical reference:** [docs/opnsense-wireguard.md](../docs/opnsense-wireguard.md) — topology, NAT, peers, access, troubleshooting.

## Setup

1. Copy credentials:

```bash
cp opnsense/.env.example opnsense/.env   # edit passwords; never commit
```

2. Optional UI tunnel to remote OPNsense:

```bash
ssh -i ~/.ssh/id_rsa_wk -N \
  -L 0.0.0.0:8445:192.168.0.254:80 \
  root@192.168.0.201
```

Set `REMOTE_OPNSENSE_URL=http://127.0.0.1:8445` in `.env` when using the tunnel.

## Active scripts

| File | Purpose |
|------|---------|
| [`opnsense_api.py`](opnsense_api.py) | Login + JSON API helper |
| [`preflight_snapshot.py`](preflight_snapshot.py) | Read-only: peers, routes, NAT rules |
| [`fix_inbound_nat.py`](fix_inbound_nat.py) | Remote manual outbound NAT + LAN no-NAT rule |

```bash
python3 opnsense/preflight_snapshot.py
python3 opnsense/fix_inbound_nat.py
```

## Gitignored

| File | Purpose |
|------|---------|
| `.env` | API URLs and passwords |
| `generated-*.env` | One-off key generation output |

## Archive

One-time migration and abandoned cutover paths: [`archive/`](archive/README.md).
