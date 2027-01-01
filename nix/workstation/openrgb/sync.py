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
DEFAULT_MOTHERBOARD_BRIGHTNESS = 1.0
DEFAULT_MOTHERBOARD_ZONE_SIZE = 30
DEFAULT_STABILIZE_DELAY_S = 2.0
DEFAULT_STABILIZE_CHECKS = 2
LED_GAMMA = 2.2
PREFERRED_MODES: tuple[str, ...] = ("Static", "Direct")
MOTHERBOARD_PREFERRED_MODES: tuple[str, ...] = ("Direct", "Static")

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


def _split_tokens(raw: str) -> list[str]:
    if not raw:
        return []
    try:
        return shlex.split(raw)
    except ValueError:
        return raw.split()


def parse_detailed_devices(output: str) -> list[dict[str, Any]]:
    """Parse `openrgb --list-detailed` output into structured device entries."""
    devices: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for line in output.splitlines():
        header = _DEVICE_HEADER_RE.match(line)
        if header:
            current = {
                "index": int(header.group(1)),
                "name": header.group(2).strip(),
                "type": "",
                "description": "",
                "modes": [],
                "zones": [],
                "leds": [],
            }
            devices.append(current)
            continue
        if current is None:
            continue
        stripped = line.strip()
        if stripped.startswith("Type:"):
            current["type"] = stripped[len("Type:") :].strip()
        elif stripped.startswith("Description:"):
            current["description"] = stripped[len("Description:") :].strip()
        elif stripped.startswith("Modes:"):
            raw_modes = stripped[len("Modes:") :].strip()
            modes: list[str] = []
            for token in _split_tokens(raw_modes):
                cleaned = token.strip("[]").strip("'\"")
                if cleaned:
                    modes.append(cleaned)
            current["modes"] = modes
        elif stripped.startswith("Zones:"):
            raw_zones = stripped[len("Zones:") :].strip()
            current["zones"] = [t.strip("'\"") for t in _split_tokens(raw_zones) if t.strip("'\"")]
        elif stripped.startswith("LEDs:"):
            raw_leds = stripped[len("LEDs:") :].strip()
            current["leds"] = [t.strip("'\"") for t in _split_tokens(raw_leds) if t.strip("'\"")]
    return devices


def is_motherboard(device: dict[str, Any]) -> bool:
    dev_type = str(device.get("type") or "").strip().lower()
    desc = str(device.get("description") or "").strip().lower()
    return dev_type == "motherboard" or "761-byte" in desc


def choose_mode(modes: list[str], *, prefer_direct: bool = False) -> str | None:
    by_lower = {m.lower(): m for m in modes}
    order = MOTHERBOARD_PREFERRED_MODES if prefer_direct else PREFERRED_MODES
    for preferred in order:
        found = by_lower.get(preferred.lower())
        if found is not None:
            return found
    return None


def uninitialized_motherboard_zones(device: dict[str, Any]) -> list[int]:
    """Return 0-based zone indices on a motherboard that currently expose zero LEDs."""
    if not is_motherboard(device):
        return []
    zones = device.get("zones") or []
    leds = device.get("leds") or []
    missing: list[int] = []
    for zone_idx, zone_name in enumerate(zones):
        has_led = any(
            led == zone_name
            or led.startswith(f"{zone_name},")
            or led.startswith(f"{zone_name} ")
            for led in leds
        )
        if not has_led:
            missing.append(zone_idx)
    return missing


def base_openrgb_args(server: str) -> list[str]:
    """OpenRGB CLI autoconnects to 127.0.0.1:6742; adding --client duplicates it."""
    args = ["openrgb", "--nodetect"]
    if server not in ("127.0.0.1:6742", "localhost:6742"):
        args.extend(["--noautoconnect", "--client", server])
    return args


def build_resize_args(
    devices: list[dict[str, Any]],
    server: str,
    zone_size: int = DEFAULT_MOTHERBOARD_ZONE_SIZE,
) -> list[str]:
    args: list[str] = []
    for dev in devices:
        missing = uninitialized_motherboard_zones(dev)
        if not missing:
            continue
        args.extend(["-d", str(dev["index"])])
        for zone_idx in missing:
            args.extend(["-z", str(zone_idx), "-sz", str(zone_size)])
    if not args:
        return []
    return [*base_openrgb_args(server), *args]


