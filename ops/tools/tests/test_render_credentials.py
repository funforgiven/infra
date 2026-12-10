import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import render_credentials as credentials


class CredentialRefresh(unittest.TestCase):
    def outputs(self):
        return {app + "_client_" + field: {"value": "new-" + app + "-" + field}
                for app in credentials.OIDC_APPS for field in ("id", "secret")}

    def test_missing_outputs_fail_before_decryption_or_writes(self):
        outputs = self.outputs()
        del outputs["netbird_client_secret"]
        with patch.object(credentials, "decrypt") as decrypt, patch.object(credentials, "save") as save:
            with self.assertRaises(ValueError):
                credentials.render(Path("/test"), outputs)
            decrypt.assert_not_called()
            save.assert_not_called()

    def test_refresh_preserves_netbird_identity_metadata(self):
        netbird = {"kind": "Secret", "metadata": {"name": "identity"}, "stringData": {"extra": "preserved"}}
        written = {}
        with patch.object(credentials, "decrypt", return_value=[copy.deepcopy(netbird)]):
            credentials.update_identity(Path("/test"), self.outputs(), lambda path, docs: written.update({path: docs}))
        result = written["secrets/homelab/netbird-policy/identity.sops.yaml"][0]["stringData"]
        self.assertEqual(result["extra"], "preserved")
        self.assertEqual(result["netbird_client_id"], "new-netbird-id")
        self.assertEqual(result["netbird_client_secret"], "new-netbird-secret")

    def test_netbird_archive_uses_the_velero_writer_and_declared_region(self):
        root = Path(__file__).resolve().parents[3]
        runtime = {"B2_APPLICATION_KEY_ID": "key-id", "B2_APPLICATION_KEY": "key",
                   "DISCORD_MUSIC_BOT_TOKEN": "d", "DISCORD_MUSIC_YOUTUBE_API_KEY": "y"}

        def decrypt(path):
            if "service-runtime" in str(path):
                return [{"stringData": dict(runtime, **{key: "x" for key in [
                    "ND_LASTFM_APIKEY", "ND_LASTFM_SECRET", "ND_PASSWORDENCRYPTIONKEY", "SFTPGO_ADMIN_PASSWORD",
                    "AUDIOMUSE_NAVIDROME_PASSWORD", "AUDIOMUSE_POSTGRES_PASSWORD",
                    "NAVIDROME_OAUTH2_COOKIE_SECRET", "AUDIOMUSE_OAUTH2_COOKIE_SECRET"]})}]
            return [{"stringData": {}}]

        written = {}
        with patch.object(credentials, "decrypt", side_effect=decrypt), \
             patch.object(credentials, "save", side_effect=lambda root, path, docs: written.update({path: docs}) or True):
            credentials.render(root)
        region = yaml.safe_load((root / "ops/contracts/backup-destination.yaml").read_text())["bucket"]["region"]
        backup = written["cluster/apps/netbird/server/backup.sops.yaml"][0]
        self.assertEqual(backup["metadata"], {"name": "netbird-backup", "namespace": "netbird"})
        self.assertEqual(backup["stringData"], {"ACCESS_KEY_ID": "key-id", "ACCESS_SECRET_KEY": "key", "AWS_REGION": region})


if __name__ == "__main__":
    unittest.main()
