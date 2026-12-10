# Resend Domain & Domain-Scoped Sending Keys

Declaratively manages the Resend sending domain and domain-scoped (`sending_access`) API keys:

- `stalwart`: SMTP sending key for `mail-gcp` Stalwart, written directly to `mail-resend` in
  `mail-gcp` GCP Secret Manager when `mail_gcp_project_id` is configured.
- `alertmanager`: SMTP sending key for in-cluster Alertmanager email notifications, exported as a
  sensitive output for public-age-key SOPS encryption into
  `cluster/infrastructure/observability/alertmanager-email.sops.yaml`.

State is stored in the client-side encrypted Cloudflare R2 OpenTofu state bucket with
`use_lockfile = true`. Increment `stalwart_key_generation` or `alertmanager_key_generation` to
rotate either key with `create_before_destroy`.
