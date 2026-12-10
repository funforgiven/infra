from dataclasses import replace
from pathlib import Path
import unittest

from fake_store import FakeStore
from reconcile_services_resend import (
    ResendKeyReconciler,
    ResendKeySpec,
)
from reconcile_support import ReconcileError


SPEC = ResendKeySpec(
    name="homelab-stalwart-smtp",
    permission="sending_access",
    domain="example.invalid",
    administration_file=Path("runtime.sops.yaml"),
    administration_credential="RESEND_ADMIN_API_KEY",
    output_file=Path("resend.sops.yaml"),
    output_credential="STALWART_RESEND_API_KEY",
)


class FakeClient:
    def __init__(self) -> None:
        self.inventory = []
        self.deleted = []

    def domain(self, name: str) -> dict:
        return {"id": "domain-id", "name": name, "status": "verified"}

    def keys(self) -> list[dict]:
        return list(self.inventory)

    def create(self, spec: ResendKeySpec, domain_id: str) -> tuple[str, str]:
        self.created = (spec.name, spec.permission, domain_id)
        return "new-id", "new-secret"

    def delete(self, key_id: str) -> None:
        self.deleted.append(key_id)


class ResendKeyReconcilerTest(unittest.TestCase):
    def test_creates_domain_scoped_key_without_reporting_material(self) -> None:
        client = FakeClient()
        store = FakeStore()
        report = ResendKeyReconciler(SPEC, client, store).reconcile(
            apply=True, rotate=False
        )
        self.assertEqual(
            client.created,
            ("homelab-stalwart-smtp", "sending_access", "domain-id"),
        )
        self.assertEqual(
            store.read(SPEC.output_file, SPEC.output_credential), "new-secret"
        )
        self.assertNotIn("new-secret", report)
        self.assertNotIn("new-id", report)

    def test_alerts_key_does_not_rotate_stalwart(self) -> None:
        client = FakeClient()
        client.inventory = [{"id": "stalwart-id", "name": SPEC.name}]
        spec = replace(SPEC, name="homelab-alertmanager-smtp",
                       output_credential="ALERTMANAGER_RESEND_API_KEY")
        store = FakeStore()
        report = ResendKeyReconciler(spec, client, store).reconcile(
            apply=True, rotate=False
        )
        self.assertEqual(client.created, (spec.name, "sending_access", "domain-id"))
        self.assertEqual(client.deleted, [])
        self.assertNotIn("new-secret", report)

    def test_partial_or_unrecoverable_state_requires_rotation(self) -> None:
        client = FakeClient()
        client.inventory = [{"id": "old-id", "name": SPEC.name}]
        with self.assertRaisesRegex(ReconcileError, "--rotate"):
            ResendKeyReconciler(SPEC, client, FakeStore()).reconcile(
                apply=True, rotate=False
            )

    def test_rotation_switches_ciphertext_before_revoking_old_key(self) -> None:
        client = FakeClient()
        client.inventory = [{"id": "old-id", "name": SPEC.name}]
        store = FakeStore()
        store.values[(SPEC.output_file, SPEC.output_credential)] = "old-secret"
        ResendKeyReconciler(SPEC, client, store).reconcile(apply=True, rotate=True)
        self.assertEqual(
            store.read(SPEC.output_file, SPEC.output_credential), "new-secret"
        )
        self.assertEqual(client.deleted, ["old-id"])


if __name__ == "__main__":
    unittest.main()
