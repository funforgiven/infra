from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[2]
INVENTORY = ROOT / "network/inventory/network-inventory.yaml"
HOST_INVENTORY = (
    ROOT / "nix/hosts/cluster/inventory.json"
    if (ROOT / "nix/hosts/cluster/inventory.json").is_file()
    else ROOT / "nix/hosts/cluster/inventory.example.json"
)
HOST_KEYS = ROOT / "machines/ssh-host-keys.json"
INTERNAL_DNS = ROOT / "cluster/infrastructure/dns/configmap.yaml"
PLAYBOOK = ROOT / "network/reconcile-routeros.yaml"
CLUSTER_BASE = (
    ROOT / "vendor/infra/cluster"
    if (ROOT / "vendor/infra/cluster").is_dir()
    else ROOT / "cluster"
)
FACTORIO_WORKLOAD = CLUSTER_BASE / "apps/factorio/factorio.yaml"
ANSIBLE_CONFIG = ROOT / "network/ansible.cfg"


class NetworkInventoryContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        inventory = yaml.safe_load(INVENTORY.read_text())
        cls.root = inventory["all"]
        cls.switch_name, cls.switch = next(
            iter(cls.root["children"]["core_switch"]["hosts"].items())
        )
        cls.router_name, cls.router = next(
            iter(cls.root["children"]["core_router"]["hosts"].items())
        )
        cls.inventory_doc = json.loads(HOST_INVENTORY.read_text())
        cls.host_inventory = cls.inventory_doc["hosts"]
        cls.host_keys = (
            json.loads(HOST_KEYS.read_text()) if HOST_KEYS.is_file() else None
        )
        cls.internal_dns = "\n".join(
            value
            for document in yaml.safe_load_all(INTERNAL_DNS.read_text())
            if document["kind"] == "ConfigMap"
            for value in document.get("data", {}).values()
        )
        cls.playbook = PLAYBOOK.read_text()
        factorio_documents = list(yaml.safe_load_all(FACTORIO_WORKLOAD.read_text()))
        cls.factorio_service = next(
            document
            for document in factorio_documents
            if document["kind"] == "Service"
        )
        cls.ansible_config = ANSIBLE_CONFIG.read_text()

    def test_routeros_connections_use_standard_pinned_host_keys(self) -> None:
        self.assertEqual("admin", self.root["vars"]["ansible_user"])
        for name, host in {
            self.switch_name: self.switch,
            self.router_name: self.router,
        }.items():
            self.assertEqual(
                f"/run/secrets/homelab-routeros-{name}-login-password",
                host["routeros_login_password_file"],
            )
            if self.host_keys is not None and name in self.host_keys:
                self.assertEqual(
                    [host["ansible_host"]], self.host_keys[name]["hostNames"]
                )
                self.assertTrue(self.host_keys[name]["publicKey"].startswith("ssh-"))
        self.assertIn("host_key_checking = True", self.ansible_config)
        self.assertIn("host_key_auto_add = False", self.ansible_config)

    def test_cloud_fabric_has_unique_two_member_bonds(self) -> None:
        fabric = self.switch["crs_cloud_fabric"]
        bonds = fabric["server_bonds"]
        self.assertEqual(len(self.host_inventory), len(bonds))
        self.assertEqual("802.3ad", fabric["bond_policy"]["mode"])
        self.assertEqual(9000, fabric["bond_policy"]["mtu"])
        self.assertEqual(9216, fabric["bond_policy"]["l2_mtu"])
        ports = [
            member["switch_port"] for bond in bonds for member in bond["members"]
        ]
        self.assertTrue(all(len(bond["members"]) == 2 for bond in bonds))
        self.assertEqual(len(ports), len(set(ports)))

    def test_router_preserves_trunks_and_separates_isolated_lan_ports(self) -> None:
        lan = self.router["routeros_lan"]
        isolated = self.router["routeros_isolated_lan"]
        vlans = {row["id"]: row for row in lan["bridge_vlans"]}
        self.assertEqual([lan["bridge"]], vlans[isolated["vlan_id"]]["tagged"])
        self.assertEqual(isolated["ports"], vlans[isolated["vlan_id"]]["untagged"])
        reserved = set(lan.get("reserved_ports", []))
        for vlan_id, row in vlans.items():
            self.assertFalse(set(row["tagged"]) & set(row["untagged"]))
            self.assertFalse(reserved & set(row["tagged"] + row["untagged"]))
            if vlan_id == isolated["vlan_id"]:
                continue
            self.assertFalse(
                set(isolated["ports"]) & set(row["tagged"] + row["untagged"])
            )
            membership = row["untagged"] if vlan_id == 1 else row["tagged"]
            self.assertTrue(set(lan["trunk_ports"]) <= set(membership))

    def test_lan_port_tag_preserves_preflight_and_limits_writes(self) -> None:
        def selected_tasks(*arguments: str) -> str:
            return subprocess.run(
                [
                    "ansible-playbook",
                    "--list-tasks",
                    "--limit",
                    "core_router",
                    *arguments,
                    "reconcile-routeros.yaml",
                ],
                cwd=PLAYBOOK.parent,
                check=True,
                capture_output=True,
                text=True,
            ).stdout

        readonly = selected_tasks()
        selected = selected_tasks("--tags", "lan-ports")
        mutation = (
            "Reconcile isolated client LAN routing and DHCP before enabling access ports"
        )
        self.assertNotIn(mutation, readonly)
        self.assertIn("Read the core router LAN ports and VLANs", readonly)
        self.assertIn(mutation, selected)
        self.assertLess(
            selected.index("Read the core router LAN ports and VLANs"),
            selected.index(mutation),
        )

    def test_static_leases_and_rules_are_unique(self) -> None:
        leases = self.router["routeros_static_leases"]
        self.assertEqual(len(leases), len({row["comment"] for row in leases}))
        self.assertEqual(len(leases), len({row["address"] for row in leases}))
        self.assertEqual(len(leases), len({row["mac_address"] for row in leases}))
        rules = self.router["routeros_access_rules"]
        self.assertEqual(len(rules), len({row["comment"] for row in rules}))
        forwards = self.router["routeros_port_forwards"]
        self.assertEqual(len(forwards), len({row["comment"] for row in forwards}))
        factorio_ports = {
            str(port["port"]) for port in self.factorio_service["spec"]["ports"]
        }
        self.assertTrue(
            any(
                row["protocol"] == "udp" and str(row["to_port"]) in factorio_ports
                for row in forwards
            )
        )

    def test_bgp_tag_preserves_preflight_and_limits_writes(self) -> None:
        bgp = self.router["routeros_bgp"]
        self.assertNotEqual(bgp["local_asn"], bgp["peer_asn"])
        self.assertEqual(len(self.host_inventory), len(bgp["peers"]))
        self.assertEqual(
            {host["management"] for host in self.host_inventory.values()},
            {peer["address"] for peer in bgp["peers"]},
        )

        def selected_tasks(*arguments: str) -> str:
            return subprocess.run(
                [
                    "ansible-playbook",
                    "--list-tasks",
                    "--limit",
                    "core_router",
                    *arguments,
                    "reconcile-routeros.yaml",
                ],
                cwd=PLAYBOOK.parent,
                check=True,
                capture_output=True,
                text=True,
            ).stdout

        readonly = selected_tasks()
        selected = selected_tasks("--tags", "bgp")
        mutation = "Reconcile Kubernetes BGP peer connections"
        self.assertNotIn(mutation, readonly)
        self.assertIn("Read current Kubernetes BGP state", readonly)
        self.assertIn(mutation, selected)
        self.assertLess(
            selected.index("Read current Kubernetes BGP state"),
            selected.index(mutation),
        )
        self.assertIn("Prove every Kubernetes BGP peer connection", selected)
        self.assertNotIn("Reconcile Git-owned WAN port forwards\t", selected)


if __name__ == "__main__":
    unittest.main()
