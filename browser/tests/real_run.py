"""Real run: the realign extension in a throwaway, headless Helium profile.

Never touches the real Helium profile or the real hostblock: a fake helper
answers `blocked`. Run: python3 browser/tests/real_run.py
"""
import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request
import functools
import http.server
import threading
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
EXT_DIR = REPO / "browser" / "extension"
EXT_ID = (EXT_DIR / "EXTENSION_ID").read_text().strip()
HELIUM = "/Applications/Helium.app/Contents/MacOS/Helium"
PORT = 9334
HOST_NAME = "io.github.esoteric_frog.hostblock"
PAGE = f"chrome-extension://{EXT_ID}/realign.html"

FAKE_HOST = r'''#!/usr/bin/env python3
import json, struct, sys, os
state = os.path.join(os.path.dirname(os.path.abspath(__file__)), "answer.json")
raw = sys.stdin.buffer.read(4)
if len(raw) == 4:
    msg = json.loads(sys.stdin.buffer.read(struct.unpack("=I", raw)[0]))
    out = json.load(open(state)) if msg.get("cmd") == "blocked" else {"ok": True}
    data = json.dumps(out).encode()
    sys.stdout.buffer.write(struct.pack("=I", len(data)) + data)
    sys.stdout.buffer.flush()
'''


class WS:
    """Tiny text-only websocket client (enough for CDP)."""

    def __init__(self, url):
        host, path = url[len("ws://"):].split("/", 1)
        h, p = host.split(":")
        self.s = socket.create_connection((h, int(p)))
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall(f"GET /{path} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                       f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.s.recv(1)
        self.n = 0

    def _recv_exact(self, n):
        b = b""
        while len(b) < n:
            b += self.s.recv(n - len(b))
        return b

    def call(self, method, **params):
        self.n += 1
        data = json.dumps({"id": self.n, "method": method, "params": params}).encode()
        mask = os.urandom(4)
        head = bytes([0x81]) + (bytes([0x80 | len(data)]) if len(data) < 126 else bytes([0x80 | 126]) + struct.pack(">H", len(data)))
        self.s.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))
        while True:
            _b0, b1 = self._recv_exact(2)
            ln = b1 & 0x7F
            if ln == 126:
                ln = struct.unpack(">H", self._recv_exact(2))[0]
            elif ln == 127:
                ln = struct.unpack(">Q", self._recv_exact(8))[0]
            msg = json.loads(self._recv_exact(ln))
            if msg.get("id") == self.n:
                return msg


def js(ws, expr):
    r = ws.call("Runtime.evaluate", expression=expr, awaitPromise=True, returnByValue=True)
    if "exceptionDetails" in r.get("result", {}):
        raise RuntimeError(r["result"]["exceptionDetails"])
    return r["result"]["result"].get("value")


def targets():
    return json.load(urllib.request.urlopen(f"http://localhost:{PORT}/json/list"))


def wait_for(pred, what, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        for t in targets():
            if pred(t):
                return t
        time.sleep(0.3)
    sys.exit(f"FAIL: {what} (targets: {[t['url'] for t in targets()]})")


def open_tab(url):
    req = urllib.request.Request(f"http://localhost:{PORT}/json/new?{url}", method="PUT")
    return json.load(urllib.request.urlopen(req))["id"]


def main():
    tmp = Path(tempfile.mkdtemp(prefix="hb-helium-"))
    hosts = tmp / "profile" / "NativeMessagingHosts"
    hosts.mkdir(parents=True)
    fake = tmp / "fake_host.py"
    fake.write_text(FAKE_HOST)
    fake.chmod(0o755)
    answer = tmp / "answer.json"
    until = "2026-11-30T17:00"
    answer.write_text(json.dumps({"ok": True, "names": ["blocked.test", "www.blocked.test"],
                                  "until": {"blocked.test": until, "www.blocked.test": until}}))
    (hosts / f"{HOST_NAME}.json").write_text(json.dumps({
        "name": HOST_NAME, "description": "fake", "path": str(fake), "type": "stdio",
        "allowed_origins": [f"chrome-extension://{EXT_ID}/"]}))

    proc = subprocess.Popen([HELIUM, f"--user-data-dir={tmp / 'profile'}", f"--remote-debugging-port={PORT}",
                             "--headless=new", "--no-first-run", "--no-default-browser-check",
                             f"--load-extension={EXT_DIR}", "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                targets()
                break
            except OSError:
                time.sleep(0.2)
        sw = wait_for(lambda t: t["type"] == "service_worker" and t["url"].startswith(f"chrome-extension://{EXT_ID}/"),
                      "extension service worker did not start")
        w = WS(sw["webSocketDebuggerUrl"])
        # The worker target shows up before its module has run; wait for it.
        for _ in range(50):
            if js(w, "typeof self.hbRefresh") == "function":
                break
            time.sleep(0.1)
        else:
            sys.exit("FAIL: background script never finished loading")
        js(w, "self.hbRefresh()")
        rules = js(w, "chrome.declarativeNetRequest.getDynamicRules().then(r => r.length)")
        assert rules == 1, f"expected 1 rule, got {rules}"

        open_tab("https://blocked.test/x")
        page = wait_for(lambda t: t["type"] == "page" and t["url"].startswith(PAGE), "blocked.test was not redirected")
        assert page["url"] == f"{PAGE}?from=blocked.test", page["url"]
        p = WS(page["webSocketDebuggerUrl"])
        time.sleep(0.5)
        head = js(p, "document.getElementById('blocked-name').textContent")
        opens = js(p, "document.getElementById('opens-at').textContent")
        assert head == "blocked.test is blocked", head
        assert "17:00" in opens, opens
        tiles = js(p, "document.querySelectorAll('#grid .tile').length")
        assert tiles == 3, f"starter layout should show 3 tiles, got {tiles}"
        print("PASS: redirect, heading, opens-at, starter tiles")

        open_tab("https://www.blocked.test/y")
        www = wait_for(lambda t: t["type"] == "page" and t["url"] == f"{PAGE}?from=www.blocked.test",
                       "www.blocked.test was not redirected with its own host")
        assert www

        site = tmp / "site"
        site.mkdir()
        (site / "index.html").write_text(f'<iframe src="{PAGE}?from=evil.example"></iframe>')
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(site))
        httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        open_tab(f"http://127.0.0.1:{httpd.server_address[1]}/index.html")
        frame = wait_for(lambda t: t["type"] == "iframe" and "evil.example" in t["url"], "frame target not found")
        f = WS(frame["webSocketDebuggerUrl"])
        time.sleep(0.5)
        shown = js(f, "document.body ? document.body.innerText.trim() : ''")
        assert shown == "", f"framed page still renders: {shown[:60]!r}"
        print("PASS: www host passed through, page refuses to run in a frame")

        answer.write_text(json.dumps({"ok": True, "names": [], "until": {}}))
        js(w, "self.hbRefresh()")
        left = js(w, "chrome.declarativeNetRequest.getDynamicRules().then(r => r.length)")
        assert left == 0, f"rules left after unblock: {left}"
        tab = open_tab("https://blocked.test/again")
        time.sleep(2)
        now = next(t for t in targets() if t["id"] == tab)
        assert not now["url"].startswith(PAGE), now["url"]
        print("PASS: unblock drops the rule")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
