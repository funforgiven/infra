"""Protocol and persistence contracts; no hardware or vendor libraries required."""

import json
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from controller import Controller, Store, reply
from transport import Camera, decode_status, frame


def control(value, low=0, high=100, inactive=False):
    return {"id": 1, "name": "Test", "type": 1, "minimum": low,
            "maximum": high, "step": 1, "value": value,
            "inactive": inactive, "options": []}


class FakeCamera:
    name = "OBSBOT Tiny 3"
    path = "/dev/video0"

    def __init__(self):
        self.state = {"awake": True, "hdr": False, "tracking": False,
                      "voiceMask": 127, "microphoneEnabled": True,
                      "trackingSpeed": 0, "trackingSpeedSupported": False}
        self.values = {"zoom_absolute": 0, "white_balance_automatic": 1,
                       "white_balance_temperature": 4500, "brightness": 0}
        self.pose = {"pan_absolute": 10800, "tilt_absolute": -7200}
        self.writes = []
        self.closed = False
        self.position_error = False
        self.calls = {"status": 0, "controls": 0}

    def close(self):
        self.closed = True

    def privacy(self):
        self.state.update(voiceMask=0, microphoneEnabled=False)
        return self.status()

    def status(self):
        self.calls["status"] += 1
        return dict(self.state)

    def controls(self):
        self.calls["controls"] += 1
        descriptors = {key: {**control(value, high=10000 if "temperature" in key else 100,
                               inactive=key == "white_balance_temperature" and
                               self.values["white_balance_automatic"] == 1), "name": key}
                for key, value in self.values.items()}
        descriptors.update(pan_absolute=control(self.pose["pan_absolute"], -468000, 468000),
                           tilt_absolute=control(self.pose["tilt_absolute"], -324000, 324000))
        return descriptors

    def set(self, descriptor, value):
        Camera.validate(descriptor, value)
        self.writes.append((descriptor["name"], value))
        self.values[descriptor["name"]] = value

    def hdr(self, value):
        self.writes.append(("hdr", value))
        self.state["hdr"] = value

    def position(self):
        if self.position_error:
            raise RuntimeError("No position reply")
        return dict(self.pose)

    def settle(self):
        return self.position()

    def tracking(self, value):
        self.writes.append(("tracking", value))
        self.state["tracking"] = value

    def move(self, pose, wait=True):
        self.writes.append(("move", pose, wait))
        self.pose = dict(pose)

    def center(self, wait=False):
        if self.state["tracking"]:
            self.tracking(False)
        target = {"pan_absolute": 0, "tilt_absolute": 0}
        self.move(target, wait=wait)
        return target

    def nudge(self, direction, degrees=5, base_pose=None):
        step = int(round(degrees * 3600))
        axes = {"left": (step, 0), "right": (-step, 0),
                "up": (0, step), "down": (0, -step)}
        if direction not in axes:
            raise ValueError("Invalid PTZ direction")
        if self.state["tracking"]:
            self.tracking(False)
        pose = dict(base_pose) if base_pose is not None else dict(self.pose)
        pan, tilt = axes[direction]
        target = {
            "pan_absolute": max(-468000, min(468000, pose["pan_absolute"] + pan)),
            "tilt_absolute": max(-324000, min(324000, pose["tilt_absolute"] + tilt)),
        }
        self.move(target, wait=False)
        return target


