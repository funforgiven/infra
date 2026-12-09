"""Manage only workstation's dedicated SSH link to the Windows peer. Paths are pinned by Nix."""

import base64
import ctypes
import fcntl
import json
import os
import resource
import socket
import subprocess
import sys
from pathlib import Path

IP = "@ip@"
WG = "@wg@"
NFT = "@nft@"
IPTABLES = "@iptables@"
SOPS = "@sops@"
SECRET = "@secret@"
IFACE = "@iface@"
LOCAL, REMOTE = "@local@", "@remote@"
UPLINK, LAN, WINDOWS = "@uplink@", "@lan@", "@windows@"
PUBLIC = "@public@"
PEER = "@peer@"
PORT = int("@port@")
TABLE = "@table@"
OWNER = "@owner@"
ALLOW = [
    "INPUT",
    "-i",
    UPLINK,
    "-s",
    WINDOWS,
    "-d",
    LAN,
    "-p",
    "udp",
    "--dport",
    str(PORT),
    "-m",
    "comment",
    "--comment",
    OWNER,
    "-j",
    "ACCEPT",
]


def run(args, *, data=None, required=True, fds=()):
    result = subprocess.run(
        args,
        input=data,
        capture_output=True,
        pass_fds=fds,
        check=False,
        env={"LC_ALL": "C", "SOPS_AGE_KEY_FILE": "/var/lib/sops-nix/age-pq.txt"},
    )
    if required and result.returncode:
        # Tool diagnostics can contain key material.
        raise RuntimeError(f"{Path(args[0]).name} failed during {args[1]}")
    return result


def routes(*args):
    return json.loads(run([IP, "-j", "-4", "route", *args]).stdout)


def tunnel_present():
    links = json.loads(run([IP, "-j", "link", "show"]).stdout)
    if not any(link["ifname"] == IFACE for link in links):
        return False
    if run([WG, "show", IFACE, "public-key"]).stdout.decode().strip() != PUBLIC:
        raise RuntimeError("Interface name is already owned by another configuration")
    if run([WG, "show", IFACE, "peers"]).stdout.decode().split() != [PEER]:
        raise RuntimeError("Unexpected peers on the management interface")
    return True


def check_lan():
    r = routes("get", WINDOWS)[0]
    if r.get("dev") != UPLINK or r.get("prefsrc") != LAN:
        raise RuntimeError("The original direct Windows LAN route is unavailable")


def table_exists():
    tables = json.loads(run([NFT, "-j", "list", "tables"]).stdout)["nftables"]
    if not any(
        x.get("table", {}).get("family") == "inet" and x["table"]["name"] == TABLE
        for x in tables
    ):
        return False
    existing = json.loads(run([NFT, "-j", "list", "table", "inet", TABLE]).stdout)[
        "nftables"
    ]
    if not any(x.get("table", {}).get("comment") == OWNER for x in existing):
        raise RuntimeError("Firewall table name is already in use")
    return True


def firewall(enable):
    exists = table_exists()
    allow = run([IPTABLES, "-w", "-C", *ALLOW], required=False).returncode == 0
    if not enable:
        if allow:
            run([IPTABLES, "-w", "-D", *ALLOW])
        if exists:
            run([NFT, "delete", "table", "inet", TABLE])
        return
    # nft drops precede the ordinary workstation firewall. Its one exact-source
    # accept below lets a Windows-initiated handshake through NixOS's input policy.
    rules = f'''table inet {TABLE} {{
        comment "{OWNER}"
        chain input {{
            type filter hook input priority -10; policy accept;
            iifname "{UPLINK}" ip saddr {WINDOWS} ip daddr {LAN} udp dport {PORT} return
            udp dport {PORT} drop
            iifname "{IFACE}" ip saddr {REMOTE} ip daddr {LOCAL} tcp sport 22 ct state established return
            iifname "{IFACE}" drop
        }}
        chain forward {{
            type filter hook forward priority -10; policy accept;
            iifname "{IFACE}" drop
            oifname "{IFACE}" drop
        }}
        chain output {{
            type filter hook output priority -10; policy accept;
            ip daddr {REMOTE} oifname != "{IFACE}" drop
            oifname "{IFACE}" ip saddr {LOCAL} ip daddr {REMOTE} tcp dport 22 return
            oifname "{IFACE}" drop
        }}
    }}'''
    if exists:
        rules = f"delete table inet {TABLE}\n" + rules
    run([NFT, "-f", "-"], data=rules.encode())
    if not allow:
        run([IPTABLES, "-w", "-I", *ALLOW])


