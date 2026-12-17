# K3s Raspberry Pi + VM Cluster (Ansible)

Ansible automation for operating a **K3s** cluster on Raspberry Pis with dedicated Longhorn storage VMs.

> Note: Older role names still say `micro_k8s` / MicroK8s; the live runtime is **K3s v1.32**.

## Architecture

| Role | Hosts | IPs (`10.19.94.0/24`) |
|------|-------|------------------------|
| Control plane + etcd | pudge, crystalmaiden, **enigma** (remote) | `.151`, `.152`, `10.100.100.4` (WG VIP) |
| Workers | mirana, juggernaut, invoker | `.153`, `.154`, `.155` |
| Longhorn storage | k3s-longhorn-01, k3s-longhorn-02 | `.156`, `.157` |
| Ansible controller | wraithking | `.72` |

- **API VIP (kube-vip):** `10.19.94.251:6443`
- **MetalLB L2 pool:** `10.19.94.181–10.19.94.200`
- Workers run `k3s-node.service`; masters run `k3s.service`
- Longhorn nodes are tainted `dedicated=longhorn:NoSchedule` and excluded from MetalLB speakers

Non-cluster inventory hosts (`oracle`, `ogremagi`, `bloodseeker`) may still use older LAN addresses and are not required for K3s lifecycle playbooks.

## Project layout

```
micro_k8s/
├── inventories/production/hosts.yml
├── group_vars/          # all, masters, workers, longhorn, …
├── playbooks/           # site, vault_unseal, label_nodes, pbs_*, …
├── shutdown_k3s_cluster.yml
├── start_k3s_cluster.yml
├── restart_k3s_cluster.yml
├── docs/opnsense-wireguard.md
├── docs/enigma-control-plane.md
├── docs/metallb-speaker-restarts.md
├── ansible.cfg          # vault_password_file = vault_pass.txt
└── vault_pass.txt       # gitignored — Ansible Vault password only
```

## Prerequisites

1. Ansible controller with `kubectl` configured against `https://10.19.94.251:6443`
2. `vault_pass.txt` containing the Ansible Vault password (single line)
3. SSH reachability to `10.19.94.151–157`

## Quick start

```bash
cd micro_k8s
printf '%s' 'YOUR_VAULT_PASSWORD' > vault_pass.txt && chmod 600 vault_pass.txt

# Connectivity
ansible k3s -m ping

# Cluster status
kubectl get nodes -o wide
```

## Cluster lifecycle

```bash
# Graceful drain + stop + power off (PDB-safe drain uses --disable-eviction)
ansible-playbook shutdown_k3s_cluster.yml

# After power-on: wait for SSH, start services, uncordon
ansible-playbook start_k3s_cluster.yml

# Restart K3s in place (no power cycle) + uncordon
ansible-playbook restart_k3s_cluster.yml

# Re-apply node-role labels
ansible-playbook playbooks/label_nodes.yml

# Unseal HashiCorp Vault after a cold start
ansible-playbook playbooks/vault_unseal.yml
```

Shutdown order: workers → longhorn → masters. Start order is the reverse.

## kubeconfig / VIP

Clients must use the VIP, not a single master IP:

```bash
kubectl config set-cluster dev-cluster --server=https://10.19.94.251:6443
```

kube-vip address is defined in `/var/lib/rancher/k3s/server/manifests/vip.yaml` on the primary server (K3s addon). TLS SANs for the VIP are in `/etc/rancher/k3s/config.yaml` and the `k3s.service` ExecStart flags.

## Monitoring (Glances)

If Glances is installed:

- http://10.19.94.151:61208 (pudge)
- http://10.19.94.152:61208 (crystalmaiden)
- http://10.19.94.153:61208 (mirana)
- http://10.19.94.154:61208 (juggernaut)
- http://10.19.94.155:61208 (invoker)

## Vault

```bash
# Encrypt / edit inventory secrets
ansible-vault edit inventories/production/hosts.yml

# After cluster restart, unseal if needed
ansible-playbook playbooks/vault_unseal.yml
kubectl -n hashicorpvault exec hashicorpvault-0 -- vault status
```

Unseal CronJob runs every 10 minutes; dependent Redis/Vault healer CronJobs every 15 minutes. Readiness uses HTTP `/v1/sys/seal-status` so a sealed Vault remains reachable for unseal jobs.

## Deferred / follow-ups

- Third Longhorn node (local Proxmox)
- BestEffort → Burstable resource requests (track via HyperDX / ClickHouse / OTel)
- Demote dual default StorageClasses (`local-path` vs `longhorn`)
## Third control-plane (enigma)

Remote VM on Proxmox; cluster IP `10.100.100.4`. WireGuard path and access: [docs/opnsense-wireguard.md](docs/opnsense-wireguard.md). Node details: [docs/enigma-control-plane.md](docs/enigma-control-plane.md).

## License

MIT — see LICENSE if present.
