# ZITADEL client-encrypted database archive

The private writer and restore services present Barman's S3 API at `s3://archive/postgresql`. Each healthy database node has a local gateway. Envoy requires TLS 1.3 with X25519MLKEM768, authenticates to clients using the archive CA, and loads renewed certificates from the Kubernetes Secret. The private CA uses RSA and the service certificates use ECDSA. The hybrid group protects captured sessions. Post-quantum certificate authentication remains a separate requirement. rclone encrypts object contents and filenames before sending them to Backblaze B2. The recovery gateway uses its own frontend credential and a provider-enforced read-only application key restricted to `homelab-recovery-example/undercloud/zitadel/client-encrypted-v2/`.

The original production archive and schedule refer to `zitadel-postgres-backup`. Deploying these resources makes a second destination available. A new backup's recovery requires its completed base backup and an uninterrupted range of WAL through the target. Record the Barman backup ID and the successfully replayed target for each qualification. Historical objects in the original archive retain their original encryption.

## Recovery

Use `zitadel-encrypted-reader` as the external cluster plugin's `barmanObjectName` and `zitadel-postgres` as its `serverName`. Label the restore cluster's instance pods via `spec.inheritedMetadata.labels` with `backup.example.invalid/archive: zitadel-restore`. Use a separate name and fresh volumes. Restore traffic must reach the reader service from the same node. Extend both DaemonSets to Node-1 and prove the local endpoints there before assigning a recovery to that node.

Recover the versioned rclone secrets, archive CA and endpoint credentials with the personal hybrid age identity from the individual SOPS files in `credentials/`. The provider restore key is also escrowed in the personal `secrets/escrow/backblaze.yaml`. Keep the original rclone password and salt throughout the archive lifetime. Rotate the encryption key into a new empty B2 prefix, qualify a cold restore there, and preserve access to older prefixes throughout their retention periods.

B2's virtual buckets need one file in the encrypted logical bucket before the first S3 HeadBucket. Initialize `archive/.bucket-initialized` through the crypt backend once. The Barman path ends at `postgresql` without a trailing slash. Barman clients use `AWS_REQUEST_CHECKSUM_CALCULATION=when_required` for compatibility with the pinned S3 server. Multipart sessions live on one rclone process and require a retry from the beginning if it restarts. Both services use node-local routing. The existing two-voter database needs a separate rollout decision before changing its WAL archiver or sidecar environment.

## Qualify a parallel backup

The production cluster selects its Barman destination in `spec.plugins`. The pinned v0.14 plugin resolves this setting for a native `Backup`. Overriding the destination on a separate Backup object is insufficient. The following procedure uses the existing standby's installed Barman 3.19.1 and PostgreSQL socket for an independent physical backup.

1. Record the primary name, voter pod UIDs, restart counts, current timeline and healthy synchronous standby. Confirm that the original archiver is advancing, that no other base backup is running, and that the local recovery range will be retained. Both database pods must be able to reach the private writer and verify its certificate. Check the available space for the restored database.
2. Start a separate Barman process in the standby's `plugin-barman-cloud` container. Use the pinned hybrid SSH connection directly to the host and the exact running container ID. Supply only the writer frontend access key and secret and the public archive CA by private stdin. Set `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_DEFAULT_REGION=us-east-1`, `AWS_REQUEST_CHECKSUM_CALCULATION=when_required`, and `AWS_CA_BUNDLE` in that process. A mode-0700 temporary directory under `/controller/backup` can hold the public CA and transient Barman files. Remove it after the command finishes.

   ```sh
   barman-cloud-backup --endpoint-url https://zitadel-archive-writer.identity.svc \
     --addressing-style path -h /controller/run -U postgres -d postgres \
     -z -J 1 --immediate-checkpoint s3://archive/postgresql zitadel-postgres
   ```