def up():
    check_lan()
    exists = tunnel_present()
    before = routes("show", "default")
    others = set(run([WG, "show", "interfaces"]).stdout.split()) - {IFACE.encode()}
    if any(r.get("dev") != IFACE for r in routes("show", "exact", REMOTE + "/32")):
        raise RuntimeError("Requested Windows host route is already owned")
    for link in json.loads(run([IP, "-j", "-4", "address", "show"]).stdout):
        if link["ifname"] != IFACE and any(
            a.get("local") in (LOCAL, REMOTE) for a in link.get("addr_info", [])
        ):
            raise RuntimeError("Requested tunnel address is already assigned")
    if not exists:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
            udp.bind(("0.0.0.0", PORT))
    material = json.loads(
        run([SOPS, "decrypt", "--output-type", "json", SECRET]).stdout
    )
    private, psk = (
        material[k].encode("ascii") for k in ("private_key", "preshared_key")
    )
    if any(
        len(base64.b64decode(k, validate=True)) != 32
        or base64.b64decode(k) == bytes(32)
        for k in (private, psk)
    ):
        raise ValueError("Invalid nonzero WireGuard key")
    if run([WG, "pubkey"], data=private + b"\n").stdout.strip() != PUBLIC.encode():
        raise ValueError("Wrong workstation identity in escrow")
    cfg = (
        b"[Interface]\nPrivateKey = "
        + private
        + f"\nListenPort = {PORT}\n[Peer]\nPublicKey = {PEER}\n".encode()
    )
    cfg += b"PresharedKey = " + psk + f"\nAllowedIPs = {REMOTE}/32\n".encode()
    created = False
    try:
        firewall(True)
        if not exists:
            run([IP, "link", "add", IFACE, "type", "wireguard"])
            created = True
        fd = os.memfd_create("wireguard-config")
        try:
            os.write(fd, cfg)
            os.lseek(fd, 0, os.SEEK_SET)
            run([WG, "syncconf", IFACE, f"/proc/self/fd/{fd}"], fds=(fd,))
        finally:
            os.close(fd)
        run([IP, "-4", "address", "replace", LOCAL + "/32", "dev", IFACE])
        run([IP, "link", "set", IFACE, "up"])
        run([IP, "-4", "route", "replace", REMOTE + "/32", "dev", IFACE, "src", LOCAL])
        check_lan()
        after = set(run([WG, "show", "interfaces"]).stdout.split()) - {IFACE.encode()}
        if (
            not tunnel_present()
            or routes("get", REMOTE)[0]["dev"] != IFACE
            or before != routes("show", "default")
            or others != after
        ):
            raise RuntimeError(
                "Management or pre-existing network state failed verification"
            )
    except Exception:
        if not exists:
            if created:
                run([IP, "link", "delete", IFACE])
            firewall(False)
        raise


def main():
    if os.geteuid() != 0 or sys.argv[1:] not in (["up"], ["down"], ["firewall"]):
        raise SystemExit("Use the root-managed up, down or firewall operation")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    ctypes.CDLL(None).prctl(4, 0, 0, 0, 0)
    with open(f"/run/infra-{IFACE}.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if sys.argv[1] == "down":
            if tunnel_present():
                run([IP, "link", "delete", IFACE])
            firewall(False)
        elif sys.argv[1] == "firewall":
            if tunnel_present():
                firewall(True)
        else:
            up()
    print("Windows peer WireGuard", sys.argv[1], "complete")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        sys.exit(
            f"Windows peer WireGuard operation failed: {type(exc).__name__}: {exc}"
            if isinstance(exc, RuntimeError)
            else f"Windows peer WireGuard operation failed: {type(exc).__name__}"
        )
