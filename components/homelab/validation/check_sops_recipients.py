"""Verify the repository's single-group age policies without private keys."""

import base64
import json
from pathlib import Path
import re
import sys

import yaml


class RecipientPolicyError(Exception):
    pass


def is_hybrid_wrap(key):
    lines = key["enc"].splitlines()
    if lines[:1] != ["-----BEGIN AGE ENCRYPTED FILE-----"] or lines[-1:] != ["-----END AGE ENCRYPTED FILE-----"]:
        return False
    envelope = base64.b64decode("".join(lines[1:-1]), validate=True)
    header, separator, _ = envelope.partition(b"\n--- ")
    stanzas = [line.split(b" ")[1] for line in header.split(b"\n") if line.startswith(b"-> ")]
    # age can add random grease stanzas. Only the ML-KEM stanza may carry
    # a recognized recipient type in this policy.
    return (bool(separator) and header.startswith(b"age-encryption.org/v1\n")
            and stanzas.count(b"mlkem768x25519") == 1
            and all(s == b"mlkem768x25519" or s.endswith(b"-grease") for s in stanzas))


def verify(root):
    rules = yaml.safe_load((root / ".sops.yaml").read_bytes())["creation_rules"]
    recovery = (root / "secrets/recovery-age.pub").read_text().strip()
    policies = []
    for rule in rules:
        groups = rule["key_groups"]
        if len(groups) != 1 or set(groups[0]) != {"age"} or not groups[0]["age"]:
            raise RecipientPolicyError("The recipient check needs support for this SOPS key policy")
        recipients = set(groups[0]["age"])
        if not all(key.startswith("age1pq1") for key in recipients):
            raise RecipientPolicyError("Every SOPS policy reader must have a hybrid age recipient")
        if recovery not in recipients:
            raise RecipientPolicyError("The backup recovery recipient must open every SOPS file")
        policies.append((re.compile(rule["path_regex"]), recipients))

    paths = set((root / "deployments").rglob("*.sops.yaml"))
    paths.update(p for p in (root / "secrets").iterdir() if p.suffix in {".yaml", ".json", ".sops"})
    for path in sorted(paths):
        relative = path.relative_to(root).as_posix()
        expected = next((keys for regex, keys in policies if regex.search(relative)), None)
        if expected is None:
            raise RecipientPolicyError(f"{relative}: missing creation rule")
        if relative == "secrets/age-bootstrap.yaml" and expected != {recovery}:
            raise RecipientPolicyError(f"{relative}: only personal recovery may open the machine identities")
        raw = path.read_bytes()
        documents = [json.loads(raw)] if path.suffix in {".json", ".sops"} else list(yaml.safe_load_all(raw))
        if not documents:
            raise RecipientPolicyError(f"{relative}: empty SOPS file")
        for index, doc in enumerate(documents, start=1):
            metadata = doc.get("sops", {}) if isinstance(doc, dict) else {}
            keys = metadata.get("age", [])
            actual = {key["recipient"] for key in keys}
            other_keys = ("key_groups", "kms", "gcp_kms", "azure_kv", "hckms", "hc_vault", "pgp")
            if actual != expected or any(metadata.get(field) for field in other_keys):
                raise RecipientPolicyError(f"{relative} document {index}: recipients differ from .sops.yaml")
            if len(keys) != len(actual) or not all(is_hybrid_wrap(key) for key in keys):
                raise RecipientPolicyError(f"{relative} document {index}: invalid hybrid age envelope")
    return len(paths)


if __name__ == "__main__":
    try:
        count = verify(Path(sys.argv[1]))
    except RecipientPolicyError as error:
        sys.exit(str(error))
    except (AttributeError, KeyError, TypeError, ValueError, yaml.YAMLError):
        # Parser errors can contain input lines.
        sys.exit("Invalid SOPS metadata or recipient policy")
    print(f"Verified recipient policies for {count} SOPS files")
