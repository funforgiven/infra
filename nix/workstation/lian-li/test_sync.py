"""Unit tests for lianli-dms-sync template, RGB negotiation, and IPC behavior."""

from __future__ import annotations

import json
from pathlib import Path
import socket
import tempfile
import threading
import unittest

import sync


SAMPLE_PALETTE = {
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


class SyncUnitTests(unittest.TestCase):
    def test_load_palette_parses_hex_and_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "palette.json"
            p.write_text(json.dumps({"primary": "#112233", "secondary": "bad"}))
            loaded = sync.load_palette(p)
            self.assertEqual(loaded["primary"], [0x11, 0x22, 0x33])
            self.assertEqual(loaded["secondary"], [0xE0, 0xC1, 0xA3])

    def test_template_with_coolant_has_dual_gauges_and_coolant_bar(self) -> None:
        palette = {k: sync.parse_hex_rgb(v, (0, 0, 0)) for k, v in SAMPLE_PALETTE.items()}
        tmpl = sync.build_telemetry_template(
            palette,
            cpu_source={"type": "hwmon", "name": "k10temp", "label": "Tctl", "device_path": ""},
            gpu_source={"type": "nvidia_gpu", "gpu_index": 0, "metric": "temp"},
            coolant_source={"type": "wireless_coolant", "device_id": "hid:0416:739a"},
        )
        self.assertEqual(tmpl["id"], "dms-telemetry")
        self.assertEqual(tmpl["base_width"], 480)
        self.assertEqual(tmpl["base_height"], 480)
        self.assertEqual(tmpl["background"], {"type": "color", "rgb": [24, 18, 12, 255]})
        ids = {w["id"] for w in tmpl["widgets"]}
        self.assertTrue(
            {"header", "cpu_arc", "cpu_val", "cpu_label", "gpu_arc", "gpu_val", "gpu_label", "coolant_bar", "coolant_label", "coolant_val"}
            <= ids
        )
        cpu_arc = next(w for w in tmpl["widgets"] if w["id"] == "cpu_arc")
        self.assertEqual(cpu_arc["kind"]["start_angle"], 135.0)
        self.assertEqual(cpu_arc["kind"]["sweep_angle"], 270.0)
        self.assertEqual(cpu_arc["kind"]["ranges"][0]["color"], [0xF9, 0xBA, 0x72])

    def test_template_without_coolant_centers_gauges(self) -> None:
        palette = {k: sync.parse_hex_rgb(v, (0, 0, 0)) for k, v in SAMPLE_PALETTE.items()}
        tmpl = sync.build_telemetry_template(palette, None, None, None)
        ids = {w["id"] for w in tmpl["widgets"]}
        self.assertNotIn("coolant_bar", ids)
        cpu_arc = next(w for w in tmpl["widgets"] if w["id"] == "cpu_arc")
        self.assertEqual(cpu_arc["y"], 240.0)

    def test_rgb_negotiation_handles_wired_wireless_strimer_and_rf_owned(self) -> None:
        palette = {k: sync.parse_hex_rgb(v, (0, 0, 0)) for k, v in SAMPLE_PALETTE.items()}
        caps = [
            {
                "device_id": "hid:0416:7372:1-2:port0",
                "supported_modes": ["Static", "Breathing", "Wave"],
                "effect_parameters": [],
                "effect_regions": [],
                "zones": [{"name": "Fan 1", "led_count": 26}, {"name": "Fan 2", "led_count": 26}],
            },
            {
                "device_id": "wireless:aa:bb:cc:dd:ee:01",
                "supported_modes": ["Breathing", "Static", "Direct"],
                "software_modes": ["Breathing", "Static"],
                "effect_regions": ["All", "Top", "Bottom"],
                "region_parameters": [
                    {
                        "scope": "All",
                        "effects": [
                            {
                                "mode": "Breathing",
                                "min_colors": 3,
                                "max_colors": 3,
                                "per_fan_colors": True,
                                "directions": [],
                            }
                        ],
                    },
                    {
                        "scope": "Top",
                        "effects": [{"mode": "Breathing", "min_colors": 3, "max_colors": 3, "per_fan_colors": True, "directions": []}],
                    },
                ],
                "zones": [
                    {"name": "Fan 1", "led_count": 26},
                    {"name": "Fan 2", "led_count": 26},
                    {"name": "Fan 3", "led_count": 26},
                ],
            },
            {
                "device_id": "wireless:aa:bb:cc:dd:ee:02",
                "supported_modes": ["Mixing", "Breathing", "Static", "Direct"],
                "software_modes": ["Mixing", "Breathing", "Static"],
                "effect_regions": ["All", "Segment1", "Segment2", "Segment3", "Segment4"],
                "region_parameters": [
                    {
                        "scope": "All",
                        "effects": [{"mode": "Mixing", "min_colors": 2, "max_colors": 2, "per_fan_colors": False, "directions": []}],
                    },
                    *[
                        {
                            "scope": f"Segment{i}",
                            "effects": [{"mode": "Breathing", "min_colors": 1, "max_colors": 1, "per_fan_colors": False, "directions": []}],
                        }
                        for i in range(1, 5)
                    ],
                ],
                "zones": [{"name": "LED Strip", "led_count": 88}],
            },
            {
                "device_id": "hid:rf-duplicate",
                "rf_owned": True,
                "supported_modes": ["Breathing"],
                "effect_parameters": [],
                "zones": [{"name": "Fan 1", "led_count": 26}],
            },
            {
                "device_id": "static-only",
                "supported_modes": ["Static"],
                "effect_parameters": [],
                "zones": [{"name": "Ring", "led_count": 16}],
            },
        ]
        built = sync.build_rgb_devices(caps, palette)
        by_id = {d["device_id"]: d for d in built}

        self.assertNotIn("hid:rf-duplicate", by_id)

        # Wired TL port uses zones without regions
        tl_wired = by_id["hid:0416:7372:1-2:port0"]
        self.assertNotIn("regions", tl_wired)
        self.assertEqual(len(tl_wired["zones"]), 2)
        tl_eff = tl_wired["zones"][0]["effect"]
        self.assertEqual(tl_eff["mode"], "Breathing")
        self.assertEqual(tl_eff["speed"], 1)
        self.assertEqual(tl_eff["brightness"], 2)
        self.assertEqual(tl_eff["colors"], [[0xF9, 0xBA, 0x72], [0xE0, 0xC1, 0xA3]])

        # Wireless TL fan uses single "All" region with exact per_fan_colors count (3)
        tl_wireless = by_id["wireless:aa:bb:cc:dd:ee:01"]
        self.assertEqual(tl_wireless["zones"], [])
        self.assertEqual(len(tl_wireless["regions"]), 1)
        self.assertEqual(tl_wireless["regions"][0]["effect"]["scope"], "All")
        self.assertEqual(tl_wireless["regions"][0]["effect"]["mode"], "Breathing")
        self.assertEqual(
            tl_wireless["regions"][0]["effect"]["colors"],
            [[0xF9, 0xBA, 0x72], [0xE0, 0xC1, 0xA3], [0xF9, 0xBA, 0x72]],
        )

        # Wireless Strimer cannot combine "All" with segments; uses Segment1..Segment4
        strimer = by_id["wireless:aa:bb:cc:dd:ee:02"]
        self.assertEqual(strimer["zones"], [])
        self.assertEqual(
            [r["effect"]["scope"] for r in strimer["regions"]],
            ["Segment1", "Segment2", "Segment3", "Segment4"],
        )
        self.assertEqual(strimer["regions"][0]["effect"]["mode"], "Breathing")
        self.assertEqual(strimer["regions"][0]["effect"]["colors"], [[0xF9, 0xBA, 0x72]])
        self.assertEqual(strimer["regions"][1]["effect"]["colors"], [[0xE0, 0xC1, 0xA3]])

        static_eff = by_id["static-only"]["zones"][0]["effect"]
        self.assertEqual(static_eff["mode"], "Static")
        self.assertEqual(static_eff["colors"], [[0xF9, 0xBA, 0x72]])

    def test_updated_config_leaves_cooling_untouched(self) -> None:
        palette = {k: sync.parse_hex_rgb(v, (0, 0, 0)) for k, v in SAMPLE_PALETTE.items()}
        current = {
            "turn_off_lcds_on_shutdown": False,
            "lcds": [],
            "fan_curves": [],
            "fans": None,
            "aio": {},
            "rgb": None,
        }
        devices = [
            {
                "device_id": "hid:0416:739a:1-3.2",
                "family": "HydroShiftLcd",
                "serial": "HS-001",
                "has_lcd": True,
            }
        ]
        caps = [
            {
                "device_id": "wireless:strimer",
                "supported_modes": ["Breathing", "Static"],
                "effect_parameters": [],
                "zones": [{"name": "Strimer", "led_count": 108}],
            }
        ]
        updated = sync.build_updated_config(current, devices, caps, palette)
        self.assertTrue(updated["turn_off_lcds_on_shutdown"])
        self.assertIsNone(updated["fans"])
        self.assertEqual(updated["fan_curves"], [])
        self.assertEqual(updated["aio"], {})
        self.assertEqual(len(updated["lcds"]), 1)
        self.assertEqual(updated["lcds"][0]["serial"], "hid:0416:739a:1-3.2")
        self.assertEqual(updated["lcds"][0]["type"], "custom")
        self.assertEqual(updated["lcds"][0]["template_id"], "dms-telemetry")
        self.assertEqual(updated["lcds"][0]["orientation"], 0.0)
        self.assertEqual(updated["lcds"][0]["brightness"], 75)
        self.assertTrue(updated["rgb"]["enabled"])
        self.assertEqual(len(updated["rgb"]["devices"]), 1)

    def test_end_to_end_ipc_wraps_writes_in_guard(self) -> None:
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
                        req = json.loads(conn.recv(65536).decode("utf-8").strip())
                        recorded.append(req)
                        method = req["method"]
                        if method == "GetDaemonInfo":
                            data = {"version": "0.5.0", "protocol_version": 1, "instance_id": "abc-1"}
                        elif method == "ListDevices":
                            data = [{"device_id": "hs0", "family": "HydroShiftLcd", "serial": "S1", "has_lcd": True}]
                        elif method == "ListSensors":
                            data = [{"source": {"type": "wireless_coolant", "device_id": "hs0"}}]
                        elif method == "SuggestSensorSources":
                            data = [
                                {"type": "hwmon", "name": "k10temp", "label": "Tctl", "device_path": ""},
                                {"type": "nvidia_gpu", "gpu_index": 0, "metric": "temp"},
                            ]
                        elif method == "GetLcdTemplates":
                            data = [{"id": "user-custom", "name": "Mine"}]
                        elif method == "GetConfig":
                            data = {"lcds": [], "fan_curves": [], "fans": None, "aio": {}}
                        elif method == "GetRgbCapabilities":
                            data = [
                                {
                                    "device_id": "tl0",
                                    "supported_modes": ["Breathing", "Static"],
                                    "effect_parameters": [],
                                    "zones": [{"name": "P1", "led_count": 26}],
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
                sync.sync(palette_path=palette_path, socket_path=sock_path)
            finally:
                stop.set()
                thread.join(timeout=2)
                server.close()

        guarded_calls = [r for r in recorded if r["method"] == "Guarded"]
        self.assertEqual(len(guarded_calls), 2)
        self.assertEqual(guarded_calls[0]["params"]["guard"]["instance_id"], "abc-1")
        self.assertEqual(guarded_calls[0]["params"]["request"]["method"], "SetLcdTemplates")
        template_ids = [t["id"] for t in guarded_calls[0]["params"]["request"]["params"]["templates"]]
        self.assertEqual(template_ids, ["user-custom", "dms-telemetry"])
        self.assertEqual(guarded_calls[1]["params"]["request"]["method"], "SetConfig")
        cfg = guarded_calls[1]["params"]["request"]["params"]["config"]
        self.assertIsNone(cfg["fans"])
        self.assertEqual(cfg["fan_curves"], [])
        self.assertEqual(cfg["aio"], {})


if __name__ == "__main__":
    unittest.main()
