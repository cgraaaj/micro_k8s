# Home ↔ remote K3s WireGuard (OPNsense)

**Status:** Migration complete (2026-08-23). Cluster traffic uses **remote OPNsense only**; PVE WireGuard is retired.

Related: [enigma-control-plane.md](enigma-control-plane.md) (enigma node details).

---

## 1. What this path carries

Site-to-site WireGuard between **home OPNsense** and **remote OPNsense** (`fw-dada`) for the third control-plane node **enigma** and cross-site K3s/etcd traffic.

This is **not** a Kubernetes workload migration — only the network path between sites.

We **never** advertise remote LAN `192.168.0.0/24` to home. Cluster and management targets use explicit WG or host routes only.

---

## 2. Address plan (`10.100.100.0/28`)

| IP | Role | Status |
|----|------|--------|
| `.1` | Home OPNsense `K3sWG` (`wg2`) | Active |
| `.2` | Remote OPNsense `K3sWG` (`wg0` / `opt1`) | Active |
| `.3` | ~~PVE WireGuard~~ | **Retired** (do not use) |
| `.4` | Enigma K3s VIP (`k3s-vip` on guest `192.168.0.210`) | Active |
| `.5`–`.14` | Free | — |

---

## 3. Sites and interfaces

### Home (`10.19.94.x` homelab + `10.67.13.x` home LAN)

| Item | Value |
|------|--------|
| Firewall | Home OPNsense |
| Homelab VLAN | `opt3` / HLNetwork — `10.19.94.1/24` |
| Home VLAN | `opt2` / HomeNetwork — `10.67.13.1/24` |
| K3s WG instance | `K3sWG` on `wg2` — `10.100.100.1/28` |
| WAN listen | UDP `31763` → public `106.51.18.9:31763` |
| K3s API VIP (home) | `10.19.94.251` |

**Other WG instances (not this path):** `WGFast` (`wg1`), `OKDWG` (`wg0`).

### Remote (`192.168.0.x` LAN)

| Item | Value |
|------|--------|
| Hypervisor | `pve-dada` — `192.168.0.201` (no WG) |
| Site router | `192.168.0.1` (**not** OPNsense) |
| OPNsense VM | `fw-dada` VMID 402 — LAN `192.168.0.254/24`, DHCP off |
| OPNsense upstream GW | `192.168.0.1` |
| Enigma VM | VMID 401 — `192.168.0.210/24`, default GW **`192.168.0.254`** |
| Enigma cluster IP | `10.100.100.4` (node-ip / advertise / etcd) |

---

## 4. Traffic flow (final)

```mermaid
flowchart LR
  subgraph home [Home]
    HL[Homelab 10.19.94.x]
    HN[Home 10.67.13.x]
    HOPN[Home OPNsense K3sWG .1]
  end
  subgraph remote [Remote site]
    ROPN[Remote OPNsense .2 / .254]
    EN[enigma 192.168.0.210 / VIP .4]
    PVE[PVE 192.168.0.201]
  end
  HL --> HOPN
  HN --> HOPN
  HOPN <-->|WireGuard| ROPN
  ROPN --> EN
  ROPN --> PVE
```

| Direction | Path |
|-----------|------|
| **Outbound** (enigma → home) | Guest → GW `.254` → WG SNAT `10.100.100.4` → home |
| **Inbound** (home → enigma `.4`) | Home → peer `venky-fe-k3s` → remote DNAT → `192.168.0.210` (client IP preserved) |

**Critical NAT rule:** Remote outbound NAT is **Manual** with a LAN **no-NAT** rule for traffic to `192.168.0.210`. Without it, inbound DNAT SNATs to `192.168.0.254` and etcd rejects TLS.

---

## 5. WireGuard peers (home OPNsense)

