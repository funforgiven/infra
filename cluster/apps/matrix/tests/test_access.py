import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import access

class AccessTests(unittest.TestCase):
    def exercise(self, failure=False):
        descriptor = os.memfd_create("test-cluster")
        os.write(descriptor, b"administrator-credential")
        original_temporary_directory = tempfile.TemporaryDirectory
        directories = []
        def temporary_directory(**kwargs):
            directory = original_temporary_directory(prefix=kwargs["prefix"])
            directories.append(Path(directory.name))
            return directory
        def run(command, **kwargs):
            environment = kwargs["env"]
            self.assertEqual(Path(environment["KUBECONFIG"]).read_bytes(), b"administrator-credential")
            self.assertEqual(environment.get("HOME"), os.environ.get("HOME"))
            self.assertEqual(command[-2:], ["get", "nodes"])
            self.assertIn("--cache-dir", command)
            self.assertFalse(any(p.is_file() for p in directories[0].rglob("*")))
            if failure: raise subprocess.CalledProcessError(1, command)
            return subprocess.CompletedProcess(command, 0)
        with patch.object(access, "cluster_config", return_value=descriptor), patch.object(access.tempfile, "TemporaryDirectory", side_effect=temporary_directory), patch.object(access.subprocess, "run", side_effect=run):
            if failure:
                with self.assertRaises(subprocess.CalledProcessError): access.execute("cluster", ["kubectl", "get", "nodes"])
            else: self.assertEqual(access.execute("cluster", ["kubectl", "get", "nodes"]), 0)
        self.assertFalse(directories[0].exists())
        with self.assertRaises(OSError): os.fstat(descriptor)
    def test_success_closes_administrator_config_and_cache(self): self.exercise()
    def test_child_failure_closes_administrator_config_and_cache(self): self.exercise(True)
    def test_removed_cluster_names_are_rejected_before_access(self):
        with patch.object(access, "cluster_config") as config:
            with self.assertRaises(ValueError): access.execute("retired", ["kubectl", "get", "nodes"])
            config.assert_not_called()
    def test_unreachable_server_falls_back_to_the_next(self):
        calls = []
        def capture(command, **kwargs):
            calls.append(command[-2])
            self.assertIn("KexAlgorithms=mlkem768x25519-sha256", command)
            if len(calls) == 1:
                self.assertIn("/run/secrets/cluster-admin-ssh", command)
                self.assertIn("HostKeyAlgorithms=ssh-mldsa44-ed25519", command)
            else:
                self.assertIn("/run/secrets/github-ssh-key", command)
                self.assertIn("HostKeyAlgorithms=ssh-ed25519", command)
            if len(calls) == 1: raise subprocess.CalledProcessError(255, command)
            return b"config"
        pins = "node-1,10.0.20.10 ssh-mldsa44-ed25519 public\n10.0.20.11 ssh-ed25519 public\n"
        with patch.object(Path, "read_text", return_value=pins), patch.object(access, "handover_identity", return_value=None), patch.object(access, "capture", side_effect=capture):
            self.assertEqual(access.read_admin_config(), b"config")
        self.assertEqual(calls, ["funforgiven@10.0.20.10", "funforgiven@10.0.20.11"])

    def test_workstation_handover_uses_scoped_identity_and_pin(self):
        staged = (Path("/run/user/1000/infra-cluster-ssh-handover/cluster-admin-ssh"), Path("/nix/store/verified/node-1.pin"))
        with patch.object(Path, "read_text", return_value=""), patch.object(access, "handover_identity", return_value=staged), patch.object(access, "capture", return_value=b"config") as capture:
            self.assertEqual(access.read_admin_config(), b"config")
        command = capture.call_args.args[0]
        self.assertIn(str(staged[0]), command)
        self.assertIn("GlobalKnownHostsFile=" + str(staged[1]), command)
        self.assertIn("HostKeyAlgorithms=ssh-mldsa44-ed25519", command)
        self.assertIn("PubkeyAcceptedAlgorithms=ssh-mldsa44-ed25519", command)
