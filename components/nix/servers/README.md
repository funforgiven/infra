# NixOS physical servers and AWS mail

`deployments/homelab/hosts/` declares pecorino, taleggio and asiago as NixOS/K3s
servers with embedded etcd, per-node SOPS recipients, 25 Gb/s LACP/VLAN
networking and mirrored-SATA disko. Their six NVMe disks are outside disko and
belong to Rook-Ceph. Home automation runs as Kubernetes pods; UniFi runs in a
supported Ubuntu guest managed by KubeVirt. Mail runs on a separate aarch64 AWS
NixOS host.

Each server sends K3s etcd snapshots to the Restic prefix (`initialize=false`;
never initialize over the existing repository). Restore needs the snapshot, K3s
token, TLS/bootstrap state and host identities.

`enroll-service-host-secrets` delivers the UniFi backup/monitoring profiles.
Read [secret recovery](../../../secrets/README.md) before changing credentials.

## Hardware identity

| Host | CPU | Motherboard | Installed RAM |
| --- | --- | --- | --- |
| `taleggio` | Core i5-13600K | MSI PRO Z690-A WIFI (MS-7D25), revision 2.0 | 96 GiB: 2 × 48 GiB DDR5 at 5600 MT/s |
| `asiago` | Ryzen 9 9900X | MSI PRO B650M-A WIFI (MS-7D77), revision 1.0 | 64 GiB: 2 × 32 GiB DDR5 at 4800 MT/s |
| `pecorino` | Core i9-14900K | MSI MAG Z790 TOMAHAWK MAX WIFI (MS-7E25), revision 2.0 | 64 GiB: 4 × 16 GiB DDR5 at 4000 MT/s |

All three match their live SSH hostnames, CPU and DMI data. The DIMMs in
Taleggio and Asiago occupy A2/B2; Pecorino uses all four slots. The speeds
above are firmware-reported configured speeds.
Taleggio uses `F5-6400J3239F48G` modules and BIOS `A.H0`; Asiago uses
`F5-6000J3040G32G` modules and BIOS `1.R5`. Pecorino uses
`F5-6000J3040F16G` modules and BIOS `A.80`.

Pecorino uses automatic memory frequency and timings, with XMP and Memory
Fast Boot disabled. After CMOS resets or RAM changes, check that Secure Boot
remains disabled for the installed GRUB loader.

Taleggio and Asiago each have two Kingston `SKC600256G` SATA boot disks and
two `SKC3000D2048G` NVMe Ceph disks, plus a dual-port Intel 25 Gb/s NIC
(`8086:159b`, driver `ice`). Both enumerate integrated graphics without an
NVIDIA GPU.

