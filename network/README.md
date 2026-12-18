# Physical network automation

RouterOS edge routing and 25 Gb/s fabric switching are managed declaratively
with OpenTofu ([`tofu/routeros`](../tofu/routeros/README.md)), while the
interim access switch uses the thin Omada API adapter here until hardware
replacement. See the [RouterOS runbook](routeros.md).

Neither tool owns firmware upgrades, device resets, adoption, or controller
objects absent from its input.

## RouterOS

`tofu/routeros` consumes `infra-private/tofu/routeros/routeros.tfvars.json` over
source-restricted HTTPS REST API (`www-ssl`, verified against a local ECDSA
P-256 CA) with client-side encrypted Cloudflare R2 state. Run plans and guarded
applies manually from `infra-private`:

```sh
nix run .#routeros-tofu -- plan
nix run .#routeros-tofu -- apply
```

`apply` automatically saves an encrypted pre-apply RouterOS backup, arms a
7-minute `/system/scheduler` dead-man's-switch auto-restore timer on both
devices, verifies REST API, DNS, WAN, and BGP health after apply, and disarms
the timer only on success. Rescue ports (`ether8` / `ether1`), PPPoE
credentials, and WireGuard private/preshared keys stay out-of-band.

## Omada

`omada_reconcile.py` consumes `omada-network.yaml`. It manages the declared
switch-only networks, profiles and port assignments for the exact configured
site and switch. The version-2 `scope: switch-only` input never reads or mutates
AP/WLAN objects. UniFi owns WLANs; see the
[UniFi README](../cluster/apps/unifi/README.md). The controller UI owns the
switch management interface because the public API does not expose it.

The adapter:

- accepts credentials only as JSON on standard input;
- requires HTTPS and the system trust store;
- refuses redirects and deletion;
- plans by default; and
- polls readable state after a write.

Use `--apply` only after reviewing the plan. The switch-only input does not
access PSKs or configure SSIDs.