| Peer | Allowed IPs | Purpose |
|------|-------------|---------|
| `venky-fe-k3s` | `10.100.100.2/32`, `10.100.100.4/32`, `192.168.0.201/32` | Remote OPNsense + enigma VIP + Proxmox mgmt |
| ~~`venky-k3s`~~ | — | **Removed** (was PVE `.3`) |

Remote peer toward home: `10.100.100.1/32`, `10.19.94.0/24`, `10.67.13.0/24`.

---

## 6. Remote OPNsense NAT / firewall (summary)

| Type | Rule |
|------|------|
| Outbound mode | **Manual** |
| Outbound no-NAT | LAN: any → `192.168.0.210/32` (`nonat=1`) |
| Outbound SNAT | WG group: `192.168.0.210` → `10.100.100.4` |
| Inbound DNAT | WG group: `k3s_vip4` → `192.168.0.210` (6443, 2379, 2380, 10250, 8472) |
| Static routes | `10.19.94.0/24`, `10.67.13.0/24` via `K3sWG_GW` (`10.100.100.1`) |
| Forward | Homelab + home LAN → Proxmox `192.168.0.201` (ICMP, 22, 8006) on K3sWG + LAN |

Aliases: `enigma_lan` (`192.168.0.210`), `k3s_vip4` (`10.100.100.4`).

---

## 7. Access from home

### Proxmox UI

DNS (Unbound on home OPNsense): `pve-dada.mcvr.in` → `192.168.0.201`.

```text
https://pve-dada.mcvr.in:8006/
```

Cert is for `pve-dada.mcvr.in` — use the hostname, not the IP, in the browser.

### SSH / jump hosts

```bash
KEY=~/.ssh/id_rsa_wk

# Proxmox shell
ssh -i "$KEY" root@192.168.0.201

# Enigma guest
ssh -i "$KEY" -J root@192.168.0.201 ubuntu@192.168.0.210

# Remote OPNsense UI tunnel
ssh -i "$KEY" -N -L 0.0.0.0:8445:192.168.0.254:80 root@192.168.0.201
# → http://localhost:8445
```

`kubectl` from wraithking uses `https://10.100.100.4:6443` (or home API VIP `10.19.94.251`).

### Homelab vs home LAN (`10.67.13.x`)

Both subnets must reach remote targets via home OPNsense. If a client on `10.67.13.x` cannot reach `192.168.0.201`:

1. Confirm remote firewall allows `10.67.13.0/24` → Proxmox.
2. On **VPN clients** into `10.67.13.x`, add `192.168.0.201/32` to WireGuard `AllowedIPs` (split tunnel).

---

## 8. Verification

```bash
ping -c2 10.100.100.2    # remote OPNsense WG — must work
ping -c2 10.100.100.4    # enigma VIP — must work
ping -c2 10.100.100.3    # PVE WG — must **fail** (retired)

nc -vz 10.100.100.4 6443 2379 2380
nc -vz 192.168.0.201 8006

kubectl get nodes    # all Ready, enigma Ready
```

On enigma, etcd peers should show home sources `10.19.94.151` / `.152`, **not** `192.168.0.254`.

---

## 9. PVE rollback (emergency only)

Backup on PVE: `/root/wg-enigma-backup-20260812-021016/` (`ROLLBACK.sh`, `FLIP-DOWN-PVE-WG.sh`).

Use **Proxmox console** if SSH to `192.168.0.201` is down. Restoring PVE WG is a major rollback — only if remote path is broken.

---

## 10. Automation (`opnsense/`)

| Script | Use |
|--------|-----|
| [`opnsense/README.md`](../opnsense/README.md) | Setup, API helpers, archive index |
| `opnsense_api.py` | Shared API login |
| `preflight_snapshot.py` | Read-only dump of routes/peers/NAT |
| `fix_inbound_nat.py` | Re-apply manual NAT + no-NAT LAN rule |

Copy `opnsense/.env.example` → `opnsense/.env` (gitignored) for API credentials.

Historical migration scripts live in [`opnsense/archive/`](../opnsense/archive/).
