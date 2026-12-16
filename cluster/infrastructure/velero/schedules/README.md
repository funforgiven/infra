# Backup and restore

## Schedules

See [Kopia filesystem backups](daily/filesystem.yaml), [CSI data movement](daily/data-movement.yaml)
and [R2 credentials](../controller/README.md). Inspect the `velero-v2` namespace.
[Extra checkpoints](intraday/kustomization.yaml) use the same templates and expire after 72 hours.
Keep the [weekly schedule and volume policy](schedules.yaml). Require a completed backup, expected namespaces and PVCs, completed
PodVolumeBackups or DataUploads, and representative reads. Investigate
warnings and missing claims even for a completed run.

Use a protected schedule as the template for ad hoc backups or explicitly
exclude Secrets. Velero stores object metadata separately from Kopia.
Exclude Secrets from historical restores too. Old archives may contain
retired applications or credentials.

### Recover Kubernetes Secrets

Before starting restored applications, reconcile the signed Flux configuration
and its hybrid-age SOPS identity. This restores the declared credentials. For
runtime Secrets, recover the required class as follows.

| Runtime Secret | Source during recovery |
| --- | --- |
| Prometheus and Alertmanager generated configuration, TLS assets, web config and Thanos HTTP client files | Reconcile their SOPS-backed inputs, Helm release and custom resources. The Prometheus Operator regenerates these derived Secrets. |
| Base Alertmanager configuration and Helm release history | Reconcile the pinned Helm releases and their SOPS-backed values. Helm writes the new release state. For exact historical Helm state, use the protected cluster snapshot. |
| Prometheus admission and root certificates | The two cert-manager Certificates in `services-observability` issue these Secrets. To preserve existing trust, recover the matching source CA before reconciling cert-manager. |

The recovery-encrypted etcd backup preserves a consistent copy of Kubernetes
Secrets and cluster state. For an exact value, restore the matching snapshot
and K3s material into an isolated recovery environment. Export only the needed
Secret through an authenticated Kubernetes API, strip server-managed metadata,
and apply it to the matching consumer through a private channel. A fresh
ServiceAccount UID or service-account signing key requires a new token even if
the old Secret can be read. See [recovering individual Kubernetes Secrets](../../../../nix/hosts/cluster/README.md#recovering-individual-kubernetes-secrets).

The [monthly CSI drill](csi-restore.yaml) checks media, automation, Sroster,
Harbor and history [one namespace at a time](scripts/csi_drill.py).
[Velero](../controller/controller-values.yaml) binds downloads without a consumer
because RBD is accessible from every node. Revisit `ignoreDelayBinding` before
adding topology constraints. Keep [isolation](csi-isolation.yaml) in force.
The [readers](csi-readers.yaml) have
no production or PV permissions. Keep writable workspaces in bounded memory.
Disk-backed scratch competes with etcd. The Prometheus reader links immutable
block files read-only. It accepts an interrupted append only at the newest WAL
file's exact end, after a clean restart and a sample within two minutes of
capture. If a check fails, preserve the scratch
claims, check Restore and DataDownload ownership and inspect the corresponding
reader. Before releasing a claim, verify that its UID, PV and CSI handle differ
from production and its bound scratch disk has the Delete policy. Never
recycle a namespace or patch a production disk.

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
   counts and Helm setting. The ordinary schedule keeps Harbor online.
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
   omit all external routes, background jobs and callbacks. Confirm all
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
python3 scripts/verify-harbor.py --port 25443 --hostname harbor.ops.example.invalid \
  --ca-file recovered-core-ca.pem --robot-records recovered-robot-grants.json \
  homelab/home-assistant@sha256:<ha-digest> \
  sroster/api@sha256:<api-digest> \
  sroster/web@sha256:<web-digest>
```

Harbor describes the read-only capture and Redis handling in its
[backup and restore procedure](https://goharbor.io/docs/2.15.0/administration/backup-restore/).
Concrete cluster qualification receipts (backup/restore/PVC/PV UIDs and Kopia snapshot IDs) are kept in `infra-private/docs/velero-recovery-receipts.md`.

AudioMuse's live PostgreSQL volume is excluded from filesystem backup. Its
`audiomuse-postgres-backup` CronJob writes a PostgreSQL 15 custom-format dump to the `audiomuse-postgres-dumps` PVC and retains the
nine newest dumps. The volume-snapshot schedule backs up that dump volume even
when the dump Job has completed. Recover AudioMuse from a
dump, not from the empty restored live-data PVC.

Home automation uses a coordinated recovery archive instead of live database
copies. The backup hook gracefully stops its writers, archives their complete
state, resumes them, and validates file hashes and SQLite integrity. The monthly
`home-automation-restore` CronJob downloads the latest filesystem archive into an
isolated namespace and executes only the offline verifier. It cannot start
Home Assistant, MQTT, Zigbee or Matter. See the [automation runbook](../../../apps/home-automation/README.md)
for the separate Thread dataset and activation requirements.

## Automated restore check

Review the [game and canary job](restore-qualification.yaml) and its
[network isolation](qualification-isolation.yaml). Use the latest completed filesystem checkpoint. The [controller](scripts/qualify.py)
checks the newest attempt, snapshot IDs, bytes and target UIDs. Only one-shot
readers run. Successful checks delete their own pods and claims. For a failed
check, inspect the Restore, PodVolumeRestores and claim identities before
releasing any leftovers. Verify distinct Ceph handles and reclaim policies.
Never delete the namespaces or reuse an unverified claim.

Verify the canary checksum, BeamNG configuration, Factorio save ZIPs and
Valheim archive and world marker. Keep public Services, game startup and credentials disabled.
Check [home automation](home-automation-restore.yaml) separately.

```sh
kubectl -n backup-qualification create job --from=cronjob/restore-qualification <unique-name>
kubectl -n backup-qualification wait --for=condition=complete job/<unique-name> --timeout=90m
kubectl -n velero-v2 get restores -l backup.homelab.internal/qualification=games
```

## Isolated media restore

The monthly [media drill](media-restore.yaml) reads the entire library
claim and Navidrome database together. The [reader](../../../apps/media/scripts/verify_media.py)
checks audio headers, sizes, original batch hashes, quarantine, SQLite
integrity, playlists and listening history. Keep the restored volumes
read-only. Never start the importer or a scrobbler in the scratch namespace.

The CSI readers check [catalogs and Koito archives](scripts/offline_catalog.py),
[AudioMuse dumps and Harbor blob digests](scripts/verify-db.sh), and
[monitoring WAL replay and historical queries](scripts/history.py).
Keep the coordinated automation and Thread archives as the primary recovery
path. Separate CSI snapshots can represent different instants.

For live recovery, quiesce writers, preserve previous volumes for rollback,
restore dependencies first and reopen routes after application checks pass.
