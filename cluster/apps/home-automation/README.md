# Home automation

Home Assistant, Zigbee2MQTT, Mosquitto, and an optional OpenThread Border Router
run in Kubernetes with a secondary Multus macvlan attachment onto the IoT VLAN
and a dedicated HTTP-only MetalLB LoadBalancer Service on the services VLAN.

## Architecture

- **Gateway path**: `https://home.<domain>` -> MetalLB VIP -> Envoy Gateway -> Home Assistant `:8123` on `eth0`.
- **LAN path**: Dedicated MetalLB LoadBalancer on `<home-assistant-vip>:8123` (trusted VLAN / admin WireGuard only).
- **IoT path**: Static macvlan interface (`net1`) on the IoT VLAN with a pod-scoped nftables firewall (`config/iot-firewall.nft`) restricting outbound/inbound device access.
- **Zigbee2MQTT**: Connects to a network Zigbee coordinator (`config/radios.env`) over TCP and publishes via local Mosquitto (`127.0.0.1:1883`). Frontend is served at `https://zigbee.ops.<domain>/` via the `management` gateway.
- **Thread / Matter**: Optional OTBR StatefulSet (`thread.yaml`) attaching an Ethernet RCP coordinator (`config/thread.env`).
- **Baked OCI image**: `image/Dockerfile` (built via Argo `WorkflowTemplate/home-assistant-build` into Harbor `homelab/home-assistant` and digest-pinned by Flux Image Automation) bakes pinned `homeconnect_ws` + `homeconnect-websocket`, `daikin_onecta` with `image/onecta-application-credentials.py` (`HOME_EXTERNAL_URL`), and Lovelace frontend JS assets so pod startup runs 100% offline.
- **Private overlay**: Credentials (`credentials.sops.yaml`), personal dashboards, room layouts, and device-specific automations live in `infra-private/cluster/apps/home-automation/`.
