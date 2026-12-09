# Backup and restore

Velero uses Kopia to make filesystem backups of the homelab’s
`backup-qualification`, `games`, `home-automation`, `matrix`, `media`, and
`services-databases` namespaces.
Separate daily CSI data-movement schedules in `data-movement.yaml` export
monitoring history, the Beets/AudioMuse dump claims and the trial
home automation volumes to Backblaze, including claims with no running Pod.
They snapshot through `ceph-block-snapshot`, the RBD class Velero selects by its
`velero.io/csi-volumesnapshot-class` label.

## Schedules

| Name | Schedule | Retention | Purpose |
| --- | --- | --- | --- |
| `services-daily` | 02:30 UTC every day (`30 2 * * *`) | 720 hours (30 days) | Daily application backup |
| `services-weekly` | 03:15 UTC every Sunday (`15 3 * * 0`) | 2160 hours (90 days) | Weekly application backup |
| `observability-history` | 03:45 UTC every day (`45 3 * * *`) | 720 hours (30 days) | CSI snapshots exported to B2 for Prometheus, Loki, Grafana and Alertmanager |
| `volume-snapshots` | 04:15 UTC every day (`15 4 * * *`) | 720 hours (30 days) | CSI snapshots exported to B2 for claims labelled `backup.homelab.internal/volume-snapshot=true`: Beets catalog, native AudioMuse dumps, and the automation and Thread state volumes on trial alongside their archives |
| `harbor-state` | 04:35 UTC every day | 720 hours (30 days) | CSI data movement for Harbor's PostgreSQL and Distribution claims |
| `restore-qualification` | `0 7 1 * *`, `UTC` | Latest restored namespace remains until the next run | Monthly B2 restore test |

The Velero controller runs the backup schedules in UTC in `velero-v2`.
To recover an older backup, use `--namespace velero`. Both controller namespaces
carry the same application restore modifiers and scoped recovery permissions.

The new filesystem schedules and the monitoring CSI schedule exclude Kubernetes
Secret objects at the resource-type level. The other CSI schedule includes only
PVs and PVCs. Velero stores its Kubernetes object archive separately from
Kopia's encrypted volume data. For an ad hoc backup, use a protected schedule
as its template or pass `--exclude-resources secrets` explicitly. All historical
archives retain the policy in effect when they were written. Earlier
multi-application backups can include the retired `forge` namespace. Restore
qualifications use isolated volumes and omit Secret objects from historical restores too.

### Recover Kubernetes Secrets

Before starting restored applications, reconcile the signed Flux configuration
and its hybrid-age SOPS identity. This restores the declared credentials. For
runtime Secrets, recover the required class as follows.

| Runtime Secret | Source during recovery |
| --- | --- |
| Prometheus and Alertmanager generated configuration, TLS assets, web config and Thanos HTTP client files | Reconcile their SOPS-backed inputs, Helm release and custom resources. The Prometheus Operator regenerates these derived Secrets. |
| Base Alertmanager configuration and Helm release history | Reconcile the pinned Helm releases and their SOPS-backed values. Helm writes the new release state. For exact historical Helm state, use the protected cluster snapshot. |
| Prometheus admission and root certificates | The two cert-manager Certificates in `services-observability` issue these Secrets. To preserve existing trust, recover the matching source CA before reconciling cert-manager. |
| Matrix PostgreSQL CA, replication and server certificates | The CNPG Cluster declares the associated certificate names and can bootstrap a new chain. For continuity with existing clients, recover the original CA and matching leaf Secrets from the same protected cluster snapshot before starting CNPG. |
| `games/legion-publisher-token` | The repository declares the ServiceAccount and token Secret. Kubernetes populates a newly issued token on a fresh cluster. Re-enroll external phBot clients with the Legion publisher installer. Recover the exact prior token only with its matching ServiceAccount, UID and cluster signing material when the original trust must be preserved. |
| `games/legion-dashboard-tls` | There is no matching Certificate or tracked consumer. Recover the exact legacy key and chain from a protected snapshot if an older deployed consumer requires them. |

