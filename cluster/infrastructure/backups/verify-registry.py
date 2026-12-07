#!/usr/bin/env python3
"""Verify pinned OCI manifests and all of their blobs on a restored zot volume."""

import argparse
import hashlib
import json
from pathlib import Path
import re


def verify(root, reference):
    repository, separator, required_digest = reference.rpartition("@")
    if not separator or not re.fullmatch(r"sha256:[0-9a-f]{64}", required_digest):
        raise ValueError(f"Expected repository@sha256:<digest>, got {reference!r}")
    if any(not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", part) for part in repository.split("/")):
        raise ValueError(f"Invalid local repository name {repository!r}")
    layout = (root / repository).resolve()
    layout.relative_to(root)
    if json.loads((layout / "oci-layout").read_text())["imageLayoutVersion"] != "1.0.0":
        raise ValueError(f"Unsupported OCI layout in {repository}")
    index = json.loads((layout / "index.json").read_text())
    digests = {item["digest"]: item for item in index["manifests"]}
    if required_digest not in digests:
        raise ValueError(f"Pinned manifest missing from {repository}/index.json")

    checked = set()

    def visit(descriptor, structured=False):
        digest = descriptor["digest"]
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
            raise ValueError(f"Unsupported content digest {digest!r}")
        blob = (layout / "blobs" / "sha256" / digest[7:]).resolve()
        blob.relative_to(root)
        if blob.stat().st_size != descriptor["size"]:
            raise ValueError(f"Descriptor size mismatch for {digest}")
        if digest in checked:
            return
        with blob.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest[7:]:
                raise ValueError(f"Blob digest mismatch for {digest}")
        checked.add(digest)
        if not structured:
            return
        item = json.loads(blob.read_bytes())
        if item.get("schemaVersion") != 2:
            raise ValueError(f"Unexpected manifest format for {digest}")
        if "manifests" in item:
            if not item["manifests"]:
                raise ValueError(f"Empty manifest index for {digest}")
            for child in item["manifests"]:
                visit(child, structured=True)
        else:
            visit(item["config"])
            for layer in item["layers"]:
                visit(layer)

    visit(digests[required_digest], structured=True)
    print(f"{reference} verified ({len(checked)} content digests)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mount", type=Path, help="root of the restored, read-only zot PVC")
    parser.add_argument("references", nargs="+", help="local repository@sha256:<digest>")
    args = parser.parse_args()
    for ref in args.references:
        verify(args.mount.resolve(), ref)
