"""Enroll a phBot Windows host over pinned SSH or a hybrid age console envelope."""

import argparse
import base64
import hashlib
import json
import subprocess
from pathlib import Path

CURL_SHA256 = "b1766b4450ea20037b35a0fdd9e3e004d13c533227a7c5f7cf9c85ff46cecc85"


def encoded(data):
    return base64.b64encode(data).decode("ascii")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--ssh-config")
    target.add_argument("--age-recipient")
    parser.add_argument("--host")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--phbot-dir", required=True)
    parser.add_argument(
        "--curl-exe",
        required=True,
        type=Path,
        help="qualified Windows x64 curl executable",
    )
    args = parser.parse_args()
    if args.age_recipient:
        if not args.age_recipient.startswith("age1pq1") or not args.output or args.host:
            parser.error(
                "Console enrollment requires a hybrid age recipient and --output"
            )
    elif not args.host or args.output:
        parser.error("SSH enrollment requires --host and --ssh-config")
    curl = args.curl_exe.read_bytes()
    if hashlib.sha256(curl).hexdigest() != CURL_SHA256:
        parser.error("Unexpected curl.exe SHA-256")
    api = subprocess.check_output(
        [
            "kubectl",
            "config",
            "view",
            "--minify",
            "-o",
            "jsonpath={.clusters[0].cluster.server}",
        ],
        text=True,
    ).strip()
    if not api.startswith("https://"):
        parser.error("The Kubernetes context must use HTTPS")
    secret = json.loads(
        subprocess.check_output(
            [
                "kubectl",
                "-n",
                "games",
                "get",
                "secret",
                "legion-publisher-token-v2",
                "-o",
                "json",
            ]
        )
    )["data"]
    payload = {
        "plugin": encoded(
            (Path(__file__).resolve().parents[1] / "src/PartyStats.py").read_bytes()
        ),
        "curl": encoded(curl),
        "endpoint": api.rstrip("/")
        + "/api/v1/namespaces/games/services/legion-ingest:http/proxy/v1/report",
        "root": args.phbot_dir,
        "token": secret["token"],
        "ca": secret["ca.crt"],
    }
    if args.age_recipient:
        # Only ciphertext reaches the filesystem, and an incomplete envelope is unusable.
        ciphertext = subprocess.run(
            ["age", "--encrypt", "--recipient", args.age_recipient],
            input=json.dumps(payload).encode("ascii"),
            capture_output=True,
            check=True,
        ).stdout
        with args.output.open("xb") as output:
            output.write(ciphertext)
        print("Encrypted enrollment SHA-256", hashlib.sha256(ciphertext).hexdigest())
        return
    # Keep credentials in stdin data. PowerShell script-block logs can record source text.
    payload["installer"] = (
        Path(__file__).with_suffix(".ps1").read_text(encoding="utf-8")
    )
    command = "$d = [Console]::In.ReadToEnd() | ConvertFrom-Json; & ([ScriptBlock]::Create($d.installer)) -Enrollment $d"
    result = subprocess.run(
        [
            "ssh",
            "-T",
            "-F",
            args.ssh_config,
            "-o",
            "BatchMode=yes",
            "-o",
            "StrictHostKeyChecking=yes",
            "-o",
            "ControlPath=none",
            "-o",
            "PreferredAuthentications=publickey",
            "-o",
            "HostKeyAlgorithms=ssh-mldsa44-ed25519",
            "-o",
            "PubkeyAcceptedAlgorithms=ssh-mldsa44-ed25519",
            "-o",
            "KexAlgorithms=mlkem768x25519-sha256,sntrup761x25519-sha512,sntrup761x25519-sha512@openssh.com",
            "-o",
            "Ciphers=chacha20-poly1305@openssh.com,aes256-gcm@openssh.com",
            args.host,
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-EncodedCommand",
            encoded(command.encode("utf-16le")),
        ],
        input=json.dumps(payload).encode("ascii"),
        capture_output=True,
        check=False,
        timeout=90,
    )
    if result.returncode or b"Plugin installed" not in result.stdout:
        raise SystemExit(
            "Plugin installation failed; diagnostics suppressed to protect enrollment"
        )
    print("Plugin and private telemetry settings installed")


if __name__ == "__main__":
    main()
