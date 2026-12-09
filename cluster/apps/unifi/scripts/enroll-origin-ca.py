#!/usr/bin/env python3
"""Enroll only the PUBLIC origin CA over an already pinned SSH identity."""
import argparse
from pathlib import Path
import subprocess
import tempfile

import yaml

ROOT = Path(__file__).resolve().parents[4]
DESTINATION = ROOT / "cluster/apps/unifi"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="ubuntu@10.0.40.127", help="SSH target for the UniFi VM (user@host)")
    parser.add_argument("--identity-file", help="Override the enrolled UniFi SSH client identity")
    parser.add_argument("--known-hosts-file", help="Optional file containing the console-verified host key")
    args = parser.parse_args()
    known_hosts = ["-o", f"UserKnownHostsFile={args.known_hosts_file}"] if args.known_hosts_file else []
    identity = ["-i", args.identity_file] if args.identity_file else []
    result = subprocess.run(
        ["ssh", *identity, "-o", "IdentitiesOnly=yes",
         "-o", "KexAlgorithms=mlkem768x25519-sha256",
         "-o", "HostKeyAlgorithms=ssh-mldsa44-ed25519",
         "-o", "PubkeyAcceptedAlgorithms=ssh-mldsa44-ed25519",
         "-o", "IdentityAgent=none", "-o", "StrictHostKeyChecking=yes",
         "-o", "BatchMode=yes", *known_hosts, args.host,
         "sudo -n cat /var/lib/unifi-proxy/tls/ca.crt"],
        capture_output=True, check=True,
    )
    certificate = result.stdout.decode("ascii")
    if not certificate.startswith("-----BEGIN CERTIFICATE-----") or len(certificate) > 16384:
        raise SystemExit("The host did not return one public PEM certificate")
    with tempfile.TemporaryDirectory() as temporary:
        ca = Path(temporary) / "ca.crt"
        ca.write_text(certificate)
        subprocess.run(["openssl", "verify", "-CAfile", str(ca), str(ca)], check=True)
        subprocess.run(["openssl", "x509", "-checkend", "2592000", "-noout", "-in", str(ca)], check=True)
    document = {
        "apiVersion": "v1", "kind": "ConfigMap",
        "metadata": {"name": "unifi-origin-ca", "namespace": "unifi"},
        "data": {"ca.crt": certificate},
    }
    (DESTINATION / "origin-ca.yaml").write_text(yaml.safe_dump(document, sort_keys=False))
    path = DESTINATION / "kustomization.yaml"
    kustomization = yaml.safe_load(path.read_text())
    if "origin-ca.yaml" not in kustomization["resources"]:
        kustomization["resources"].append("origin-ca.yaml")
        path.write_text(yaml.safe_dump(kustomization, sort_keys=False))
    print("Public CA enrolled; review and commit origin-ca.yaml and kustomization.yaml.")


if __name__ == "__main__":
    main()
