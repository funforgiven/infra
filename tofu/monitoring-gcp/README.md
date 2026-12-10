# External homelab monitoring (GCP)

This OpenTofu root provisions an isolated GCP Cloud Monitoring project for
external homelab observability, completely separate from `mail-gcp`.

It manages:

- External HTTPS uptime checks for declared public homelab endpoints.
- A `custom.googleapis.com/homelab/watchdog` custom metric descriptor and
  10-minute `condition_absent` dead-man's-switch alert policy fed by an
  in-cluster Alertmanager Watchdog heartbeat CronJob.
- A write-only `homelab-watchdog` service account (`roles/monitoring.metricWriter`
  only; no read/admin permissions and no access to `mail-gcp`).
- An external email notification channel and monthly billing budget alert.
