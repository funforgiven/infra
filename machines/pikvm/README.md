# Out-of-band IP-KVM

Out-of-band console access for bare-metal servers uses dedicated IP-KVM hardware
placed on the isolated management VLAN, paired with multi-port KVM switch
extenders where multiple servers share a single IP-KVM unit.

Concrete device models, management VLAN IP assignments, switch port cabling,
and per-port server-to-hardware mappings are maintained exclusively in
`infra-private/machines/pikvm/README.md` and `infra-private/docs/hardware-inventory.md`.

## Security & operational guidelines

- Place IP-KVM management interfaces on the dedicated management VLAN with no direct WAN exposure.
- Restrict HTTPS and SSH access to operator workstations and the admin WireGuard VPN via core-router ACLs.
- Use out-of-band console access to verify initial SSH host keys before recording them in `infra-private/machines/ssh-host-keys.json` and for bare-metal NixOS installation (`nixos-anywhere` / rescue media).
- Keep IP-KVM credentials SOPS-encrypted in `infra-private/secrets/`.
