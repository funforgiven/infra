import unittest
from pathlib import Path

import yaml


class GuestSshBootstrapTests(unittest.TestCase):
    def test_cloud_init_matches_operator_enrollment(self):
        source = Path(__file__).resolve().parents[1]
        root = source.parents[3]
        manifest = root / "deployments/homelab/cluster/apps/unifi/cloud-init.yaml"
        config = yaml.safe_load(yaml.safe_load(manifest.read_text())["stringData"]["userdata"])
        files = {Path(item["path"]): item for item in config["write_files"]}

        for name in ("bootstrap-admin-ssh.sh", "build-admin-ssh-native.sh", "install-admin-ssh.sh", "admin-ssh.pub"):
            with self.subTest(name=name):
                target = Path("/usr/local/lib/unifi") / name
                self.assertEqual(files[target]["content"], (source / name).read_text())
        self.assertEqual(config["runcmd"][0], ["/usr/local/lib/unifi/bootstrap-admin-ssh.sh"])
        self.assertNotIn("ssh_authorized_keys", config["users"][0])
        self.assertTrue((source / "admin-ssh.pub").read_text().startswith("ssh-mldsa44-ed25519 "))
