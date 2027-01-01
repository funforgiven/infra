"""Sync DMS matugen palette to lianli-daemon (Material 3 LCD + steady static RGB)."""

from __future__ import annotations

import argparse
import colorsys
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
HOST_CONFIG_PATH = Path("/etc/lianli-dms-sync.json")

DEFAULT_PALETTE: dict[str, str] = {
    "source_color": "#c02030",
    "surface": "#1a1111",
    "surface_container": "#271d1d",
    "surface_container_high": "#322827",
    "surface_container_highest": "#3d3232",
    "primary": "#ffb3b0",
    "primary_container": "#733333",
    "on_primary_container": "#ffdad8",
    "secondary": "#e6bdbb",
    "tertiary": "#e3c28c",
    "tertiary_container": "#5a4319",
    "on_tertiary_container": "#ffdeab",
    "on_surface": "#f0dedd",
    "on_surface_variant": "#d7c1c0",
    "outline_variant": "#524342",
    "error": "#ffb4ab",
}

DEFAULT_RGB_BRIGHTNESS = 2
DEFAULT_LCD_BRIGHTNESS = 75
DEFAULT_LCD_ORIENTATION = 0.0
DEFAULT_LCD_POLL_MS = 1000
LED_GAMMA = 2.2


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


def blend_rgb(a: list[int], b: list[int], t: float) -> list[int]:
    u = max(0.0, min(1.0, t))
    return [int(round(a[i] * (1.0 - u) + b[i] * u)) for i in range(3)]


def load_palette(path: Path) -> dict[str, list[int]]:
    data: dict[str, Any] = {}
    if path.exists():
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            data = loaded
    # Merge missing Material 3 tokens from DMS's main cache if the matugen template predates them.
    missing = [k for k in DEFAULT_PALETTE if k not in data]
    if missing:
        dms_colors = path.parent / "dms-colors.json"
        if dms_colors.exists():
            try:
                cached = json.loads(dms_colors.read_text(encoding="utf-8"))
                dark = (cached.get("colors") or {}).get("dark") or {}
                if isinstance(dark, dict):
                    for key in missing:
                        if dark.get(key):
                            data[key] = dark[key]
            except (OSError, ValueError, AttributeError):
                pass
    parsed: dict[str, list[int]] = {}
    for key, default_hex in DEFAULT_PALETTE.items():
        fallback = tuple(parse_hex_rgb(default_hex, (255, 255, 255)))
        raw_value = data.get(key)
        if key == "source_color" and not raw_value:
            raw_value = data.get("primary", default_hex)
        parsed[key] = parse_hex_rgb(str(raw_value or default_hex), fallback)
    return parsed


def load_host_config(path: Path = HOST_CONFIG_PATH) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else {}
    except (OSError, ValueError):
        return {}


def _hsv_to_rgb_int(h: float, s: float, v: float) -> list[int]:
    r, g, b = colorsys.hsv_to_rgb(
        h % 1.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, v))
    )
    return [int(round(r * 255)), int(round(g * 255)), int(round(b * 255))]


def _boost_chroma(rgb: list[int], min_sat: float, min_val: float) -> list[int]:
    h, s, v = colorsys.rgb_to_hsv(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)
    if s < 0.10:
        return list(rgb)
    return _hsv_to_rgb_int(h, max(s, min_sat), max(v, min_val))


def derive_led_color(palette: dict[str, list[int]]) -> list[int]:
    """Convert DMS sRGB seed color to linear PWM ARGB LED ratios (gamma 2.2).

    Physical ARGB LEDs are linear light emitters; sending raw sRGB values
    over-drives minor channels (making red look pinkish/bluish). Applying gamma
    2.2 and normalizing to peak 255 reproduces the exact theme hue while
    letting hardware `brightness` control intensity.
    """
    seed = palette.get("source_color") or palette["primary"]
    linear = [(c / 255.0) ** LED_GAMMA for c in seed]
    peak = max(linear)
    if peak <= 1e-6:
        return [255, 255, 255]
    return [int(round((c / peak) * 255.0)) for c in linear]


def derive_lcd_accents(palette: dict[str, list[int]]) -> tuple[list[int], list[int]]:
    """Derive distinct, vibrant Material 3 accents for CPU (primary seed) and GPU (tertiary)."""
    cpu_accent = _boost_chroma(
        palette.get("source_color") or palette["primary"], min_sat=0.72, min_val=0.98
    )
    gpu_accent = _boost_chroma(palette["tertiary"], min_sat=0.62, min_val=0.95)
    return cpu_accent, gpu_accent


