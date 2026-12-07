from pathlib import Path
import sys
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[3]
INFRA = ROOT / "cluster/infrastructure"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from manifests import chart_owner, key, release_values


class VeleroGenerations(unittest.TestCase):
    def test_releases_share_chart_and_backend_but_use_independent_locations(self):
        source = INFRA / "velero/controller"
        objects = {}
        for name in ("velero.yaml", "v2.yaml", "runtime-values.yaml"):
            for document in yaml.safe_load_all((source / name).read_text()):
                objects[key(document)] = document
        common = {"kind": "ConfigMap", "metadata": {"namespace": "velero", "name": "velero-controller-values"},
                  "data": {"values.yaml": (source / "controller-values.yaml").read_text()}}
        objects[key(common)] = common
        legacy = objects["HelmRelease", "velero", "velero"]
        protected = objects["HelmRelease", "velero", "velero-v2"]
        self.assertIs(chart_owner(protected, objects), legacy)
        self.assertEqual(protected["spec"]["targetNamespace"], "velero-v2")
        locations = []
        for release, mode, generation in ((legacy, "ReadOnly", "v1"), (protected, "ReadWrite", "v2")):
            location, = release_values(release, objects)["configuration"]["backupStorageLocation"]
            self.assertEqual(location.pop("accessMode"), mode)
            self.assertEqual(location.pop("prefix"),
                             "services/kubernetes/plugins/nixos-" + generation + "/velero")
            locations.append(location)
        self.assertEqual(*locations)

    def test_schedules_cannot_archive_kubernetes_secret_objects(self):
        for filename in ("schedules.yaml", "data-movement.yaml"):
            for schedule in yaml.safe_load_all((INFRA / "velero/schedules" / filename).read_text()):
                with self.subTest(schedule=schedule["metadata"]["name"]):
                    self.assertEqual(schedule["metadata"]["namespace"], "velero-v2")
                    template = schedule["spec"]["template"]
                    if "includedResources" in template:
                        self.assertEqual(set(template["includedResources"]), {"persistentvolumeclaims", "persistentvolumes"})
                    else:
                        self.assertIn("secrets", template["excludedResources"])


if __name__ == "__main__":
    unittest.main()
