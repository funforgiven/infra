import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validate import require_inventory_copies

INVENTORY = {
    "cluster": {"apiVip": "10.0.0.128", "apiName": "cluster-api.mgmt.ops.example.invalid"},
    "hosts": {"a": {"management": "10.0.0.10", "ceph": "10.0.1.10"}},
}


def objects(vip="10.0.0.128", record="10.0.0.10", mon="10.0.1.10"):
    zone = f"{record} a.mgmt.ops.example.invalid\n10.0.0.128 cluster-api.mgmt.ops.example.invalid\n"
    return {
        ("ConfigMap", "kube-system", "cilium-values"): {"kind": "ConfigMap", "data": {"values.yaml": f"k8sServiceHost: {vip}\n"}},
        ("ConfigMap", "network-services", "internal-coredns"): {"kind": "ConfigMap", "data": {"management.hosts": zone}},
        ("Node", "", "a"): {"kind": "Node", "metadata": {"name": "a", "annotations": {"network.rook.io/mon-ip": mon}}},
    }


class InventoryCopies(unittest.TestCase):
    def test_matching_copies_pass(self):
        require_inventory_copies(INVENTORY, objects())

    def test_recovery_hosts_cannot_replace_an_endpoint_or_shadow_an_issuer(self):
        for fqdn in ("a.mgmt.ops.example.invalid", "id.example.invalid", "music.ops.example.invalid"):
            candidate = objects()
            config = candidate[("ConfigMap", "network-services", "internal-coredns")]
            config["data"]["management.hosts"] += f"10.0.0.15 {fqdn}\n"
            with self.subTest(fqdn), self.assertRaisesRegex(ValueError, "DNS"):
                require_inventory_copies(INVENTORY, candidate)

    def test_drift_is_rejected(self):
        for drift, message in [({"vip": "10.0.0.1"}, "Cilium"), ({"record": "10.0.0.9"}, "DNS"), ({"mon": "10.0.1.9"}, "Ceph")]:
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                require_inventory_copies(copy.deepcopy(INVENTORY), objects(**drift))


if __name__ == "__main__":
    unittest.main()
