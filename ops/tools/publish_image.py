#!/usr/bin/env python3
"""Publish an application image from an OCI layout or a single-image Docker archive."""

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from encrypted_inputs import decrypt_one


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("application", choices=("matrix", "sroster-api", "sroster-web"))
    parser.add_argument("tag")
    parser.add_argument("image", type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r"[\w][\w.-]{0,127}", args.tag, re.ASCII):
        parser.error("Invalid image tag")
    path = args.image.resolve()
    if path.is_dir() and (path / "oci-layout").is_file():
        source = f"oci:{path}"
    elif path.is_file():
        source = f"docker-archive:{path}"
    else:
        parser.error("Expected a single-image Docker archive or an OCI image layout")

    project, repository = {
        "matrix": ("matrix", "runtime"),
        "sroster-api": ("sroster", "api"),
        "sroster-web": ("sroster", "web"),
    }[args.application]
    repo_root = Path.cwd() if (Path.cwd() / "secrets/homelab/harbor-registry.yaml").is_file() else ROOT
    settings = decrypt_one(repo_root / "secrets/homelab/harbor-registry.yaml")
    hostname = settings["registry"]
    if not isinstance(hostname, str) or not hostname.startswith("harbor.cloud."):
        sys.exit("Unexpected publishing destination in registry credentials")
    image_name = f"{hostname}/{project}/{repository}"
    destination = f"{image_name}:{args.tag}"
    credential = settings["projects"][project]["publisher"]
    token = base64.b64encode(
        f"{credential['username']}:{credential['password']}".encode()
    ).decode()
    auth = os.memfd_create("private-registry-auth", os.MFD_CLOEXEC)
    try:
        os.write(auth, json.dumps({"auths": {hostname: {"auth": token}}}).encode())
        os.lseek(auth, 0, os.SEEK_SET)
        auth_path = f"/proc/self/fd/{auth}"
        # Ask Skopeo for the digest actually published. Docker archives can be
        # converted to a registry manifest during transfer.
        with os.fdopen(os.memfd_create("published-digest"), "w+b") as digest:
            subprocess.run(
                ["skopeo", "copy", "--quiet", "--all", "--dest-authfile", auth_path,
                 "--digestfile", f"/proc/self/fd/{digest.fileno()}", source, "docker://" + destination],
                pass_fds=(auth, digest.fileno()), check=True,
            )
            digest.seek(0)
            expected = digest.read().decode("ascii").strip()
        manifest = subprocess.check_output(
            ["skopeo", "inspect", "--raw", "--authfile", auth_path, "docker://" + destination],
            pass_fds=(auth,),
        )
        if expected != "sha256:" + hashlib.sha256(manifest).hexdigest():
            sys.exit("Registry tag does not serve the manifest that was published")
        print(f"{image_name}@{expected}")
    finally:
        os.close(auth)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        sys.exit(f"Registry publication failed (exit {exc.returncode})")
