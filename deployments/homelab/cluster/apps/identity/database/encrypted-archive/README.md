# ZITADEL client-encrypted database archive

The private writer and restore services present Barman's S3 API at `s3://archive/postgresql`. Each healthy database node has a local gateway. Envoy requires TLS 1.3 with X25519MLKEM768, authenticates to clients using the archive CA, and loads renewed certificates from the Kubernetes Secret. rclone encrypts object contents and filenames before sending them to Backblaze B2. The recovery gateway uses its own frontend credential and a provider-enforced read-only application key restricted to `fahrican-cloud-recovery/undercloud/zitadel/client-encrypted-v2/`.

The original production archive and schedule refer to `zitadel-postgres-backup`. Deploying these resources makes a second destination available. A new backup's recovery requires its completed base backup and an uninterrupted range of WAL through the target. Record the Barman backup ID and the successfully replayed target for each qualification. Historical objects in the original archive retain their original encryption.

## Recovery

Use `zitadel-encrypted-reader` as the external cluster plugin's `barmanObjectName` and `zitadel-postgres` as its `serverName`. Label the restore cluster's instance pods via `spec.inheritedMetadata.labels` with `backup.fahrican.com/archive: zitadel-restore`. Use a separate name and fresh volumes. Restore traffic must reach the reader service from the same node. Extend both DaemonSets to Pecorino and prove the local endpoints there before assigning a recovery to that node.

Recover the versioned rclone secrets, archive CA and endpoint credentials with the personal hybrid age identity from `credentials.sops.yaml`. The provider restore key is also escrowed in the personal `secrets/backblaze.yaml`. Keep the original rclone password and salt throughout the archive lifetime. Rotate the encryption key into a new empty B2 prefix, qualify a cold restore there, and preserve access to older prefixes throughout their retention periods.

B2's virtual buckets need one file in the encrypted logical bucket before the first S3 HeadBucket. Initialize `archive/.bucket-initialized` through the crypt backend once. The Barman path ends at `postgresql` without a trailing slash. Barman clients use `AWS_REQUEST_CHECKSUM_CALCULATION=when_required` for compatibility with the pinned S3 server. Multipart sessions live on one rclone process and require a retry from the beginning if it restarts. Both services use node-local routing. The existing two-voter database needs a separate rollout decision before changing its WAL archiver or sidecar environment.
