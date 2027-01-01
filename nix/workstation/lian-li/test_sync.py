"""Unit tests for lianli-dms-sync Material 3 template, gamma-corrected static RGB, and IPC."""

from __future__ import annotations

import json
from pathlib import Path
import socket
import tempfile
import threading
import unittest

import sync


SAMPLE_PALETTE = {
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


class SyncUnitTests(unittest.TestCase):
    def test_load_palette_merges_missing_tokens_from_dms_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "palette.json"
            p.write_text(json.dumps({"primary": "#ffb3b0", "secondary": "bad"}))
            (Path(tmp) / "dms-colors.json").write_text(
                json.dumps(
                    {
                        "colors": {
                            "dark": {
                                "source_color": "#c02030",
                                "primary_container": "#733333",
                            }
                        }
                    }
                )
            )
            loaded = sync.load_palette(p)
            self.assertEqual(loaded["primary"], [0xFF, 0xB3, 0xB0])
            self.assertEqual(loaded["source_color"], [0xC0, 0x20, 0x30])
            self.assertEqual(loaded["primary_container"], [0x73, 0x33, 0x33])

    def test_derive_led_color_linearizes_srgb_for_pure_led_hue(self) -> None:
        palette = {k: sync.parse_hex_rgb(v, (0, 0, 0)) for k, v in SAMPLE_PALETTE.items()}
        led = sync.derive_led_color(palette)
        # #c02030 linearized with gamma 2.2 suppresses minor G/B channels cleanly.
        self.assertEqual(led[0], 255)
        self.assertLessEqual(led[1], 8)
        self.assertLessEqual(led[2], 16)

    def test_material_template_has_clock_cards_usage_and_vivid_accents(self) -> None:
        palette = {k: sync.parse_hex_rgb(v, (0, 0, 0)) for k, v in SAMPLE_PALETTE.items()}
        tmpl = sync.build_telemetry_template(
            palette,
            cpu_temp_source={"type": "hwmon", "name": "k10temp", "label": "temp1", "device_path": ""},
            gpu_temp_source={"type": "nvidia_gpu", "gpu_index": 0, "metric": "temp"},
            cpu_usage_source={"type": "cpu_usage"},
            gpu_usage_source={"type": "nvidia_gpu", "gpu_index": 0, "metric": "usage"},
        )
        self.assertEqual(tmpl["id"], "dms-telemetry")
        self.assertEqual(tmpl["base_width"], 480)
        self.assertEqual(tmpl["base_height"], 480)
        bg = tmpl["background"]["rgb"]
        self.assertGreater(bg[0], 45)
        self.assertGreater(bg[0], bg[1])

        by_id = {w["id"]: w for w in tmpl["widgets"]}
        self.assertTrue(
            {
                "clock_card",
                "clock_time",
                "date_chip",
                "clock_date",
                "cpu_card",
                "cpu_chip",
                "cpu_arc",
                "cpu_val",
                "cpu_load_val",
                "cpu_load_bar",
                "gpu_card",
                "gpu_chip",
                "gpu_arc",
                "gpu_val",
                "gpu_load_val",
                "gpu_load_bar",
            }
            <= set(by_id)
        )
        cpu_color = by_id["cpu_arc"]["kind"]["ranges"][0]["color"]
        gpu_color = by_id["gpu_arc"]["kind"]["ranges"][0]["color"]
        self.assertNotEqual(cpu_color, gpu_color)
        self.assertGreater(cpu_color[0] - cpu_color[1], 140)
        self.assertGreater(gpu_color[0] - gpu_color[2], 100)
        self.assertEqual(by_id["cpu_label"]["kind"]["color"][:3], [0xFF, 0xDA, 0xD8])
        self.assertEqual(by_id["gpu_label"]["kind"]["color"][:3], [0xFF, 0xDE, 0xAB])

    def test_template_with_coolant_adds_bottom_pill(self) -> None:
        palette = {k: sync.parse_hex_rgb(v, (0, 0, 0)) for k, v in SAMPLE_PALETTE.items()}
        tmpl = sync.build_telemetry_template(
            palette,
            None,
            None,
            coolant_source={"type": "wireless_coolant", "device_id": "hid:0416:739a"},
        )
        ids = {w["id"] for w in tmpl["widgets"]}
        self.assertTrue({"coolant_card", "coolant_bar", "coolant_val"} <= ids)

    def test_rgb_uses_steady_static_and_skips_rf_owned(self) -> None:
        palette = {k: sync.parse_hex_rgb(v, (0, 0, 0)) for k, v in SAMPLE_PALETTE.items()}
        led_color = sync.derive_led_color(palette)
        caps = [
            {
                "device_id": "wireless:tl",
                "supported_modes": ["Static", "Breathing", "Direct"],
                "software_modes": ["Static", "Breathing"],
                "effect_regions": ["All", "Top", "Bottom"],
                "region_parameters": [
                    {
                        "scope": "All",
                        "effects": [{"mode": "Static", "min_colors": 3, "max_colors": 3, "per_fan_colors": True, "directions": []}],
                    }
                ],
                "zones": [{"name": "Fan 1", "led_count": 26}] * 3,
            },
            {
                "device_id": "wireless:strimer",
                "supported_modes": ["Static", "Breathing", "Direct"],
                "software_modes": ["Static", "Breathing"],
                "effect_regions": ["All", "Segment1", "Segment2", "Segment3", "Segment4"],
                "region_parameters": [
                    {"scope": "All", "effects": [{"mode": "Mixing", "min_colors": 2, "max_colors": 2, "per_fan_colors": False, "directions": []}]},
                    *[
                        {"scope": f"Segment{i}", "effects": [{"mode": "Static", "min_colors": 1, "max_colors": 1, "per_fan_colors": False, "directions": []}]}
                        for i in range(1, 5)
                    ],
                ],
                "zones": [{"name": "LED Strip", "led_count": 88}],
            },
            {
                "device_id": "hid:rf-duplicate",
                "rf_owned": True,
                "supported_modes": ["Static"],
                "zones": [{"name": "Fan 1", "led_count": 26}],
            },
        ]
        built = sync.build_rgb_devices(caps, palette)
        by_id = {d["device_id"]: d for d in built}
        self.assertNotIn("hid:rf-duplicate", by_id)
        self.assertEqual(by_id["wireless:tl"]["regions"][0]["effect"]["mode"], "Static")
        self.assertEqual(by_id["wireless:tl"]["regions"][0]["effect"]["colors"], [led_color] * 3)
        self.assertEqual(
            [r["effect"]["scope"] for r in by_id["wireless:strimer"]["regions"]],
            ["Segment1", "Segment2", "Segment3", "Segment4"],
        )
        self.assertEqual(by_id["wireless:strimer"]["regions"][0]["effect"]["mode"], "Static")

    def test_end_to_end_ipc_sets_material_lcd_and_static_rgb(self) -> None:
        recorded: list[dict] = []

        with tempfile.TemporaryDirectory() as tmp:
            sock_path = Path(tmp) / "lianli.sock"
            palette_path = Path(tmp) / "palette.json"
            palette_path.write_text(json.dumps(SAMPLE_PALETTE))

            server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            server.bind(str(sock_path))
            server.listen(16)
            stop = threading.Event()

            def serve() -> None:
                server.settimeout(0.1)
                while not stop.is_set():
                    try:
                        conn, _ = server.accept()
                    except TimeoutError:
                        continue
                    with conn:
                        chunks = []
                        while True:
                            part = conn.recv(65536)
                            if not part:
                                break
                            chunks.append(part)
                            if b"\n" in part:
                                break
                        req = json.loads(b"".join(chunks).split(b"\n", 1)[0].decode("utf-8").strip())
                        recorded.append(req)
                        method = req["method"]
                        if method == "GetDaemonInfo":
                            data = {"version": "1.4.1", "protocol_version": 1, "instance_id": "abc-1"}
                        elif method == "ListDevices":
                            data = [{"device_id": "hid:0416:739a:8-9", "family": "HydroShiftLcd", "serial": "S1", "has_lcd": True}]
                        elif method == "ListSensors":
                            data = []
                        elif method == "SuggestSensorSources":
                            data = [
                                {"type": "hwmon", "name": "k10temp", "label": "temp1", "device_path": ""},
                                {"type": "nvidia_gpu", "gpu_index": 0, "metric": "temp"},
                                {"type": "cpu_usage"},
                                {"type": "nvidia_gpu", "gpu_index": 0, "metric": "usage"},
                            ]
                        elif method == "GetLcdTemplates":
                            data = [{"id": "user-custom", "name": "Mine"}]
                        elif method == "GetConfig":
                            data = {"lcds": [], "fan_curves": [], "fans": None, "aio": {}}
                        elif method == "GetRgbCapabilities":
                            data = [
                                {
                                    "device_id": "wireless:tl",
                                    "supported_modes": ["Static", "Direct"],
                                    "software_modes": ["Static"],
                                    "effect_regions": ["All"],
                                    "region_parameters": [
                                        {"scope": "All", "effects": [{"mode": "Static", "min_colors": 2, "max_colors": 2, "per_fan_colors": True, "directions": []}]}
                                    ],
                                    "zones": [{"name": "Fan 1", "led_count": 26}, {"name": "Fan 2", "led_count": 26}],
                                }
                            ]
                        elif method == "Guarded":
                            data = None
                        else:
                            conn.sendall(json.dumps({"status": "error", "message": f"unexpected {method}"}).encode() + b"\n")
                            continue
                        conn.sendall(json.dumps({"status": "ok", "data": data}).encode() + b"\n")

            thread = threading.Thread(target=serve, daemon=True)
            thread.start()
            try:
                sync.sync(
                    palette_path=palette_path,
                    socket_path=sock_path,
                    lcd_orientation=270.0,
                )
            finally:
                stop.set()
                thread.join(timeout=2)
                server.close()

        guarded_methods = [
            r["params"]["request"]["method"]
            for r in recorded
            if r["method"] == "Guarded"
        ]
        self.assertEqual(guarded_methods, ["SetLcdTemplates", "SetConfig"])
        set_cfg = next(
            r["params"]["request"]["params"]["config"]
            for r in recorded
            if r["method"] == "Guarded" and r["params"]["request"]["method"] == "SetConfig"
        )
        self.assertEqual(set_cfg["lcds"][0]["orientation"], 270.0)
        self.assertIsNone(set_cfg["rgb"]["merge_lighting"])
        self.assertIsNone(set_cfg["fans"])
        self.assertEqual(set_cfg["fan_curves"], [])
        self.assertEqual(set_cfg["aio"], {})


if __name__ == "__main__":
    unittest.main()
