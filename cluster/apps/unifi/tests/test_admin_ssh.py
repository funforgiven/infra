import subprocess
import unittest
from pathlib import Path

import yaml


class GuestSshBootstrapTests(unittest.TestCase):
    def test_cloud_init_matches_operator_enrollment(self):
        unifi = Path(__file__).resolve().parents[1]
        source = unifi / "scripts"
        docs = list(yaml.safe_load_all(subprocess.check_output(["kustomize", "build", unifi])))
        self.assertFalse(any(o["kind"] == "ConfigMap" and o["metadata"]["name"].startswith(
            ("unifi-files", "unifi-site")) for o in docs))
        guest, = [o for o in docs if o["kind"] == "Secret" and o["metadata"]["name"] == "unifi-cloud-init"]
        self.assertEqual(guest["metadata"]["annotations"]["kustomize.toolkit.fluxcd.io/substitute"], "disabled")
        data = guest["stringData"]
        self.assertTrue(data["userdata"].startswith("#cloud-config\n"))
        self.assertEqual(data["networkdata"], (source / "network-config.yaml").read_text())
        config = yaml.safe_load(data["userdata"])
        files = {Path(item["path"]): item for item in config["write_files"]}

        self.assertEqual(len(files), len(config["write_files"]))
        for target, entry in files.items():
            with self.subTest(file=target.name):
                self.assertTrue(entry["content"])
                self.assertEqual(entry["content"], (source / target.name).read_text())
        self.assertEqual(files[Path("/etc/nftables.conf")]["permissions"], "0600")
        self.assertTrue(files[Path("/usr/local/lib/unifi/admin-ssh.pub")]["content"].startswith("ssh-mldsa44-ed25519 "))
        self.assertEqual(config["runcmd"][0], ["/usr/local/lib/unifi/bootstrap-admin-ssh.sh"])
        self.assertNotIn("ssh_authorized_keys", config["users"][0])
