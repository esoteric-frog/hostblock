#!/usr/bin/env python3
"""Native messaging helper for the hostblock realign extension.

Two commands only: `blocked` (asks hostblock what is blocked now) and `open`
(opens a Mac app by name). It cannot change what hostblock blocks.
"""
import json
import os
import re
import struct
import subprocess
import sys

APP_DIRS = ["/Applications", "/System/Applications", os.path.expanduser("~/Applications")]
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
        if os.path.isdir(path) and os.path.dirname(os.path.realpath(path)) == os.path.realpath(d):
            return path
    return None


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
    return {"ok": False, "error": "unknown command"}


def main():
    msg = read_msg(sys.stdin.buffer)
    if msg is not None:
        write_msg(sys.stdout.buffer, handle(msg))


if __name__ == "__main__":
    main()
