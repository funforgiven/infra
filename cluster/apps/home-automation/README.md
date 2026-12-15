# Home automation

Use the private `cluster/apps/home-automation/README.md` for pairing,
device settings and recovery. Keep one writer per Zigbee network and
Matter fabric. Restore both [application](scripts/backup.py) and
[Thread](scripts/thread-recovery.py) state before enabling radios.

[NetworkPolicy](network-policy.yaml) covers the primary interface. The
secondary [IoT attachment](network-attachment.yaml) needs separate
[application](config/iot-firewall.nft) and [Thread](config/thread-firewall.nft)
firewalls. Keep MQTT and Matter management on loopback.
