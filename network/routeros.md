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

## DNS changes

Keep DHCP and both client networks on RouterOS. Use a local rescue console,
export the current DNS settings and rows, and rehearse restoring them first.
Check time, trusted CAs, bootstrap after a cold start, parent suffixes and
regular expressions. Test uncached answers on both client networks before and
after each step. Revert the single change on any regression.

- Verify private answers and negatives directly. Test one exact inventory name
  with `--limit core_router --tags dns-forwards -e dns_trial=<fqdn>`. Move a
  proven entry to the regular list separately. Retire an unused row only by
  its inspected identity. Never infer removal from an absent inventory entry.
- For [DoH](https://manual.mikrotik.com/docs/network-management/dns/), pin an
  independent bootstrap A for `cloudflare-dns.com` at `1.1.1.1`. Test a named,
  certificate-verified DoH-only forwarder on a disposable exact canary first.
  Require no dynamic DNS servers. The global target is
  `/ip dns set servers="" use-doh-server=https://cloudflare-dns.com/dns-query verify-doh-cert=yes`.
  Keep private FWD targets explicit. Test signed and bogus DNSSEC answers.
  Cloudflare validates upstream. Public cache misses fail during a DoH outage.

## Verification

```sh
nix build .#checks.x86_64-linux.homelab-python \
  .#checks.x86_64-linux.homelab-routeros-syntax \
  --no-link --accept-flake-config
```
