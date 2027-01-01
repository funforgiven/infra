"""Unit tests for openrgb-dms-sync palette linearization, parsing, resizing, and stabilization."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import sync


SAMPLE_LIST_DETAILED = """
0: ASUS TUF GeForce RTX 5090 Gaming OC
  Type:           GPU
  Description:    ENE SMBus Device
  Modes: Direct Off [Static] Breathing Flashing 'Spectrum Cycle' Rainbow
  Zones: Unknown
  LEDs: 'Unknown LED 1' 'Unknown LED 2'

1: ENE DRAM
  Type:           DRAM
  Description:    ENE SMBus Device
  Modes: [Direct] Off Static Breathing 'Spectrum Cycle' Rainbow
  Zones: DRAM
  LEDs: 'DRAM LED 1' 'DRAM LED 2'

2: MSI MYSTIC LIGHT
  Type:           Motherboard
  Description:    MSI Mystic Light Device (761-byte)
  Modes: [Direct] Static Off Breathing
  Zones: JAF 'JARGB 1' 'JARGB 2' 'JARGB 3' 'Dragon / IO Shield' 'Carbon M.2' 'JRGB 1'
  LEDs: 'Dragon / IO Shield, LED 1' 'Carbon M.2, LED 1' 'JRGB 1, LED 1'
"""

SAMPLE_LIST_RESIZED = SAMPLE_LIST_DETAILED.replace(
    "LEDs: 'Dragon / IO Shield, LED 1' 'Carbon M.2, LED 1' 'JRGB 1, LED 1'",
    "LEDs: 'JAF, LED 1' 'JARGB 1, LED 1' 'JARGB 2, LED 1' 'JARGB 3, LED 1' "
    "'Dragon / IO Shield, LED 1' 'Carbon M.2, LED 1' 'JRGB 1, LED 1'",
)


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
        self.assertEqual(sync.derive_led_hex([0xC0, 0x20, 0x30], brightness=1.0), "FF050C")

    def test_parse_resize_and_build_apply_args(self) -> None:
        devices = sync.parse_detailed_devices(SAMPLE_LIST_DETAILED)
        self.assertEqual(len(devices), 3)
        self.assertEqual(sync.uninitialized_motherboard_zones(devices[0]), [])
        self.assertEqual(sync.uninitialized_motherboard_zones(devices[2]), [0, 1, 2, 3])
        self.assertEqual(
            sync.build_resize_args(devices, "127.0.0.1:6742"),
            [
                "openrgb",
                "--nodetect",
                "-d",
                "2",
                "-z",
                "0",
                "-sz",
                "30",
                "-z",
                "1",
                "-sz",
                "30",
                "-z",
                "2",
                "-sz",
                "30",
                "-z",
                "3",
                "-sz",
                "30",
            ],
        )

        resized = sync.parse_detailed_devices(SAMPLE_LIST_RESIZED)
        self.assertEqual(sync.build_resize_args(resized, "127.0.0.1:6742"), [])

        cmd = sync.build_apply_args(
            devices,
            "A60308",
            "127.0.0.1:6742",
            motherboard_color_hex="FF050C",
        )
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
                "FF050C",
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

    def test_sync_catches_late_motherboard_and_aborts_on_palette_change(self) -> None:
        initial_devs = sync.parse_detailed_devices(SAMPLE_LIST_DETAILED)[:2]
        full_devs = sync.parse_detailed_devices(SAMPLE_LIST_DETAILED)

        with tempfile.TemporaryDirectory() as tmp:
            palette = Path(tmp) / "openrgb-palette.json"
            palette.write_text(json.dumps({"source_color": "#c02030"}))

            with (
                mock.patch.object(sync, "wait_for_server"),
                mock.patch.object(sync.time, "sleep") as sleep_mock,
                mock.patch.object(
                    sync,
                    "_list_devices",
                    side_effect=[initial_devs, full_devs, full_devs],
                ),
                mock.patch.object(sync, "_apply_devices") as apply_mock,
            ):
                sync.sync(palette, stabilize_delay_s=2.0, stabilize_checks=2)
                self.assertEqual(apply_mock.call_count, 2)
                self.assertEqual(len(apply_mock.call_args_list[0].args[0]), 2)
                self.assertEqual(len(apply_mock.call_args_list[1].args[0]), 3)
                self.assertEqual(sleep_mock.call_count, 2)

            # A newer palette write during the sleep aborts the stale re-check.
            def touch_palette(_delay: float) -> None:
                st = palette.stat()
                palette.write_text(json.dumps({"source_color": "#2050c0"}))
                os_mtime = st.st_mtime_ns + 1_000_000_000
                import os

                os.utime(palette, ns=(os_mtime, os_mtime))

            with (
                mock.patch.object(sync, "wait_for_server"),
                mock.patch.object(sync.time, "sleep", side_effect=touch_palette),
                mock.patch.object(sync, "_list_devices", return_value=initial_devs) as list_mock,
                mock.patch.object(sync, "_apply_devices") as apply_mock,
            ):
                sync.sync(palette, stabilize_delay_s=2.0, stabilize_checks=2)
                self.assertEqual(apply_mock.call_count, 1)
                self.assertEqual(list_mock.call_count, 1)


if __name__ == "__main__":
    unittest.main()
