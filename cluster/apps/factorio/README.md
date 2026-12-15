# Factorio Space Age

Factorio runs as one stateful workload in the homelab cluster. This is a
single-writer simulation, so high availability means rescheduling its RBD volume
on another node rather than running unsafe active replicas.

See the [server and Service](factorio.yaml) for the client version,
expansions and network policy.

The server is published in Factorio's public multiplayer browser as `Homelab
Space Age`. Joining requires both a verified Factorio account and the
separately shared game password. Friends need Space Age; the normal Steam stable
branch supplies the matching client. RCON binds only to pod
loopback and is never part of a Service or RouterOS forward.

The automatic administrator list is empty so privileged operations stay
confined to loopback RCON from an authenticated Kubernetes
session, for example:

```console
kubectl -n games exec statefulset/factorio -c factorio -- \
  /bin/rcon /players
```

Grant persistent in-game administrator rights only as a reviewed operational
change, even though player names are verified.

From any local LAN, use the public game browser; the trusted VLAN may also
direct-connect to `<factorio-vip>:34197`. Remote friends use the public game
browser or direct-connect to the site's public IP on port `34197`. The WAN path
forwards UDP 34197 to the Cilium VIP. The CNI may randomize an outbound probe's
source port, so a narrow CCR source-NAT rule pins only VIP-originated UDP
traffic to destination port 34197 back to public source port 34197. Factorio's
public endpoint detection therefore advertises the same port accepted by the
inbound rule. A UDP-only NAT reflection lets local LAN clients use that same
public endpoint. Save-archive verification runs continuously for observability but
does not control game readiness; only the Factorio process can remove the
player endpoint from service.

## Backup and recovery

Before every scheduled Velero backup, the pod hook runs `/server-save velero`
over loopback RCON. Factorio completes `velero.zip` before Kopia copies the
volume to [R2](../../infrastructure/velero/schedules/README.md). Twelve ten-minute in-volume autosaves
provide a separate two-hour operational rollback window.

The monthly restore check also maps `games` to an isolated
`games-restore` namespace. The restored StatefulSet recognizes that it is not
in the production namespace and refuses to launch the game server; its
integrity sidecar tests every recovered save archive before the check can
succeed.

Before a version or mod change, create and inspect an on-demand backup:

```console
velero --namespace velero-v2 backup create factorio-before-change \
  --from-schedule services-daily --wait
velero --namespace velero-v2 backup describe factorio-before-change --details
velero --namespace velero-v2 backup logs factorio-before-change
```

Do not accept an upgrade until the backup is `Completed` and an isolated
restore has passed. Factorio saves are forward-migrated; rolling the container
image back does not make a newer world compatible with an older server.
