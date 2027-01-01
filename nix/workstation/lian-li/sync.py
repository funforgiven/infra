"""Sync DMS matugen palette to lianli-daemon (HydroShift LCD + RGB, cooling untouched)."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import socket
import sys
import time
from typing import Any


TEMPLATE_ID = "dms-telemetry"
TEMPLATE_NAME = "DMS Telemetry"
SYSTEM_SOCKET = Path("/run/lianli/lianli-daemon.sock")

DEFAULT_PALETTE: dict[str, str] = {
    "surface": "#18120c",
    "surface_container": "#251d16",
    "surface_container_high": "#36291b",
    "primary": "#f9ba72",
    "secondary": "#e0c1a3",
    "tertiary": "#d8e9b7",
    "on_surface": "#eee0d5",
    "on_surface_variant": "#c7b8ab",
    "outline": "#908174",
    "error": "#ffb4ab",
}

DEFAULT_RGB_SPEED = 1
DEFAULT_RGB_BRIGHTNESS = 2
DEFAULT_LCD_BRIGHTNESS = 75
DEFAULT_LCD_ORIENTATION = 0.0
DEFAULT_LCD_POLL_MS = 1000


def parse_hex_rgb(value: str, fallback: tuple[int, int, int]) -> list[int]:
    raw = str(value or "").strip().lstrip("#")
    if len(raw) == 6:
        try:
            return [int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16)]
        except ValueError:
            pass
    return list(fallback)


def rgba(rgb: list[int], alpha: int = 255) -> list[int]:
    return [rgb[0], rgb[1], rgb[2], alpha]


def load_palette(path: Path) -> dict[str, list[int]]:
    data: dict[str, Any] = {}
    if path.exists():
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            data = loaded
    parsed: dict[str, list[int]] = {}
    for key, default_hex in DEFAULT_PALETTE.items():
        fallback = tuple(parse_hex_rgb(default_hex, (255, 255, 255)))
        parsed[key] = parse_hex_rgb(str(data.get(key, default_hex)), fallback)
    return parsed


def default_socket_paths() -> list[Path]:
    paths = [SYSTEM_SOCKET]
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR")
    if runtime_dir:
        paths.append(Path(runtime_dir) / "lianli-daemon.sock")
    return paths


class DaemonClient:
    """Line-delimited JSON IPC client for lianli-daemon."""

    def __init__(self, socket_path: Path, timeout: float = 5.0) -> None:
        self.socket_path = socket_path
        self.timeout = timeout
        self._guard: dict[str, Any] | None = None

    def request(self, method: str, params: dict[str, Any] | None = None) -> Any:
        payload: dict[str, Any] = {"method": method}
        if params is not None:
            payload["params"] = params
        return self._send(payload)

    def guarded(self, method: str, params: dict[str, Any] | None = None) -> Any:
        if self._guard is None:
            info = self.request("GetDaemonInfo")
            self._guard = {
                "client_version": info["version"],
                "protocol_version": info["protocol_version"],
                "instance_id": info["instance_id"],
            }
        inner: dict[str, Any] = {"method": method}
        if params is not None:
            inner["params"] = params
        return self._send(
            {
                "method": "Guarded",
                "params": {
                    "guard": self._guard,
                    "request": inner,
                },
            }
        )

    def _send(self, payload: dict[str, Any]) -> Any:
        encoded = (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(self.timeout)
            sock.connect(str(self.socket_path))
            sock.sendall(encoded)
            chunks: list[bytes] = []
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                chunks.append(chunk)
                if b"\n" in chunk:
                    break
        raw = b"".join(chunks).split(b"\n", 1)[0].decode("utf-8").strip()
        if not raw:
            raise RuntimeError(f"Empty IPC response for {payload.get('method')}")
        response = json.loads(raw)
        if response.get("status") != "ok":
            raise RuntimeError(
                f"lianli-daemon rejected {payload.get('method')}: "
                f"{response.get('message', response)}"
            )
        return response.get("data")


def wait_for_socket(
    candidates: list[Path], retries: int = 10, delay_s: float = 0.5
) -> Path:
    for attempt in range(max(1, retries)):
        for candidate in candidates:
            if candidate.exists():
                return candidate
        if attempt + 1 < retries:
            time.sleep(delay_s)
    joined = ", ".join(str(p) for p in candidates)
    raise FileNotFoundError(f"lianli-daemon socket not found ({joined})")


def pick_coolant_sensor(
    sensors: list[dict[str, Any]], hydroshift_device_id: str | None
) -> dict[str, Any] | None:
    coolants = [
        s["source"]
        for s in sensors
        if isinstance(s, dict)
        and isinstance(s.get("source"), dict)
        and s["source"].get("type") == "wireless_coolant"
    ]
    if hydroshift_device_id:
        for src in coolants:
            if src.get("device_id") == hydroshift_device_id:
                return src
    return coolants[0] if coolants else None


def build_telemetry_template(
    palette: dict[str, list[int]],
    cpu_source: dict[str, Any] | None,
    gpu_source: dict[str, Any] | None,
    coolant_source: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build a 480x480 clean dual-metric telemetry template tinted with DMS colors."""
    surface = palette["surface"]
    track = palette["surface_container_high"]
    primary = palette["primary"]
    secondary = palette["secondary"]
    tertiary = palette["tertiary"]
    on_surface = palette["on_surface"]
    on_surface_variant = palette["on_surface_variant"]
    error = palette["error"]

    # Center gauges vertically when coolant sensor is unavailable; shift slightly
    # up when coolant bar + readout occupy the lower band.
    gauge_y = 200.0 if coolant_source else 240.0
    label_y = gauge_y + 66.0

    widgets: list[dict[str, Any]] = [
        {
            "id": "header",
            "x": 240.0,
            "y": 54.0,
            "width": 360.0,
            "height": 28.0,
            "rotation": 0.0,
            "visible": True,
            "kind": {
                "type": "label",
                "text": "THERMALS",
                "font": {"path": None},
                "font_size": 16.0,
                "color": rgba(on_surface_variant),
                "align": "center",
                "letter_spacing": 4.0,
            },
        }
    ]

    def add_gauge(
        prefix: str,
        label: str,
        cx: float,
        source: dict[str, Any] | None,
        accent: list[int],
        max_temp: float,
    ) -> None:
        effective_source = source if source is not None else {"type": "constant", "value": 0.0}
        widgets.extend(
            [
                {
                    "id": f"{prefix}_arc",
                    "x": cx,
                    "y": gauge_y,
                    "width": 196.0,
                    "height": 196.0,
                    "rotation": 0.0,
                    "visible": True,
                    "kind": {
                        "type": "radial_gauge",
                        "source": effective_source,
                        "value_min": 25.0,
                        "value_max": max_temp,
                        "start_angle": 135.0,
                        "sweep_angle": 270.0,
                        "inner_radius_pct": 0.80,
                        "background_color": rgba(track),
                        "ranges": [
                            {"max": 85.0, "color": accent, "alpha": 255},
                            {"max": None, "color": error, "alpha": 255},
                        ],
                        "bg_corner_radius": 10.0,
                        "value_corner_radius": 10.0,
                        "gradient": False,
                    },
                },
                {
                    "id": f"{prefix}_val",
                    "x": cx,
                    "y": gauge_y - 2.0,
                    "width": 136.0,
                    "height": 68.0,
                    "rotation": 0.0,
                    "visible": True,
                    "kind": {
                        "type": "value_text",
                        "source": effective_source,
                        "format": "{:.0}",
                        "unit": "°",
                        "font": {"path": None},
                        "font_size": 52.0,
                        "color": rgba(on_surface),
                        "align": "center",
                        "value_min": 25.0,
                        "value_max": max_temp,
                        "ranges": [
                            {"max": 85.0, "color": on_surface, "alpha": 255},
                            {"max": None, "color": error, "alpha": 255},
                        ],
                        "letter_spacing": 0.0,
                    },
                },
                {
                    "id": f"{prefix}_label",
                    "x": cx,
                    "y": label_y,
                    "width": 110.0,
                    "height": 28.0,
                    "rotation": 0.0,
                    "visible": True,
                    "kind": {
                        "type": "label",
                        "text": label,
                        "font": {"path": None},
                        "font_size": 20.0,
                        "color": rgba(accent),
                        "align": "center",
                        "letter_spacing": 2.5,
                    },
                },
            ]
        )

    add_gauge("cpu", "CPU", 132.0, cpu_source, primary, 95.0)
    add_gauge("gpu", "GPU", 348.0, gpu_source, secondary, 90.0)

    if coolant_source is not None:
        widgets.extend(
            [
                {
                    "id": "coolant_bar",
                    "x": 240.0,
                    "y": 352.0,
                    "width": 344.0,
                    "height": 12.0,
                    "rotation": 0.0,
                    "visible": True,
                    "kind": {
                        "type": "horizontal_bar",
                        "source": coolant_source,
                        "value_min": 20.0,
                        "value_max": 55.0,
                        "background_color": rgba(track),
                        "corner_radius": 6.0,
                        "ranges": [
                            {"max": 80.0, "color": tertiary, "alpha": 255},
                            {"max": None, "color": error, "alpha": 255},
                        ],
                    },
                },
                {
                    "id": "coolant_label",
                    "x": 154.0,
                    "y": 394.0,
                    "width": 172.0,
                    "height": 34.0,
                    "rotation": 0.0,
                    "visible": True,
                    "kind": {
                        "type": "label",
                        "text": "COOLANT",
                        "font": {"path": None},
                        "font_size": 19.0,
                        "color": rgba(on_surface_variant),
                        "align": "left",
                        "letter_spacing": 2.5,
                    },
                },
                {
                    "id": "coolant_val",
                    "x": 326.0,
                    "y": 394.0,
                    "width": 172.0,
                    "height": 38.0,
                    "rotation": 0.0,
                    "visible": True,
                    "kind": {
                        "type": "value_text",
                        "source": coolant_source,
                        "format": "{:.1}",
                        "unit": "°C",
                        "font": {"path": None},
                        "font_size": 28.0,
                        "color": rgba(on_surface),
                        "align": "right",
                        "value_min": 20.0,
                        "value_max": 55.0,
                        "ranges": [
                            {"max": 80.0, "color": on_surface, "alpha": 255},
                            {"max": None, "color": error, "alpha": 255},
                        ],
                        "letter_spacing": 0.0,
                    },
                },
            ]
        )

    return {
        "id": TEMPLATE_ID,
        "name": TEMPLATE_NAME,
        "base_width": 480,
        "base_height": 480,
        "background": {"type": "color", "rgb": rgba(surface)},
        "widgets": widgets,
        "rotated": False,
        "target_device": "HydroShift LCD AIO (480x480)",
    }


