# R2 credential rotation

Use the [bucket and token declarations](main.tf). The legacy `zitadel`
archive name still serves Pocket ID. Keep restore readers separate from
writers and the mail backup credentials outside K3s.

- Provider auth: `CLOUDFLARE_API_TOKEN` scoped to Account `Workers R2 Storage: Edit`,
  `Account API Tokens: Edit`, and `Account Settings: Read`.
- Backend auth: `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` from `tfstate_credentials` and
  `TF_VAR_state_encryption_passphrase` (>= 32 chars).
- S3 credentials for each bucket-scoped Cloudflare Account API token follow Cloudflare's R2 S3
  derivation: `access_key_id = token.id` and `secret_access_key = sha256(token.value)`.
- Increment an entry in `token_generations` to rotate a single bucket's credential cleanly.
