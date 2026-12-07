#!/usr/bin/env python3
"""Clipboard history controller backed by cliphist and wl-clipboard."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

SENSITIVE_MIME_PATTERNS = (
    "x-kde-passwordmanagerhint",
    "1password",
    "onepassword",
    "password",
    "concealed",
    "secret",
    "bitwarden",
    "keepass",
)
SENSITIVE_APP_IDS = ("1password", "onepassword")
IMAGE_FORMATS = frozenset({"png", "jpg", "jpeg", "webp", "gif", "bmp", "tiff", "avif", "heif"})
BINARY_PREVIEW_RE = re.compile(
    r"^\[\[\s*binary data\s+([^\s]+\s+[A-Za-z]+)\s+([A-Za-z0-9]+)\s+(\d+x\d+)\s*\]\]$"
)
MAX_ITEMS = 100


def cliphist_bin() -> str:
    return os.environ.get("CLIPHIST_BIN", "cliphist")


def wl_copy_bin() -> str:
    return os.environ.get("WL_COPY_BIN", "wl-copy")


def wl_paste_bin() -> str:
    return os.environ.get("WL_PASTE_BIN", "wl-paste")


def niri_bin() -> str:
    return os.environ.get("NIRI_BIN", "niri")


def runtime_db_path() -> Path:
    explicit = os.environ.get("CLIPHIST_DB_PATH")
    if explicit:
        return Path(explicit)
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    return Path(runtime_dir) / "cliphist" / "db"


def thumbs_dir(db_path: Path) -> Path:
    return db_path.parent / "thumbs"


def ensure_private_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    os.chmod(path, 0o700)


def is_sensitive_mime_list(mime_types: list[str]) -> bool:
    for mime_type in mime_types:
        lowered = mime_type.strip().lower()
        if any(pattern in lowered for pattern in SENSITIVE_MIME_PATTERNS):
            return True
    return False


def is_sensitive_app_id(app_id: str | None) -> bool:
    if not app_id:
        return False
    lowered = app_id.strip().lower()
    return any(token in lowered for token in SENSITIVE_APP_IDS)


def should_skip_clipboard_capture() -> bool:
    state = os.environ.get("CLIPBOARD_STATE", "data").strip().lower()
    if state and state != "data":
        return True

    try:
        listed = subprocess.run(
            [wl_paste_bin(), "--list-types"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        if listed.returncode == 0 and is_sensitive_mime_list(listed.stdout.splitlines()):
            return True
    except (OSError, subprocess.SubprocessError):
        pass

    if os.environ.get("NIRI_SOCKET"):
        try:
            focused = subprocess.run(
                [niri_bin(), "msg", "--json", "focused-window"],
                capture_output=True,
                text=True,
                timeout=1,
                check=False,
            )
            if focused.returncode == 0 and focused.stdout.strip():
                payload = json.loads(focused.stdout)
                if isinstance(payload, dict) and is_sensitive_app_id(payload.get("app_id")):
                    return True
        except (OSError, subprocess.SubprocessError, ValueError):
            pass

    return False


def detect_image_mime(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"BM"):
        return "image/bmp"
    return None


def parse_cliphist_line(raw_line: str) -> dict[str, object] | None:
    if "\t" not in raw_line:
        return None
    entry_id, preview = raw_line.split("\t", 1)
    entry_id = entry_id.strip()
    if not entry_id:
        return None

    trimmed = preview.strip()
    match = BINARY_PREVIEW_RE.match(trimmed)
    if match:
        size_label, fmt, dimensions = match.groups()
        normalized_fmt = fmt.lower()
        is_image = normalized_fmt in IMAGE_FORMATS
        return {
            "id": entry_id,
            "preview": trimmed,
            "isImage": is_image,
            "format": normalized_fmt.upper() if is_image else "",
            "sizeLabel": size_label,
            "dimensions": dimensions,
            "thumbnailPath": "",
        }

    return {
        "id": entry_id,
        "preview": preview,
        "isImage": False,
        "format": "",
        "sizeLabel": "",
        "dimensions": "",
        "thumbnailPath": "",
    }


def cliphist_base_args(db_path: Path) -> list[str]:
    return [cliphist_bin(), "-db-path", str(db_path)]


def read_raw_lines(db_path: Path) -> list[str]:
    if not db_path.exists():
        return []
    result = subprocess.run(
        [*cliphist_base_args(db_path), "list"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return [line for line in result.stdout.splitlines() if line]


def ensure_thumbnail(db_path: Path, entry_id: str, fmt: str) -> str:
    directory = thumbs_dir(db_path)
    ensure_private_dir(directory)
    extension = fmt.lower() or "png"
    target = directory / f"{entry_id}.{extension}"
    if target.exists():
        return str(target)

    decoded = subprocess.run(
        [*cliphist_base_args(db_path), "decode", entry_id],
        capture_output=True,
        check=True,
    )
    if not decoded.stdout:
        return ""

    tmp_path = directory / f".{entry_id}.{os.getpid()}.tmp"
    with open(tmp_path, "wb") as handle:
        handle.write(decoded.stdout)
    os.chmod(tmp_path, 0o600)
    tmp_path.replace(target)
    return str(target)


def prune_thumbnails(db_path: Path, active_image_ids: set[str]) -> None:
    directory = thumbs_dir(db_path)
    if not directory.is_dir():
        return
    for entry in directory.iterdir():
        if not entry.is_file():
            continue
        if entry.stem not in active_image_ids:
            try:
                entry.unlink()
            except OSError:
                pass


def build_list_payload(db_path: Path) -> dict[str, object]:
    items: list[dict[str, object]] = []
    active_image_ids: set[str] = set()

    for raw_line in read_raw_lines(db_path):
        parsed = parse_cliphist_line(raw_line)
        if parsed is None:
            continue
        if parsed["isImage"]:
            entry_id = str(parsed["id"])
            active_image_ids.add(entry_id)
            try:
                parsed["thumbnailPath"] = ensure_thumbnail(
                    db_path, entry_id, str(parsed["format"])
                )
            except (OSError, subprocess.SubprocessError):
                parsed["thumbnailPath"] = ""
        items.append(parsed)

    prune_thumbnails(db_path, active_image_ids)
    return {"ok": True, "items": items, "error": ""}


def cmd_store(db_path: Path) -> int:
    if should_skip_clipboard_capture():
        return 0

    data = sys.stdin.buffer.read()
    if not data:
        return 0
    if detect_image_mime(data) is None and not data.strip():
        return 0

    ensure_private_dir(db_path.parent)
    subprocess.run(
        [*cliphist_base_args(db_path), "-max-items", str(MAX_ITEMS), "store"],
        input=data,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )
    return 0


def cmd_list(db_path: Path) -> int:
    print(json.dumps(build_list_payload(db_path)))
    return 0


def cmd_select(db_path: Path, entry_id: str) -> int:
    decoded = subprocess.run(
        [*cliphist_base_args(db_path), "decode", entry_id],
        capture_output=True,
        check=True,
    )
    command = [wl_copy_bin()]
    mime_type = detect_image_mime(decoded.stdout)
    if mime_type is not None:
        command.extend(["--type", mime_type])

    # Detach stdio from wl-copy so its background selection daemon does not keep
    # pipes open in the caller (Quickshell Process).
    subprocess.run(
        command,
        input=decoded.stdout,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        check=True,
    )
    print(json.dumps({"ok": True, "selectedId": entry_id, "error": ""}))
    return 0


def cmd_delete(db_path: Path, entry_id: str) -> int:
    raw_lines = read_raw_lines(db_path)
    matching = next((line for line in raw_lines if line.startswith(f"{entry_id}\t")), None)
    if matching is not None:
        subprocess.run(
            [*cliphist_base_args(db_path), "delete"],
            input=f"{matching}\n".encode("utf-8"),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
        )
    print(json.dumps(build_list_payload(db_path)))
    return 0


def cmd_wipe(db_path: Path) -> int:
    if db_path.exists():
        subprocess.run(
            [*cliphist_base_args(db_path), "wipe"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
        )
    prune_thumbnails(db_path, set())
    print(json.dumps({"ok": True, "items": [], "error": ""}))
    return 0


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("usage: controller.py <store|list|select|delete|wipe> [id]", file=sys.stderr)
        return 2

    action = argv[1]
    db_path = runtime_db_path()
    try:
        if action == "store":
            return cmd_store(db_path)
        if action == "list":
            return cmd_list(db_path)
        if action == "select" and len(argv) == 3:
            return cmd_select(db_path, argv[2])
        if action == "delete" and len(argv) == 3:
            return cmd_delete(db_path, argv[2])
        if action == "wipe":
            return cmd_wipe(db_path)
        print(f"invalid action or arguments: {argv[1:]}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001
        if action == "store":
            print(str(exc), file=sys.stderr)
            return 1
        print(json.dumps({"ok": False, "items": [], "error": str(exc)}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
