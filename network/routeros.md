# Core router and switch runbook

Physical network automation reconciles the RouterOS core router (`ccr`) and
core 25 Gb/s fabric switch (`crs`) via [`tofu/routeros`](../tofu/routeros/README.md),
an access switch (Omada) via [`omada_reconcile.py`](omada_reconcile.py), and
Wi-Fi access points via UniFi.

Concrete hardware models, ISP/PPPoE parameters, physical port cabling, live VLAN
numbering/subnets, DHCP reservations, WireGuard keys/ports, WAN port forwards,
and rescue addresses live in `infra-private/network/routeros.md` and
`infra-private/tofu/routeros/routeros.tfvars.json`.

## Operating model

- **Manual workstation execution only:** Core physical networking never runs in
  GitHub Actions or in-cluster `tofu-controller`.
- **Verified HTTPS REST API:** `tofu/routeros` authenticates as a dedicated
  least-privilege `tofu` REST API user over `www-ssl` (`tls-version=only-1.2`),
  verified against a pinned local ECDSA P-256 CA (`ca_certificate`) and
  source-restricted to the admin workstation and admin WireGuard peer.
- **Dead-man's-switch rollback:** `nix run .#routeros-tofu -- apply` snapshots
  both devices and arms a 7-minute `/system/scheduler` restore timer before
  running `tofu apply`, disarming only after REST API, DNS, WAN, and BGP health
  checks pass.
- **Out-of-band recovery & secrets:** Direct rescue ports (`ether8` / `ether1`),
  PPPoE credentials, and WireGuard private/preshared keys remain out-of-band
  (`ignore_changes`).

## Verification

```sh
nix build .#checks.x86_64-linux.homelab-configuration --no-link --accept-flake-config
```
