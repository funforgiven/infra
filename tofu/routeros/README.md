# RouterOS fabric (`tofu/routeros`)

Declarative OpenTofu root managing the RouterOS core edge router (`ccr`) and
core 25 Gb/s fabric switch (`crs`) over source-restricted HTTPS REST API
(`www-ssl`) with verified local ECDSA P-256 CA certificates and client-side
encrypted R2 state (`pbkdf2` + `aes_gcm`, `use_lockfile = true`).

## Safety boundary

- **Workstation-only, strictly manual:** Never runs in GitHub Actions or K3s
  `tofu-controller`; router credentials stay in workstation SOPS ciphertext.
- **Out-of-band recovery & secrets:** Direct rescue port addresses
  (`ether8` / `ether1`), PPPoE credentials, and WireGuard private/preshared keys
  remain out-of-band (`ignore_changes`), so OpenTofu never writes secrets into
  state or drops rescue access.
- **Dead-man's-switch rollback:** Run applies via `nix run .#routeros-tofu -- apply`
  in `infra-private`. The wrapper saves a pre-apply RouterOS backup, arms a
  7-minute `/system/scheduler` auto-restore timer on both devices, runs
  `tofu apply`, verifies REST API, DNS, WAN, and BGP health, and disarms the
  timer only after all checks pass.

## Usage (from `infra-private`)

```sh
nix run .#routeros-tofu -- plan
nix run .#routeros-tofu -- apply
```
