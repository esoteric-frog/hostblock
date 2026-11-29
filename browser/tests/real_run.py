"""Real run: the realign extension in a throwaway, headless Helium profile.

Never touches the real Helium profile or the real hostblock: a fake helper
answers `blocked`. Run: python3 browser/tests/real_run.py
"""
import base64
import zlib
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
    out = (json.load(open(state)) if msg.get("cmd") == "blocked"
           else {"ok": True, "apps": ["Calendar", "Notes"]} if msg.get("cmd") == "apps" else {"ok": True})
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


def decode_png(data):
    """8-bit RGB/RGBA, non-interlaced PNG (what Chromium screenshots are) -> (w, h, rows of (r,g,b))."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, idat, w = 8, b"", 0
    while pos < len(data):
        n = struct.unpack(">I", data[pos:pos + 4])[0]
        kind, body = data[pos + 4:pos + 8], data[pos + 8:pos + 8 + n]
        if kind == b"IHDR":
            w, h, depth, ctype = struct.unpack(">IIBB", body[:10])
            assert depth == 8 and ctype in (2, 6), (depth, ctype)
            bpp = 4 if ctype == 6 else 3
        elif kind == b"IDAT":
            idat += body
        pos += 12 + n
    raw, stride, rows, prev = zlib.decompress(idat), w * bpp, [], bytearray(w * bpp)
    for y in range(h):
        f, line = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b, c = prev[i], prev[i - bpp] if i >= bpp else 0
            if f == 1: line[i] = (line[i] + a) & 255
            elif f == 2: line[i] = (line[i] + b) & 255
            elif f == 3: line[i] = (line[i] + (a + b) // 2) & 255
            elif f == 4:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        rows.append([tuple(line[x * bpp:x * bpp + 3]) for x in range(w)])
        prev = line
    return w, h, rows


def lum(rgb):
    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


INK = (17, 19, 21)


def worst_contrast(page):
    """Hide the words, read the pixels behind each one, return the lowest contrast found."""
    page.call("Emulation.setDeviceMetricsOverride", width=1280, height=900, deviceScaleFactor=1, mobile=False)
    time.sleep(1.5)                                  # tiles settle, glass maps are drawn
    boxes = js(page, """(() => {
      const out = [];
      for (const sel of ["#blocked-name", ".tile h2", "#opens-at", ".tile-sub", ".tile-kind", ".tile-text"])
        for (const el of document.querySelectorAll(sel)) {
          const r = el.getBoundingClientRect();
          const m = getComputedStyle(el).color.match(/[\\d.]+/g).map(Number);   // the word's real colour
          if (r.width && r.height) out.push([sel, m.length > 3 ? m[3] : 1, r.x, r.y, r.width, r.height]);
        }
      const st = document.createElement("style");
      st.textContent = "*{color:transparent !important} img,svg{visibility:hidden !important}";
      document.head.append(st);
      return out;
    })()""")
    assert boxes, "no text boxes found"
    time.sleep(0.3)
    shot = base64.b64decode(page.call("Page.captureScreenshot", format="png")["result"]["data"])
    w, h, rows = decode_png(shot)
    worst = (99, "")
    for sel, alpha, x, y, bw, bh in boxes:
        px = [rows[j][i] for j in range(max(0, int(y)), min(h, int(y + bh))) for i in range(max(0, int(x)), min(w, int(x + bw)))]
        px.sort(key=lum)
        bg = px[len(px) // 20]                       # 5th percentile: the darkest the glass gets under the word
        text = tuple(alpha * INK[c] + (1 - alpha) * bg[c] for c in range(3))
        hi, lo = sorted((lum(bg), lum(text)), reverse=True)
        ratio = (hi + 0.05) / (lo + 0.05)
        if ratio < worst[0]:
            worst = (ratio, sel)
    return worst


def wait_stable(page, timeout=15):
    """The redirected page reloads a few times in its first seconds; wait until one copy lasts 1.5 s."""
    end = time.time() + timeout
    while time.time() < end:
        js(page, "window.__hbMark = 1")
        time.sleep(1.5)
        if js(page, "window.__hbMark === 1 && !!document.querySelector('#grid .tile')"):
            return
    sys.exit("FAIL: the page never settled")


def bend_draws(page):
    """True when the liquid glass bend changes real pixels at the pane's edge (proof the filter is drawn)."""
    # Stripes behind the glass: the bend only shows where something crosses the edge at an angle.
    js(page, "(() => { const st = document.createElement('style'); st.id = 'stripes'; st.textContent = 'body::after{opacity:1;background-image:repeating-linear-gradient(45deg,#000 0 3px,#fff 3px 9px);background-size:auto}'; document.head.append(st); })()")
    time.sleep(0.3)
    box = js(page, "(() => { const r = document.querySelector('.intro').getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; })()")
    clip = {"x": box[0] - 2, "y": box[1] + box[3] - 14, "width": box[2] + 4, "height": 18, "scale": 1}
    def grab():
        return base64.b64decode(page.call("Page.captureScreenshot", format="png", clip=clip)["result"]["data"])
    # Studio Frost blurs 24 px, which smooths the stripes before the bend moves them: measure without the frost.
    js(page, "(() => { const el = document.querySelector('.intro'); el.dataset.f = el.style.backdropFilter; el.style.backdropFilter = el.style.backdropFilter.replace(/blur\\([^)]*\\)/, 'blur(0px)'); })()")
    time.sleep(0.3)
    with_bend = grab()
    js(page, "(() => { const el = document.querySelector('.intro'); el.style.backdropFilter = el.style.backdropFilter.replace(/url\\([^)]*\\)/, ''); })()")
    time.sleep(0.3)
    without = grab()
    js(page, "(() => { const el = document.querySelector('.intro'); el.style.backdropFilter = el.dataset.f; document.getElementById('stripes').remove(); })()")
    a, b = decode_png(with_bend)[2], decode_png(without)[2]
    changed = sum(1 for ra, rb in zip(a, b) for pa, pb in zip(ra, rb) if max(abs(x - y) for x, y in zip(pa, pb)) > 6)
    return changed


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
        wait_stable(p)
        head = js(p, "document.getElementById('blocked-name').textContent")
        opens = js(p, "document.getElementById('opens-at').textContent")
        assert head == "blocked.test is blocked", head
        assert "17:00" in opens, opens
        tiles = js(p, "document.querySelectorAll('#grid .tile').length")
        assert tiles == 3, f"starter layout should show 3 tiles, got {tiles}"
        print("PASS: redirect, heading, opens-at, starter tiles")
        moved = bend_draws(p)
        assert moved > 50, f"liquid glass bend is not drawn ({moved} pixels changed)"
        print(f"PASS: the glass bend is drawn ({moved} pixels bend at the pane edge)")
        ratio, where = worst_contrast(p)
        assert ratio >= 4.5, f"text on glass too faint: {ratio:.2f}:1 at {where}"
        print(f"PASS: text on the glass is readable (worst {ratio:.2f}:1 at {where})")

        until = json.loads(answer.read_text())["until"]
        answer.write_text(json.dumps({"ok": True, "names": ["blocked.test", "www.blocked.test", "en.wikipedia.org"],
                                      "until": until}))
        js(w, "self.hbRefresh()")
        for _ in range(30):
            if js(p, "document.querySelectorAll('#grid .tile.is-blocked').length") == 1:
                break
            time.sleep(0.1)
        else:
            sys.exit("FAIL: an open page did not mark a newly blocked tile")
        print("PASS: an open page marks a tile whose site became blocked")

        js(p, "document.getElementById('edit-toggle').click()")
        js(p, """(() => { const h = document.querySelector('.note-title'); h.value = 'Breathe';
                 h.dispatchEvent(new Event('change')); document.querySelector('.note-input').focus(); })()""")
        time.sleep(0.5)
        focus = js(p, "document.activeElement && document.activeElement.className")
        kept = js(p, "document.querySelector('.note-title').value")
        assert focus == "note-input" and kept == "Breathe", (focus, kept)
        print("PASS: editing a note keeps the cursor in the next field")

        # Pick the app from a list: on the add form, and on an app tile in edit mode.
        js(p, "document.getElementById('add-tile').click()")
        js(p, "(() => { const f = document.getElementById('tile-form'); f.elements.kind.value = 'app'; f.elements.kind.dispatchEvent(new Event('change')); })()")
        for _ in range(30):
            opts = js(p, "[...document.querySelectorAll('#tile-form select[name=app] option')].map(o => o.value).filter(Boolean).join(',')")
            if opts:
                break
            time.sleep(0.1)
        assert opts == "Calendar,Notes", f"add form app list: {opts!r}"
        js(p, "(() => { const f = document.getElementById('tile-form'); f.elements.app.value = 'Calendar'; f.elements.app.dispatchEvent(new Event('change')); f.requestSubmit(); })()")
        time.sleep(0.5)
        added = js(p, "chrome.storage.local.get('layout').then(s => JSON.stringify(s.layout.tiles.at(-1)))")
        assert '"app":"Calendar"' in added and '"title":"Calendar"' in added, added
        js(p, "(() => { const s = document.querySelector('.tile[data-kind=app] select.app-pick'); s.value = 'Calendar'; s.dispatchEvent(new Event('change')); })()")
        time.sleep(0.5)
        first = js(p, "chrome.storage.local.get('layout').then(s => s.layout.tiles.find(t => t.kind === 'app').app)")
        assert first == "Calendar", f"app tile was not switched: {first!r}"
        print("PASS: an app is picked from a list, on the add form and on an app tile")

        open_tab("https://www.blocked.test/y")
        www = wait_for(lambda t: t["type"] == "page" and t["url"] == f"{PAGE}?from=blocked.test",
                       "www.blocked.test was not redirected to the blocked name's page")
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
        print("PASS: www goes to the page for the blocked name, page refuses to run in a frame")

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
