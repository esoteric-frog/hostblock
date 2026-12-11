"""Unit checks for the list download helpers in the CLI.

Run: python3 -m unittest tests/test_listsync.py
"""
import importlib.machinery
import importlib.util
import json
import os
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_loader = importlib.machinery.SourceFileLoader(
    "hostblock_cli", os.path.join(_HERE, "..", "cli", "hostblock"))
cli = importlib.util.module_from_spec(importlib.util.spec_from_loader("hostblock_cli", _loader))
_loader.exec_module(cli)


class ParseList(unittest.TestCase):
    def test_keeps_only_sink_rows(self):
        text = "\n".join([
            "# Title: a test list",
            "",
            "0.0.0.0 0.0.0.0",
            "0.0.0.0 Beta.Example",
            "0.0.0.0 alpha.example # a note",
            "0.0.0.0 alpha.example",
            "127.0.0.1 gamma.example",
            "1.2.3.4 other.example",
            "0.0.0.0 two fields.example",
            "0.0.0.0 " + "x" * 300 + ".example",
            "<html>not a list</html>",
        ])
        self.assertEqual(cli.parse_list(text),
                         ["0.0.0.0", "alpha.example", "beta.example", "gamma.example"])

    def test_empty_text_gives_no_names(self):
        self.assertEqual(cli.parse_list(""), [])


class Chunks(unittest.TestCase):
    def test_every_request_fits_the_daemon_limit_and_no_name_is_lost(self):
        names = ["%06d" % i + "a" * 243 + ".com" for i in range(10000)]
        self.assertEqual(len(names[0]), 253)
        parts = list(cli.chunks(names))
        self.assertGreater(len(parts), 1)
        self.assertEqual([n for part in parts for n in part], names)
        for part in parts:
            self.assertLess(len(json.dumps({"cmd": "autoadd", "domains": part})), 1 << 20)

    def test_no_names_gives_no_requests(self):
        self.assertEqual(list(cli.chunks([])), [])


class Request(unittest.TestCase):
    def test_reply_is_read_when_the_daemon_closes_first(self):
        import shutil
        import socket
        import tempfile
        import threading
        import time

        folder = tempfile.mkdtemp(dir="/tmp")
        self.addCleanup(shutil.rmtree, folder)
        path = os.path.join(folder, "sock")
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(path)
        server.listen(1)
        closed = threading.Event()

        def answer_and_close():
            conn, _ = server.accept()
            data = b""
            while b"\n" not in data:
                data += conn.recv(65536)
            conn.sendall(b'{"ok": true}\n')
            conn.close()
            closed.set()

        threading.Thread(target=answer_and_close, daemon=True).start()

        class SlowSocket(socket.socket):
            def sendall(self, data):
                super().sendall(data)
                closed.wait(2)
                time.sleep(0.05)

        old_path, old_socket = cli.SOCKET_PATH, cli.socket.socket
        cli.SOCKET_PATH, cli.socket.socket = path, SlowSocket
        try:
            self.assertEqual(cli.request({"cmd": "status"}), {"ok": True})
        finally:
            cli.SOCKET_PATH, cli.socket.socket = old_path, old_socket
            server.close()


if __name__ == "__main__":
    unittest.main()
