#!/usr/bin/env python3
"""Run a command with an ephemeral homelab Kubernetes administrator config."""
import argparse
import json
import os
import subprocess
import tempfile
from pathlib import Path
import yaml

def capture(command, timeout=45, **kwargs):
    return subprocess.run(command, capture_output=True, check=True, timeout=timeout, **kwargs).stdout

def _default_inventory_path():
    repo = Path(__file__).resolve().parents[2]
    live = repo / "nix/hosts/cluster/inventory.json"
    return live if live.is_file() else repo / "nix/hosts/cluster/inventory.example.json"


INVENTORY = json.loads(Path(
    os.environ.get("HOMELAB_INVENTORY") or _default_inventory_path()
).read_text())
SERVERS = tuple(host["management"] for host in INVENTORY["hosts"].values())

def handover_identity(server):
    # Until the workstation generation switches, the user service holds the
    # key in tmpfs. Trust only the repository pin for this exact node.
    state = Path.home() / ".local/state/infra-cluster-ssh-handover"
    host = next(name for name, node in INVENTORY["hosts"].items() if node["management"] == server)
    if not (state / (host + ".enabled")).is_file():
        return None
    pin = (state / "bundle" / (host + ".pin")).resolve(strict=True)
    inventory = Path(os.environ.get("HOMELAB_HOST_KEYS") or
                     Path(__file__).resolve().parents[2] / "machines/ssh-host-keys.json")
    entry = json.loads(inventory.read_text())[host + "-pq"]
    expected = ",".join(entry["hostNames"]) + " " + entry["publicKey"]
    if not pin.is_relative_to("/nix/store") or pin.read_text().strip() != expected:
        raise ValueError("Cluster handover host pin differs from the repository")
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
    return runtime / "infra-cluster-ssh-handover/cluster-admin-ssh", pin

def read_admin_config():
    # Use the trust policy installed on the workstation. Once a node has a
    # hybrid pin, a missing key or failed login must fail closed for that node.
    pins = Path("/etc/ssh/ssh_known_hosts").read_text().splitlines()
    hybrid_hosts = set()
    for line in pins:
        fields = line.split()
        if len(fields) >= 3 and fields[1] == "ssh-mldsa44-ed25519":
            hybrid_hosts.update(fields[0].split(","))
    for index, server in enumerate(SERVERS):
        identity = "/run/secrets/cluster-admin-ssh"
        known_hosts = "/etc/ssh/ssh_known_hosts"
        if server not in hybrid_hosts:
            staged = handover_identity(server)
            if not staged:
                if index == len(SERVERS) - 1:
                    raise RuntimeError(f"No pinned ssh-mldsa44-ed25519 host key for {server}")
                continue
            identity, known_hosts = map(str, staged)
        command = ["ssh", "-F", "/dev/null", "-i", identity,
                   "-o", "KexAlgorithms=mlkem768x25519-sha256",
                   "-o", "HostKeyAlgorithms=ssh-mldsa44-ed25519",
                   "-o", "PubkeyAcceptedAlgorithms=ssh-mldsa44-ed25519",
                   "-o", "IdentitiesOnly=yes", "-o", "IdentityAgent=none",
                   "-o", "UserKnownHostsFile=/dev/null", "-o", "GlobalKnownHostsFile=" + known_hosts,
                   "-o", "StrictHostKeyChecking=yes", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
                   f"funforgiven@{server}", "sudo -n cat /etc/rancher/k3s/k3s.yaml"]
        try: return capture(command)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            if index == len(SERVERS) - 1: raise

def cluster_config():
    document = yaml.safe_load(read_admin_config())
    document["clusters"][0]["cluster"]["server"] = "https://" + INVENTORY["cluster"]["apiVip"] + ":6443"
    fd = os.memfd_create("homelab-kubeconfig")
    try:
        os.write(fd, yaml.safe_dump(document).encode())
    except BaseException:
        os.close(fd)
        raise
    return fd

def execute(cluster, command):
    if cluster != "cluster":
        raise ValueError("only the homelab cluster is configured")
    fd = cluster_config()
    try:
        with tempfile.TemporaryDirectory(prefix="homelab-access-", dir="/dev/shm") as temporary:
            environment = dict(os.environ)
            environment["KUBECONFIG"] = f"/proc/{os.getpid()}/fd/{fd}"
            if Path(command[0]).name == "kubectl":
                command = [command[0], "--cache-dir", temporary + "/discovery", *command[1:]]
            return subprocess.run(command, env=environment).returncode
    finally:
        os.close(fd)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cluster", choices=("cluster",))
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command: parser.error("provide a command after cluster")
    return execute(args.cluster, command)

if __name__ == "__main__":
    os.umask(0o077)
    try: raise SystemExit(main())
    except Exception: raise SystemExit("Homelab access failed; check pinned SSH access and cluster networking. Credential diagnostics suppressed.") from None
