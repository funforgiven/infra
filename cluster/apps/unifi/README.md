# UniFi OS Server (KubeVirt VM)

UniFi OS Server runs inside an Ubuntu KubeVirt VirtualMachine (`base/vm.yaml`)
attached to the services VLAN bridge (`br-services`) with a fixed IP (`<unifi-ip>`).

## Architecture

- **HTTPS administration**: Envoy Gateway terminates public/LAN TLS for `https://unifi.<domain>` and forwards to nginx on the VM (`:8443`) verified against the VM-local origin CA (`origin-ca.yaml`).
- **AP inform & metrics**: APs reach `:8080/tcp` and `:3478/udp` directly on the services VLAN; `unpoller` and `node_exporter` expose Prometheus metrics (`:9130`, `:9100`).
- **Operator SSH**: `cloud-init.yaml` compiles OpenSSH 10.6 with hybrid key exchange (`mlkem768x25519-sha256`) and composite ML-DSA/Ed25519 keys. The real operator public key and live `origin-ca.yaml` are supplied by `infra-private/cluster/apps/unifi/`.
- **Backups**: Daily Restic backups stop `uosserver` cleanly, archive controller state, and upload to Backblaze B2 using credentials enrolled via `enroll-service-host-secrets`.
