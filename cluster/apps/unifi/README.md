# UniFi OS Server (KubeVirt VM)

UniFi OS Server runs inside an Ubuntu KubeVirt VirtualMachine (`base/vm.yaml`)
attached to the services VLAN bridge (`br-services`) with a fixed IP (`<unifi-ip>`).

## Architecture

- **HTTPS administration (unexposed)**: The UniFi web UI is intentionally not exposed on any cluster `HTTPRoute`. Access it on demand over an operator PQ SSH local port-forward (`ssh -L 11443:127.0.0.1:11443 unifi` -> `https://127.0.0.1:11443`). The in-cluster `cert-manager` origin CA and leaf TLS Secret (`unifi-origin-tls`) remain mounted live into the VM via KubeVirt `virtiofs` at `/run/unifi-secrets/tls` for nginx (`:8443`) and `unifi-origin` health checks.
- **AP inform & metrics**: APs reach `:8080/tcp` and `:3478/udp` directly on the services VLAN; `unpoller` and `node_exporter` expose Prometheus metrics (`:9130`, `:9100`). `unpoller` reads its read-only credentials from the KubeVirt `virtiofs` mount `/run/unifi-secrets/runtime/poller-environment` (Flux-decrypted SOPS Secret `unifi-runtime-secrets`).
- **Operator SSH**: [Cloud-init](scripts/cloud-init.yaml) builds OpenSSH with hybrid key exchange (`mlkem768x25519-sha256`) and composite ML-DSA/Ed25519 keys. The deployment supplies the operator public key, guest firewall and network settings. [Kustomize](scripts/kustomization.yaml) inserts them and the scripts at build time. Keep the substitution opt-out on the resulting Secret.
- **Backups**: Daily Restic backups (`unifi-backup.timer`) stop `uosserver` cleanly, archive controller state, and upload to Cloudflare R2 (`unifi-v1`) using credentials mounted live via KubeVirt `virtiofs` from Flux-decrypted SOPS Secrets (`unifi-r2-backup` rotated by `tofu/r2` GHA, and `unifi-runtime-secrets`).
