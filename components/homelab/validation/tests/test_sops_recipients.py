import base64
import json
from pathlib import Path
import sys
import tempfile
import unittest

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from check_sops_recipients import DATA_REGEX, RecipientPolicyError, verify


def b64(value):
    return base64.b64encode(value).decode()


# Structurally valid fixtures only. The checker does not use decryption keys.
CIPHER = f"ENC[AES256_GCM,data:{b64(b'x')},iv:{b64(bytes(32))},tag:{b64(bytes(16))},type:str]"
RECIPIENT = "age1pq1fixture"
CLUSTER = "deployments/homelab/cluster/test.sops.yaml"


def wrap(payload):
    return "\n".join((
        "-----BEGIN AGE ENCRYPTED FILE-----",
        b64(b"age-encryption.org/v1\n-> mlkem768x25519\n" + payload + b"\n--- test\n"),
        "-----END AGE ENCRYPTED FILE-----",
    ))


class SopsPayloadTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "secrets").mkdir()
        (self.root / "secrets/recovery-age.pub").write_text(RECIPIENT)

    def write(self, file, documents, selection=None):
        rule = {"path_regex": ".*", "key_groups": [{"age": [RECIPIENT]}], **(selection or {})}
        (self.root / ".sops.yaml").write_text(yaml.safe_dump({"creation_rules": [rule]}))
        path = self.root / file
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix in {".json", ".sops"}:
            path.write_text(json.dumps(documents[0]))
        else:
            path.write_text(yaml.safe_dump_all(documents))
        return path

    def document(self, payload, **selection):
        return {**payload, "sops": {"age": [{"recipient": RECIPIENT, "enc": wrap(b"fixture")}], "mac": CIPHER, **selection}}

    def test_manifests_allow_public_metadata_and_require_nested_ciphertext(self):
        select = {"encrypted_regex": DATA_REGEX}
        doc = self.document({"metadata": {"name": "public"}, "data": {"a": [CIPHER, None, "", {}, []]}}, **select)
        for file in (CLUSTER, "deployments/homelab/credentials/host-runtime/backups.sops.yaml"):
            with self.subTest(file=file):
                path = self.write(file, [doc, doc], select)
                self.assertEqual(verify(self.root), 1)
                bad = self.document({"stringData": {"a": [{"b": "sensitive-marker"}]}}, **select)
                self.write(file, [doc, bad], select)
                with self.assertRaisesRegex(RecipientPolicyError, "document 2: expected") as error:
                    verify(self.root)
                self.assertNotIn("sensitive-marker", str(error.exception))
                path.unlink()

    def test_yaml_stream_uses_one_encryption_metadata_mapping(self):
        select = {"encrypted_regex": DATA_REGEX}
        first = self.document({"metadata": {"name": "first"}, "data": {"first": CIPHER}}, **select)
        second = self.document({"metadata": {"name": "second"}, "stringData": {"second": CIPHER}}, **select)
        second["sops"] = dict(reversed(second["sops"].items()))
        self.write(CLUSTER, [first, second], select)
        self.assertEqual(verify(self.root), 1)

        other_key = {"age": [{"recipient": RECIPIENT, "enc": wrap(b"other")}]}
        other_mac = {"mac": CIPHER.replace("data:" + b64(b"x"), "data:" + b64(b"y"))}
        for change in (other_key, other_mac, {**other_key, **other_mac}):
            with self.subTest(changed_fields=list(change)):
                independent = {**second, "sops": {**second["sops"], **change}}
                self.write(CLUSTER, [independent], select)
                self.assertEqual(verify(self.root), 1)
                self.write(CLUSTER, [first, independent], select)
                with self.assertRaisesRegex(RecipientPolicyError, "document 2: SOPS metadata differs"):
                    verify(self.root)

    def test_whole_payload_and_binary_implicit_default(self):
        for file in ("secrets/fixture.yaml", "secrets/fixture.json", "secrets/fixture.sops"):
            with self.subTest(file=file):
                selection = {} if file.endswith(".sops") else {"unencrypted_suffix": "_unencrypted"}
                path = self.write(file, [self.document({"data": CIPHER, "other": [None, CIPHER]}, **selection)])
                self.assertEqual(verify(self.root), 1)
                for plain in ("plaintext", False, 0, "ENC[AES256_GCM,invalid]",
                              CIPHER.replace("AES256_GCM", "AES128_GCM"), CIPHER.replace(b64(bytes(16)), "YQ==")):
                    self.write(file, [self.document({"outside_unencrypted": [plain]}, **selection)])
                    with self.assertRaisesRegex(RecipientPolicyError, "encrypted payload"):
                        verify(self.root)
                path.unlink()

    def test_rejects_changed_selection_in_rule_or_envelope(self):
        correct = {"encrypted_regex": DATA_REGEX}
        for changed in ({}, {"encrypted_regex": "^stringData$"}, {"unencrypted_suffix": "_skip"},
                        {**correct, "encrypted_comment_regex": "encrypt"}, {**correct, "mac_only_encrypted": True}):
            for rule, metadata in ((correct, changed), (changed, correct), (changed, changed)):
                with self.subTest(rule=rule, metadata=metadata):
                    self.write(CLUSTER, [self.document({"data": {"password": CIPHER}}, **metadata)], rule)
                    with self.assertRaisesRegex(RecipientPolicyError, "field selection or MAC scope"):
                        verify(self.root)
        (self.root / CLUSTER).unlink()
        self.write("secrets/fixture.yaml", [self.document({"other": "clear"}, **correct)], correct)
        with self.assertRaisesRegex(RecipientPolicyError, "creation rule"):
            verify(self.root)

    def test_duplicate_keys_cannot_hide_serialized_plaintext(self):
        for file in ("secrets/fixture.yaml", "secrets/fixture.sops"):
            path = self.write(file, [self.document({"selected": CIPHER})])
            raw = path.read_text()
            if file.endswith(".yaml"):
                raw = "selected: hidden-plaintext\n" + raw
            else:
                raw = raw.replace('{"selected":', '{"selected":"hidden-plaintext","selected":', 1)
            path.write_text(raw)
            with self.assertRaisesRegex(RecipientPolicyError, "Duplicate mapping"):
                verify(self.root)
            path.unlink()
