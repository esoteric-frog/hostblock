#!/usr/bin/env python3
"""Native messaging helper for the hostblock realign extension.

Four commands only: `blocked` (asks hostblock what is blocked now), `open`
(opens a Mac app by name), `apps` (lists those app names) and `icon`.
It cannot change what hostblock blocks.
"""
import base64
import json
import os
import plistlib
import tempfile
import re
import struct
import subprocess
import sys

APP_DIRS = ["/Applications", "/Applications/Utilities", "/System/Applications",
            "/System/Applications/Utilities", os.path.expanduser("~/Applications")]
NAME_RE = re.compile(r"^[A-Za-z0-9 ._-]{1,60}$")


def read_msg(stream):
    raw = stream.read(4)
    if len(raw) < 4:
        return None
    (n,) = struct.unpack("=I", raw)
    if n > 64 * 1024:
        return None
    return json.loads(stream.read(n).decode("utf-8"))


def write_msg(stream, obj):
    data = json.dumps(obj).encode("utf-8")
    stream.write(struct.pack("=I", len(data)))
    stream.write(data)
    stream.flush()


def app_path(name, dirs=APP_DIRS):
    """The .app folder for `name`, directly inside one of `dirs`, or None."""
    if not isinstance(name, str) or not NAME_RE.match(name) or name.startswith("."):
        return None
    for d in dirs:
        path = os.path.join(d, name + ".app")
        if not os.path.isdir(path):
            continue
        real = os.path.realpath(path)
        # A link is trusted only in a root-owned folder (Safari in /Applications
        # links into the system); a link in the user's own folder is refused.
        inside = os.path.dirname(real) == os.path.realpath(d)
        if inside or (os.stat(d).st_uid == 0 and real.endswith(".app") and os.path.islink(path)):
            return path
    return None


def app_names(dirs=APP_DIRS):
    """Every app name `open` would accept, sorted, for the page's app picker."""
    names = set()
    for d in dirs:
        try:
            entries = os.listdir(d)
        except OSError:
            continue
        for e in entries:
            if e.endswith(".app") and app_path(e[:-4], [d]):
                names.add(e[:-4])
    return sorted(names, key=str.lower)


def icon_png(app):
    """The app's own icon as PNG bytes (128 px), or None. `app` is a checked .app path."""
    try:
        with open(os.path.join(app, "Contents", "Info.plist"), "rb") as fh:
            info = plistlib.load(fh)
    except (OSError, ValueError, plistlib.InvalidFileException):
        return None
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "icon.png")
        name = info.get("CFBundleIconFile") if isinstance(info, dict) else None
        if isinstance(name, str) and name and "/" not in name:
            icns = os.path.join(app, "Contents", "Resources", name if name.endswith(".icns") else name + ".icns")
            if os.path.isfile(icns):
                subprocess.run(["/usr/bin/sips", "-s", "format", "png", "-Z", "128", icns, "--out", out],
                               capture_output=True, timeout=10)
        if not os.path.isfile(out):
            # Apps that keep their icon in an asset catalog: ask Quick Look for it.
            subprocess.run(["/usr/bin/qlmanage", "-t", "-s", "128", "-o", tmp, app], capture_output=True, timeout=15)
            ql = os.path.join(tmp, os.path.basename(app) + ".png")
            if os.path.isfile(ql):
                out = ql
        if not os.path.isfile(out):
            return None
        with open(out, "rb") as fh:
            data = fh.read()
    return data if data.startswith(b"\x89PNG") and len(data) < 200 * 1024 else None


def handle(msg):
    cmd = msg.get("cmd") if isinstance(msg, dict) else None
    if cmd == "blocked":
        cli = os.environ.get("HOSTBLOCK_CLI", "/usr/local/bin/hostblock")
        try:
            out = subprocess.run([cli, "blocked", "--json"], capture_output=True, text=True, timeout=10)
            return json.loads(out.stdout) if out.returncode == 0 else {"ok": False, "error": out.stderr.strip()}
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            return {"ok": False, "error": str(exc)}
    if cmd == "open":
        path = app_path(msg.get("app"))
        if not path:
            return {"ok": False, "error": "That app is not in Applications."}
        try:
            subprocess.run(["/usr/bin/open", path], timeout=10, check=True)
            return {"ok": True}
        except (OSError, subprocess.SubprocessError) as exc:
            return {"ok": False, "error": str(exc)}
    if cmd == "apps":
        return {"ok": True, "apps": app_names()}
    if cmd == "icon":
        path = app_path(msg.get("app"))
        png = icon_png(path) if path else None
        if not png:
            return {"ok": False, "error": "No icon for that app."}
        return {"ok": True, "png": base64.b64encode(png).decode("ascii")}
    return {"ok": False, "error": "unknown command"}


def main():
    msg = read_msg(sys.stdin.buffer)
    if msg is not None:
        write_msg(sys.stdout.buffer, handle(msg))


if __name__ == "__main__":
    main()
