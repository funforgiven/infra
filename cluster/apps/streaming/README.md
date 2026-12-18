# Streaming stack (Suyori)

Declarative Suyori deployment over LAN, WireGuard, and NetBird VPN (no public WAN routes), running under `restricted` Pod Security Admission with PostgreSQL HA state.

## Components

- **[suyori](suyori.yaml)**: `suyori-core` (2 replicas, HA PostgreSQL state), `suyori-plugin-runner` (official public ConnectRPC plugins), `suyori-client-web` (`watch.<domain>`), and `suyori-ops-ui` (`suyori.ops.<domain>`).
- **[streaming-postgres](postgres.yaml)**: 3-instance CloudNativePG PostgreSQL 18 cluster (`X25519MLKEM768` TLS 1.3) hosting the `suyori` database, archiving WAL and daily base backups through [encrypted-archive](encrypted-archive/) to R2 with daily PITR replay checks.

## Access and monitoring

- `https://watch.<domain>`: Suyori web client over LAN, WireGuard, or NetBird VPN with native Pocket ID OIDC (`infra-admin` and `media-users` groups).
- `https://suyori.ops.<domain>`: Read-only diagnostics UI behind management Gateway Pocket ID SSO (`infra-admin`) and LAN/VPN CIDR restrictions.
- [monitoring.yaml](monitoring.yaml) scrapes `suyori-core:9090/metrics`, probes internal health endpoints, and alerts on deployment availability, plugin errors, and PostgreSQL archive health.