def choose_rgb_effect(
    palette: dict[str, list[int]],
    supported_modes: list[str],
    effect_parameters: list[dict[str, Any]],
    scope: str = "All",
    speed: int = DEFAULT_RGB_SPEED,
    brightness: int = DEFAULT_RGB_BRIGHTNESS,
    preferred_modes: tuple[str, ...] = (
        "Breathing",
        "Mixing",
        "Wave",
        "ColorCycle",
        "Static",
    ),
    color_offset: int = 0,
) -> dict[str, Any] | None:
    available = set(supported_modes)
    mode = next((m for m in preferred_modes if m in available), None)
    if mode is None:
        return None

    params = next(
        (p for p in effect_parameters if isinstance(p, dict) and p.get("mode") == mode),
        None,
    )
    primary = palette["primary"]
    secondary = palette["secondary"]
    pool = [primary, secondary] if color_offset % 2 == 0 else [secondary, primary]

    if params is not None:
        min_colors = int(params.get("min_colors", 1))
        max_colors = int(params.get("max_colors", 2))
        if max_colors <= 0:
            colors: list[list[int]] = []
        elif params.get("per_fan_colors"):
            count = max(min_colors, max_colors)
            colors = [pool[i % len(pool)] for i in range(count)]
        else:
            desired = (
                2
                if mode in ("Breathing", "Mixing", "Wave", "ColorCycle")
                else 1
            )
            count = max(min_colors, min(desired, max_colors))
            colors = [pool[i % len(pool)] for i in range(count)]
        directions = params.get("directions") or []
        direction = directions[0] if directions else "Clockwise"
    else:
        colors = [pool[0], pool[1]] if mode != "Static" else [pool[0]]
        direction = "Clockwise"

    return {
        "mode": mode,
        "colors": colors,
        "speed": max(0, min(4, speed)),
        "brightness": max(0, min(4, brightness)),
        "direction": direction,
        "scope": scope,
        "disabled": False,
    }


