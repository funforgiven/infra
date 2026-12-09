# BeamNG.Earth

The homelab runs one BeamNG.Earth 1.10.1-beta dedicated server in `games` using
the upstream BeamMP bundle. The Ceph volume holds the server configuration and
the plugin's shared road plans and baked packs. The launcher running on each
player's computer generates the world tiles.

Players start BeamNG.drive with the matching BeamNG.Earth launcher, choose
**More → BeamMP → Direct Connect**, and enter the site's public IPv4 address and
port `30814`. Guests can join. Each player can spawn up to 32 vehicles,
including player cars, AI traffic, and parked cars. The core router forwards TCP and
UDP `30814` to the MetalLB VIP (`CLUSTER_BEAMNG_VIP:30814`) and reflects the public endpoint for LAN
clients. The trusted LAN can also connect directly to the MetalLB address.

`BEAMMP_PRIVATE=true` and `BNGE_LISTED=false` keep the server unlisted. BeamMP's
configuration requires a nonempty AuthKey, so this private server uses a
placeholder. Players only need the matching launcher and the address.

Check the server with `kubectl -n games logs statefulset/beamng-earth` for the
plugin startup message. After a change, verify a Direct Connect join from
outside the LAN so the test covers the WAN forwarding as well.

To upgrade, pin the new upstream image tag and digest, then ask players to
update their BeamNG.Earth app to the same release.