3. Record the completed Barman catalog ID, source system identifier, timeline, `begin_wal` and `end_wal`. Create a unique named restore point on the primary using `pg_create_restore_point`. Record the segment containing it using `pg_walfile_name`, close it using `pg_switch_wal()`, and wait for the original archiver's `.done` acknowledgment. Collect every consecutive completed segment from `begin_wal` through the target segment and matching timeline histories. Abort the qualification if a segment is unavailable or the source timeline changes.
4. For a bounded seed, Barman's `CloudWalUploader(None, "zitadel-postgres", compression="gzip")` provides the encoded filename and compressed stream. The key relative to the crypt remote is `archive/postgresql/zitadel-postgres/wals/<hash_dir>/<encoded filename>`, with `barman.xlog.hash_dir` providing the directory. The history-file subdirectory is empty. On one source node, pipe the existing database container's compressed output directly into `rclone rcat` in its local writer container. A private node-local pipe keeps plaintext inside the host. Check any existing object first. Read each completed object through the crypt remote, decompress it in the source container, and compare SHA-256 with the original completed WAL file. For longer capture windows, account for PostgreSQL's WAL recycling before taking the base backup.
5. Render [the isolated restore example](recover.yaml.example) with a fresh cluster name, an online reader node, a sufficient scratch volume size, the backup ID and the named target. Use the source-compatible PostgreSQL image and recovery parameters. Confirm that the name and volume are unused and that the `automation-restore` storage class has `Delete` reclaim policy. From this directory, the same rendered manifest can be validated and created privately.

   ```sh
   envsubst '${RESTORE_NAME} ${RESTORE_NODE} ${RESTORE_SIZE} ${BACKUP_ID} ${TARGET_NAME}' \
     < recover.yaml.example | kubectl create --dry-run=server -f -
   envsubst '${RESTORE_NAME} ${RESTORE_NODE} ${RESTORE_SIZE} ${BACKUP_ID} ${TARGET_NAME}' \
     < recover.yaml.example | kubectl create -f -
   ```

6. Record PostgreSQL's exact `recovery stopping at restore point` message, readiness and `pg_is_in_recovery() = false`. Compare the restored application schema and confirm the event store is populated using aggregate queries. Delete the temporary cluster and its named network policy, and verify removal of the exact scratch PVC and backing PV. Keep the archive and recovery credentials.

## First production-data restore

On 6 December 2026, backup `20261206T160001` completed from the live Node-3 standby. The matching primary on Node-2 archived the eight required WAL segments `0000000600000150000000F1` through `0000000600000150000000F8`. All eight and three timeline histories matched their original digests after encryption and decryption. A separate 8 GiB cluster on Node-2 replayed to `zitadel_archive_v2_20261206T160440` at 16:04:40.769667 UTC using the independent B2 reader. It promoted, matched the live catalog digest across 143 application tables and contained events in `eventstore.events2`. The temporary cluster, services, PVC and backing PV were removed. Both production voters retained their original identities and restart counts.

This recovery point covers the verified finite WAL range. The daily schedule and ongoing production WAL still use `zitadel-postgres-backup`. Prove sustained native writes, failover and an overlapping recovery range before changing the live archiver. The reader requires the original rclone encryption key and salt in addition to its separate restricted Backblaze credential.

## Writer qualification

The original two-second directory cache expired while rclone traversed the populated archive. An authenticated HEAD for the same WAL repeatedly took 9–11 seconds. TCP and hybrid TLS setup took about 1 ms. A real read-only pilot returned the repeated HEAD in 1 ms with a 60-second cache. In the earlier two-second configuration, a small write could reach B2 even though the client timed out before receiving acknowledgment. Check catalog state and object bytes before retrying an interrupted upload.

At signed revision `a41579d`, both staged writer pods rolled one at a time with the 60-second cache. The separate reader kept its two-second cache to discover data written through other processes. With the current private service name, its CA and per-process checksum setting, the unmodified Barman WAL CLI archived a fresh 16 MiB incompressible synthetic segment from Node-2 in 11.1 seconds using its default read timeout. Native recovery on Node-2 took 2.4 seconds. A cold native read from Node-3 took 10.3 seconds. Both copies and an independent read through the provider-restricted credential matched the source SHA-256. The one synthetic object, its versions and the temporary test workload were removed. Both original voters kept their identities and restart counts.

## Before enabling regular production backups

The two live Barman sidecars use the AWS SDK default `when_supported`. In a bounded test with the pinned Barman and rclone images, the standalone WAL commands succeeded at this default. A physical backup failed twice with `MissingContentLength` on multipart `UploadPart`. With `when_required`, the same physical backup and a cold restore succeeded. The v2 ObjectStores declare this setting. Plugin v0.14 injects instance-sidecar environment during pod admission. Verify the effective setting on each instance that can receive a scheduled backup before switching destinations.

Keep the current WAL archive and its readers available through the handover. Coordinate any pod replacements with the required synchronous standby and the offline third node. Qualify every node eligible to become primary, produce a fresh v2 base with an uninterrupted WAL range spanning the transition, replay an actual post-transition target with the restricted reader, then review retention for both archives. The first seed and synthetic WAL checks cover the recorded recovery points. New WAL continues to the v1 archive until that separately authorized handover.