def build_apply_args(
    devices: list[dict[str, Any]],
    color_hex: str,
    server: str,
    *,
    motherboard_color_hex: str | None = None,
) -> list[str]:
    args: list[str] = []
    for dev in devices:
        mobo = is_motherboard(dev)
        mode = choose_mode(dev.get("modes") or [], prefer_direct=mobo)
        if mode is None:
            continue
        dev_color = (
            motherboard_color_hex
            if (mobo and motherboard_color_hex is not None)
            else color_hex
        )
        args.extend(["-d", str(dev["index"]), "-m", mode, "-c", dev_color])
    if not args:
        return []
    return [*base_openrgb_args(server), *args]


def wait_for_server(server: str, retries: int = 30, delay_s: float = 0.5) -> None:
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


def _palette_mtime(path: Path) -> int | None:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return None


def _device_signature(devices: list[dict[str, Any]]) -> list[tuple[int, str]]:
    return [(int(dev["index"]), str(dev["name"])) for dev in devices]


def _list_devices(server: str) -> list[dict[str, Any]]:
    listed = subprocess.run(
        [*base_openrgb_args(server), "--list-detailed"],
        check=True,
        capture_output=True,
        text=True,
        timeout=15,
    )
    return parse_detailed_devices(listed.stdout)


def _apply_devices(
    devices: list[dict[str, Any]],
    color_hex: str,
    motherboard_color_hex: str,
    server: str,
) -> None:
    resize_cmd = build_resize_args(devices, server)
    if resize_cmd:
        subprocess.run(resize_cmd, check=True, capture_output=True, text=True, timeout=15)
    apply_cmd = build_apply_args(
        devices,
        color_hex,
        server,
        motherboard_color_hex=motherboard_color_hex,
    )
    if apply_cmd:
        subprocess.run(apply_cmd, check=True, capture_output=True, text=True, timeout=15)


def sync(
    palette_path: Path,
    server: str = DEFAULT_SERVER,
    brightness: float = DEFAULT_BRIGHTNESS,
    motherboard_brightness: float = DEFAULT_MOTHERBOARD_BRIGHTNESS,
    stabilize_delay_s: float = DEFAULT_STABILIZE_DELAY_S,
    stabilize_checks: int = DEFAULT_STABILIZE_CHECKS,
) -> None:
    initial_mtime = _palette_mtime(palette_path)
    seed_rgb = load_seed_rgb(palette_path)
    color_hex = derive_led_hex(seed_rgb, brightness=brightness)
    mobo_color_hex = derive_led_hex(seed_rgb, brightness=motherboard_brightness)

    wait_for_server(server)

    devices: list[dict[str, Any]] = []
    for attempt in range(20):
        try:
            devices = _list_devices(server)
        except (subprocess.SubprocessError, OSError):
            devices = []
        if devices:
            break
        if attempt + 1 < 20:
            time.sleep(0.5)
    if not devices:
        return

    _apply_devices(devices, color_hex, mobo_color_hex, server)
    applied_sig = _device_signature(devices)

    # OpenRGB opens port 6742 before finishing HID scans; re-check briefly so
    # late-arriving devices (e.g. MSI Mystic Light) are synced without delaying
    # immediate wallpaper updates or overwriting newer palette changes.
    for _ in range(max(0, stabilize_checks)):
        if stabilize_delay_s <= 0:
            break
        time.sleep(stabilize_delay_s)
        if _palette_mtime(palette_path) != initial_mtime:
            return
        try:
            latest = _list_devices(server)
        except (subprocess.SubprocessError, OSError):
            continue
        if not latest:
            continue
        latest_sig = _device_signature(latest)
        if latest_sig == applied_sig:
            break
        _apply_devices(latest, color_hex, mobo_color_hex, server)
        applied_sig = latest_sig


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
        help="LED brightness scale for RAM/GPU devices in (0.05..1.0]",
    )
    parser.add_argument(
        "--motherboard-brightness",
        type=float,
        default=DEFAULT_MOTHERBOARD_BRIGHTNESS,
        help="LED brightness scale for motherboard onboard/ARGB zones in (0.05..1.0]",
    )
    parser.add_argument(
        "--stabilize-delay",
        type=float,
        default=DEFAULT_STABILIZE_DELAY_S,
        help="Seconds to wait before checking for late-detected HID devices",
    )
    parser.add_argument(
        "--stabilize-checks",
        type=int,
        default=DEFAULT_STABILIZE_CHECKS,
        help="Maximum post-apply device stabilization checks",
    )
    args = parser.parse_args(argv)
    try:
        sync(
            palette_path=args.palette,
            server=args.server,
            brightness=args.brightness,
            motherboard_brightness=args.motherboard_brightness,
            stabilize_delay_s=args.stabilize_delay,
            stabilize_checks=args.stabilize_checks,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"openrgb-dms-sync: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
