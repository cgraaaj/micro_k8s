# Third control-plane: enigma (remote)

Full WireGuard / OPNsense design: [opnsense-wireguard.md](opnsense-wireguard.md).

## Topology (current)

| Role | Address |
|------|---------|
| Proxmox host | `pve-dada` — `192.168.0.201` (**no** WireGuard) |
| Remote OPNsense | `fw-dada` — `192.168.0.254`, WG `10.100.100.2` |
| Home OPNsense K3sWG | `10.100.100.1/28` (`wg2`) |
| enigma guest LAN | `192.168.0.210/24`, default GW **`192.168.0.254`** |
| enigma cluster identity | **`10.100.100.4`** (advertise / node-ip / etcd) |
| Home API VIP | `10.19.94.251` |

WireGuard prefix is **`10.100.100.0/28`** — do not treat as `/24`.

## Reachability

Home does **not** route the whole remote LAN. Traffic uses WG addresses and explicit host routes (e.g. `192.168.0.201/32` for Proxmox mgmt).

1. Remote OPNsense DNATs `10.100.100.4` → `192.168.0.210` (k3s ports).
2. Remote OPNsense SNATs guest `192.168.0.210` → `10.100.100.4` on outbound WG.
3. Guest `k3s-vip` holds `10.100.100.4/32`.
4. MTU `1280` on enigma `eth0` and WG path.

## SSH

```bash
ssh -i ~/.ssh/id_rsa_wk -J root@192.168.0.201 ubuntu@192.168.0.210
```

## Labels

```bash
kubectl label node enigma node-role.kubernetes.io/remote=true metallb.universe.tf/speaker-exclude=true --overwrite
```

Do **not** pass `node-role.kubernetes.io/*` via kubelet `--node-label` (rejected); label after join.

## Ops notes

- PVE rollback backup: `/root/wg-enigma-backup-20260812-021016/` on `pve-dada`
- Etcd RTT across WAN is higher; watch raft apply latency
- Proxmox UI: `https://pve-dada.mcvr.in:8006/` (DNS on home OPNsense → `192.168.0.201`)