class ProtocolTests(unittest.TestCase):
    def test_vendor_frame_matches_captured_obsbot_center_packet(self):
        # Primary reference: lxman/obsbot-mcp's captured Standard packet.
        packet = frame(0x0cc4, 4, b"\0", sequence=0x14)
        self.assertEqual(packet[:17].hex(), "aa2514000c00eae10a04c40c0100e63f00")
        self.assertEqual(len(packet), 60)
        self.assertEqual(packet[17:], bytes(43))

    def test_payload_size_is_bounded(self):
        with self.assertRaises(ValueError):
            frame(1, 4, bytes(45))

    def test_privacy_disables_all_voice_commands_and_usb_audio(self):
        camera = Camera.__new__(Camera)
        status = {"voiceMask": 127, "microphoneEnabled": True, "microphoneInSleep": True}
        writes = []

        def tag(code, payload):
            writes.append((code, payload))
            if code == 0x15:
                status["voiceMask"] &= ~(1 << payload[0])
            elif code == 0x13:
                status["microphoneInSleep"] = False
            elif code == 0x1c:
                status["microphoneEnabled"] = False

        camera.status = lambda: dict(status)
        camera.tag = tag
        with patch("transport.time.sleep"):
            camera.privacy()
            camera.privacy()  # Already disabled: no repeated USB reset.
        self.assertEqual(writes, [(0x15, bytes((bit, 0))) for bit in range(7)] +
                         [(0x13, b"\0"), (0x1c, b"\0")])

    def test_unknown_status_is_rejected(self):
        with self.assertRaises(ValueError):
            decode_status(bytes(60))

    def test_motor_pose_uses_signed_tenths_and_ignores_euler_orientation(self):
        camera = Camera.__new__(Camera)
        camera.read_command = lambda *_: struct.pack("<12h", 0, 100, 900, 0, -25,
                                                    123, 0, 0, 0, 0, 0, 0)
        self.assertEqual(camera.position(), {"pan_absolute": 44280, "tilt_absolute": 9000})

    def test_arrow_movement_is_bounded_absolute_position(self):
        camera = Camera.__new__(Camera)
        tracking_calls = []
        camera.status = lambda: {"tracking": False}
        camera.tracking = tracking_calls.append
        camera.position = lambda: {"pan_absolute": 467000, "tilt_absolute": 0}
        camera.settle = lambda *_: self.fail("nudge must not block on settle()")
        moved = []
        camera.move = lambda pose, wait=True: moved.append((pose, wait))
        target = camera.nudge("left")
        self.assertEqual(target, {"pan_absolute": 468000, "tilt_absolute": 0})
        self.assertEqual(moved, [({"pan_absolute": 468000, "tilt_absolute": 0}, False)])
        self.assertEqual(tracking_calls, [])
        with self.assertRaises(ValueError):
            camera.nudge("arbitrary")
        with self.assertRaises(ValueError):
            camera.nudge("left", degrees=90)


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "profiles.json"
        self.store = Store(self.path)
        self.camera = FakeCamera()
        self.controller = Controller(self.store, lambda: self.camera)

    def tearDown(self):
        self.controller.close()
        self.directory.cleanup()

    def test_corrupt_and_non_object_files_are_preserved(self):
        for contents in ("[1, 2]", "{broken", '{"version":2}'):
            self.path.write_text(contents)
            store = Store(self.path)
            self.assertTrue(store.error)
            with self.assertRaises(RuntimeError):
                store.setting("hdr", True)
            self.assertEqual(self.path.read_text(), contents)

    def test_atomic_private_storage_and_reload(self):
        self.store.setting("hdr", True)
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)
        self.assertEqual(Store(self.path).data["settings"], {"hdr": True})
        self.assertEqual(list(self.path.parent.glob(".profiles-*")), [])

    def test_manual_controls_follow_auto_controls_when_restoring(self):
        self.controller.connect()
        self.controller.apply_settings({"white_balance_temperature": 5200,
                                        "white_balance_automatic": 0})
        self.assertEqual(self.camera.writes, [("white_balance_automatic", 0),
                                             ("white_balance_temperature", 5200)])
        self.camera.writes.clear()
        self.controller.apply_settings({"white_balance_temperature": 5200,
                                        "white_balance_automatic": 1})
        self.assertEqual(self.camera.writes, [("white_balance_automatic", 1)])

    def test_unconfirmed_control_is_not_persisted(self):
        self.controller.connect()
        self.camera.set = lambda *_: (_ for _ in ()).throw(RuntimeError("Rejected"))
        result = reply(self.controller, {"action": "set", "control": "brightness", "value": 20})
        self.assertFalse(result["ok"])
        self.assertFalse(self.path.exists())

    def test_preset_roundtrip_uses_live_pose_and_saved_image_profile(self):
        self.controller.action({"action": "save-preset", "preset": "call"})
        saved = json.loads(self.path.read_text())["presets"]["call"]
        self.assertEqual(saved["position"], self.camera.pose)
        self.assertNotIn("trackingSpeed", saved["settings"])
        self.camera.pose = {"pan_absolute": 0, "tilt_absolute": 0}
        self.camera.values["brightness"] = 30
        self.controller.action({"action": "recall-preset", "preset": "call"})
        self.assertEqual(self.camera.pose, saved["position"])
        self.assertEqual(self.camera.values["brightness"], 0)
        self.assertEqual(self.store.data["settings"], saved["settings"])

    def test_invalid_preset_is_rejected_before_hardware_changes(self):
        self.store.data["presets"]["call"] = {
            "position": {"pan_absolute": 0, "tilt_absolute": 0},
            "zoom": 10, "settings": {"hdr": "true"}}
        with self.assertRaises(ValueError):
            self.controller.action({"action": "recall-preset", "preset": "call"})
        self.assertEqual(self.camera.writes, [])

    def test_shell_start_does_not_wake_or_move_sleeping_camera(self):
        self.store.setting("brightness", 20)
        self.camera.state["awake"] = False
        state = self.controller.snapshot()
        self.assertTrue(state["connected"])
        self.assertFalse(state["awake"])
        self.assertEqual(state["controls"], {})
        self.assertEqual(self.camera.writes, [])
        self.assertEqual(state["voiceMask"], 0)
        self.assertFalse(state["microphoneEnabled"])

    def test_bad_profile_and_missing_position_do_not_hide_connected_camera(self):
        self.store.data["settings"] = {"brightness": "invalid"}
        self.camera.position_error = True
        first = self.controller.snapshot()
        self.assertTrue(first["connected"])
        self.assertFalse(first["positionReadable"])
        self.assertIn("Cannot restore", first["settingsError"])
        self.assertEqual(self.controller.snapshot()["settingsError"], first["settingsError"])
        self.assertFalse(self.camera.closed)

    def test_watched_snapshots_reuse_status_and_controls_until_a_change(self):
        now = [1000.0]
        with patch("controller.time.monotonic", lambda: now[0]):
            self.controller.snapshot()
            self.camera.calls.update(status=0, controls=0)
            self.controller.snapshot()
            self.controller.snapshot()
            # One status read per poll and no control enumeration while fresh.
            self.assertEqual(self.camera.calls, {"status": 2, "controls": 0})
            now[0] += 5
            self.controller.snapshot()
            self.assertEqual(self.camera.calls["controls"], 1)
            result = reply(self.controller, {"action": "set", "control": "brightness", "value": 20})
        self.assertTrue(result["ok"])
        self.assertEqual(result["state"]["controls"]["brightness"]["value"], 20)

    def test_restoring_rereads_controls_only_after_auto_writes(self):
        self.controller.connect()
        self.camera.calls["controls"] = 0
        self.controller.apply_settings({"brightness": 5, "white_balance_automatic": 0,
                                        "white_balance_temperature": 5200})
        self.assertEqual(self.camera.calls["controls"], 2)
        self.assertEqual(self.camera.values["white_balance_temperature"], 5200)

    def test_rapid_nudges_accumulate_without_re_enumerating_controls(self):
        now = [2000.0]
        # Simulate slow gimbal hardware that hasn't moved yet between clicks.
        fixed_pose = {"pan_absolute": 0, "tilt_absolute": 0}
        self.camera.pose = dict(fixed_pose)
        self.camera.position = lambda: dict(fixed_pose)
        with patch("controller.time.monotonic", lambda: now[0]):
            self.controller.snapshot()
            self.camera.calls["controls"] = 0
            r1 = reply(self.controller, {"action": "nudge", "direction": "left", "degrees": 5})
            now[0] += 0.2
            r2 = reply(self.controller, {"action": "nudge", "direction": "left", "degrees": 5})
        self.assertTrue(r1["ok"] and r2["ok"])
        self.assertEqual(self.camera.calls["controls"], 0)
        self.assertEqual(self.camera.writes, [
            ("move", {"pan_absolute": 18000, "tilt_absolute": 0}, False),
            ("move", {"pan_absolute": 36000, "tilt_absolute": 0}, False),
        ])


if __name__ == "__main__":
    unittest.main()
