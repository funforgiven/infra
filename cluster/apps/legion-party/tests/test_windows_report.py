"""Verify that strict publisher configuration cannot release a bearer via a downgrade."""

import hashlib
import hmac
import importlib.util
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

PLUGIN = Path(__file__).resolve().parents[1] / "src/PartyStats.py"


class WindowsReportTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        phbot = types.ModuleType("phBot")
        phbot.__getattr__ = lambda name: lambda: None
        phbot.get_config_dir = lambda: str(self.root)
        spec = importlib.util.spec_from_file_location("party_plugin", PLUGIN)
        self.plugin = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, phBot=phbot):
            spec.loader.exec_module(self.plugin)
        self.token = "synthetic.publisher.credential." * 3
        self.curl = self.root / "curl.exe"
        self.curl.write_bytes(b"test executable")
        self.plugin.CURL_SHA256 = hashlib.sha256(self.curl.read_bytes()).hexdigest()
        (self.root / "token").write_text(self.token)
        (self.root / "ca").write_text("synthetic ca")
        self.config = {
            "endpoint": "https://fixture/api/v1/namespaces/games/services/legion-ingest:http/proxy/v1/report",
            "transport": "curl-mlkem768",
            "ca_file": "ca",
            "token_file": "token",
            "curl_file": str(self.curl),
            "kubernetes_proxy": True,
        }
        self.plugin.PQ_CONFIG.write_text(json.dumps(self.config))
        self.plugin.CONFIG.write_text(
            json.dumps({"endpoint": "https://legacy.invalid"})
        )
        self.data = {"name": 'quote " slash \\ unicode ☆ and newline \n'}

    def test_strict_request_keeps_credentials_and_report_out_of_argv(self):
        with (
            patch.object(self.plugin.subprocess, "run") as run,
            patch.dict(
                os.environ, {"SSLKEYLOGFILE": "forbidden", "HTTPS_PROXY": "untrusted"}
            ),
        ):
            run.return_value.returncode = 0
            run.return_value.stdout = b"204"
            self.plugin.send(self.data)
        self.assertEqual(self.plugin.outcome, "sent")
        argv, kwargs = run.call_args.args[0], run.call_args.kwargs
        self.assertEqual(argv[:4], [str(self.curl), "-q", "--config", "-"])
        for option, value in (
            ("--proto", "=https"),
            ("--tls-max", "1.3"),
            ("--curves", "X25519MLKEM768"),
            ("--noproxy", "*"),
            ("--cacert", str(self.root / "ca")),
        ):
            self.assertEqual(argv[argv.index(option) + 1], value)
        for flag in ("--tlsv1.3", "--no-location", "--no-ca-native"):
            self.assertIn(flag, argv)
        self.assertNotIn("SSLKEYLOGFILE", kwargs["env"])
        self.assertNotIn("HTTPS_PROXY", kwargs["env"])
        self.assertNotIn(self.token, str(argv))
        self.assertNotIn(self.data["name"], str(argv))
        settings = [
            line.split(" = ", 1)
            for line in kwargs["input"].decode("ascii").splitlines()
        ]
        body = next(
            json.loads(value).encode("ascii")
            for key, value in settings
            if key == "data-binary"
        )
        self.assertEqual(json.loads(body), self.data)
        headers = [json.loads(value) for key, value in settings if key == "header"]
        proof = hmac.new(
            self.token.encode(), b"legion-party/v1 POST /v1/report\n" + body, "sha256"
        )
        self.assertCountEqual(
            headers,
            [
                "Authorization: Bearer " + self.token,
                "X-Stats-Proof: v1=" + proof.hexdigest(),
            ],
        )

    def test_invalid_strict_settings_and_rejected_tls_never_use_legacy(self):
        with (
            patch.object(self.plugin.request, "build_opener") as legacy,
            patch.object(self.plugin.subprocess, "run") as run,
        ):
            run.return_value.returncode = 35
            self.plugin.send(self.data)
            self.assertEqual(self.plugin.outcome, "TLS/transport error 35")
            self.plugin.PQ_CONFIG.write_text(
                json.dumps({**self.config, "transport": "unknown"})
            )
            self.plugin.send(self.data)
            self.assertEqual(self.plugin.outcome, "ValueError")
            self.plugin.PQ_CONFIG.write_text(json.dumps(self.config))
            self.curl.write_bytes(b"unexpected executable")
            self.plugin.send(self.data)
            self.assertEqual(self.plugin.outcome, "ValueError")
            self.assertEqual(run.call_count, 1)
            legacy.assert_not_called()
