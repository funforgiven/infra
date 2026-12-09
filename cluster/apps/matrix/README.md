# Private Matrix community

Synapse, PostgreSQL, Matrix Authentication Service (MAS), Element Web and
the encrypted alert relay run in the `matrix` namespace of the single physical
homelab cluster. Accounts are `@name:matrix.example.invalid`. Federation, remote
media downloads, public registration, guests and URL previews are disabled.
The separate ZITADEL membership project admits friends without granting
infrastructure access. Accounts, OIDC clients, signing/session keys, the bot
device and approved recipient devices must be preserved on restore.

| Endpoint | Access |
| --- | --- |
| `https://matrix.example.invalid` | Public client API; federation, signing-key and Synapse admin routes rejected |
| `https://matrix-auth.example.invalid` | Public MAS login/OAuth; administration stays private |
| `https://element.example.invalid` | Public Element Web fixed to this homeserver |
| `https://auth.cloud.example.invalid` | Public ZITADEL discovery/login assets; management stays private |
| `https://matrix-alerts.example.invalid/notify` | Trusted LAN/WireGuard; scoped producer bearer authentication |

The dedicated public Envoy VIP is `CLUSTER_PUBLIC_GW_VIP`, with RouterOS forwarding
WAN TCP 443 and narrow LAN reflection. The private gateway is
`CLUSTER_SERVICES_GW_VIP`; ZITADEL management uses `CLUSTER_MGMT_GW_VIP`. The canonical client is
`element.example.invalid`; `chat.example.invalid` redirects there. Public records use
the WAN IPv4 with Cloudflare proxying disabled. Cert-manager uses
public resolvers for DNS-01 checks; see its
[split DNS guidance](https://cert-manager.io/docs/configuration/acme/dns01/#setting-nameservers-for-dns01-self-check).

## Database

The `matrix-postgres` CloudNativePG cluster runs three instances with
synchronous replication and holds the `synapse` and `mas` databases. Their
role passwords live in the `matrix-postgres-synapse` and `matrix-postgres-mas`
Secrets in `database.sops.yaml`; the encrypted Synapse and MAS configs in
`runtime.sops.yaml` embed the same passwords and connect to CloudNativePG's
`matrix-postgres-rw` Service. Rotate a password in both files together.

The Velero pre-backup hook on `matrix-dumps` writes checksummed logical dumps
of both databases before each scheduled backup copies the dump volume, reading
the role passwords from the CloudNativePG Secrets. A failed dump fails the
backup, which the Velero backup alerts report.

## Recovery

Keep the Matrix Flux Kustomization suspended until both PostgreSQL databases,
local media and relay state are restored and verified. Restore logical dumps of
Synapse and MAS into the `matrix-postgres` cluster; a filesystem copy of live
PostgreSQL is insufficient. Use both databases from the **same completed dump generation**.

Restore the encrypted `runtime.sops.yaml`, `database.sops.yaml` and
`email.sops.yaml`, the media PVC and the relay PVC. The relay snapshot under `relay/backups` holds its SQLite
queue, crypto store, bot device `INFRA_ALERTS` and encrypted Megolm canary;
place the recovered crypto databases and queue at the root of the relay state
directory. Verify the queue, bot/device identity and canary offline before
releasing the application. Do not enroll a second bot with that device against
an empty crypto store.

Start PostgreSQL, MAS, Synapse and the relay in that order. Compare the bot
fingerprint, test decryption from a recovered recipient, then reopen routes.
Check member SSO, room history, local media, encrypted firing/resolved alerts
and background mobile delivery. Account login alone cannot recover encrypted
history; members keep their Element recovery keys and device backups.

The monthly isolated restore controller restores PVCs and inert verifier Pods
into the deny-all `matrix-restore` namespace, restores both logical databases
into disposable PostgreSQL, checks queue integrity and decrypts the recovered
canary. See the [backup policy](../../infrastructure/velero/schedules/README.md). This
checks the recovery data; browser SSO, push and a complete live restore are
separate checks.

## Administration

The access wrapper reads the K3s administrator config over pinned SSH from the
first reachable server and keeps it in a Linux memory file. Run from the administration
workstation with its enrolled key and private network access:

```sh
nix run .#matrix-access -- cluster -- kubectl -n matrix get pods,pvc
nix run .#matrix-access -- cluster -- nix run .#matrix-admin -- qualify
```

The dump pod uses a separate digest of the runtime image with PostgreSQL 18.
The restore controller takes its verifier image from the dump pod so both use
the same PostgreSQL major version. When upgrading the database, test a dump
and restore with the proposed image and update the `matrix-backup-runtime`
digest in `kustomization.yaml`.

Build the runtime image and run the disposable local test with:

```sh
nix run .#matrix-qualify-local
nix build .#matrix-runtime-image
```

After review and a passing local test, run `nix run .#matrix-admin -- publish-image result`
from the infra checkout on the private network. It publishes the reviewed archive to
`harbor.cloud.example.invalid/matrix/runtime:1.0.0` with the Matrix project’s Harbor publisher and
pins the verified digest in `kustomization.yaml` and the embedded restore modifiers.
Matrix and its isolated restore use the Matrix project’s pull-only Harbor robot. The two pull
Secrets live in the `matrix` and `backup-qualification` namespaces, and the restore
controller copies the Matrix reader into its disposable namespace. Deployment
Secrets contain the enrolled identity and session material. `matrix-admin
initialize` writes the MAS upstream provider without a client; fill it, and
later refresh it, through `render-cluster-credentials --identity-outputs-stdin`
rather than generating new client identities. Every `matrix-admin` change to
`runtime.sops.yaml` restamps `runtime-rollouts.yaml` for the workloads whose
mounted keys changed; after changing that Secret by other means, restart the
affected workloads.

## Membership

Create friends as ZITADEL users through the private management interface and
grant only the Matrix project's `matrix-member` role. Their first login
provisions a local account through MAS; then invite them to local rooms. Adding
someone to **Infra Alerts** also requires enrolling the allowed user and
pinning their devices; ordinary chat rooms do not use the relay's pin list.
Local members can upload local media, so moderate membership and storage even
though remote servers cannot supply content.

Rotate an individual intake token, then re-enroll that host before rollout.
For Resend rotation, reconcile its provider key, regenerate the Alertmanager and
host files, and reinstall each host profile. Replacing the bot credential or
crypto store is a planned identity change that requires recipient
re-verification; do not silently reset the device.

## Encrypted delivery and devices

Each intended recipient must join **Infra Alerts** and keep an approved
active device. Compare its Ed25519 public fingerprint through a trusted channel
before approving it:

```sh
nix run .#matrix-admin -- approve-device --user @NAME:matrix.example.invalid \
  --device DEVICE_ID --fingerprint 'VERIFIED ED25519 PUBLIC FINGERPRINT'
```

In Element Web, open avatar → All Settings → Encryption → Advanced and use
Session ID and the public Session key. A recovery key or access token is not a
device fingerprint. Device changes pause delivery and the encrypted canary until
approved; intake stays durable and the relay does not fall back to plaintext.
Cross-signing is described in the
[Matrix specification](https://spec.matrix.org/v1.16/client-server-api/#cross-signing).

Alertmanager sends to the internal relay Service. External host producers use
the private intake route with their own scoped tokens. Enroll a host with
`configure-alerting --host NAME`. Alert delivery uses Matrix only; the command
preserves producer identities and does not enroll SMTP or Telegram fallbacks.

Cilium enforces the Matrix, ZITADEL, DNS, mail and push-gateway allowlists.

## Alert delivery

`rollout.json` records the `matrix` delivery phase. Alertmanager sends initial
and resolved alerts only to the encrypted Matrix relay. Telegram and email
receivers, SMTP alert credentials and the Telegram credential mount are
disabled. Matrix values are required rather than falling back to another
channel. Regenerate them with:

```sh
nix run .#matrix-admin -- configure-alerting
```

Delivery qualification remains a separate check. From outside the LAN, trigger
a database backup and isolated restore, test Element decryption and recovery,
and test push with the phone locked:

```sh
nix run .#matrix-access -- cluster -- velero --namespace velero-v2 backup create matrix-check \
  --from-schedule services-daily --wait
nix run .#matrix-access -- cluster -- kubectl -n backup-qualification create job \
  --from=cronjob/matrix-restore-qualification matrix-restore-check
nix run .#matrix-access -- cluster -- kubectl -n backup-qualification wait \
  --for=condition=Complete job/matrix-restore-check --timeout=110m
nix run .#matrix-access -- cluster -- nix run .#matrix-admin -- qualify \
  --mobile-and-recovery-checked
```

`qualify` checks the rejected public federation/admin/remote-media routes and an
isolated restore within 40 days. Homelab Prometheus monitors the relay queue,
availability and the last successful encrypted delivery canary. Matrix's durable
queue keeps accepted events until encrypted delivery succeeds; it does not send
notification emails during an outage. Matrix has no resources or credentials in
the AWS mail account. These local checks cannot report a complete homelab outage
through the same homelab-hosted Matrix service.