The recovery-encrypted etcd backup preserves a consistent copy of Kubernetes
Secrets and cluster state. For an exact value, restore the matching snapshot
and K3s material into an isolated recovery environment. Export only the needed
Secret through an authenticated Kubernetes API, strip server-managed metadata,
and apply it to the matching consumer through a private channel. A fresh
ServiceAccount UID or service-account signing key requires a new token even if
the old Secret can be read. See [recovering individual Kubernetes Secrets](../../../../nix/hosts/cluster/README.md#recovering-individual-kubernetes-secrets)
and [publisher installation](../../../apps/legion-party/README.md).

For an isolated PVC-only CSI restore into a `WaitForFirstConsumer` scratch
storage class, create an inert consumer after the restored PVCs appear. Velero
1.18 waits for the scheduler's selected-node annotation before provisioning
the temporary download volumes. Keep that consumer unprivileged, without a
service-account token, and inside the deny-all restore namespace. After every
DataDownload and the Restore complete, remove it before starting the offline
native database readers. Application restores normally supply their own
consumers; restore checks must keep their production writers inactive.

### Recover Harbor

The `harbor-state` schedule exports only `harbor-database` and `harbor-registry`
from the `harbor` namespace. PostgreSQL contains projects, robot grants, artifact
metadata and job logs. Distribution stores manifests, configurations and layers.
The Redis queue and Trivy cache can start empty. Recover the matching
`infrastructure/harbor/credentials.sops.yaml` and `token.sops.yaml` with the
hybrid recovery identity. They supply Harbor's stable encryption key, database
password, component credentials and token signer. The internal CA and component
certificates can be reissued as a group inside the recovery namespace.

1. Finish in-flight publications before taking a coordinated recovery point.
   The chart sets `CONFIG_OVERWRITE_JSON`, which locks the global settings API.
   From a trusted cluster-admin context, run the command below for a cold
   capture. It temporarily suspends Helm reconciliation, gracefully stops
   the Harbor writers and PostgreSQL, then starts them again as soon as both
   CSI snapshots are ready for data movement. Image pulls briefly pause.
   It checks both completed DataUploads and their byte counts. If the
   workstation loses power before restoration, use the same command with
   `--resume` and its original state file to recover the recorded replica
   counts and Helm setting. The ordinary 04:35 UTC schedule keeps Harbor online.
   Its separate PVC snapshots can represent different instants during a push,
   database change or garbage collection. Qualify each such backup before use.

   ```console
   python3 scripts/capture-harbor.py harbor-cold-YYYYMMDD --state-file "$HOME/.local/state/harbor-cold-YYYYMMDD.json"
   ```

2. Create a fresh namespace with ingress and egress limited to its own pods and
   DNS. Restore only PVs/PVCs with `includeClusterResources: false`, map `harbor`
   to the fresh namespace, and specify `harbor-restore-modifiers` in `velero-v2`.
   Start an inert consumer for both waiting claims. Verify two completed
   DataDownloads and distinct source/target claim UIDs, PV names and Ceph volume
   handles before removing the consumer. Inspect the **restored PVs' actual
   reclaim policies**. Velero can copy `Retain` from the production PV even
   when the scratch storage class specifies `Delete`. After confirming the
   new claim UID, PV UID, namespace and distinct CSI handle, set only those
   recovery PVs to `Delete` so that cleanup reclaims them.
3. Render the matching chart and values from Git. Start only recovered
   PostgreSQL, Distribution, an empty Redis and core inside the isolated
   namespace. Reissue internal TLS there, load the two SOPS Secrets, and
   omit all external routes, background jobs and callbacks. Confirm the four
   required artifact digests exist in the restored catalog. Include the core
   deployment's hybrid TLS sidecar and its ConfigMap, then forward only
   `service/harbor-core-hybrid` to workstation loopback using the authenticated
   management connection. Its listener enforces TLS 1.3 with X25519MLKEM768.
4. Stream each original pull Secret's Docker config on stdin as a JSON object
   keyed by project name. With a read-only API request for each reader, collect
   its name, level, disabled status and complete permissions from
   `GET /api/v2.0/robots/{id}` into a JSON array. Pass the array to the verifier
   through `--robot-records` along with the recovered core's public CA and **every** deployed reference. It authenticates both
   readers, checks that each has only pull on its project, rejects cross-project
   and anonymous access, and hashes each manifest, image configuration and layer.
   Save the Backup, Restore, transfer IDs, bytes and test results before releasing
   this recovery point for use.

```console
python3 scripts/verify-harbor.py --port 25443 --hostname harbor.cloud.example.invalid \
  --ca-file recovered-core-ca.pem --robot-records recovered-robot-grants.json \
  matrix/runtime@sha256:<production-digest> \
  matrix/runtime@sha256:<restore-digest> sroster/api@sha256:<api-digest> \
  sroster/web@sha256:<web-digest>
```

Harbor describes the read-only capture and Redis handling in its
[backup and restore procedure](https://goharbor.io/docs/2.15.0/administration/backup-restore/).
Concrete cluster qualification receipts (backup/restore/PVC/PV UIDs and Kopia snapshot IDs) are kept in `infra-private/docs/velero-recovery-receipts.md`.

### Qualify an image registry backup

Before treating any registry snapshot as a recovery point, record the backup
name, its CSI DataUpload and DataDownload, the distinct source and recovery
PVCs, the application image references from the matching signed Git revision,
and the result for **each** manifest. A completed transfer alone cannot detect
a snapshot taken while an image is being published.

1. Finish publishing and verify each pinned digest from the live registry.
   Schedule registry writes outside the 04:15 UTC volume-snapshot run. For
   an immediate qualification, leave the registry free of writes until CSI
   creates the snapshot.
2. For a historical zot backup, restore only the `image-registry/images` PVC from the selected protected
   `volume-snapshots` backup to a fresh deny-all namespace. Include PVs and
   PVCs, map the source namespace, and use `isolated-restore-modifiers` to
   clear its production binding. Check both the namespace and the new PV/claim
   UIDs before mounting the recovery copy read-only.
3. Run the verifier below on the restored files with **all** production
   repository/digest pairs from the signed manifests. It checks each entry
   in the zot OCI index, its manifest, configuration, and every referenced
   layer, including any nested image index. Save the result with the backup
   and restore IDs. After a mismatch, keep the failed receipt, select or
   create a later quiescent backup, and repeat the full restore before use.

```console
python3 scripts/verify-registry.py /mnt/restored-zot 'runtime/matrix@sha256:<digest>' \
  'runtime/matrix@sha256:<second-digest>' 'runtime/sroster-api@sha256:<digest>' \
  'runtime/sroster-web@sha256:<digest>'
```

The Sroster web image was republished around the first snapshot. The second started
after publishing stopped and before the registry durability setting changed.
The CSI mover reported 1,874,071,439 and 1,877,049,269 bytes respectively.
The transfer difference equals the combined size of the four divergent files.
The exact reason the first snapshot captured empty files is undetermined.

AudioMuse's live PostgreSQL volume is excluded from filesystem backup. Its
`audiomuse-postgres-backup` CronJob writes a PostgreSQL 15 custom-format dump at
01:45 `UTC` to the `audiomuse-postgres-dumps` PVC and retains the
three newest dumps. The volume-snapshot schedule backs up that dump volume even
when the dump Job has completed. Recover AudioMuse from a
dump, not from the empty restored live-data PVC.

Home automation uses a coordinated recovery archive instead of live database
copies. The backup hook gracefully stops its writers, archives their complete
state, resumes them, and validates file hashes and SQLite integrity. The monthly
`home-automation-restore` CronJob downloads the newest daily archive into an
isolated namespace and executes only the offline verifier. It cannot start
Home Assistant, MQTT, Zigbee or Matter. See the [automation runbook](../../../apps/home-automation/README.md)
for the separate Thread dataset and activation requirements.

Matrix keeps its CloudNativePG data out of Velero. It creates logical dumps of
Synapse and MAS in a fail-on-error Velero pre-backup hook on the `matrix-dumps`
pod.
The relay hook snapshots its SQLite queue and crypto store, recording the bot
device identity and an encrypted recovery canary. Velero copies these recovery
sources and local media. A separate monthly `matrix-restore-qualification`
controller restores only Matrix PVCs and inert pods into the deny-all
`matrix-restore` namespace, restores both databases into disposable PostgreSQL,
checks queue integrity, and decrypts the canary with its recovered session.
See the [Matrix runbook](../../../apps/matrix/README.md) for on-demand restore checks,
SOPS recovery requirements and the coordinated live recovery sequence.

## Run and inspect a backup

Run these commands with the homelab kubeconfig:

```console
velero --namespace velero-v2 backup create <backup-name> --from-schedule services-daily --wait
velero --namespace velero-v2 backup describe <backup-name> --details
velero --namespace velero-v2 backup logs <backup-name>
velero --namespace velero-v2 backup get --selector velero.io/schedule-name=services-daily
```

Use a unique lowercase name. Check that the backup is `Completed`, that every
expected PodVolumeBackup completed, and that no expected namespace or PVC is
missing.

## Automated restore check

The source `backup-qualification` namespace contains a 1 GiB `ceph-block` PVC. Its
canary writes a fixed file only in that source namespace and verifies its
SHA-256 checksum whenever it starts. Factorio's backup hook creates a completed
named save before the filesystem copy begins. Valheim's hook briefly stops the
game, archives the entire 1.0 world directory with a checksum, and resumes play
before the filesystem copy. Its archive is the coordinated recovery source.

At 07:00 UTC on the first day of each month, after the daily 02:30 UTC
backup, the restore job selects the newest `Completed` `services-daily` backup
whose completion is less than 26 hours old. It fails if none matches. Unique restore
names let an on-demand retry validate the same backup again. The job then:

1. deletes only `backup-qualification-restore` and waits for it to disappear;
2. deletes `games-restore` through the same narrow resource-name permission;
3. selects the canary, Factorio and Valheim resources from `backup-qualification`
   and `games` and restores them into the two disposable namespaces;
4. removes the backed-up PVCs' `spec.volumeName` fields so `ceph-block` provisions
   new volumes;
5. gives the isolated sleepers small restore-only resource requests;
6. waits for the restored canary Deployment and both game StatefulSets to become
   ready and verifies those resource requests were applied.

The restored Valheim container skips installation and gameplay, verifies its
recovery archive checksum and committed world marker, and only then becomes
ready. This checks archive integrity without launching a second public server.

The restored Factorio container detects that it is outside the production
`games` namespace and sleeps instead of starting a public server. Its integrity
sidecar tests every recovered save ZIP; the StatefulSet cannot become ready if
any save is corrupt. The restored Factorio container requests only 10m CPU and
64 MiB of memory while it sleeps, so leaving the latest restore available for
inspection does not reserve the production game's capacity. LoadBalancer
Services are excluded from the restore. A Cilium policy permanently denies
ingress and egress for pods in these two disposable namespaces.

The job cannot read Secrets or delete any other namespace. It leaves both
restored namespaces available for inspection until the next run. Each run
downloads Kubernetes 1.36.2 `kubectl` and verifies its pinned SHA-256 checksum,
so access to `dl.k8s.io` is required.

Run the same check on demand with a unique Job name:

```console
kubectl -n backup-qualification create job \
  --from=cronjob/restore-qualification <job-name>
kubectl -n backup-qualification wait \
  --for=condition=complete job/<job-name> --timeout=90m
kubectl -n backup-qualification logs job/<job-name>
kubectl -n velero-v2 get restores \
  -l backup.homelab.internal/qualification=true
```

## Isolated media restore

Never test a media restore against production routes, mail relays, Telegram
bots, or identity callbacks. Create a disposable namespace and apply a deny-all
NetworkPolicy before creating the restore:

```console
kubectl create namespace media-restore
kubectl label namespace media-restore \
  pod-security.kubernetes.io/enforce=restricted \
  pod-security.kubernetes.io/enforce-version=v1.35 --overwrite
kubectl -n media-restore apply -f - <<'EOF'
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: deny-all
spec:
  podSelector: {}
  policyTypes:
    - Ingress
    - Egress
EOF
```

Restore a completed backup with the declared media PVC modifier:

```console
velero --namespace velero-v2 restore create <restore-name> \
  --from-backup <backup-name> \
  --include-namespaces media \
  --include-cluster-resources=false \
  --namespace-mappings media:media-restore \
  --exclude-resources httproutes.gateway.networking.k8s.io,services,cronjobs.batch,jobs.batch \
  --resource-modifier-configmap isolated-restore-modifiers \
  --wait
velero --namespace velero-v2 restore describe <restore-name> --details
velero --namespace velero-v2 restore logs <restore-name>
kubectl -n media-restore get pvc,pods
```

`isolated-restore-modifiers` removes every restored PVC's production
`spec.volumeName`, allowing direct Ceph CSI to provision isolated volumes.
Inspect representative audio and application files. Mount the restored
`audiomuse-postgres-dumps` PVC in a disposable PostgreSQL 15 environment, run
`pg_restore --list` on the chosen dump, restore it into an empty database, and
run representative queries. Use the checks in the
[`../../../apps/media/README.md`](../../../apps/media/README.md) for the rest of the media
workflow.

For a live recovery, first verify the selected recovery point in isolation.
Then quiesce every writer before replacing data, restore services in dependency
order, and reopen routes only after application-native integrity checks pass.

## Alerts and limits

The backup controller alerts on a failed scheduled backup and on any schedule
without a recent success (`VeleroScheduleBackupStale`). This policy adds:

- `ServicesRestoreQualificationFailed`, after a restore-check Job has failed
  for 15 minutes;
- `ServicesRestoreQualificationStale`, when no restore check has succeeded for
  40 days, after a one-hour delay.

The automated canary checks object-store discovery, namespace mapping, dynamic
PVC provisioning, node-agent access, Kopia transfer, and workload startup. It
does not validate application consistency or recovery after loss of the whole
Ceph storage cluster. Filesystem backups can capture changing application
files at different instants, so application-native dumps and isolated restore
checks are still necessary. The B2 prefix is not protected by Object Lock.

Recover observability history by replaying Prometheus/Loki WAL and checking
Grafana SQLite integrity before serving traffic; each volume is a separate
crash-consistent point. Recover AudioMuse from its native dump, and verify Beets
SQLite integrity plus its paths against the restored media library.
