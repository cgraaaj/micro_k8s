# MetalLB speaker restarts — findings (2026-08-08)

## Summary
High historical `restartCount` on speakers (especially `juggernaut` ~13k) is **not an active crash loop**.

## Evidence
- Last terminations are `Unknown` / `Error` timestamps that align with **node power-off / reboot** (cluster shutdown window ~2026-08-08 13:05–13:12 IST).
- After nodes came back, speakers have been continuously Running (`runningSince` matches post-boot).
- No OOMKilled events found for speaker pods.
- Recent speaker logs show normal Service/Node reconcile and memberlist discovery only.

## Actions taken
1. Labeled Longhorn storage nodes:
   - `metallb.universe.tf/speaker-exclude=true` on `k3s-longhorn-01` / `k3s-longhorn-02`
2. Patched `metallb-system/speaker` DaemonSet with nodeAffinity to **exclude** nodes with:
   - `longhorn` label present
   - `metallb.universe.tf/speaker-exclude` label present

Rationale: L2 ARP announcements for LoadBalancer services should stay on general workers/control-plane; storage-only VMs do not need speakers and add memberlist churn.

## Follow-up if flapping returns
- Check kubelet/journald on the affected node for OOM or `frr`/memberlist errors
- Confirm MetalLB L2 mode and that VIP/LB IPs are not conflicting with kube-vip (`10.19.94.251`) or DHCP
- Consider upgrading MetalLB if still on the older chart bundled via k3s manifests
