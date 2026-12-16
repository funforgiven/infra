# Pocket ID database recovery

[Pocket ID](../pocket-id-postgres.yaml) uses `zitadel-encrypted-writer`
for both base backups and WAL. The [ObjectStores](object-stores.yaml),
[Cloudflare R2 backend](storage.yaml), Secrets and access policies retain
legacy names. The PostgreSQL archive server name identifies the database.
Keep the original rclone password and salt for every retained generation.

1. Recover the matching archive CA, credentials, crypt keys and independent
   R2 reader from the private SOPS overlay. Check the reader endpoint on the
   selected node. The local proxy requires hybrid TLS and a trusted certificate.
2. Identify a complete base backup and uninterrupted WAL to the target.
   Verify timeline history and available space. Check the latest
   [daily replay](../../../../infrastructure/databases/restore-check/job.yaml).
   Keep checksum calculation at
   `when_required` to avoid multipart `MissingContentLength` errors.
   Check the catalog before retrying an interrupted upload.
3. In the [restore example](recover.yaml.example) set `ARCHIVE_SERVER` to the
   source generation's `serverName` (initially `pocket-id-postgres`) and
   `TARGET_TIME` to a covered UTC instant. Use a unique cluster name, fresh
   scratch volumes and a node with a local reader. Keep the `zitadel-restore`
   access label and check the [R2 proxy](../../../../infrastructure/databases/postgres-r2.yaml).
   Validate with server-side dry-run. Keep production writers and routes out.
4. Check the exact replay point, promotion, application schema and aggregate
   reads. Record backup ID and target, then verify cleanup of only the
   scratch cluster, policy, PVC and PV. A rebuilt writer needs a **new**
   server name. Retain previous readers and qualify the new archive before
   retiring any recovery path.

## Retention during outages

For both databases, [Barman keep](https://docs.pgbarman.org/release/3.19.1/user_guide/barman_cloud.html#barman-cloud-backup-keep)
with `--target full` protects a base and all subsequent WAL from pruning.
After a successful replay, confirm the backup ID, WAL and keys independently,
apply the new hold and check `--status` and the read-only copy before releasing
an older hold. Review before the 30-day window expires to bound storage cost.
Keep the last verified point through any outage. If WAL is missing on return,
keep surviving data, take and verify a new base and resume from it. Never
clear `pg_wal` or acknowledge failed uploads.

The historical ZITADEL archive cannot recover Pocket ID.
