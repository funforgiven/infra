# Velero backup controller

Velero writes homelab backups to the private
`homelab-recovery-example` Backblaze B2 bucket under
`services/kubernetes/`. Other recovery data shares the bucket but uses
different prefixes and credentials.

Flux applies this controller after observability and before the backup
policy. The dependency order is declared in [`../../../waves/stages.yaml`](../../../waves/stages.yaml).

## Storage and credentials

Concrete runtime objects are SOPS-encrypted in this stage:

- `velero/velero-object-storage` contains the scoped B2 key in AWS credentials-file format.
- `velero/velero-runtime-values` contains bucket, endpoint, region and prefix.

Refresh these from reviewed local enrollment inputs with
`render-cluster-credentials`. Follow the
[credential procedure](../../../../ops/credentials/README.md); do not create a new
repository, and keep the separate restore credentials outside the cluster.

Velero uses Kopia filesystem backups with a node agent on every node. Two
schedules also export CSI snapshot data to B2. The namespaces require privileged
access to kubelet host paths. See the [backup schedules](../schedules/README.md#schedules).

The B2 bucket uses server-side encryption and a 30-day lifecycle for hidden
versions under this prefix. Object Lock is disabled. The Velero key can list,
read, write, and delete within its scope, so a compromised homelab
credential can damage these backups. Keep the administrative and restore
credentials outside the cluster.

## Kopia repository migration

The `velero-v2` Helm release runs a separate server and node agents in
`velero-v2`. It writes under `services/kubernetes/plugins/nixos-v2/velero`.
Both releases use the same pinned chart and images. Velero 1.18 reads a single
repository password per installation namespace. A different prefix alone
cannot select a different password. [Velero repository credentials](https://velero.io/docs/v1.18/file-system-backup/#install-velero-node-agent)

`v2-repository.sops.yaml` escrows a random 256-bit credential under the
operator and Flux hybrid age recipients. The server requires this Secret
before startup. Restore the same Secret when rebuilding this generation.
`v2-object-storage.sops.yaml` contains the B2 writer for the new namespace
and is refreshed by `render-cluster-credentials`.

All four schedules write to `velero-v2`. The original `velero` server keeps
its original password and a read-only backup location for historical restores.
The previous Kopia volumes retain their factory password. Velero skips retention
and repository maintenance for the read-only location, so these historical
archives remain available until an explicit retirement. The read-only setting
applies to Velero. The scoped Backblaze writer also serves other live recovery paths.
Use `velero --namespace velero` to list and restore an old backup.

## Check the controller

Run these commands with the homelab kubeconfig:

```console
kubectl -n flux-system get kustomization velero
kubectl -n velero get helmrelease velero velero-v2
kubectl -n velero-v2 get deployment,daemonset,pods
kubectl -n velero-v2 get backupstoragelocations.velero.io default
kubectl -n velero-v2 get backuprepositories.velero.io
velero --namespace velero-v2 backup get
```

The BackupStorageLocation must report `Available`. Every schedulable node must
have a Ready node-agent pod. A BackupRepository appears after the first
filesystem backup.

On-demand backup, inspection, and restore commands are in the
[backup and restore runbook](../schedules/README.md).

## Alerts

The Helm release installs two critical alerts:

- `VeleroBackupFailed` fires when a scheduled backup reports a non-success
  status for 15 minutes.
- `VeleroScheduleBackupStale` fires, after a one-hour delay, when any schedule
  has no successful backup within 26 hours (8 days for `*-weekly` schedules),
  or has attempted backups without a success since Velero started.
  It requires the schedule's attempt counter to remain present, so leftover
  success timestamps from deleted schedules do not keep an incident firing.

Velero metrics, node-agent metrics, and these rules are selected by the
Prometheus stack.

## Recovery and known compatibility issue

After rebuilding the homelab cluster, restore the reviewed concrete credentials
and release the Velero Flux stage after its dependencies are ready. Do not initialize a
new repository over the old prefix. Confirm that the BackupStorageLocation is
Available, that the stored backups are listed, and that the Kopia repository
is Ready before starting a restore.

The AWS object-store plugin is pinned by digest to the upstream `main` image
built on 2026-08-14. It contains commit `8dbd6b8`, which omits an empty
`x-amz-tagging` header rejected by B2. Replace it only with a tagged release
that contains the same fix. B2 request checksums are disabled for compatibility;
TLS transport and Kopia repository integrity checks remain in use.
