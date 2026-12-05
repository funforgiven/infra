"""Stage a Mullvad gateway and a synthetic routed client in private network namespaces."""

import argparse
import base64
import configparser
import contextlib
import ipaddress
import json
import os
from pathlib import Path
import secrets
import signal
import socket
import subprocess
import sys
import time


RELAYS = {
    "jp": ("jp-osa-wg-102", "4Gl6OMUtsLEDIrg23j/COdpKsCi7W9tzM4zvBPXOy18="),
    "us": ("us-nyc-wg-301", "IzqkjVCdJYC1AShILfzebchTlKCqVCt/SMEXolaS3Uc="),
}
GATEWAY = "mullvad-gateway"
CLIENT = "mullvad-canary"
WG = "wg0"


def run(*args, data=None, timeout=20):
    # wg and the provider client can print sensitive diagnostics. Report only the operation.
    result = subprocess.run(args, input=data, capture_output=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"{Path(args[0]).name} {args[1]} returned {result.returncode}")
    return result.stdout.strip()


def profile(path, region):
    config = configparser.ConfigParser(interpolation=None)
    with path.open() as stream:
        config.read_file(stream)
    interface, peer = config["Interface"], config["Peer"]
    if (set(config) != {"DEFAULT", "Interface", "Peer"} or config.defaults()
            or set(interface) - {"address", "privatekey", "dns", "mtu"}
            or set(peer) - {"publickey", "endpoint", "allowedips", "persistentkeepalive"}):
        raise ValueError("unexpected provider profile options")
    public = peer["PublicKey"]
    if public != RELAYS[region][1]:
        raise ValueError("unexpected relay public key")
    ip, port = peer["Endpoint"].rsplit(":", 1)
    if ipaddress.ip_address(ip).version != 4 or not 1 <= int(port) <= 65535:
        raise ValueError("invalid relay endpoint")
    allowed = {ipaddress.ip_network(s.strip()) for s in peer["AllowedIPs"].split(",")}
    if allowed != {ipaddress.ip_network("0.0.0.0/0"), ipaddress.ip_network("::/0")}:
        raise ValueError("profile must support both IP families")
    addresses = [ipaddress.ip_interface(s.strip()) for s in interface["Address"].split(",")]
    if sorted(a.network.prefixlen for a in addresses) != [32, 128]:
        raise ValueError("expected one address per family")
    key = interface["PrivateKey"].encode()
    if len(base64.b64decode(key, validate=True)) != 32:
        raise ValueError("invalid device key")
    return key, public, peer["Endpoint"], addresses


def inside(namespace, *cmd, **kwargs):
    return run("ip", "netns", "exec", namespace, *cmd, **kwargs)


def ip(namespace, *cmd):
    return run("ip", "-n", namespace, *cmd)


def configure_tunnel(key, public, endpoint, addresses):
    inside(GATEWAY, "wg", "set", WG, "private-key", "/dev/stdin", "peer", public,
           "endpoint", endpoint, "allowed-ips", "0.0.0.0/0,::/0", "persistent-keepalive", "25",
           data=key + b"\n")
    original = inside(GATEWAY, "wg", "show", WG, "public-key")
    for address in addresses:
        ip(GATEWAY, "address", "add", str(address), "dev", WG)
    ip(GATEWAY, "link", "set", WG, "mtu", "1280", "up")
    # The initial peer may reach only Mullvad's ephemeral-peer negotiation API.
    ip(GATEWAY, "route", "add", "10.64.0.1/32", "dev", WG)
    inside(GATEWAY, "mullvad-upgrade-tunnel", "-kem", "cme-mlkem", "-wg-interface", WG, timeout=100)
    verify_session(original)
    for family in ("-4", "-6"):
        ip(GATEWAY, family, "route", "add", "default", "dev", WG)
    return original


def verify_session(original):
    psk = inside(GATEWAY, "wg", "show", WG, "preshared-keys").split()
    if len(psk) != 2 or psk[1] == b"(none)" or not any(base64.b64decode(psk[1], validate=True)):
        raise RuntimeError("negotiation did not install a PSK")
    if inside(GATEWAY, "wg", "show", WG, "public-key") == original:
        raise RuntimeError("negotiation did not replace the device key with an ephemeral key")


