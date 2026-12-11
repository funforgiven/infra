# UniFi OS Server (KubeVirt VM)

UniFi OS Server runs inside an Ubuntu KubeVirt VirtualMachine (`base/vm.yaml`)
attached to the services VLAN bridge (`br-services`) with a fixed IP (`<unifi-ip>`).

## Architecture

- **HTTPS administration**: Envoy Gateway terminates public/LAN TLS for `https://unifi.<domain>` and forwards to nginx on the VM (`:8443`) verified against the in-cluster `cert-manager` origin CA (`base/tls.yaml`, `BackendTLSPolicy/unifi`). The leaf TLS Secret (`unifi-origin-tls`) is mounted live into the VM via KubeVirt `virtiofs` at `/run/unifi-secrets/tls`, and `unifi-health.service` reloads nginx automatically on certificate renewal.
- **AP inform & metrics**: APs reach `:8080/tcp` and `:3478/udp` directly on the services VLAN; `unpoller` and `node_exporter` expose Prometheus metrics (`:9130`, `:9100`). `unpoller` reads its read-only credentials from the KubeVirt `virtiofs` mount `/run/unifi-secrets/runtime/poller-environment` (Flux-decrypted SOPS Secret `unifi-runtime-secrets`).
- **Operator SSH**: `cloud-init.yaml` compiles OpenSSH 10.6 with hybrid key exchange (`mlkem768x25519-sha256`) and composite ML-DSA/Ed25519 keys. The real operator public key is supplied by `infra-private/cluster/apps/unifi/`.
- **Backups**: Daily Restic backups (`unifi-backup.timer`) stop `uosserver` cleanly, archive controller state, and upload to Cloudflare R2 (`unifi-v1`) using credentials mounted live via KubeVirt `virtiofs` from Flux-decrypted SOPS Secrets (`unifi-r2-backup` rotated by `tofu/r2` GHA, and `unifi-runtime-secrets`).
