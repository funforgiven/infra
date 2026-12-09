# Physical network automation

This component contains the RouterOS Ansible playbook and the Omada API
adapter. Both read desired state from `network/inventory/` (synthetic examples
here; live inventory in `infra-private/network/inventory/`) and default to
inspection only. See the [RouterOS runbook](routeros.md).

Neither tool owns firmware upgrades, device resets, adoption, or controller
objects absent from its input.

## RouterOS

`reconcile-routeros.yaml` consumes `network-inventory.yaml` and manages:

- core-switch server bonds, bridge ports, and cluster VLANs;
- server-port speed, FEC, LACP, and MTU settings;
- core-router bridge VLAN membership, switch trunks, and isolated client VLAN
  routing/DHCP;
- direct AP hybrid ports (native management VLAN plus tagged WLAN VLANs);
- bidirectional inter-VLAN peer allow rules declared in inventory;
- management VLAN DHCP, declared static leases, and lease-scoped controller
  discovery through DHCP option 43;
- private split-DNS forwarding and controller A records;
- admin WireGuard interface and firewall rules;
- declared WAN destination NAT, NAT reflection, source-port pins, and matching
  forward-filter rules; and
- the services-VLAN provider gateway and related forwarding/NAT rules.

The core-switch bridge, core-router management VLAN interface/address, and
`allow-remote-requests=yes` must already exist. The playbook checks those
prerequisites but does not manage them. Removing an item from inventory does
not delete the corresponding live RouterOS object.

RouterOS SSH passwords are read from user-owned mode-`0400` sops-nix files.
Enroll WireGuard identities and PSKs over serial or a directly attached rescue
port. The playbook compares the interface public key and a router-local SHA-512
fingerprint of each enrolled PSK before applying public settings. Public SSH
host keys come from `infra-private/machines/ssh-host-keys.json`; automatic SSH
host-key enrollment is disabled.

RouterOS 7.x sends a terminal-position query discarded by the upstream Ansible
terminal filter. The local `homelab.routeros` adapter handles only that
negotiation and delegates everything else to the pinned upstream plugin.

Run the component tests and syntax check with:

```sh
nix build .#checks.x86_64-linux.homelab-python \
  .#checks.x86_64-linux.homelab-routeros-syntax \
  --no-link --accept-flake-config
```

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

## Removing old network rows

Inventory may list retired VLANs and legacy filter rules for explicit cleanup;
dropping a desired row does not delete the live object. The `retire-legacy` tag
deletes only rows whose captured identity matches and is never selected by
`apply`:

```sh
ansible-playbook reconcile-routeros.yaml --tags retire-legacy \
  --extra-vars migration_exports_verified=true
```
