# RouterOS fabric

The CCR2004 is the routed edge and the CRS510 is the 25 Gb/s east-west
fabric. The Omada-managed SG3210XHP-M2 connects copper endpoints and the
CCR/CRS uplinks.

There are two inputs:

- `../network/network-inventory.yaml` is the RouterOS inventory: device
  identity, server bonds/VLANs, link policy, provider routing, declared
  static DHCP leases, cluster DNS forward, WireGuard administration
  routes, and destination-scoped Mullvad egress.
- `components/homelab/network-automation/reconcile-routeros.yaml` applies it
  until a RouterOS Terraform provider replaces the Ansible playbook.

Device exports belong in encrypted backups, not in the desired-state tree.

The cluster network and MTU design is in
[the architecture](../../../docs/ARCHITECTURE.md). Omada state is documented by
its compact desired-state file and reconciler.

## Physical map

| Device | Port | Role |
| --- | --- | --- |
| CCR2004 | `ether1` | TurkNet ONT, VLAN 35 PPPoE |
| CCR2004 | `ether8` | direct rescue, `192.168.88.1/24` |
| CCR2004 | `ether2` | prepared replacement for the SG3210XHP-M2 port 1 trunk |
| CCR2004 | `ether3/4` | HOUSEMATE access, untagged VLAN 70 |
| CCR2004 | `ether5` | second U7 Pro Max `A4:F8:FF:8E:53:5C` through a UniFi 30 W PoE+ adapter; untagged management VLAN 90, tagged WLAN VLANs 10/50; reserved `10.21.90.7` |
| CCR2004 | `ether15` | current SG3210XHP-M2 port 1 routed trunk (move to `ether2` when recabled) |
| CCR2004 | `ether16` | hybrid connection (to be recabled) |
| CRS510 | `sfp28-1` | SG3210XHP-M2 port 9 routed uplink |
| CRS510 | `sfp28-2` | direct admin workstation; tagged VLANs 10 and 20 |
| CRS510 | `sfp28-3/4` | `bond-server1`, `taleggio` |
| CRS510 | `sfp28-5/6` | `bond-server2`, `asiago` |
| CRS510 | `sfp28-7/8` | `bond-server3`, `pecorino` |
| CRS510 | `ether1` | direct rescue, `192.168.89.2/24` |
| SG3210XHP-M2 | port 6 | U7 Pro Max `74:F9:2C:3C:99:F7`; untagged management VLAN 90, tagged WLAN VLANs 10/50; reserved `10.21.90.6` |
| SG3210XHP-M2 | port 3 | Windows desktop `gorgonzola`, GMKtec NucBox K8 Plus, Ethernet MAC `C8:FF:BF:04:46:7B`; untagged trusted VLAN 10 |
| SG3210XHP-M2 | port 7 | PiKVM V4 Plus `burrata`, MAC `88:A2:9E:41:73:2C`; VLAN 90 DHCP reservation `10.21.90.8`; two PiKVM Switch units |

CCR ports 2 and 15 both carry native VLAN 1 and tagged VLANs 10, 20, 40, 50,
60, and 90. Move the Omada uplink cable from 15 to 2 when ready; port 15 stays
configured until then. VLAN 40 bridge membership is
owned by the LAN port reconciler along with the other CCR bridge VLAN rows.

Ports 3 and 4 share HOUSEMATE VLAN 70 (`10.21.70.0/24`), separate from GUEST
VLAN 60. They accept untagged client traffic, use PVID 70 and ingress filtering,
and reject VLAN-tagged client traffic. The gateway and DNS server are
`10.21.70.1`; DHCP leases `10.21.70.100–199` for one day. Devices on these two
ports can communicate with each other and reach the internet. Four
forward rules allow Steam traffic in both directions between HOUSEMATE
(`10.21.70.0/24`) and TRUSTED (`10.21.10.0/24`): TCP 27040 for transfers and
UDP 27031–27036 for discovery. Each rule matches both subnets and both VLAN
interfaces. Other traffic follows the normal forward policy, and router
administration is governed separately by the input firewall. The public game
port reflections are available through `INFRA-LAN`.

