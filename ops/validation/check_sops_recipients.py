"""Verify age recipients, field selection, and encrypted values without private keys."""

import base64
import json
from pathlib import Path
import re
import sys

import yaml


class RecipientPolicyError(Exception):
    pass


DATA_REGEX = "^(data|stringData)$"
HOST_RUNTIME_MANIFESTS = {
    f"ops/credentials/host-runtime/{name}.sops.yaml"
    for name in ("backups", "generated", "unifi")
}
FIELD_SELECTORS = (
    "encrypted_regex", "unencrypted_regex", "encrypted_suffix", "unencrypted_suffix",
    "encrypted_comment_regex", "unencrypted_comment_regex",
)
CIPHERTEXT = re.compile(
    r"ENC\[AES256_GCM,data:([A-Za-z0-9+/=]+),iv:([A-Za-z0-9+/=]+),"
    r"tag:([A-Za-z0-9+/=]+),type:(str|bytes|int|float|bool|time|comment)\]"
)


def check_selection(settings, partial, location):
    selectors = {key: settings[key] for key in FIELD_SELECTORS if key in settings}
    expected = ({"encrypted_regex": DATA_REGEX},) if partial else ({}, {"unencrypted_suffix": "_unencrypted"})
    if selectors not in expected or settings.get("mac_only_encrypted", False) is not False:
        raise RecipientPolicyError(f"{location}: unexpected SOPS field selection or MAC scope")


def is_ciphertext(value):
    match = CIPHERTEXT.fullmatch(value) if isinstance(value, str) else None
    if not match:
        return False
    try:
        data, iv, tag = (base64.b64decode(part, validate=True) for part in match.groups()[:3])
    except ValueError:
        return False
    return bool(data) and len(iv) == 32 and len(tag) == 16


def check_values(value, selected, location):
    if isinstance(value, dict):
        for key, child in value.items():
            check_values(child, selected or key in ("data", "stringData"), location)
    elif isinstance(value, list):
        for child in value:
            check_values(child, selected, location)
    elif selected and value not in (None, "", b"") and not is_ciphertext(value):
        raise RecipientPolicyError(f"{location}: expected an AES-256-GCM encrypted payload value")


def unique_mapping(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise RecipientPolicyError("Duplicate mapping key in SOPS input")
        result[key] = value
    return result


class UniqueSafeLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        self.flatten_mapping(node)
        return unique_mapping(self.construct_pairs(node, deep=deep))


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
    rules = yaml.load((root / ".sops.yaml").read_bytes(), Loader=UniqueSafeLoader)["creation_rules"]
    recovery = (root / "secrets/keys/recovery-age.pub").read_text().strip()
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
        policies.append((re.compile(rule["path_regex"]), recipients, rule))

    paths = set()
    for subtree in ("cluster", "nix/hosts/cluster", "ops/credentials"):
        directory = root / subtree
        if directory.is_dir():
            paths.update(directory.rglob("*.sops.yaml"))
    secrets_dir = root / "secrets"
    if secrets_dir.is_dir():
        for p in secrets_dir.rglob("*"):
            if p.is_file() and p.suffix in {".yaml", ".json", ".sops"} and "recovery" not in p.relative_to(secrets_dir).parts:
                paths.add(p)
    for path in sorted(paths):
        relative = path.relative_to(root).as_posix()
        match = next(((keys, rule) for regex, keys, rule in policies if regex.search(relative)), None)
        if match is None:
            raise RecipientPolicyError(f"{relative}: missing creation rule")
        expected, rule = match
        partial = relative.startswith("cluster/") or relative in HOST_RUNTIME_MANIFESTS
        check_selection(rule, partial, f"{relative} creation rule")
        if relative == "secrets/escrow/age-bootstrap.yaml" and expected != {recovery}:
            raise RecipientPolicyError(f"{relative}: only personal recovery may open the machine identities")
        raw = path.read_bytes()
        if path.suffix in {".json", ".sops"}:
            documents = [json.loads(raw, object_pairs_hook=unique_mapping)]
        else:
            documents = list(yaml.load_all(raw, Loader=UniqueSafeLoader))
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
            location = f"{relative} document {index}"
            check_selection(metadata, partial, location)
            if not is_ciphertext(metadata.get("mac")):
                raise RecipientPolicyError(f"{location}: invalid encrypted MAC")
            # SOPS encrypts one tree and repeats its metadata in each YAML document.
            # During decryption it uses document 1's data key and MAC for the whole stream.
            if index > 1 and metadata != documents[0]["sops"]:
                raise RecipientPolicyError(
                    f"{location}: SOPS metadata differs from document 1; "
                    "encrypt the whole YAML stream together or store separate files"
                )
            check_values({key: value for key, value in doc.items() if key != "sops"}, not partial, location)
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
