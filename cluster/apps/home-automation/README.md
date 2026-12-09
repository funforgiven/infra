# Home automation

Home Assistant, Zigbee2MQTT, Mosquitto, and an optional OpenThread Border Router
run in Kubernetes with a secondary Multus macvlan attachment onto the IoT VLAN
and a dedicated HTTP-only MetalLB LoadBalancer Service on the services VLAN.

## Architecture

- **Gateway path**: `https://home.<domain>` -> MetalLB VIP -> Envoy Gateway -> Home Assistant `:8123` on `eth0`.
- **LAN path**: Dedicated MetalLB LoadBalancer on `<home-assistant-vip>:8123` (trusted VLAN / admin WireGuard only).
- **IoT path**: Static macvlan interface (`net1`) on the IoT VLAN with a pod-scoped nftables firewall (`config/iot-firewall.nft`) restricting outbound/inbound device access.
- **Zigbee2MQTT**: Connects to a network Zigbee coordinator (`config/radios.env`) over TCP and publishes via local Mosquitto (`127.0.0.1:1883`). Frontend is served at `/zigbee2mqtt/`.
- **Thread / Matter**: Optional OTBR StatefulSet (`thread.yaml`) attaching an Ethernet RCP coordinator (`config/thread.env`).
- **HVAC OAuth helper**: Custom OAuth callback extension (`scripts/onecta-application-credentials.py`) using `HOME_EXTERNAL_URL`.
- **Private overlay**: Credentials (`credentials.sops.yaml`), personal dashboards, room layouts, and device-specific automations live in `infra-private/cluster/apps/home-automation/`.
