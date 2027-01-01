"""Unit tests for openrgb-dms-sync palette linearization, parsing, and CLI args."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

import sync


SAMPLE_LIST_DETAILED = """
Connection attempt failed
0: ASUS TUF GeForce RTX 5090 Gaming OC
  Type:           GPU
  Description:    ENE SMBus Device
  Modes: Direct Off [Static] Breathing Flashing 'Spectrum Cycle' Rainbow
  Zones: GPU

1: ENE DRAM
  Type:           DRAM
  Description:    ENE SMBus Device
  Modes: [Direct] Off Static Breathing 'Spectrum Cycle' Rainbow
  Zones: DRAM

2: MSI MPG X870E CARBON MAX WIFI (MS-7E49)
  Type:           Motherboard
  Modes: [Direct]
  Zones: 'Dragon / IO Shield' 'Carbon M.2'
"""


class OpenRgbSyncTests(unittest.TestCase):
    def test_load_seed_rgb_uses_dms_cache_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "openrgb-palette.json"
            (Path(tmp) / "dms-colors.json").write_text(
                json.dumps({"colors": {"dark": {"source_color": "#c02030"}}})
            )
            self.assertEqual(sync.load_seed_rgb(p), [0xC0, 0x20, 0x30])

    def test_derive_led_hex_linearizes_and_scales_brightness(self) -> None:
        hex_color = sync.derive_led_hex([0xC0, 0x20, 0x30], brightness=0.65)
        r = int(hex_color[0:2], 16)
        g = int(hex_color[2:4], 16)
        b = int(hex_color[4:6], 16)
        self.assertEqual(r, 166)
        self.assertLessEqual(g, 5)
        self.assertLessEqual(b, 10)

    def test_parse_detailed_devices_and_build_apply_args(self) -> None:
        devices = sync.parse_detailed_devices(SAMPLE_LIST_DETAILED)
        self.assertEqual(len(devices), 3)
        self.assertEqual(devices[0]["index"], 0)
        self.assertIn("Static", devices[0]["modes"])
        self.assertIn("Spectrum Cycle", devices[0]["modes"])
        self.assertEqual(devices[2]["modes"], ["Direct"])

        cmd = sync.build_apply_args(devices, "A60308", "127.0.0.1:6742")
        self.assertEqual(
            cmd,
            [
                "openrgb",
                "--nodetect",
                "-d",
                "0",
                "-m",
                "Static",
                "-c",
                "A60308",
                "-d",
                "1",
                "-m",
                "Static",
                "-c",
                "A60308",
                "-d",
                "2",
                "-m",
                "Direct",
                "-c",
                "A60308",
            ],
        )

        remote_cmd = sync.build_apply_args(devices[:1], "A60308", "127.0.0.1:6743")
        self.assertEqual(
            remote_cmd,
            [
                "openrgb",
                "--nodetect",
                "--noautoconnect",
                "--client",
                "127.0.0.1:6743",
                "-d",
                "0",
                "-m",
                "Static",
                "-c",
                "A60308",
            ],
        )


if __name__ == "__main__":
    unittest.main()
