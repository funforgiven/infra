"""Resolve Wine window icons and install the artwork for their launcher shortcuts."""

import base64
import io
import json
import os
import sys
import tempfile
from contextlib import closing
from pathlib import Path, PureWindowsPath

from icoextract import IconExtractor, IconExtractorError
from pefile import PEFormatError
from PIL import Image
from Xlib import Xatom, display, error


def executable_for_pid(pid):
    proc = Path("/proc") / str(pid)
    try:
        args = (proc / "cmdline").read_bytes().split(b"\0")
        program = os.fsdecode(args[0])
        loaders = {"wine", "wine64", "wine-preloader", "wine64-preloader"}
        if Path(program).name in loaders and len(args) > 1:
            program = os.fsdecode(args[1])
        path = PureWindowsPath(program)
        if path.suffix.lower() != ".exe":
            return None
        if program.startswith("/"):
            return Path(program).resolve(strict=True)
        if path.drive and path.root:
            env = (proc / "environ").read_bytes().split(b"\0")
            prefix = next(
                (os.fsdecode(v.removeprefix(b"WINEPREFIX=")) for v in env if v.startswith(b"WINEPREFIX=")),
                Path.home() / ".wine",
            )
            directory = Path(prefix) / "dosdevices" / path.drive.lower()
        else:
            directory = proc / "cwd"
        parts = path.parts[1:] if path.anchor else path.parts
        for part in parts:
            candidate = directory / part
            if not candidate.exists():
                candidate = next(p for p in directory.iterdir() if p.name.casefold() == part.casefold())
            directory = candidate
        return directory.resolve(strict=True)
    except (OSError, StopIteration):
        return None


def x11_pid(app_id, title):
    # Niri may report xwayland-satellite's PID. Wine sets the Unix PID on its X window.
    with closing(display.Display()) as connection:
        root = connection.screen().root
        clients = root.get_full_property(connection.intern_atom("_NET_CLIENT_LIST"), Xatom.WINDOW)
        # xwayland-satellite can expose the top-level windows directly under the
        # root without publishing the EWMH client list.
        windows = (
            [connection.create_resource_object("window", xid) for xid in clients.value]
            if clients and len(clients.value)
            else root.query_tree().children
        )
        pid_atom = connection.intern_atom("_NET_WM_PID")
        name_atom = connection.intern_atom("_NET_WM_NAME")
        utf8 = connection.intern_atom("UTF8_STRING")
        class_matches, title_matches = set(), set()
        for window in windows:
            try:
                if app_id.casefold() not in [s.casefold() for s in window.get_wm_class() or ()]:
                    continue
                prop = window.get_full_property(pid_atom, Xatom.CARDINAL)
                if prop is None or len(prop.value) != 1:
                    continue
                pid = prop.value[0]
                class_matches.add(pid)
                if title == (window.get_full_text_property(name_atom, utf8) or window.get_wm_name()):
                    title_matches.add(pid)
            except error.BadWindow:
                continue
        matches = title_matches or class_matches
        return matches.pop() if len(matches) == 1 else None


def embedded_png(exe):
    try:
        with Image.open(IconExtractor(str(exe)).get_icon()) as icon:
            icon.thumbnail((128, 128), Image.Resampling.LANCZOS)
            png = io.BytesIO()
            icon.save(png, "PNG")
            return png.getvalue()
    except (IconExtractorError, PEFormatError, OSError, ValueError):
        return None


def install_launcher_icons(sources, directory):
    directory.mkdir(parents=True, exist_ok=True)
    for desktop_id, candidates in sources.items():
        target = directory / (desktop_id + ".png")
        for exe in map(Path, candidates):
            png = embedded_png(exe) if exe.is_file() else None
            if not png:
                continue
            if not target.is_file() or target.read_bytes() != png:
                with tempfile.TemporaryDirectory(dir=directory) as staging:
                    tmp = Path(staging) / target.name
                    tmp.write_bytes(png)
                    tmp.replace(target)
            break


def window_icon(pid, app_id, title):
    exe = executable_for_pid(pid)
    if exe is None and os.environ.get("DISPLAY"):
        try:
            client_pid = x11_pid(app_id, title)
            if client_pid:
                exe = executable_for_pid(client_pid)
        except (error.DisplayError, OSError):
            pass
    if exe is None or not exe.is_file():
        return {}

    result = {"executable": str(exe)}
    png = embedded_png(exe)
    if png:
        result["icon"] = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
    return result


if __name__ == "__main__":
    if sys.argv[1] == "--install-launcher-icons":
        install_launcher_icons(json.loads(Path(sys.argv[2]).read_text()), Path(sys.argv[3]))
    else:
        print(json.dumps(window_icon(int(sys.argv[1]), sys.argv[2], sys.argv[3])))
