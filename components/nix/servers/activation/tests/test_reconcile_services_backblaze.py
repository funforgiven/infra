from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

import yaml

from reconcile_services_backblaze import (
    BACKUP_CONTRACT_PATH,
    BackblazeClient,
    BackupContract,
    ServicesBackblazeReconciler,
    _bucket_policy_matches,
)
from reconcile_support import ReconcileError
from fake_store import FakeStore
from initialize_services_restic import ResticRunner, ServicesResticInitializer
from runtime_contract import CONTRACT_PATH
from sops_credentials import SopsCredentialError


RUNTIME_FILE = "runtime.sops.yaml"
BACKUPS_FILE = "backups.sops.yaml"


def runtime_document() -> dict:
    return {
        "schemaVersion": 11,
        "secretFile": RUNTIME_FILE,
        "credentials": {"external": ["EXTERNAL_KEY"]},
        "hostCredentials": {
            "host": {"secretFile": "host.sops.yaml", "keys": ["HOST_KEY"]}
        },
        "generatedSecrets": {
            "local": {
                "secretFile": "generated.sops.yaml",
                "keys": [
                    "GENERATED_KEY",
                    "HOME_ASSISTANT_BACKUP_RESTIC_PASSWORD",
                ],
            }
        },
        "provisionedSecrets": {
            "backblaze-services": {
                "provisioner": "reconcile-services-backblaze",
                "secretFile": RUNTIME_FILE,
                "keys": ["B2_APPLICATION_KEY_ID", "B2_APPLICATION_KEY"],
            },
            "backblaze-hosts": {
                "provisioner": "reconcile-services-backblaze",
                "secretFile": BACKUPS_FILE,
                "keys": [
                    "HOME_ASSISTANT_BACKUP_B2_APPLICATION_KEY_ID",
                    "HOME_ASSISTANT_BACKUP_B2_APPLICATION_KEY",
                ],
            },
        },
    }


def backup_document() -> dict:
    capabilities = [
        "deleteFiles",
        "listAllBucketNames",
        "listBuckets",
        "listFiles",
        "readBuckets",
        "readFiles",
        "writeFiles",
    ]
    return {
        "provider": "backblaze-b2",
        "bucket": {
            "name": "test-recovery",
            "s3Endpoint": "https://s3.test-region.backblazeb2.com",
            "region": "test-region",
            "operatorBootstrap": {
                "applicationKeyIdFile": "secrets/B2_MASTER_APPLICATION_KEY_ID.key",
                "applicationKeyFile": "secrets/B2_MASTER_APPLICATION_KEY.key",
                "clearAfterSuccess": True,
            },
            "lifecycleRules": [{"fileNamePrefix": "services/"}],
        },
        "services": {
            "kubernetes": {
                "keyName": "test-services-velero",
                "namePrefix": "services/kubernetes/",
                "capabilities": capabilities,
                "secretFile": RUNTIME_FILE,
                "idField": "B2_APPLICATION_KEY_ID",
                "valueField": "B2_APPLICATION_KEY",
            },
            "hosts": [
                {
                    "host": name,
                    "keyName": f"test-services-{name}",
                    "namePrefix": f"services/hosts/{name}/",
                    "secretFile": BACKUPS_FILE,
                    "idField": f"{prefix}_BACKUP_B2_APPLICATION_KEY_ID",
                    "valueField": f"{prefix}_BACKUP_B2_APPLICATION_KEY",
                    "resticPasswordField": f"{prefix}_BACKUP_RESTIC_PASSWORD",
                }
                for name, prefix in (("home-assistant", "HOME_ASSISTANT"),)
            ],
            "hostCapabilities": capabilities,
        },
    }