Steam local transfers use TCP 27040 and UDP 27031–27036 for discovery. Both
clients must enable local transfers for friends (or any user), and their host
firewalls must permit them. The workstation NixOS configuration enables
`programs.steam.localNetworkGameTransfers.openFirewall`. Routed access does not
relay subnet broadcasts; Steam discovery and an actual transfer still need to
be checked between the two running clients. See
[Valve's local-transfer requirements](https://help.steampowered.com/en/faqs/view/46BD-6BA8-B012-CE43).

All server links use forced `25G-baseCR`, RS-FEC (`fec91`), active/fast
802.3ad, minimum links 1, layer-3+4 hashing, and MTU 9000. Cable make/model is
not part of the desired state.

VLAN 20 goes to the routed/admin uplinks, Ceph VLAN 30 stays on the CRS server
bonds, and VLAN 40 runs through Omada ports 1/9 to the CCR provider gateway at
MTU 1500; WAN NAT uses the 1492-byte PPPoE path MTU. The CCR's 1 Gb/s core
uplink is not an east-west path.

The CCR desired state contains exactly one split-DNS row: a `FWD` entry for
`cloud.fahrican.com` and all subdomains to the internal CoreDNS service at
`10.21.20.129`. The read-only preflight requires
`allow-remote-requests=yes`; the playbook does not own that router-wide
setting. Mutation uses the same `apply` tag as the other
CCR resources and proves the row's unique comment, name, type, target,
subdomain match, and enabled state afterward.

Syncthing reaches the primary workstation through Git-owned TCP and QUIC
destination-NAT rules on port `22000`. They forward to the workstation's stable
VLAN-10 reservation `10.21.10.20`; the Syncthing GUI is not exposed.

Factorio reaches the services cluster through one Git-owned UDP destination-NAT
rule. WAN port `34197` is forwarded without translation to the dedicated MetalLB
VIP `10.21.40.123:34197`. A matching destination-specific
forward-filter rule admits only that translated flow; RCON is not forwarded.
The server is published through Factorio's matching service and joining requires
both a verified Factorio account and the shared game password. The automatic
in-game administrator list is empty so privileged operations stay confined to
loopback-only RCON. One UDP-only NAT-reflection rule lets local LAN interfaces
use the same public address and port as WAN players; it matches only a local
non-LAN destination address and does not grant general inter-VLAN access.

Valheim uses the same forwarding model at `10.21.40.124`, with UDP ports
`2456-2457` unchanged for game traffic and Steam queries. Its own LAN reflection
rule lets local players use the public endpoint. Joining requires the Valheim
game password; no administration ports are forwarded.

## OTOTOY Mullvad egress

The CCR2004 terminates a separate Mullvad WireGuard client interface named
`wg-mullvad-jp`. Only traffic entering from `vlan10-trusted` with destination
`210.135.96.195/32`, the declared address of `ototoy.jp`, uses the
`mullvad-ototoy` routing table and the Osaka `jp-osa-wg-102` exit. DNS and all
other traffic continue through TurkNet. The routing rule uses
`lookup-only-in-table`, so loss of the Mullvad route fails closed instead of
falling back to the direct ISP path.

The Mullvad client private key is a user-owned `0400` sops-nix runtime secret;
only its path, assigned tunnel address, server public key, and public endpoint
are declared in inventory. If OTOTOY's public address changes, update the
inventory destination and recheck DNS, the WireGuard handshake, HTTPS, and
the observed Japanese exit before applying the new `/32`.

## Wowhead Mullvad egress

`wg-mullvad-us` uses the New York `us-nyc-wg-301` exit and the
`mullvad-wowhead` routing table for IPv4 Wowhead traffic from TRUSTED VLAN 10
(`10.21.10.0/24`) and HOUSEMATE VLAN 70 (`10.21.70.0/24`). It reuses the
registered Mullvad device key and tunnel address with a separate local UDP
port and server peer. The Japan tunnel continues to serve OTOTOY independently.

Wowhead uses changing CDN addresses. RouterOS DNS `FWD` records for
`wowhead.com` and `wow.zamimg.com`, including subdomains, populate the
`infra-wowhead` address list from DNS answers. FQDN address-list entries also
refresh the apex, `www`, `nether`, and asset host without waiting for client
queries. Clients should use their VLAN gateway for DNS; encrypted or external
DNS can return different CDN addresses that the router has not learned.
The rules match destination IP addresses, so another hostname sharing an address
in the list also uses the US exit from these two VLANs.

Each VLAN's classifier checks both its ingress interface and source subnet.
Connection marks keep active sessions on the US route across DNS expiry;
outbound NAT and TCP MSS clamping apply to those marked connections. A backup
blackhole default route and an early forward guard prevent marked connections
from falling back to the ISP if the tunnel route disappears. Other VLANs and
destinations keep their normal routing. Existing browser connections must
reconnect to pick up the new policy.

Inspect with the default read-only run and apply only this egress with
`--limit core_router --tags wowhead`. Verify the US peer's handshake, the
resolved address list, HTTPS to both the site and asset host, and the two VLANs'
classifier/routing counters. The preflight refuses active FastTrack rules,
which would bypass this policy.

## Testing the replacement Mullvad gateways

The node role defines an opt-in `mullvad-gateway.service` on Taleggio for
`jp-osa-wg-102` and Asiago for `us-nyc-wg-301`. Each node receives its own
registered WireGuard profile from its node-specific SOPS file. The pinned
Mullvad v1.0.6 utility negotiates Classic McEliece and ML-KEM-1024 with the
relay and installs an ephemeral WireGuard identity and PSK. Its release
signature was checked against the Mullvad RSW key
`10241484929EEC4248D6F68035332B90D3936CAE`. The package pins the archive
and extracted executable by SHA-256. [Mullvad's guide](https://mullvad.net/en/help/quantum-resistant-tunnels-with-wireguard)

On a node running this configuration, start the test explicitly. Startup
succeeds after a client in a second namespace reaches the expected Mullvad
exit over both IPv4 and IPv6. The gateway permits forwarding from that client's
veth through the upgraded tunnel. WireGuard's UDP socket uses the existing
host network. The service has private routes, nftables rules and namespace
mounts, and stops both namespaces together. The service checks the PSK, ephemeral public key and handshake age every
minute and retests both authenticated exits every five minutes. Loss of the
PSK, return of the registered key, a handshake older than five minutes, or a
failed exit check ends the service and tears down forwarding. Systemd retries
30 seconds later with a new negotiation using the registered identity.

```sh
sudo systemctl start mullvad-gateway
sudo systemctl is-active mullvad-gateway
sudo journalctl -u mullvad-gateway --no-pager -n 10
sudo systemctl stop mullvad-gateway
```

On 5 December 2026 a one-shot test on each node verified both IP families,
then lowered its own WireGuard link and confirmed that neither family could
reach the public endpoint. Both tests removed their private namespaces and
profiles. Each node also passed a fresh service startup through systemd's
credential directory, readiness notification and explicit stop. Host routes
and K3s invocation IDs matched the pre-test state.

The current router policy still directs production traffic to its existing
peers. Attaching a server-VLAN ingress and selecting it for routed traffic
are separate changes. Validate addresses against live DHCP leases, MetalLB
and static reservations, then run duplicate-address detection. Test the
alternative next hop with one source and a specific destination before moving
either policy table. Preserve the existing location-specific selectors,
return routes and fail-closed filters. Keep the previous tables and a
verified router management session available during that switch.

## Remote administration

Native MikroTik WireGuard is the infrastructure recovery path. Keep its client
configuration, direct management addresses and recovery credentials available
without Kubernetes, ZITADEL or NetBird. Everyday private service access uses
[NetBird](../cluster/apps/netbird/README.md); adding a normal service client
does not add a RouterOS WireGuard peer. The router only forwards NetBird's public
STUN port (UDP 3478) and the public HTTPS gateway traffic.

The CCR2004 terminates the split-tunnel `wg-admin` network at
`10.21.91.1/24`, UDP port `51820`, MTU `1420`. It is not added to a trusted
interface list and is not NATed toward the internet. Firewall rules allow only
DNS on the CCR, SSH to the three NixOS hosts, HTTPS to the private and personal
services Gateways, the homelab Kubernetes API at `10.21.20.128`, and the declared
management ports for the CCR, CRS, PiKVM, UniFi AP, and Omada switch.

Each administrator device supplies its own WireGuard public key and receives a
unique SOPS-encrypted preshared key. Add the public key and sops-nix runtime
path under `routeros_wireguard.peers` in `network-inventory.yaml`, using a
unique `/32` from `10.21.91.0/24`; never commit the client private or preshared
key as plaintext. A client routes only `10.21.20.0/24`, `10.21.40.0/24`,
`10.21.90.0/24`, and `10.21.91.1/32` through the tunnel and
uses `10.21.91.1` for private DNS. The stable `10.21.40.122` services Gateway
fronts every personal service hostname, so publishing another application on
that Gateway does not require another WireGuard route or firewall rule.

The mail administration backend is an isolated peer on the same WireGuard
interface at `10.21.91.3/32`. Only the three server management egress addresses
`10.21.20.10/32`, `.11/32` and `.12/32` may reach its port 8080; Envoy admits end users to that route only from the admin
VPN. Early input and forward drops prevent the mail peer from initiating any
router or homelab connection, while established replies continue normally. Its
preshared key is in `secrets/mail-vpn.yaml`, exposed by sops-nix at the declared
runtime path. The private mail route uses the services Gateway and does
not change administrator client routes.

## Reconciliation

Enter the repository shell and validate the standard Ansible/YAML/Python
surfaces:

```sh
nix develop --accept-flake-config
cd components/homelab/network-automation
python3 -m unittest discover -s tests -p 'test_*.py' -v
ansible-playbook --syntax-check reconcile-routeros.yaml
```

The default run is read-only:

```sh
ansible-playbook reconcile-routeros.yaml
```

`--tags apply` enables writes. Apply one device at a time with its
direct rescue path available:

```sh
ansible-playbook reconcile-routeros.yaml --limit core_switch --tags apply
ansible-playbook reconcile-routeros.yaml --limit core_router --tags apply
```

Use `--limit core_router --tags mullvad` to select only the destination-scoped
Mullvad objects while keeping the standard read-only CCR preflight. Use
`--limit core_router --tags wowhead` to select just the US Wowhead egress for
TRUSTED and HOUSEMATE.
Use `--limit core_router --tags lan-ports` to reconcile the CCR bridge VLANs,
the Omada trunks (ports 15 and 2), direct AP ports, and the housemate network and access
ports after the read-only preflight. This tag enables writes; omit it for
inspection only.
Use `--limit core_router --tags ap-ports` to reconcile the bridge VLAN table
and direct UniFi AP ports without changing the Omada trunks or housemate
services. AP ports use PVID 90, admit tagged and untagged frames, and carry only
management VLAN 90 and WLAN VLANs 10/50. The preflight refuses another owner's
bridge port or an already-connected, unassigned Ethernet port.
Use `--limit core_router --tags lan-peers` to reconcile the four Steam client-VLAN
forward rules after preflight. This tag enables writes and verifies both rule
contents and placement before the final forward drop.
Use `--limit core_router --tags wan-port-forwards` to reconcile only the
declared Factorio/Valheim WAN/reflection and Syncthing destination-NAT rows after the
usual preflight.
Use `--limit core_router --tags static-leases` to reconcile only declared DHCP
options and reservations after the normal preflight. An extra-vars file can select the
exact `routeros_static_leases` rows. VLAN 90 stays static-only.
The second AP's reservation alone receives `infra-unifi-inform`, DHCP option
43 with value `0x01040a15287f`, directing factory-default UniFi adoption to
`10.21.40.127:8080`. Other management leases keep their options.
Use `--limit core_router --tags unifi-dns` to reconcile the exact local A record
`unifi -> 10.21.40.127`. Native adoption assigns `http://unifi:8080/inform`;
the router's LAN DNS service resolves that name after provisioning.
The preflight rejects a conflicting record owned by another service.
Use `--limit core_router --tags private-access` to reconcile and verify routed
access rules while keeping the read-only preflight. An `--extra-vars` file
containing `routeros_access_rules` can select the exact inventory rows for a
service rollout.

The playbook owns only the inventory-declared subset. It does not infer unknown
cabling or rewrite unrelated dynamic leases. Static lease activity is not
configuration, so an offline workstation or Hue Bridge does not create false
drift.

VLAN 90 reserves `10.21.90.3` for PiKVM `ricotta` through a CCR2004 static
DHCP lease on a static-only management DHCP server; no dynamic management pool
exists. The second PiKVM, V4 Plus `burrata`, reserves `10.21.90.8` for its
distinct MAC `88:A2:9E:41:73:2C`. The SG3210XHP-M2 uses the same model at
`10.21.90.5`. Omada ports 3 and 7 are untagged VLAN-90 access ports for
`ricotta` and `burrata`, respectively, so neither PiKVM needs host-side VLAN
configuration. See the [PiKVM runbook](../pikvm/README.md) for access,
credentials, and the two-switch setup on `burrata`.
The switch's sole management interface uses VLAN 90 and DHCP; other
management interfaces are disabled. If DHCP is unavailable, its direct-recovery
address is `192.168.90.5/24` with no gateway.

RouterOS 7.21.5 sends terminal-position queries that the upstream Ansible
terminal filter discards. The small local terminal adapter answers that
negotiation and keeps `community.routeros.command`. Recheck on RouterOS or
`community.routeros` upgrades; delete the adapter with the Ansible playbook
once a REST provider replaces it.

## Omada reconciliation

The Omada adapter plans by default. It receives the API credential on standard
input from SOPS:

```sh
set -o pipefail
nix run .#sops --accept-flake-config -- \
  decrypt --output-type json secrets/omada.yaml \
  | nix develop --accept-flake-config -c \
      python3 components/homelab/network-automation/omada_reconcile.py \
      --credentials-stdin
```

After reviewing the plan, add `--apply`. The input is switch-only; the
adapter does not touch APs/WLANs and never deletes controller objects. UniFi
manages the APs;
follow the [UniFi runbook](../cluster/apps/unifi/README.md).

## Secrets and identity

Device passwords and PPPoE credentials are SOPS ciphertext in
`secrets/routeros.yaml`. sops-nix exposes only narrow `0400` runtime files.
The Ansible inventory contains secret paths, never passwords. Nix renders the
public keys in `../ssh-host-keys.json` into the standard system known-hosts file;
Ansible/libssh checks it and cannot auto-enrol a replacement key.

Rotate a RouterOS login through direct console or WinBox, one device at a
time, then update its SOPS value before running automation. PPPoE credential
installation is a supervised console/WinBox step; the encrypted values in Git
are the recovery copy. Do not pass them on a command line or add a bespoke credential helper.

## Recovery

- CCR: connect directly to `ether8`, use `192.168.88.2/24`, and reach
  `192.168.88.1`.
- CRS: connect directly to `ether1`, use `192.168.89.3/24`, and reach
  `192.168.89.2`.
- Do not use remote RouterOS Safe Mode as the only rollback path; RouterOS
  7.21.5 can reset SSH and generate support output when it is entered.
- Keep a direct rescue or console path for every management, REST, bridge, or
  firewall change.