Their live LACP partners confirm Taleggio on CRS510 ports `sfp28-3/4` and
Asiago on `sfp28-5/6`, matching the [network map](../../../deployments/homelab/routeros/README.md#physical-map).
Use the hostname and hardware together to identify a chassis; link lights and
switch port labels alone do not establish which server is attached. The
[PiKVM map](../../../deployments/homelab/pikvm/README.md#two-switch-chain)
lists console ports.

## Reinstall a host / rebuild the cluster

Boot an installer through [PiKVM](../../../deployments/homelab/pikvm/README.md)
and match the host's SATA serials and connectors against
`deployments/homelab/hosts/inventory.json` before formatting. Only the two SATA
members are in disko; never wipe the NVMe OSD disks while Ceph holds data.

Prepare an owner-only directory on a private RAM filesystem for the target's
bootstrap files. Run in the repository dev shell with the personal recovery
key available to SOPS. Set `host` to the machine being installed. Keep the
shell open and use the resulting `$EXTRA` with the installer below.

```sh
set -euo pipefail
umask 077
host=pecorino
EXTRA=$(mktemp -d -p "$XDG_RUNTIME_DIR" "$host-install.XXXXXXXX")
install -d -m 0700 "$EXTRA/var/lib/sops-nix" "$EXTRA/etc/ssh"
sops decrypt --extract "[\"$host\"]" secrets/age-bootstrap.yaml > "$EXTRA/var/lib/sops-nix/age-pq.txt"
for kind in ed25519 mldsa44_ed25519; do
  key="ssh_host_${kind}_key"
  sops decrypt --extract "[\"$key\"]" "deployments/homelab/hosts/$host.sops.yaml" > "$EXTRA/etc/ssh/$key"
  actual=$(ssh-keygen -y -f "$EXTRA/etc/ssh/$key" | cut -d ' ' -f 1,2)
  pin="$host"
  if [ "$kind" = mldsa44_ed25519 ]; then pin="$host-pq"; fi
  expected=$(jq -r --arg pin "$pin" '.[$pin].publicKey' deployments/homelab/ssh-host-keys.json | cut -d ' ' -f 1,2)
  test "$actual" = "$expected"
done
```

For an existing host, install its age file at `/var/lib/sops-nix/age-pq.txt`
as root with mode `0600` before switching generations. Stage the workstation
first with the `workstation` identity from the same encrypted file. Keep a
console or an existing SSH session open. The new configuration requires the
10.6 spelling of the hybrid signature on the three cluster nodes. Test from a
client with the repository's new public pins and the cluster administrator
key. Roll one healthy node at a time with etcd quorum and a working recovery path.
Pecorino needs hardware repair before its identity can be installed.

Boot the NixOS installer and obtain its temporary Ed25519 host key from its
trusted console (PiKVM or physical console) with
`cat /etc/ssh/ssh_host_ed25519_key.pub`. On the workstation, put that public
key in an owner-only known-hosts file outside `$EXTRA`. Use one line of the
form `INSTALLER_ADDRESS ssh-ed25519 PUBLIC_KEY_BASE64`, substituting the same
address used below. Verify its fingerprint with `ssh-keygen -lf` against the
installer console. The repository-packaged installer requires this SSH trust
check and hybrid key exchange. If the installer reboots with a new key,
verify it at the console before continuing.

Installation runs disko and destroys the selected SATA contents.

```sh
nix run .#nixos-anywhere -- \
  --flake .#pecorino --target-host root@INSTALLER_ADDRESS \
  --ssh-option "UserKnownHostsFile=/private/path/installer_known_hosts" \
  --ssh-option GlobalKnownHostsFile=/dev/null \
  --extra-files "$EXTRA"
```

Do not use `--copy-host-keys`; those are temporary installer keys. Remove the
extra-files directory afterwards. A reinstalled host rejoins etcd through the
API VIP `10.21.20.128` with the K3s token from its secrets. Restore one host at
a time and keep etcd and Ceph quorum.

### Finishing the live enrollment

Taleggio and Asiago serve OpenSSH 10.6 on port 22. Both require hybrid key
exchange, a pinned hybrid host signature and the dedicated hybrid administrator
key. The workstation's `ssh taleggio` and `ssh asiago` aliases reach these
listeners. The user service `infra-cluster-ssh-client.service` restores the
administrator key and pins into the private runtime directory after login.
Pecorino's identity is escrowed for repair.

The live listener on each healthy node uses
`/etc/systemd/system.control/sshd.service.d/90-infra-hybrid-ssh.conf` and
`/nix/var/nix/gcroots/infra-cluster-sshd-handover`. When a node can safely
activate its declarative generation, keep an authenticated session open. Check
the native listener's OpenSSH version, host key, authorized administrator key
and algorithm policy first. Stage rollback of the override before removing it
and restarting that listener. From the workstation, open a fresh
`ssh -o ControlPath=none HOST sudo -n true` session and verify the retired
key is denied. Release the dedicated GC root after the native listener passes.
On the workstation, verify both aliases and their pinned host signatures with
the declarative identity before retiring the client handover service. The early
workstation activation also needs its own root-owned `age-pq.txt`.

The live targeted backup override uses
`/etc/systemd/system.control/restic-backups-homelab-etcd.service.d/90-infra-hybrid-backup.conf`
on Taleggio and Asiago. It survives a reboot and pins its tools under
`/nix/var/nix/gcroots/infra-etcd-hybrid-backup/`. After activating a
generation with the encrypted backup module, inspect the base unit's
`ExecStartPre` and confirm its include list names only `recovery.tar.age`.
The second override, `95-infra-restic-repository.conf`, selects the new
`nixos-etcd-v2` repository and its root-only password. Check that the native
unit points to this same repository and that its SOPS-managed password opens
it. Remove both overrides together, reload systemd and verify the timer and
effective pre-start command. Release the dedicated GC roots after verifying
the first backup from the native unit and removing the writer handover below.
Retain the overrides on older generations.

The B2 writer handover adds
`/etc/systemd/system.control/restic-backups-homelab-etcd.service.d/96-infra-b2-writer.conf`
and `/etc/systemd/system.control/infra-etcd-writer-handover.service` on both
healthy nodes. That service opens the node-encrypted copy in
`/var/lib/infra-etcd-writer-handover/env.age` into the root-only runtime file
`/run/infra-etcd-writer/env`. After activating a generation that includes the
rotated writer, use `sudo cmp -s /run/secrets/etcd-backup-environment /run/infra-etcd-writer/env`
to verify the native credentials. Wait for any active backup to finish, then
remove the writer drop-in, reload systemd, and verify that the effective
`EnvironmentFiles` names the native SOPS file. Run and restore a fresh backup
before stopping the handover service and removing its unit and encrypted copy.
On Pecorino, install the current generation and SOPS credentials as part of its
repair before enabling its backup timer.

### Rebuilding the whole cluster

After all three hosts are up, copy the admin kubeconfig from the first server
and point it at `https://10.21.20.128:6443`. Flux cannot start without a CNI,
so install Cilium first with the same chart and values as its HelmRelease:

```sh
kubectl apply -f deployments/homelab/cluster/infrastructure/cilium/vendor/
helm pull oci://quay.io/cilium/charts/cilium --version 1.20.2 --destination /tmp
helm upgrade --install cilium /tmp/cilium-1.20.2.tgz --namespace kube-system \
  --values deployments/homelab/cluster/infrastructure/cilium/values.yaml --wait --timeout 20m
kubectl wait nodes --all --for=condition=Ready --timeout=20m
```

Check the chart archive SHA-256 against
`deployments/homelab/validation/sources.json`. Flux adopts the release later.

Install Flux and deliver the `flux` identity in the `pq.agekey` field.
The production Secret uses this single hybrid identity. Personal recovery
can open the historical Flux identity in `secrets/kubernetes.yaml` when
restoring older encrypted revisions. For a fresh cluster, create the Secret
after installing the Flux components.

```sh
kubectl apply -f deployments/homelab/cluster/bootstrap/flux/gotk-components.yaml
sops decrypt --extract '["flux"]' secrets/age-bootstrap.yaml | \
  kubectl -n flux-system create secret generic sops-age --from-file=pq.agekey=/dev/stdin
kubectl -n flux-system wait deployment/source-controller --for=condition=Available --timeout=10m
kubectl apply -k deployments/homelab/recovery
```

The recovery overlay points the root `flux-system` Kustomization at itself and
suspends Ceph, observability and stateful apps. To release a held stage, first
suspend the root Kustomization; otherwise its next reconciliation sets
`suspend: true` again. Restore each app from Velero or its native backup before
releasing it. Once everything runs, `kubectl apply -k deployments/homelab/cluster`
returns the root to the normal path.


## Restoring an etcd export

After the backup module is activated, Restic stores `recovery.tar.age`
under `/var/lib/homelab-etcd-export` in new snapshots. Restore that ciphertext
with Restic, then decrypt it on the recovery workstation. Use an empty private
destination and verify that the archive contains the expected node and K3s
material. The live backup writer needs only the public age recipient.

```sh
set -euo pipefail
umask 077
restore=$(mktemp -d -p "$XDG_RUNTIME_DIR" etcd-restore.XXXXXXXX)
age -d -i ~/.config/sops/age/recovery-pq.txt /private/path/recovery.tar.age |
  tar -xf - -C "$restore"
test -s "$restore/snapshot.db"
test -s "$restore/token"
test -s "$restore/host-age-identity"
```

The active repository ends in `services/kubernetes/nixos-etcd-v2`. The
recovery-only `secrets/backblaze.yaml` stores the original repository URL and
its matching password under `restic_rotation_2026_12.etcd`. Earlier Restic
snapshots can contain the previous loose files. Randomized age
encryption reduces deduplication between new exports. Continue monitoring the
existing Restic retention and storage usage.

### Recovering individual Kubernetes Secrets

Use this procedure for values held only in Kubernetes, such as the Legion
publisher's service-account token or the Matrix database CA. Use an isolated
recovery VM or a private network namespace with only loopback, a private
memory-backed directory, and the already downloaded `recovery.tar.age`.
The drill used `bwrap --unshare-all`, etcd 3.7.3 and kube-apiserver 1.37.2
for the K3s 1.36.4 snapshot. It required only `snapshot.db` and the encryption
configuration from the same export. The example starts a disposable API server
with a fresh local identity. It does not require the production CA private key
or the production admin kubeconfig.

Set `archive`, `identity` and `restore` to absolute paths. Create `restore` as
an empty owner-only directory on the private memory volume. Run the following
inside the isolated environment, with `age`, `etcdutl`, `etcd`,
`kube-apiserver`, `openssl` and `curl` available.

```sh
set -euo pipefail
umask 077
cd "$restore"
age -d -i "$identity" "$archive" |
  tar -xf - snapshot.db cred/encryption-config.json

peer=http://127.0.0.1:12380
client=http://127.0.0.1:12379
etcdutl snapshot restore snapshot.db --data-dir=data --name=recovery \
  --initial-advertise-peer-urls="$peer" --initial-cluster="recovery=$peer" \
  --initial-cluster-token=isolated-recovery
etcd --name=recovery --data-dir=data --listen-peer-urls="$peer" \
  --initial-advertise-peer-urls="$peer" --initial-cluster="recovery=$peer" \
  --listen-client-urls="$client" --advertise-client-urls="$client" >etcd.log 2>&1 &
etcd_pid=$!
api_pid=
trap 'if [ -n "$api_pid" ]; then kill "$api_pid" 2>/dev/null || true; fi; kill "$etcd_pid" 2>/dev/null || true; wait || true' EXIT
curl --noproxy '*' -fsS --retry 30 --retry-connrefused "$client/health" >/dev/null

openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost \
  -addext subjectAltName=IP:127.0.0.1 -keyout loopback.key -out loopback.crt 2>/dev/null
token=$(openssl rand -hex 32)
printf '%s,recovery-admin,recovery-admin,"system:masters"\n' "$token" >auth.csv
printf 'header = "Authorization: Bearer %s"\n' "$token" >request.conf
unset token
kube-apiserver --etcd-servers="$client" --bind-address=127.0.0.1 --secure-port=16443 \
  --advertise-address=192.0.2.1 --endpoint-reconciler-type=none \
  --service-cluster-ip-range=172.24.0.0/16 --cert-dir="$PWD" \
  --tls-cert-file=loopback.crt --tls-private-key-file=loopback.key \
  --service-account-key-file=loopback.key --service-account-signing-key-file=loopback.key \
  --service-account-issuer=https://isolated.invalid --authorization-mode=RBAC \
  --token-auth-file=auth.csv --encryption-provider-config="$PWD/cred/encryption-config.json" \
  >apiserver.log 2>&1 &
api_pid=$!
api=https://127.0.0.1:16443
request=(curl --noproxy '*' --cacert loopback.crt --config request.conf -fsS)
"${request[@]}" --retry 30 --retry-all-errors "$api/livez" >/dev/null
"${request[@]}" "$api/api/v1/namespaces/games/secrets/legion-publisher-token" \
  --output recovered-secret.json
```

Open the recovered object only within the recovery environment. Its `data` fields
are base64-encoded. When recovering a service-account token, check that its
original service account and signing keys are still valid. If the issuer or
service account has changed, enroll the external publisher with a new token.
Remove the private scratch directory after recovery.

On 6 December the Asiago Restic snapshot `b7551f31` restored
`games/legion-publisher-token`, `games/legion-dashboard-tls` and
`matrix/matrix-postgres-ca`. The stored records had Kubernetes encryption
envelopes. The restored UIDs, types and all data bytes matched the corresponding
live objects in a private comparison. The drill read the live objects over the
pinned SSH management connection and never wrote to the running cluster.
