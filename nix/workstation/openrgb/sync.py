"""Sync DMS matugen palette to OpenRGB SDK server (steady static theme color)."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shlex
import socket
import subprocess
import sys
import time
from typing import Any


DEFAULT_SERVER = "127.0.0.1:6742"
DEFAULT_SEED_HEX = "#c02030"
DEFAULT_BRIGHTNESS = 0.65
LED_GAMMA = 2.2
PREFERRED_MODES: tuple[str, ...] = ("Static", "Direct")

_DEVICE_HEADER_RE = re.compile(r"^(\d+):\s+(.+)$")


def parse_hex_rgb(value: str, fallback: tuple[int, int, int] = (0xC0, 0x20, 0x30)) -> list[int]:
    raw = str(value or "").strip().lstrip("#")
    if len(raw) == 6:
        try:
            return [int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16)]
        except ValueError:
            pass
    return list(fallback)


def load_seed_rgb(path: Path) -> list[int]:
    data: dict[str, Any] = {}
    if path.exists():
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            data = loaded
    if not data.get("source_color"):
        dms_colors = path.parent / "dms-colors.json"
        if dms_colors.exists():
            try:
                cached = json.loads(dms_colors.read_text(encoding="utf-8"))
                dark = (cached.get("colors") or {}).get("dark") or {}
                if isinstance(dark, dict) and dark.get("source_color"):
                    data["source_color"] = dark["source_color"]
            except (OSError, ValueError, AttributeError):
                pass
    raw = data.get("source_color") or data.get("primary") or DEFAULT_SEED_HEX
    return parse_hex_rgb(str(raw))


def derive_led_hex(seed_rgb: list[int], brightness: float = DEFAULT_BRIGHTNESS) -> str:
    """Convert DMS sRGB seed color to linear-PWM gamma-2.2 hex scaled by brightness."""
    scale = max(0.05, min(1.0, float(brightness)))
    linear = [(c / 255.0) ** LED_GAMMA for c in seed_rgb]
    peak = max(linear)
    if peak <= 1e-6:
        ch = int(round(255.0 * scale))
        return f"{ch:02X}{ch:02X}{ch:02X}"
    rgb = [int(round((c / peak) * 255.0 * scale)) for c in linear]
    return f"{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"


def parse_detailed_devices(output: str) -> list[dict[str, Any]]:
    """Parse `openrgb --list-detailed` output into device indices and mode lists."""
    devices: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for line in output.splitlines():
        header = _DEVICE_HEADER_RE.match(line)
        if header:
            current = {
                "index": int(header.group(1)),
                "name": header.group(2).strip(),
                "modes": [],
            }
            devices.append(current)
            continue
        if current is None:
            continue
        stripped = line.strip()
        if stripped.startswith("Modes:"):
            raw_modes = stripped[len("Modes:") :].strip()
            modes: list[str] = []
            try:
                tokens = shlex.split(raw_modes)
            except ValueError:
                tokens = raw_modes.split()
            for token in tokens:
                cleaned = token.strip("[]").strip("'\"")
                if cleaned:
                    modes.append(cleaned)
            current["modes"] = modes
    return devices


def choose_mode(modes: list[str]) -> str | None:
    by_lower = {m.lower(): m for m in modes}
    for preferred in PREFERRED_MODES:
        found = by_lower.get(preferred.lower())
        if found is not None:
            return found
    return None


def base_openrgb_args(server: str) -> list[str]:
    """OpenRGB CLI autoconnects to 127.0.0.1:6742; adding --client duplicates it."""
    args = ["openrgb", "--nodetect"]
    if server not in ("127.0.0.1:6742", "localhost:6742"):
        args.extend(["--noautoconnect", "--client", server])
    return args


def build_apply_args(
    devices: list[dict[str, Any]], color_hex: str, server: str
) -> list[str]:
    args: list[str] = []
    for dev in devices:
        mode = choose_mode(dev.get("modes") or [])
        if mode is None:
            continue
        args.extend(["-d", str(dev["index"]), "-m", mode, "-c", color_hex])
    if not args:
        return []
    return [*base_openrgb_args(server), *args]


def wait_for_server(server: str, retries: int = 20, delay_s: float = 0.5) -> None:
    host, _, port_str = server.rpartition(":")
    host = host or "127.0.0.1"
    port = int(port_str) if port_str else 6742
    for attempt in range(max(1, retries)):
        try:
            with socket.create_connection((host, port), timeout=1.0):
                return
        except OSError:
            if attempt + 1 < retries:
                time.sleep(delay_s)
    raise ConnectionError(f"OpenRGB server not reachable at {host}:{port}")


def sync(
    palette_path: Path,
    server: str = DEFAULT_SERVER,
    brightness: float = DEFAULT_BRIGHTNESS,
) -> None:
    seed_rgb = load_seed_rgb(palette_path)
    color_hex = derive_led_hex(seed_rgb, brightness=brightness)
    wait_for_server(server)

    listed = subprocess.run(
        [*base_openrgb_args(server), "--list-detailed"],
        check=True,
        capture_output=True,
        text=True,
        timeout=15,
    )
    devices = parse_detailed_devices(listed.stdout)
    cmd = build_apply_args(devices, color_hex, server)
    if not cmd:
        return
    subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=15)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Sync DMS matugen palette to OpenRGB SDK server."
    )
    parser.add_argument(
        "--palette",
        type=Path,
        default=Path(
            os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache"))
        )
        / "dms"
        / "openrgb-palette.json",
        help="Path to the matugen-rendered DMS palette JSON",
    )
    parser.add_argument(
        "--server",
        type=str,
        default=DEFAULT_SERVER,
        help="OpenRGB SDK server host:port",
    )
    parser.add_argument(
        "--brightness",
        type=float,
        default=DEFAULT_BRIGHTNESS,
        help="LED brightness scale in (0.05..1.0]",
    )
    args = parser.parse_args(argv)
    try:
        sync(
            palette_path=args.palette,
            server=args.server,
            brightness=args.brightness,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"openrgb-dms-sync: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
