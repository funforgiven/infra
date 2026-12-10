# Cloudflare R2 Storage & Scoped Access Tokens

Manages isolated Cloudflare R2 buckets, incomplete-multipart-upload lifecycle rules, optional
bucket object locks, and least-privilege per-bucket R2 S3 API tokens:

- `<prefix>-tofu-state`: Client-side encrypted OpenTofu state (`dns`, `r2`, `resend`,
  `monitoring-gcp`, `routeros`) with native `use_lockfile = true`.
- `<prefix>-homelab-velero`: Velero cluster backups.
- `<prefix>-homelab-zitadel`: ZITADEL CloudNativePG Barman + client-encrypted archive (paired with
  separate read-write writer and read-only restore tokens).
- `<prefix>-homelab-netbird`: NetBird CloudNativePG Barman backups.
- `<prefix>-homelab-etcd`: K3s host-side age-encrypted etcd Restic snapshots.
- `<prefix>-homelab-unifi`: UniFi controller VM Restic backups.
- `<prefix>-mail-backups`: Isolated `mail-gcp` Restic backups (credentials delivered exclusively to
  `mail-gcp` GCP Secret Manager, never into K3s).

## Authentication & Rotation

- Provider auth: `CLOUDFLARE_API_TOKEN` scoped to Account `Workers R2 Storage: Edit`,
  `Account API Tokens: Edit`, and `Account Settings: Read`.
- Backend auth: `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` from `tfstate_credentials` and
  `TF_VAR_state_encryption_passphrase` (>= 32 chars).
- S3 credentials for each bucket-scoped Cloudflare Account API token follow Cloudflare's R2 S3
  derivation: `access_key_id = token.id` and `secret_access_key = sha256(token.value)`.
- Increment an entry in `token_generations` to rotate a single bucket's credential cleanly.
