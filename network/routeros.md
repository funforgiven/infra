# Core router and switch runbook

Physical network automation reconciles a RouterOS core router, a RouterOS core
fabric switch, an access switch (Omada), and Wi-Fi access points (UniFi) from
declarative inventory files supplied by the private deployment repository
(`infra-private/network/inventory/`).

Concrete hardware models, ISP/PPPoE parameters, physical port cabling, live VLAN
numbering/subnets, DHCP reservations, WireGuard keys/ports, WAN port forwards,
and rescue addresses are maintained exclusively in `infra-private/network/routeros.md`
and `infra-private/network/inventory/`.

## Operating model

- **Inspection by default**: `ansible-playbook reconcile-routeros.yaml` performs
  read-only inventory contract assertions and device preflight reads unless an
  explicit mutation tag (`apply`, `lan-ports`, `lan-peers`, `unifi-dns`, etc.) is passed.
- **Explicit credential loading**: RouterOS SSH passwords are read from user-owned
  mode-`0400` sops-nix files referenced by inventory (`routeros_login_password_file`).
- **Pinned SSH host keys**: `ansible.cfg` enforces `host_key_checking = True` and
  `host_key_auto_add = False`; host keys are pinned in `infra-private/machines/ssh-host-keys.json`.
- **Safe retirement**: Removing a rule or VLAN from inventory never deletes live
  RouterOS objects automatically; legacy objects are removed only via
  `--tags retire-legacy --extra-vars migration_exports_verified=true`.

## Verification

```sh
nix build .#checks.x86_64-linux.homelab-python \
  .#checks.x86_64-linux.homelab-routeros-syntax \
  --no-link --accept-flake-config
```