def default_socket_paths() -> list[Path]:
    paths = [SYSTEM_SOCKET]
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR")
    if runtime_dir:
        paths.append(Path(runtime_dir) / "lianli-daemon.sock")
    return paths


class DaemonClient:
    """Line-delimited JSON IPC client for lianli-daemon."""

    def __init__(self, socket_path: Path, timeout: float = 10.0) -> None:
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


def _m3_rect(
    widget_id: str,
    cx: float,
    cy: float,
    w: float,
    h: float,
    color: list[int],
    radius: float,
) -> dict[str, Any]:
    """Rounded Material 3 surface card/pill built from HorizontalBar background."""
    return {
        "id": widget_id,
        "x": cx,
        "y": cy,
        "width": w,
        "height": h,
        "rotation": 0.0,
        "visible": True,
        "kind": {
            "type": "horizontal_bar",
            "source": {"type": "constant", "value": 0.0},
            "value_min": 0.0,
            "value_max": 100.0,
            "background_color": rgba(color),
            "corner_radius": radius,
            "ranges": [],
        },
    }


def _font_ref(path: str | None) -> dict[str, Any]:
    return {"path": path if path and Path(path).is_file() else None}


def build_telemetry_template(
    palette: dict[str, list[int]],
    cpu_temp_source: dict[str, Any] | None,
    gpu_temp_source: dict[str, Any] | None,
    cpu_usage_source: dict[str, Any] | None = None,
    gpu_usage_source: dict[str, Any] | None = None,
    coolant_source: dict[str, Any] | None = None,
    font_bold: str | None = None,
    font_medium: str | None = None,
    font_mono: str | None = None,
) -> dict[str, Any]:
    """Build a 480x480 Material 3 / DMS-styled dashboard (clock + CPU/GPU temp & load)."""
    # Lift Material 3 tonal surfaces slightly toward primary_container so the
    # palette tint reads clearly on an IPS AIO LCD rather than plain black.
    canvas_bg = blend_rgb(
        palette["surface_container"], palette["primary_container"], 0.22
    )
    card_bg = blend_rgb(
        palette["surface_container_high"], palette["primary_container"], 0.30
    )
    clock_card_bg = blend_rgb(
        palette["surface_container_high"], palette["primary_container"], 0.40
    )
    track_bg = blend_rgb(
        palette["surface_container_highest"], palette["outline_variant"], 0.38
    )

    cpu_accent, gpu_accent = derive_lcd_accents(palette)
    cpu_chip_bg = palette["primary_container"]
    cpu_chip_fg = palette["on_primary_container"]
    gpu_chip_bg = palette["tertiary_container"]
    gpu_chip_fg = palette["on_tertiary_container"]
    on_surface = palette["on_surface"]
    on_surface_variant = palette["on_surface_variant"]
    error = palette["error"]

    bold_ref = _font_ref(font_bold)
    med_ref = _font_ref(font_medium or font_bold)
    mono_ref = _font_ref(font_mono or font_bold)

    widgets: list[dict[str, Any]] = [
        # Top Material 3 Clock + Date pill card (y=18..112)
        _m3_rect("clock_card", 240.0, 65.0, 444.0, 94.0, clock_card_bg, 28.0),
        {
            "id": "clock_time",
            "x": 144.0,
            "y": 65.0,
            "width": 208.0,
            "height": 64.0,
            "rotation": 0.0,
            "visible": True,
            "kind": {
                "type": "clock_digital",
                "format": "%H:%M",
                "font": bold_ref,
                "font_size": 56.0,
                "color": rgba(on_surface),
                "align": "left",
                "letter_spacing": 0.5,
            },
        },
        _m3_rect("date_chip", 362.0, 65.0, 160.0, 48.0, cpu_chip_bg, 22.0),
        {
            "id": "clock_date",
            "x": 362.0,
            "y": 65.0,
            "width": 152.0,
            "height": 36.0,
            "rotation": 0.0,
            "visible": True,
            "kind": {
                "type": "clock_digital",
                "format": "%a %d %b",
                "font": med_ref,
                "font_size": 21.0,
                "color": rgba(cpu_chip_fg),
                "align": "center",
                "letter_spacing": 0.5,
            },
        },
    ]

    # Layout heights adapt cleanly when a coolant sensor pill occupies the bottom band.
    has_coolant = coolant_source is not None
    card_top = 126.0
    card_bottom = 398.0 if has_coolant else 462.0
    card_h = card_bottom - card_top
    card_cy = (card_top + card_bottom) / 2.0
    chip_y = card_top + 30.0
    gauge_size = 152.0 if has_coolant else 172.0
    gauge_y = card_top + (120.0 if has_coolant else 142.0)
    temp_font = 44.0 if has_coolant else 50.0
    temp_sub_y = gauge_y + (50.0 if has_coolant else 58.0)
    load_row_y = card_bottom - (46.0 if has_coolant else 68.0)
    bar_y = card_bottom - (20.0 if has_coolant else 34.0)

    def add_metric_card(
        prefix: str,
        title: str,
        cx: float,
        temp_source: dict[str, Any] | None,
        usage_source: dict[str, Any] | None,
        accent: list[int],
        chip_bg: list[int],
        chip_fg: list[int],
        max_temp: float,
    ) -> None:
        eff_temp = (
            temp_source if temp_source is not None else {"type": "constant", "value": 0.0}
        )
        eff_usage = (
            usage_source
            if usage_source is not None
            else {"type": "constant", "value": 0.0}
        )
        widgets.extend(
            [
                _m3_rect(f"{prefix}_card", cx, card_cy, 215.0, card_h, card_bg, 28.0),
                _m3_rect(f"{prefix}_chip", cx, chip_y, 92.0, 34.0, chip_bg, 17.0),
                {
                    "id": f"{prefix}_label",
                    "x": cx,
                    "y": chip_y,
                    "width": 86.0,
                    "height": 26.0,
                    "rotation": 0.0,
                    "visible": True,
                    "kind": {
                        "type": "label",
                        "text": title,
                        "font": bold_ref,
                        "font_size": 18.0,
                        "color": rgba(chip_fg),
                        "align": "center",
                        "letter_spacing": 2.0,
                    },
                },
                {
                    "id": f"{prefix}_arc",
                    "x": cx,
                    "y": gauge_y,
                    "width": gauge_size,
                    "height": gauge_size,
                    "rotation": 0.0,
                    "visible": True,
                    "kind": {
                        "type": "radial_gauge",
                        "source": eff_temp,
                        "value_min": 25.0,
                        "value_max": max_temp,
                        "start_angle": 135.0,
                        "sweep_angle": 270.0,
                        "inner_radius_pct": 0.78,
                        "background_color": rgba(track_bg),
                        "ranges": [
                            {"max": 85.0, "color": accent, "alpha": 255},
                            {"max": None, "color": error, "alpha": 255},
                        ],
                        "bg_corner_radius": 9.0,
                        "value_corner_radius": 9.0,
                        "gradient": False,
                    },
                },
                {
                    "id": f"{prefix}_val",
                    "x": cx + 4.0,
                    "y": gauge_y - 2.0,
                    "width": 124.0,
                    "height": 60.0,
                    "rotation": 0.0,
                    "visible": True,
                    "kind": {
                        "type": "value_text",
                        "source": eff_temp,
                        "format": "{:.0}",
                        "unit": "°",
                        "font": bold_ref,
                        "font_size": temp_font,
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
                    "id": f"{prefix}_temp_unit",
                    "x": cx,
                    "y": temp_sub_y,
                    "width": 84.0,
                    "height": 22.0,
                    "rotation": 0.0,
                    "visible": True,
                    "kind": {
                        "type": "label",
                        "text": "TEMP",
                        "font": med_ref,
                        "font_size": 14.0,
                        "color": rgba(on_surface_variant),
                        "align": "center",
                        "letter_spacing": 2.0,
                    },
                },
                {
                    "id": f"{prefix}_load_label",
                    "x": cx - 42.0,
                    "y": load_row_y,
                    "width": 88.0,
                    "height": 26.0,
                    "rotation": 0.0,
                    "visible": True,
                    "kind": {
                        "type": "label",
                        "text": "USAGE",
                        "font": med_ref,
                        "font_size": 15.0,
                        "color": rgba(on_surface_variant),
                        "align": "left",
                        "letter_spacing": 1.5,
                    },
                },
                {
                    "id": f"{prefix}_load_val",
                    "x": cx + 42.0,
                    "y": load_row_y,
                    "width": 88.0,
                    "height": 30.0,
                    "rotation": 0.0,
                    "visible": True,
                    "kind": {
                        "type": "value_text",
                        "source": eff_usage,
                        "format": "{:.0}",
                        "unit": "%",
                        "font": mono_ref,
                        "font_size": 24.0,
                        "color": rgba(on_surface),
                        "align": "right",
                        "value_min": 0.0,
                        "value_max": 100.0,
                        "ranges": [
                            {"max": 90.0, "color": on_surface, "alpha": 255},
                            {"max": None, "color": error, "alpha": 255},
                        ],
                        "letter_spacing": 0.0,
                    },
                },
                {
                    "id": f"{prefix}_load_bar",
                    "x": cx,
                    "y": bar_y,
                    "width": 172.0,
                    "height": 14.0,
                    "rotation": 0.0,
                    "visible": True,
                    "kind": {
                        "type": "horizontal_bar",
                        "source": eff_usage,
                        "value_min": 0.0,
                        "value_max": 100.0,
                        "background_color": rgba(track_bg),
                        "corner_radius": 7.0,
                        "ranges": [
                            {"max": 90.0, "color": accent, "alpha": 255},
                            {"max": None, "color": error, "alpha": 255},
                        ],
                    },
                },
            ]
        )

    add_metric_card(
        "cpu",
        "CPU",
        125.5,
        cpu_temp_source,
        cpu_usage_source or {"type": "cpu_usage"},
        cpu_accent,
        cpu_chip_bg,
        cpu_chip_fg,
        95.0,
    )
    add_metric_card(
        "gpu",
        "GPU",
        354.5,
        gpu_temp_source,
        gpu_usage_source,
        gpu_accent,
        gpu_chip_bg,
        gpu_chip_fg,
        90.0,
    )

    if has_coolant:
        widgets.extend(
            [
                _m3_rect("coolant_card", 240.0, 437.0, 444.0, 50.0, card_bg, 22.0),
                {
                    "id": "coolant_label",
                    "x": 98.0,
                    "y": 437.0,
                    "width": 120.0,
                    "height": 26.0,
                    "rotation": 0.0,
                    "visible": True,
                    "kind": {
                        "type": "label",
                        "text": "COOLANT",
                        "font": med_ref,
                        "font_size": 16.0,
                        "color": rgba(on_surface_variant),
                        "align": "left",
                        "letter_spacing": 2.0,
                    },
                },
                {
                    "id": "coolant_bar",
                    "x": 264.0,
                    "y": 437.0,
                    "width": 176.0,
                    "height": 12.0,
                    "rotation": 0.0,
                    "visible": True,
                    "kind": {
                        "type": "horizontal_bar",
                        "source": coolant_source,
                        "value_min": 20.0,
                        "value_max": 55.0,
                        "background_color": rgba(track_bg),
                        "corner_radius": 6.0,
                        "ranges": [
                            {"max": 80.0, "color": gpu_accent, "alpha": 255},
                            {"max": None, "color": error, "alpha": 255},
                        ],
                    },
                },
                {
                    "id": "coolant_val",
                    "x": 406.0,
                    "y": 437.0,
                    "width": 88.0,
                    "height": 30.0,
                    "rotation": 0.0,
                    "visible": True,
                    "kind": {
                        "type": "value_text",
                        "source": coolant_source,
                        "format": "{:.1}",
                        "unit": "°C",
                        "font": mono_ref,
                        "font_size": 22.0,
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
        "background": {"type": "color", "rgb": rgba(canvas_bg)},
        "widgets": widgets,
        "rotated": False,
        "target_device": "HydroShift LCD AIO (480x480)",
    }


def choose_static_rgb_effect(
    led_color: list[int],
    supported_modes: list[str],
    effect_parameters: list[dict[str, Any]],
    scope: str = "All",
    brightness: int = DEFAULT_RGB_BRIGHTNESS,
) -> dict[str, Any] | None:
    """Steady non-distracting Static RGB effect matching the DMS theme color."""
    if "Static" not in set(supported_modes):
        return None

    params = next(
        (p for p in effect_parameters if isinstance(p, dict) and p.get("mode") == "Static"),
        None,
    )
    if params is not None:
        min_colors = int(params.get("min_colors", 1))
        max_colors = int(params.get("max_colors", 1))
        if max_colors <= 0:
            colors: list[list[int]] = []
        elif params.get("per_fan_colors"):
            count = max(min_colors, max_colors)
            colors = [led_color for _ in range(count)]
        else:
            count = max(min_colors, min(1, max_colors))
            colors = [led_color for _ in range(count)]
        directions = params.get("directions") or []
        direction = directions[0] if directions else "Clockwise"
    else:
        colors = [led_color]
        direction = "Clockwise"

    return {
        "mode": "Static",
        "colors": colors,
        "speed": 0,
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
    """Build steady Static RGB config across all eligible wired and wireless devices."""
    led_color = derive_led_color(palette)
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
            non_all = [s for s in effect_regions if s != "All"]
            chosen_regions: list[dict[str, Any]] = []

            if "All" in effect_regions:
                all_r_modes, all_r_params = _scope_modes(
                    "All", region_params, effect_params, all_modes
                )
                all_static = choose_static_rgb_effect(
                    led_color, all_r_modes, all_r_params, scope="All"
                )
                if all_static is not None:
                    chosen_regions = [{"effect": all_static, "flip": False}]

            if not chosen_regions and non_all:
                per_scope: list[dict[str, Any]] = []
                for scope in non_all:
                    r_modes, r_params = _scope_modes(
                        scope, region_params, effect_params, all_modes
                    )
                    r_effect = choose_static_rgb_effect(
                        led_color, r_modes, r_params, scope=scope
                    )
                    if r_effect is not None:
                        per_scope.append({"effect": r_effect, "flip": False})
                if len(per_scope) == len(non_all):
                    chosen_regions = per_scope

            if chosen_regions:
                regions = chosen_regions

        zones: list[dict[str, Any]] = []
        if regions is None:
            for idx, _zone in enumerate(zones_info):
                zone_effect = choose_static_rgb_effect(
                    led_color, all_modes, effect_params, scope="All"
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
    """Produce a new AppConfig updating only HydroShift LCD + static RGB, cooling untouched."""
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
        "merge_lighting": None,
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
    font_bold: str | None = None,
    font_medium: str | None = None,
    font_mono: str | None = None,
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
        "SuggestSensorSources",
        {"categories": ["cpu_temp", "gpu_temp", "cpu_usage", "gpu_usage"]},
    ) or [None, None, None, None]
    cpu_temp = suggested[0] if len(suggested) > 0 else None
    gpu_temp = suggested[1] if len(suggested) > 1 else None
    cpu_usage = suggested[2] if len(suggested) > 2 else None
    gpu_usage = suggested[3] if len(suggested) > 3 else None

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

    template = build_telemetry_template(
        palette,
        cpu_temp,
        gpu_temp,
        cpu_usage_source=cpu_usage,
        gpu_usage_source=gpu_usage,
        coolant_source=coolant_source,
        font_bold=font_bold,
        font_medium=font_medium,
        font_mono=font_mono,
    )
    existing_templates = client.request("GetLcdTemplates") or []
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
        description="Sync DMS matugen palette to lianli-daemon (Material 3 LCD + static RGB)."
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
        default=None,
        help="Override HydroShift LCD rotation in degrees (defaults to host config or 0)",
    )
    parser.add_argument(
        "--brightness",
        type=int,
        default=None,
        help="Override HydroShift LCD brightness 0-100 (defaults to host config or 75)",
    )
    parser.add_argument(
        "--host-config",
        type=Path,
        default=HOST_CONFIG_PATH,
        help="Path to declarative host settings JSON",
    )
    parser.add_argument("--font-bold", type=str, default=None)
    parser.add_argument("--font-medium", type=str, default=None)
    parser.add_argument("--font-mono", type=str, default=None)
    args = parser.parse_args(argv)
    host_cfg = load_host_config(args.host_config)
    orientation = (
        args.orientation
        if args.orientation is not None
        else float(host_cfg.get("lcd_orientation", DEFAULT_LCD_ORIENTATION))
    )
    brightness = (
        args.brightness
        if args.brightness is not None
        else int(host_cfg.get("lcd_brightness", DEFAULT_LCD_BRIGHTNESS))
    )
    try:
        sync(
            palette_path=args.palette,
            socket_path=args.socket,
            lcd_orientation=orientation,
            lcd_brightness=brightness,
            font_bold=args.font_bold,
            font_medium=args.font_medium,
            font_mono=args.font_mono,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"lianli-dms-sync: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
