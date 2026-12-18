# Architecture

Three NixOS machines run one flake-pinned K3s cluster with three embedded-etcd
servers. Every server also schedules applications and is a Ceph failure domain.

K3s is used for the NixOS-native module, embedded-etcd lifecycle and lower
host maintenance burden. The [flake lock](../flake.lock) pins K3s. Traefik, ServiceLB, local-path storage, bundled network policy and
the bundled Helm controller are disabled. Flux owns application/Helm lifecycles.
The first server initializes etcd; the other two join through the API VIP.

[Cilium](../cluster/infrastructure/cilium/) supplies the primary VXLAN pod network and eBPF service routing.
Kube-proxy is disabled. Its official OCI chart is pinned by manifest digest;
the matching upstream CRDs are vendored and hash checked. Flux owns the Helm
release after the identical configuration is installed during CNI bootstrap.
Standard Kubernetes NetworkPolicies enforce Pocket ID and NetBird allowlists.
Backup jobs use Cilium policies to isolate restore helpers.

Cilium BGP Control Plane and LB-IPAM allocate and announce IPv4 `/32` VIPs on
the management and services VLANs by peering over eBGP with the core router,
preserving `externalTrafficPolicy: Local` client-address behavior across all
three Gateways (`management`, `services`, `public`). Envoy Gateway handles
listeners, admission and routing. Cilium's Gateway API, ingress, and L2
announcement controllers are disabled. Its unused L7 proxy/Envoy and Hubble
relay/UI are disabled to limit workloads (so L7 `CiliumNetworkPolicy` rules are
unsupported).

The host-level keepalived service owns only the Kubernetes API VIP and does
not require CNI or Flux to bootstrap. Multus/macvlan provides IoT and the
UniFi guest's secondary VLAN attachment. `cni.exclusive: false` keeps Cilium
from renaming the Multus configuration. Socket load balancing stays in the
host namespace so the pod's primary TC datapath sees service traffic alongside
the separate secondary network. NixOS supplies cgroup v2 at `/sys/fs/cgroup`;
Cilium mounts bpffs and uses the host cgroup mount. VXLAN uses UDP 8472
between node management addresses. LoadBalancer processing attaches to
`bond0.20` and `bond0.40`, excluding the Ceph and IoT interfaces.

Policy permits for in-cluster HTTPS VIPs also select the corresponding managed
gateway pods on translated port 10443; VIP CIDRs alone cannot identify those
backends after Cilium service translation.

Rook-Ceph uses the six NVMe disks, two per host. One replicated RBD pool
(`ceph-block`) and one replicated CephFS filesystem provide storage, with
replica count three, minimum two, across three hosts. Applications restore from
off-cluster backups into fresh PVCs; keeping OSD disks alone is not a cluster
restore. Rook stores monitor state under `/var/lib/rook` on the SATA roots.

The two SATA disks hold declarative mirrored ESP and root MD arrays. Disk
selection is by inventoried physical connector, not kernel names. Ceph disks
are absent from disko. The boot filesystem uses metadata 1.0 so both members
contain a firmware-readable FAT filesystem and removable EFI boot path.

Flux Kustomizations use semantic folders, `dependsOn` and readiness checks.
The recovery overlay holds stateful applications and `tofu-reconcilers` until
their data is restored. External cloud and SaaS OpenTofu roots (`tofu/r2`,
`tofu/dns`, `tofu/resend`, `tofu/monitoring-gcp`, `tofu/mail-gcp`) run via
path-filtered GitHub Actions on `infra-private` with encrypted remote state;
cluster-local roots (`tofu/pocket-id`, `tofu/netbird`, `tofu/harbor`) reconcile
continuously in K3s via `flux-iac/tofu-controller` (state in `tofu-system`
Kubernetes Secrets) and distribute dynamic OIDC/Harbor outputs through an
in-cluster-only External Secrets Operator (`ClusterSecretStore/tofu-outputs`).

UniFi OS Server requires its supported Ubuntu environment. A single small
KubeVirt VM runs it with a fixed IP, controlled through Kubernetes; the three
physical machines are NixOS.

K3s `pkg/executor/embed/embed.go` sets embedded CNI paths only
when flannel is enabled. With flannel disabled, Cilium, Multus and the pinned
static secondary plugins use the standard containerd CNI paths `/opt/cni/bin`
and `/etc/cni/net.d`. Recheck this when upgrading K3s. Core RouterOS state
lives in [`tofu/routeros`](../tofu/routeros/README.md) (applied manually from a
workstation via `nix run .#routeros-tofu`), while Omada switch VLAN tables
remain in `network/inventory`. NixOS hosts create VLANs 20, 30, 40 and 50.

Home Assistant uses a dedicated HTTP-only Cilium LB-IPAM Service (`CLUSTER_HA_VIP`) on
port 8123. The internal Service carries Zigbee UI and metrics ports for
gateway/monitoring access. LAN access is restricted to the trusted VLAN and the
workstation's administrative WireGuard address; the IoT attachment keeps its
separate static macvlan address and firewall.

Pod CIDR is deployment-configured (`CLUSTER_POD_CIDR`); application reverse proxies trust that range. UniFi probes reach the VM's dedicated services NIC.

The GCP mail VM binds its administration listener to loopback. Administrators
reach it through an IAP SSH tunnel with OS Login. The core router disables the
retired AWS mail peer's public key. [GCP mail administration](../machines/mail-gcp/README.md)
