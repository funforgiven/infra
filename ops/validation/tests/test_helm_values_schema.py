import hashlib
import io
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from manifests import decrypted_objects, post_render, release_values, unpack_chart


def archive(files=None):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as package:
        for name, content in {"Chart.yaml": b"name: test", **(files or {})}.items():
            entry = tarfile.TarInfo("test/" + name)
            entry.size = len(content)
            package.addfile(entry, io.BytesIO(content))
    return data.getvalue()


class OfflineCharts(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def pin(self, payload):
        digest = hashlib.sha256(payload).hexdigest()
        (self.root / (digest + ".tgz")).write_bytes(payload)
        return {"archiveSHA256": digest}

    def test_flux_post_renderers_run_in_order_and_stay_local(self):
        pod = {"apiVersion": "v1", "kind": "Pod", "metadata": {"name": "demo"},
               "spec": {"containers": [{"name": "service", "image": "example:v1"}]}}
        steps = [{"kustomize": {"images": [{"name": "example", "newTag": tag}]}} for tag in ("v2", "v3")]
        release = {"spec": {"postRenderers": steps}}
        patched, = post_render(release, [pod])
        self.assertEqual(patched["spec"]["containers"][0]["image"], "example:v3")
        for config in ({"resources": ["https://example.invalid"]}, {"patches": [{"path": "../other.yaml"}]}):
            with self.assertRaises(ValueError):
                post_render({"spec": {"postRenderers": [{"kustomize": config}]}}, [pod])

    def test_nested_schema_resolution_stays_local(self):
        def nested(ref):
            values = json.dumps({"$defs": {"port": {"type": "integer"}}, "$ref": ref}).encode()
            dep = archive({"values.schema.json": values})
            return self.pin(archive({"charts/test.tgz": dep}))

        unpack_chart(self.root, nested("#/$defs/port"), self.root / "ok")
        for scheme in ("file:///tmp/other", "https://example.invalid/schema"):
            with self.assertRaisesRegex(ValueError, "External"):
                unpack_chart(self.root, nested(scheme), self.root / scheme.split(":")[0])

    def test_changed_dependency_cannot_be_rendered(self):
        source = self.pin(archive())
        dependency = self.pin(archive({"values.yaml": b"key: value"}))
        source["dependencies"] = [dependency]
        (self.root / (dependency["archiveSHA256"] + ".tgz")).write_bytes(archive())
        with self.assertRaisesRegex(ValueError, "checksum"):
            unpack_chart(self.root, source, self.root / "out")

    def test_schema_refresh_needs_no_credentials_but_full_render_does(self):
        release = {"kind": "HelmRelease", "metadata": {"namespace": "app", "name": "example"},
                   "spec": {"valuesFrom": [{"kind": "Secret", "name": "values"}]}}
        self.assertEqual(release_values(release, {}, schema_only=True), {})
        with self.assertRaisesRegex(ValueError, "Missing valuesFrom"):
            release_values(release, {})
        cluster = self.root / "cluster"
        cluster.mkdir()
        for name in ("values", "unrelated"):
            (cluster / (name + ".sops.yaml")).write_text(f"kind: Secret\nmetadata: {{name: {name}, namespace: app}}")
        with patch("manifests._decrypt_sops", return_value=[]) as decrypt:
            decrypted_objects(self.root, [release])
            decrypt.assert_called_once_with(cluster / "values.sops.yaml")