def _scope_modes(
    scope: str,
    region_params: dict[str, list[dict[str, Any]]],
    fallback_params: list[dict[str, Any]],
    fallback_modes: list[str],
) -> tuple[list[str], list[dict[str, Any]]]:
    params = region_params.get(scope)
    if params is not None:
        modes = [p["mode"] for p in params if isinstance(p, dict) and "mode" in p]
        return modes, params
    return fallback_modes, fallback_params


def build_rgb_devices(
    capabilities: list[dict[str, Any]],
    palette: dict[str, list[int]],
    existing_devices: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    existing_by_id = {
        d["device_id"]: d
        for d in (existing_devices or [])
        if isinstance(d, dict) and "device_id" in d
    }
    result: list[dict[str, Any]] = []
    for cap in capabilities:
        device_id = cap.get("device_id")
        if not device_id or cap.get("deferred_reason") or cap.get("rf_owned"):
            continue

        all_modes = list(cap.get("supported_modes") or []) + list(
            cap.get("software_modes") or []
        )
        effect_params = list(cap.get("effect_parameters") or [])
        zones_info = list(cap.get("zones") or [])
        effect_regions = list(cap.get("effect_regions") or [])
        region_params = {
            rp.get("scope"): rp.get("effects") or []
            for rp in (cap.get("region_parameters") or [])
            if isinstance(rp, dict)
        }
        prev = existing_by_id.get(device_id, {})
        prev_zones = {
            z.get("zone_index"): z
            for z in (prev.get("zones") or [])
            if isinstance(z, dict)
        }

        regions: list[dict[str, Any]] | None = None
        if effect_regions:
            # lianli-media::rgb::regions::resolve forbids combining "All" with
            # individual scopes. Prefer a single "All" region when it supports
            # Breathing (e.g., wireless TL/SL/CL fans); otherwise use every
            # non-"All" segment/region (e.g., Strimer Segment1..N, HydroShiftII).
            non_all = [s for s in effect_regions if s != "All"]
            chosen_regions: list[dict[str, Any]] = []

            if "All" in effect_regions:
                all_r_modes, all_r_params = _scope_modes(
                    "All", region_params, effect_params, all_modes
                )
                all_breathing = choose_rgb_effect(
                    palette,
                    all_r_modes,
                    all_r_params,
                    scope="All",
                    preferred_modes=("Breathing",),
                )
                if all_breathing is not None:
                    chosen_regions = [{"effect": all_breathing, "flip": False}]

            if not chosen_regions and non_all:
                per_scope: list[dict[str, Any]] = []
                for idx, scope in enumerate(non_all):
                    r_modes, r_params = _scope_modes(
                        scope, region_params, effect_params, all_modes
                    )
                    r_effect = choose_rgb_effect(
                        palette,
                        r_modes,
                        r_params,
                        scope=scope,
                        color_offset=idx,
                    )
                    if r_effect is not None:
                        per_scope.append({"effect": r_effect, "flip": False})
                if len(per_scope) == len(non_all):
                    chosen_regions = per_scope

            if not chosen_regions and "All" in effect_regions:
                all_r_modes, all_r_params = _scope_modes(
                    "All", region_params, effect_params, all_modes
                )
                fallback = choose_rgb_effect(
                    palette, all_r_modes, all_r_params, scope="All"
                )
                if fallback is not None:
                    chosen_regions = [{"effect": fallback, "flip": False}]

            if chosen_regions:
                regions = chosen_regions

        zones: list[dict[str, Any]] = []
        if regions is None:
            for idx, _zone in enumerate(zones_info):
                zone_effect = choose_rgb_effect(
                    palette,
                    all_modes,
                    effect_params,
                    scope="All",
                )
                if zone_effect is None:
                    continue
                prev_zone = prev_zones.get(idx, {})
                zones.append(
                    {
                        "zone_index": idx,
                        "effect": zone_effect,
                        "swap_lr": bool(prev_zone.get("swap_lr", False)),
                        "swap_tb": bool(prev_zone.get("swap_tb", False)),
                    }
                )

        if not zones and not regions:
            continue

        device_cfg: dict[str, Any] = {
            "device_id": device_id,
            "mb_rgb_sync": False,
            "zones": zones,
        }
        if prev.get("fan_led_count") is not None:
            device_cfg["fan_led_count"] = prev["fan_led_count"]
        if regions is not None:
            device_cfg["regions"] = regions
        result.append(device_cfg)
    return result


def _hid_id_norm(identifier: str | None) -> str | None:
    if not identifier:
        return None
    return identifier[4:] if identifier.startswith("hid:") else identifier


def build_updated_config(
    current_config: dict[str, Any],
    devices: list[dict[str, Any]],
    rgb_capabilities: list[dict[str, Any]],
    palette: dict[str, list[int]],
    lcd_orientation: float = DEFAULT_LCD_ORIENTATION,
    lcd_brightness: int = DEFAULT_LCD_BRIGHTNESS,
) -> dict[str, Any]:
    """Produce a new AppConfig updating only HydroShift LCD + RGB, leaving cooling untouched."""
    updated = json.loads(json.dumps(current_config or {}))
    updated["turn_off_lcds_on_shutdown"] = True

    hydroshifts = [
        d
        for d in devices
        if isinstance(d, dict)
        and d.get("has_lcd") is True
        and d.get("family") == "HydroShiftLcd"
    ]
    lcds: list[dict[str, Any]] = [
        entry for entry in (updated.get("lcds") or []) if isinstance(entry, dict)
    ]
    for idx, dev in enumerate(hydroshifts):
        # lianli-daemon matches LcdConfig.serial against candidate.device_id
        # (canonical USB port identity, e.g. "hid:0416:739a:1-3.2").
        canonical_id = dev.get("device_id") or dev.get("serial")
        match_norms = {
            n
            for n in (
                _hid_id_norm(dev.get("device_id")),
                _hid_id_norm(dev.get("serial")),
            )
            if n
        }
        entry = {
            "index": None if canonical_id else idx,
            "serial": canonical_id,
            "type": "custom",
            "path": None,
            "fps": None,
            "update_interval_ms": DEFAULT_LCD_POLL_MS,
            "rgb": None,
            "orientation": float(lcd_orientation),
            "template_id": TEMPLATE_ID,
            "brightness": max(0, min(100, int(lcd_brightness))),
        }
        replaced = False
        for i, existing in enumerate(lcds):
            existing_norm = _hid_id_norm(existing.get("serial"))
            if (existing_norm and existing_norm in match_norms) or (
                not canonical_id and existing.get("index") == idx
            ):
                merged = dict(existing)
                merged.update(entry)
                lcds[i] = merged
                replaced = True
                break
        if not replaced:
            lcds.append(entry)
    updated["lcds"] = lcds

    existing_rgb = updated.get("rgb") if isinstance(updated.get("rgb"), dict) else {}
    rgb_devices = build_rgb_devices(
        rgb_capabilities,
        palette,
        existing_devices=existing_rgb.get("devices"),
    )
    updated["rgb"] = {
        "enabled": True,
        "openrgb_server": bool(existing_rgb.get("openrgb_server", False)),
        "openrgb_port": int(existing_rgb.get("openrgb_port", 6743)),
        "openrgb_regions": bool(existing_rgb.get("openrgb_regions", False)),
        "openrgb_per_fan_zones": bool(existing_rgb.get("openrgb_per_fan_zones", False)),
        "devices": rgb_devices,
    }

    # Explicitly preserve cooling untouched (never add fan_curves, fans, or aio speed overrides).
    updated.setdefault("fan_curves", [])
    updated.setdefault("fans", None)
    updated.setdefault("aio", {})
    return updated


def upsert_template(
    existing_templates: list[dict[str, Any]], new_template: dict[str, Any]
) -> list[dict[str, Any]]:
    kept = [
        t
        for t in existing_templates
        if isinstance(t, dict) and t.get("id") != new_template["id"]
    ]
    kept.append(new_template)
    return kept


def sync(
    palette_path: Path,
    socket_path: Path | None = None,
    lcd_orientation: float = DEFAULT_LCD_ORIENTATION,
    lcd_brightness: int = DEFAULT_LCD_BRIGHTNESS,
) -> None:
    palette = load_palette(palette_path)
    resolved_socket = (
        socket_path
        if socket_path is not None
        else wait_for_socket(default_socket_paths())
    )
    client = DaemonClient(resolved_socket)

    devices = client.request("ListDevices") or []
    sensors = client.request("ListSensors") or []
    suggested = client.request(
        "SuggestSensorSources", {"categories": ["cpu_temp", "gpu_temp"]}
    ) or [None, None]
    cpu_source = suggested[0] if len(suggested) > 0 else None
    gpu_source = suggested[1] if len(suggested) > 1 else None

    hydroshift = next(
        (
            d
            for d in devices
            if isinstance(d, dict)
            and d.get("has_lcd") is True
            and d.get("family") == "HydroShiftLcd"
        ),
        None,
    )
    coolant_source = pick_coolant_sensor(
        sensors, hydroshift.get("device_id") if hydroshift else None
    )

    template = build_telemetry_template(palette, cpu_source, gpu_source, coolant_source)
    existing_templates = client.request("GetLcdTemplates") or []
    # Only persist user-owned templates plus our managed dms-telemetry template;
    # filter out built-in/catalog entries that aren't user templates if present.
    merged_templates = upsert_template(existing_templates, template)
    client.guarded("SetLcdTemplates", {"templates": merged_templates})

    current_config = client.request("GetConfig") or {}
    rgb_capabilities = client.request("GetRgbCapabilities") or []
    next_config = build_updated_config(
        current_config,
        devices,
        rgb_capabilities,
        palette,
        lcd_orientation=lcd_orientation,
        lcd_brightness=lcd_brightness,
    )
    client.guarded("SetConfig", {"config": next_config})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Sync DMS matugen palette to lianli-daemon (HydroShift LCD + RGB)."
    )
    parser.add_argument(
        "--palette",
        type=Path,
        default=Path(
            os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache"))
        )
        / "dms"
        / "lianli-palette.json",
        help="Path to the matugen-rendered DMS palette JSON",
    )
    parser.add_argument(
        "--socket",
        type=Path,
        default=None,
        help="Override lianli-daemon Unix socket path",
    )
    parser.add_argument(
        "--orientation",
        type=float,
        default=DEFAULT_LCD_ORIENTATION,
        help="HydroShift LCD rotation in degrees",
    )
    parser.add_argument(
        "--brightness",
        type=int,
        default=DEFAULT_LCD_BRIGHTNESS,
        help="HydroShift LCD brightness (0-100)",
    )
    args = parser.parse_args(argv)
    try:
        sync(
            palette_path=args.palette,
            socket_path=args.socket,
            lcd_orientation=args.orientation,
            lcd_brightness=args.brightness,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"lianli-dms-sync: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