def configure_client():
    ip(GATEWAY, "link", "add", "test0", "type", "veth", "peer", "name", "eth0", "netns", CLIENT)
    for ns, dev, addresses in (
        (GATEWAY, "test0", ("198.18.0.1/30", "2001:db8:10::1/64")),
        (CLIENT, "eth0", ("198.18.0.2/30", "2001:db8:10::2/64")),
    ):
        for address in addresses:
            args = ["address", "add", address, "dev", dev]
            if ":" in address:
                args.append("nodad")
            ip(ns, *args)
        ip(ns, "link", "set", dev, "mtu", "1280", "up")
    # Both interfaces are inside these two namespaces. No LAN or host ingress is attached.
    inside(GATEWAY, "nft", "-f", "-", data=b"""
        table inet gateway {
          chain forward {
            type filter hook forward priority filter; policy drop;
            iifname "test0" oifname "wg0" ip saddr 198.18.0.2 accept
            iifname "test0" oifname "wg0" ip6 saddr 2001:db8:10::2 accept
            iifname "wg0" oifname "test0" ct state established,related accept
          }
          chain postrouting {
            type nat hook postrouting priority srcnat; policy accept;
            oifname "wg0" ip saddr 198.18.0.2 masquerade
            oifname "wg0" ip6 saddr 2001:db8:10::2 masquerade
          }
        }
    """)
    inside(GATEWAY, "sysctl", "-qw", "net.ipv4.ip_forward=1", "net.ipv6.conf.all.forwarding=1")
    ip(CLIENT, "route", "add", "default", "via", "198.18.0.1")
    ip(CLIENT, "-6", "route", "add", "default", "via", "2001:db8:10::1")


def probe_exit(number, family):
    name = f"ipv{number}.am.i.mullvad.net"
    addr = socket.getaddrinfo(name, 443, family, socket.SOCK_STREAM)[0][4][0]
    target = f"[{addr}]" if number == 6 else addr
    return [f"-{number}", "--noproxy", "*", "--silent", "--fail", "--resolve",
            f"{name}:443:{target}", f"https://{name}/json"]


def verify(region):
    relay = RELAYS[region][0]
    probes = [probe_exit(4, socket.AF_INET), probe_exit(6, socket.AF_INET6)]
    for number, args in zip((4, 6), probes):
        response = inside(CLIENT, "curl", "--connect-timeout", "8", "--max-time", "20",
                          "--retry", "1", *args, timeout=50)
        result = json.loads(response)
        if (result.get("mullvad_exit_ip") is not True or result.get("mullvad_exit_ip_hostname") != relay
                or ipaddress.ip_address(result["ip"]).version != number):
            raise RuntimeError(f"unexpected IPv{number} exit relay")
    if not fresh_handshake():
        raise RuntimeError("no recent post-upgrade handshake")
    print(f"{relay} verified from the routed client over IPv4 and IPv6 with a fresh PQ PSK.", flush=True)
    return probes


def verify_closed(probes):
    ip(GATEWAY, "link", "set", WG, "down")
    for args in probes:
        response = subprocess.run(
            ["ip", "netns", "exec", CLIENT, "curl", "--max-time", "3", *args],
            capture_output=True, timeout=6,
        )
        if response.returncode not in (7, 28):
            raise RuntimeError("the routed client did not fail closed when the tunnel went down")
    print("Tunnel-down check passed for IPv4 and IPv6.", flush=True)


def fresh_handshake():
    stamp = int(inside(GATEWAY, "wg", "show", WG, "latest-handshakes").split()[1])
    return 0 <= time.time() - stamp < 300


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--region", choices=RELAYS, required=True)
    parser.add_argument("--profile", type=Path, help="use an explicit profile for a one-shot test")
    parser.add_argument("--once", action="store_true", help="tear down immediately after the routed checks")
    args = parser.parse_args()
    path = args.profile or Path(os.environ["CREDENTIALS_DIRECTORY"]) / "profile"
    key, public, endpoint, addresses = profile(path, args.region)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    with contextlib.ExitStack() as cleanup:
        for ns in (GATEWAY, CLIENT):
            run("ip", "netns", "add", ns)
            cleanup.callback(run, "ip", "netns", "delete", ns)
            ip(ns, "link", "set", "lo", "up")
        # WireGuard's UDP socket keeps the route of its birth namespace after the link moves.
        temp_link = "mvpq" + secrets.token_hex(4)
        run("ip", "link", "add", temp_link, "type", "wireguard")
        try:
            run("ip", "link", "set", temp_link, "netns", GATEWAY)
        except BaseException:
            run("ip", "link", "delete", temp_link)
            raise
        ip(GATEWAY, "link", "set", temp_link, "name", WG)
        original = configure_tunnel(key, public, endpoint, addresses)
        configure_client()
        probes = verify(args.region)
        if args.once:
            verify_closed(probes)
            return
        if "NOTIFY_SOCKET" in os.environ:
            run("systemd-notify", "--ready")
        checked_at = time.monotonic()
        while True:
            time.sleep(60)
            verify_session(original)
            if not fresh_handshake():
                raise RuntimeError("stale handshake; reconnecting with the escrowed device identity")
            if time.monotonic() - checked_at >= 300:
                verify(args.region)
                checked_at = time.monotonic()


if __name__ == "__main__":
    try:
        main()
    except (configparser.Error, KeyError, ValueError, UnicodeError):
        # These parser exceptions can include the original input line.
        sys.exit("Invalid gateway profile or exit response")
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        sys.exit(str(error) if isinstance(error, RuntimeError) else type(error).__name__)
