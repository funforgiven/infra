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
   Verify timeline history and available space. A successful WAL upload
   alone cannot verify a base backup. Keep checksum calculation at
   `when_required` to avoid multipart `MissingContentLength` errors.
   Check the catalog before retrying an interrupted upload.
3. The [legacy restore example](recover.yaml.example) targets **zitadel-postgres**.
   For Pocket ID use the source generation's `serverName` (initially
   `pocket-id-postgres`) with `zitadel-encrypted-reader`. Keep the
   `zitadel-restore` access label. Use an existing recovery target, a fresh
   cluster name and scratch volumes. Check DNS policy compatibility with
   Cilium's disabled L7 proxy before use. Validate the isolated policy and
   cluster with server-side dry-run. Keep production writers and routes out.
4. Check the exact replay point, promotion, application schema and aggregate
   reads. Record backup ID and target, then verify cleanup of only the
   scratch cluster, policy, PVC and PV. A rebuilt writer needs a **new**
   server name. Retain previous readers and qualify the new archive before
   retiring any recovery path.

Historical ZITADEL seed, handover and restore evidence remains in the Git
history of this file. Its finite WAL range cannot recover Pocket ID.
