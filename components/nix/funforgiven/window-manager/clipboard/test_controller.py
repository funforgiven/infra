"""Unit tests for the clipboard history controller."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import controller


class ClipboardControllerTests(unittest.TestCase):
    def test_sensitive_mime_detection(self) -> None:
        self.assertTrue(controller.is_sensitive_mime_list(["text/plain", "x-kde-passwordManagerHint"]))
        self.assertTrue(controller.is_sensitive_mime_list(["application/x-1password-item"]))
        self.assertTrue(controller.is_sensitive_mime_list(["text/plain", "org.freedesktop.secret"]))
        self.assertFalse(controller.is_sensitive_mime_list(["text/plain;charset=utf-8", "UTF8_STRING"]))
        self.assertFalse(controller.is_sensitive_mime_list(["image/png"]))

    def test_sensitive_app_id_detection(self) -> None:
        self.assertTrue(controller.is_sensitive_app_id("1Password"))
        self.assertTrue(controller.is_sensitive_app_id("onepassword"))
        self.assertFalse(controller.is_sensitive_app_id("org.kde.dolphin"))
        self.assertFalse(controller.is_sensitive_app_id(None))

    def test_parse_cliphist_text_and_image_lines(self) -> None:
        text_item = controller.parse_cliphist_line("42\thello world\tmore")
        self.assertIsNotNone(text_item)
        assert text_item is not None
        self.assertEqual(text_item["id"], "42")
        self.assertEqual(text_item["preview"], "hello world\tmore")
        self.assertFalse(text_item["isImage"])

        image_item = controller.parse_cliphist_line(
            "99\t[[ binary data 142 KiB png 1920x1080 ]]"
        )
        self.assertIsNotNone(image_item)
        assert image_item is not None
        self.assertEqual(image_item["id"], "99")
        self.assertTrue(image_item["isImage"])
        self.assertEqual(image_item["format"], "PNG")
        self.assertEqual(image_item["sizeLabel"], "142 KiB")
        self.assertEqual(image_item["dimensions"], "1920x1080")

        self.assertIsNone(controller.parse_cliphist_line("malformed-without-tab"))

    def test_detect_image_mime(self) -> None:
        self.assertEqual(controller.detect_image_mime(b"\x89PNG\r\n\x1a\nrest"), "image/png")
        self.assertEqual(controller.detect_image_mime(b"\xff\xd8\xff\xe0rest"), "image/jpeg")
        self.assertEqual(controller.detect_image_mime(b"GIF89arest"), "image/gif")
        self.assertEqual(controller.detect_image_mime(b"RIFF1234WEBPrest"), "image/webp")
        self.assertIsNone(controller.detect_image_mime(b"plain text"))

    def test_should_skip_when_clipboard_state_is_sensitive(self) -> None:
        with mock.patch.dict(os.environ, {"CLIPBOARD_STATE": "sensitive"}, clear=False):
            self.assertTrue(controller.should_skip_clipboard_capture())

    def test_prune_thumbnails_removes_stale_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "cliphist" / "db"
            thumbs = controller.thumbs_dir(db_path)
            controller.ensure_private_dir(thumbs)
            keep = thumbs / "10.png"
            stale = thumbs / "11.png"
            keep.write_bytes(b"keep")
            stale.write_bytes(b"stale")

            controller.prune_thumbnails(db_path, {"10"})

            self.assertTrue(keep.exists())
            self.assertFalse(stale.exists())


if __name__ == "__main__":
    unittest.main()
