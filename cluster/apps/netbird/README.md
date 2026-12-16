# NetBird service access

NetBird provides authenticated access to selected HTTPS services.
MikroTik's native `wg-admin` is the infrastructure recovery path. Router keys,
administrator peers and management routes stay outside NetBird. Mail
administration uses GCP IAP and OS Login.

The [combined server](server/workload.yaml) uses a single writer. Extra
replicas of the community server cannot provide control-plane failover.
Keep a synchronous PostgreSQL standby. [OpenTofu](../../../tofu/netbird/)
owns policy and the resource group identity. The operator owns membership
and [routing peers](access/routing.yaml). Keep automatic policy creation
disabled. Zone names must equal their domains because the operator uses
names as record suffixes. Local STUN endpoints preserve client addresses.

## Access boundaries

`netbird.example.invalid` exposes only OAuth, management/signaling gRPC, relay,
WebSocket proxying and the read-only instance-status endpoint. It has no server
dashboard. The authenticated REST API uses `netbird-api.example.invalid`, resolved
to the private gateway and limited to the administrator workstation and
native WireGuard network. Initial setup is
performed through an authenticated Kubernetes port-forward.

Require Pocket ID and explicit access grants. Leave the default mesh
policy disabled. Permit only selected HTTPS services. No peer input,
lateral access, management VLANs or internet exit routing.

The gateway has a fixed ClusterIP (`CLUSTER_NETBIRD_SERVICE_IP`), with no LoadBalancer or NodePort.
Its ingress NetworkPolicy accepts HTTPS only from the labeled NetBird routing
pods in `netbird-routing`. Application login is still required. The LAN
gateway's IP restrictions are unchanged.

[`access/routes.yaml`](./access/routes.yaml) declares the explicit `HTTPRoute`
entries bound to the `netbird-services` ClusterIP gateway, preserving request
rules, header filtering, authentication backends, and timeouts without widening
the LAN gateway's `SecurityPolicy` CIDR rules. Any new route added to the
NetBird gateway must be reviewed explicitly.

Cilium enforces the standard Kubernetes ingress/egress allowlists and default
deny. Backend gateway selectors keep in-cluster HTTPS working after service
translation.

NetBird uses individual DNS zones for the selected service hostnames. Public
mail/JMAP, SMTP, the rest of `example.invalid`, and normal LAN DNS are unaffected.
At home, ordinary LAN access works with NetBird disconnected. An active NetBird
client uses the local routing peers when connectivity permits; no dependency
on cached tunnels is assumed during an outage.

## Credential rotation

Automation PATs (`tofu-netbird` in `tofu-system/netbird-policy-credentials` and
`kubernetes-netbird` in `netbird-routing/netbird-operator-token`) expire after
365 days; `NetBirdAutomationCredentialExpiring` fires 30 days before expiry.
Rotate by creating a new PAT via the NetBird API (`POST /api/users/<id>/tokens`),
updating the SOPS-encrypted Secret with `nix run .#sops`, bumping the expiry
timestamp in `server/credentials-monitoring.yaml`, verifying reconciliation, and
revoking the old token. Device keys and addresses are managed by NetBird; they
do not require individual RouterOS peer edits.

Personal SSO peers have no periodic login or inactivity expiry. A signed-in
device stays enrolled until removed or its access is revoked.

## Connecting a personal device

In the NetBird Linux or Android app, select the self-hosted management server
`https://netbird.example.invalid`, then sign in with the authorized Pocket ID
identity. On Linux the equivalent CLI command is:

```sh
netbird up --management-url https://netbird.example.invalid
```

Use the normal service URLs, including
`https://home.example.invalid`, `https://music.example.invalid`, and the other selected
hosts. NetBird supplies the private DNS and routes. Keep the native
MikroTik WireGuard profile separately for infrastructure recovery.

### Service-router preshared key and ML-KEM-1024

The routing peers enforce native hybrid post-quantum key exchange (`NB_ENABLE_PQ_MLKEM=true`
and `NB_PQ_MLKEM_STRICT=true`), negotiating rotating `X25519 + ML-KEM-1024` WireGuard
preshared keys and blocking traffic to any peer that has not established an ML-KEM key.
The routing peers also retain a random 256-bit WireGuard preshared key (`NB_PRESHARED_KEY`)
as defense-in-depth. The native MikroTik administrator profile uses a separate key and permissions.

The routing container receives `NB_PRESHARED_KEY` from the immutable Secret
in `access/router-psk.sops.yaml`. On Android, disconnect NetBird, open
**Settings → Advanced → Pre-shared key**, enter the key, save and reconnect.
Transfer the key privately between devices.

To enroll a replacement phone, run this from the private deployment root on the
recovery workstation. The command writes only the preshared key to a private
file in the user's runtime directory.

```sh
umask 077
handoff_dir=$(mktemp -d "${XDG_RUNTIME_DIR:?}/netbird-enrollment.XXXXXX")
SOPS_AGE_KEY_FILE="$HOME/.config/sops/age/recovery-pq.txt" \
  nix run .#sops --accept-flake-config -- decrypt \
    --extract '["stringData"]["preshared-key"]' \
    cluster/apps/netbird/access/router-psk.sops.yaml \
    > "$handoff_dir/android-preshared-key.txt"
```

Transfer the value directly to the phone. An offline QR encoder can read
the private file for a device-to-device scan. After confirming a private
service over cellular data, remove the temporary file and any QR image.

For a rotation, create a new versioned Secret and change one healthy router
behind a timed rollback. Confirm a fresh phone handshake in that router’s
WireGuard kernel interface. Synchronize the second router and open a private
service over cellular data before publishing the new Secret reference. The
phone may select either router for DNS or application traffic. Verify
handshakes and traffic again after the declared router pods start.
NetBird’s quantum-resistance indicator tracks Rosenpass separately.

## Recovery

### Infrastructure access

Keep the native MikroTik WireGuard configuration and direct management addresses
on the administrator device. Infrastructure SSH and out-of-band IP-KVM must remain usable
without Kubernetes DNS, Pocket ID, NetBird or a private application gateway.
The router and home internet must still be reachable for remote recovery.
Keep the MikroTik recovery interface and administrator peer enabled; disconnect
the client tunnel when it is not needed. Disabling the router-side peer would
require another working access path to re-enable emergency access. One recovery
profile is sufficient when used on one device at a time. Keep an encrypted copy
available outside the homelab; simultaneous clients should have their
own peers. The administrator peer is labelled `workstation`, but the
label alone does not identify the physical device holding its private key.

NetBird database recovery uses the Barman archive in Cloudflare R2 with the
SOPS-encrypted database password, store encryption key, cookie key and relay
secret from `infra-private`. Restore to an isolated CloudNativePG cluster
first, using a different destination prefix for its own WAL archive. Inspect
accounts, groups and the disabled default policy before switching the server
to that database. Never point a restore-test cluster's WAL writer at
the production archive.

Use the [encrypted generation](server/encrypted-archive/object-store.yaml)
and its matching read-only R2 key and crypt secrets. Follow the shared
[retention procedure](../identity/database/encrypted-archive/README.md#retention-during-outages).
The bootstrap source in [postgres.yaml](server/postgres.yaml) targets an
older generation. Select the verified archive explicitly before rebuilding.
The [daily drill](../../infrastructure/databases/restore-check/job.yaml)
replays to a recent time in memory with no production database access.