class FakeClient:
    def __init__(
        self,
        contract: BackupContract,
        *,
        events: list[str] | None = None,
    ) -> None:
        self.contract = contract
        self.inventory: list[dict] = []
        self.created: list[str] = []
        self.deleted: list[str] = []
        self.policy_updated = False
        self.events = events

    def bucket(self, name: str) -> dict:
        assert name == self.contract.bucket_name
        return {
            "bucketId": "bucket-id",
            "bucketType": "allPrivate",
            "defaultServerSideEncryption": {"mode": "SSE-B2"},
            "lifecycleRules": list(self.contract.lifecycle_rules),
        }

    def keys(self) -> list[dict]:
        return list(self.inventory)

    def update_bucket_policy(self, bucket: dict, lifecycle_rules: tuple[dict, ...]) -> bool:
        self.policy_updated = True
        return False

    def create_key(self, bucket_id: str, spec) -> tuple[str, str]:
        assert bucket_id == "bucket-id"
        self.created.append(spec.name)
        key_id = f"id-{len(self.created)}"
        if self.events is not None:
            self.events.append(f"backblaze:create:{key_id}")
        return key_id, f"secret-{len(self.created)}"

    def delete_key(self, key_id: str) -> None:
        if self.events is not None:
            self.events.append(f"backblaze:delete:{key_id}")
        self.deleted.append(key_id)


class FakeRunner:
    def __init__(self, *, fail: bool = False) -> None:
        self.ready_prefixes: set[str] = set()
        self.initialized: list[str] = []
        self.fail = fail

    def ready(self, spec, key_id: str, application_key: str, password: str) -> bool:
        return spec.prefix in self.ready_prefixes

    def initialize(
        self, spec, key_id: str, application_key: str, password: str
    ) -> None:
        if self.fail:
            raise ReconcileError("safe initialization failure")
        self.initialized.append(spec.prefix)
        self.ready_prefixes.add(spec.prefix)


class ServicesBackblazeReconcilerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)
        contract_path = self.root / CONTRACT_PATH
        contract_path.parent.mkdir(parents=True)
        contract_path.write_text(
            yaml.safe_dump(
                {"data": {"required-keys.yaml": yaml.safe_dump(runtime_document())}}
            ),
            encoding="utf-8",
        )
        backup_path = self.root / BACKUP_CONTRACT_PATH
        backup_path.parent.mkdir(parents=True, exist_ok=True)
        backup_path.write_text(yaml.safe_dump(backup_document()), encoding="utf-8")
        self.contract = BackupContract.load(self.root)

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def test_contract_routes_independent_least_privilege_keys(self) -> None:
        self.assertEqual(len(self.contract.keys), 2)
        self.assertEqual(len({spec.prefix for spec in self.contract.keys}), 2)
        self.assertEqual(
            {spec.secret_file for spec in self.contract.keys},
            {Path(RUNTIME_FILE), Path(BACKUPS_FILE)},
        )
        self.assertTrue(
            all(
                {"listBuckets", "readBuckets"}.issubset(spec.capabilities)
                for spec in self.contract.keys
            )
        )

    def test_provider_rule_order_and_null_defaults_do_not_rewrite_policy(self) -> None:
        desired = (
            {"fileNamePrefix": "undercloud/", "daysFromHidingToDeleting": 30},
            {"fileNamePrefix": "services/", "daysFromHidingToDeleting": 30},
        )
        bucket = FakeClient(self.contract).bucket(self.contract.bucket_name)
        bucket["lifecycleRules"] = [
            dict(rule, daysFromUploadingToHiding=None,
                 daysFromStartingToCancelingUnfinishedLargeFiles=None)
            for rule in reversed(desired)
        ]
        self.assertTrue(_bucket_policy_matches(bucket, desired))
        client = object.__new__(BackblazeClient)
        client.call = MagicMock()
        self.assertFalse(client.update_bucket_policy(bucket, desired))
        client.call.assert_not_called()

    def test_retention_or_encryption_changes_still_report_drift(self) -> None:
        desired = ({"fileNamePrefix": "services/", "daysFromHidingToDeleting": 30},)
        bucket = FakeClient(self.contract).bucket(self.contract.bucket_name)
        for actual in [
            [{"fileNamePrefix": "services/", "daysFromHidingToDeleting": 7}],
            [dict(desired[0], daysFromStartingToCancelingUnfinishedLargeFiles=1)],
            [],
        ]:
            with self.subTest(actual=actual):
                bucket["lifecycleRules"] = actual
                self.assertFalse(_bucket_policy_matches(bucket, desired))
        bucket["lifecycleRules"] = list(desired)
        bucket["defaultServerSideEncryption"] = {"mode": "SSE-B2", "algorithm": "unexpected"}
        self.assertFalse(_bucket_policy_matches(bucket, desired))

    def test_each_declared_host_requires_a_restic_password(self) -> None:
        document = backup_document()
        del document["services"]["hosts"][0]["resticPasswordField"]
        (self.root / BACKUP_CONTRACT_PATH).write_text(
            yaml.safe_dump(document), encoding="utf-8"
        )

        with self.assertRaisesRegex(ReconcileError, "resticPasswordField"):
            BackupContract.load(self.root)

    def test_apply_creates_and_encrypts_without_reporting_material(self) -> None:
        client = FakeClient(self.contract)
        store = FakeStore()
        reports = ServicesBackblazeReconciler(
            self.contract, client, store
        ).reconcile(apply=True, rotate=False)
        self.assertEqual(client.created, [spec.name for spec in self.contract.keys])
        self.assertEqual(len(store.writes), 2)
        output = "\n".join(reports)
        self.assertNotIn("secret-", output)
        self.assertNotIn("id-", output)

    def test_existing_unrecoverable_key_requires_explicit_rotation(self) -> None:
        client = FakeClient(self.contract)
        client.inventory.append(
            {
                "keyName": self.contract.keys[0].name,
                "applicationKeyId": "existing-id",
            }
        )
        with self.assertRaisesRegex(ReconcileError, "--rotate"):
            ServicesBackblazeReconciler(
                self.contract, client, FakeStore()
            ).reconcile(apply=True, rotate=False)

    def test_rotation_persists_replacement_before_revoking_old_key(self) -> None:
        spec = self.contract.keys[0]
        contract = replace(self.contract, keys=(spec,))
        events: list[str] = []
        client = FakeClient(contract, events=events)
        client.inventory.append(
            {
                "keyName": spec.name,
                "applicationKeyId": "old-id",
                "bucketIds": ["bucket-id"],
                "namePrefix": "wrong-prefix/",
                "capabilities": list(spec.capabilities),
            }
        )
        store = FakeStore(events=events)
        store.values[(spec.secret_file, spec.id_credential)] = "old-id"
        store.values[(spec.secret_file, spec.key_credential)] = "old-secret"

        ServicesBackblazeReconciler(contract, client, store).reconcile(
            apply=True, rotate=True
        )

        self.assertEqual(
            events,
            [
                "backblaze:create:id-1",
                "sops:write-and-verify",
                "backblaze:delete:old-id",
            ],
        )
        self.assertEqual(
            store.values[(spec.secret_file, spec.id_credential)], "id-1"
        )
        self.assertEqual(client.deleted, ["old-id"])

    def test_rotation_rolls_back_new_key_when_sops_write_fails(self) -> None:
        spec = self.contract.keys[0]
        contract = replace(self.contract, keys=(spec,))
        events: list[str] = []
        client = FakeClient(contract, events=events)
        client.inventory.append(
            {
                "keyName": spec.name,
                "applicationKeyId": "old-id",
            }
        )
        store = FakeStore(events=events, fail_writes=True)
        store.values[(spec.secret_file, spec.id_credential)] = "old-id"
        store.values[(spec.secret_file, spec.key_credential)] = "old-secret"

        with self.assertRaisesRegex(SopsCredentialError, "simulated SOPS write failure"):
            ServicesBackblazeReconciler(contract, client, store).reconcile(
                apply=True, rotate=True
            )

        self.assertEqual(
            events,
            [
                "backblaze:create:id-1",
                "sops:write-and-verify",
                "backblaze:delete:id-1",
            ],
        )
        self.assertEqual(
            store.values[(spec.secret_file, spec.id_credential)], "old-id"
        )
        self.assertEqual(
            store.values[(spec.secret_file, spec.key_credential)], "old-secret"
        )
        self.assertNotIn("old-id", client.deleted)

    def _restic_store(self) -> FakeStore:
        store = FakeStore()
        for spec in self.contract.keys:
            if spec.restic_password_credential is None:
                continue
            store.values[(spec.secret_file, spec.id_credential)] = "scoped-id"
            store.values[(spec.secret_file, spec.key_credential)] = "scoped-secret"
            store.values[
                (spec.restic_password_file, spec.restic_password_credential)
            ] = "restic-password"
        return store

    def test_restic_initializer_uses_scoped_material_and_verifies(self) -> None:
        runner = FakeRunner()
        reports = ServicesResticInitializer(
            self.contract, self._restic_store(), runner
        ).apply()
        self.assertEqual(len(runner.initialized), 1)
        self.assertNotIn("scoped-secret", "\n".join(reports))
        self.assertNotIn("restic-password", "\n".join(reports))

    def test_restic_initializer_reports_safe_failure(self) -> None:
        with self.assertRaisesRegex(ReconcileError, "safe initialization failure"):
            ServicesResticInitializer(
                self.contract, self._restic_store(), FakeRunner(fail=True)
            ).apply()

    def test_restic_verification_does_not_require_an_ambient_home(self) -> None:
        completed = MagicMock(returncode=0)
        with (
            patch(
                "initialize_services_restic.shutil.which",
                return_value="/nix/store/restic/bin/restic",
            ),
            patch(
                "initialize_services_restic.subprocess.run",
                return_value=completed,
            ) as run,
        ):
            runner = ResticRunner(
                self.contract.bucket_name,
                self.contract.s3_endpoint,
                self.contract.region,
            )
            self.assertTrue(
                runner.ready(
                    self.contract.keys[1],
                    "scoped-id",
                    "scoped-secret",
                    "restic-password",
                )
            )
        command = run.call_args.args[0]
        self.assertEqual(
            command[:4],
            [
                "/nix/store/restic/bin/restic",
                "--no-cache",
                "--repo",
                (
                    "s3:https://s3.test-region.backblazeb2.com/test-recovery/"
                    "services/hosts/home-assistant"
                ),
            ],
        )
        self.assertNotIn("HOME", run.call_args.kwargs["env"])

    def test_existing_restic_objects_prevent_reinitialization(self) -> None:
        spec = replace(self.contract.keys[1], restic_subdirectory="v2")
        self.assertEqual(spec.prefix, "services/hosts/home-assistant/")
        self.assertEqual(spec.restic_prefix, "services/hosts/home-assistant/v2/")
        with (
            patch("initialize_services_restic.shutil.which", return_value="restic"),
            patch("initialize_services_restic.subprocess.run", return_value=MagicMock(returncode=0)),
            patch("initialize_services_restic.BackblazeClient") as factory,
        ):
            provider = factory.return_value
            provider.bucket.return_value = {"bucketId": "bucket"}
            provider.call.return_value = {"files": [{"fileName": spec.restic_prefix + "config"}]}
            runner = ResticRunner(self.contract.bucket_name, self.contract.s3_endpoint, self.contract.region)
            with self.assertRaisesRegex(ReconcileError, "nonempty"):
                runner.initialize(spec, "id", "key", "wrong-password")
            provider.call.assert_called_once_with(
                "b2_list_file_names", {"bucketId": "bucket", "prefix": spec.restic_prefix, "maxFileCount": 1}
            )
            provider.upload_file.assert_not_called()

    def test_native_upload_uses_scoped_protocol_headers(self) -> None:
        client = object.__new__(BackblazeClient)
        client.call = MagicMock(
            return_value={
                "uploadUrl": "https://upload.example.invalid/file",
                "authorizationToken": "upload-token",
            }
        )
        response = MagicMock()
        response.__enter__.return_value.read.return_value = (
            b'{"fileName": "prefix/config", "fileId": "file-id"}'
        )
        with patch(
            "reconcile_support.urllib.request.urlopen",
            return_value=response,
        ) as urlopen:
            result = client.upload_file("bucket-id", "prefix/config", b"content")
        self.assertEqual(result, ("prefix/config", "file-id"))
        client.call.assert_called_once_with(
            "b2_get_upload_url", {"bucketId": "bucket-id"}
        )
        request = urlopen.call_args.args[0]
        self.assertEqual(request.data, b"content")
        self.assertEqual(request.get_header("Authorization"), "upload-token")
        self.assertEqual(request.get_header("X-bz-file-name"), "prefix/config")
        self.assertIsNotNone(request.get_header("X-bz-content-sha1"))
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 60)

    def test_native_upload_classifies_provider_cap_block(self) -> None:
        client = object.__new__(BackblazeClient)
        client.call = MagicMock(
            side_effect=ReconcileError(
                "b2_get_upload_url failed: provider rejected HTTP 403"
            )
        )
        with self.assertRaisesRegex(ReconcileError, "storage cap or account standing"):
            client.upload_file("bucket-id", "prefix/config", b"content")


if __name__ == "__main__":
    unittest.main()
