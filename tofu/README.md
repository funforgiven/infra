# OpenTofu roots

OpenTofu state and execution are split strictly along the cluster trust boundary:

## External cloud / SaaS roots (GitHub Actions on `infra-private`)

These roots manage cluster-independent external infrastructure and keep
client-side encrypted state (`pbkdf2` + `aes_gcm`, `use_lockfile = true`) in
Cloudflare R2 (`<prefix>-tofu-state`, except `mail-gcp` which keeps its private
versioned GCS backend). Path-filtered workflows in `infra-private` run `plan` on
pull requests and `apply` on `main`:

- `tofu/r2/` — Cloudflare R2 buckets and bucket-scoped S3 API tokens
- `tofu/dns/` — Cloudflare public/private DNS zones and records
- `tofu/resend/` — Resend SMTP API keys (`stalwart-smtp`, `alertmanager-smtp`)
- `tofu/monitoring-gcp/` — external GCP Cloud Monitoring project, uptime checks,
  and Watchdog dead-man's-switch email alerting
- `tofu/mail-gcp/` — GCP mail VM and Cloud SQL stack
  ([operations guide](../machines/mail-gcp/README.md))

## In-cluster provider roots (`flux-iac/tofu-controller` + ESO)

These roots manage strictly cluster-local providers and are reconciled
continuously inside K3s by `flux-iac/tofu-controller` from the `tofu-reconcilers`
Flux stage (`cluster/infrastructure/tofu-reconcilers/`, labeled
`homelab.internal/recovery: hold`, with `destroyResourcesOnDeletion: false`):

- `tofu/identity/` — ZITADEL projects, roles, and OIDC clients
  (state in `tofu-system/tfstate-default-zitadel`; allowlisted outputs in
  `tofu-system/tofu-identity-outputs`)
- `tofu/netbird/` — NetBird policy, DNS, and IdP configuration over the
  cluster-internal `netbird-server` service
  (state in `tofu-system/tfstate-default-netbird-policy`)
- `tofu/harbor/` — Harbor project, pull/push robots, and artifact retention
  policy (state in `tofu-system/tfstate-default-harbor`; outputs in
  `tofu-system/tofu-harbor-outputs`)

The in-cluster-only External Secrets Operator (`ClusterSecretStore/tofu-outputs`,
egress locked to `kube-apiserver` and `kube-dns` via `CiliumNetworkPolicy` and
RBAC restricted to `get` on `tofu-identity-outputs` and `tofu-harbor-outputs`)
fans dynamic OIDC client credentials and Harbor `.dockerconfigjson` pull secrets
out to `services-observability`, `media`, and `sroster`. State Secrets in
`tofu-system` are protected by the 6-hourly encrypted etcd Restic backups to R2.
