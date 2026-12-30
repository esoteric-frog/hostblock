"""Checks for the approval gate and the groups catalog.

Run: python3 -m unittest tests/test_approval.py
"""
import ctypes
import json
import os
import plistlib
import socket
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_autoblock import UID, fresh_blocker, hb  # noqa: E402


def ask_daemon(blocker, req, uid=UID):
    """One request through serve_one, with the real (not test) rules."""
    ours, theirs = socket.socketpair()
    old_root, old_uid = hb.TEST_ROOT, hb.peer_uid
    hb.TEST_ROOT, hb.peer_uid = "", lambda conn: uid
    old_flush, old_sync, old_write = hb.Blocker.flush_dns, hb.start_listsync, hb.write_hosts
    hb.Blocker.flush_dns = lambda self: None
    hb.start_listsync = lambda: None
    hb.write_hosts = lambda lines: None
    try:
        ours.sendall((json.dumps(req) + "\n").encode())
        hb.serve_one(theirs, blocker, hb.Approvals())
        ours.settimeout(2)
        return json.loads(ours.recv(65536))
    finally:
        hb.TEST_ROOT, hb.peer_uid = old_root, old_uid
        hb.Blocker.flush_dns, hb.start_listsync, hb.write_hosts = old_flush, old_sync, old_write
        ours.close()


class Gate(unittest.TestCase):
    def test_a_client_with_no_approval_handle_is_refused(self):
        b = fresh_blocker()
        for req in ({"cmd": "add", "domains": ["bbc.com"]},
                    {"cmd": "setup", "groups": {"social": []}},
                    {"cmd": "schedule", "rule": {"domain": "bbc.com", "days": "mon", "from": "09:00",
                                                 "to": "10:00", "block": "during"}}):
            resp = ask_daemon(b, req)
            self.assertFalse(resp["ok"], req)
            self.assertIn("person must approve", resp["error"])
        self.assertEqual(b.status()["count"], 0)

    def test_a_normal_user_cannot_send_list_names(self):
        b = fresh_blocker()
        req = {"cmd": "autoadd", "group": "porn", "domains": ["bbc.com"]}
        self.assertFalse(ask_daemon(b, req)["ok"])
        self.assertEqual(b.auto, [])
        self.assertTrue(ask_daemon(b, req, uid=hb.NOBODY)["ok"])

    def test_root_over_ssh_needs_no_dialog(self):
        b = fresh_blocker()
        self.assertTrue(ask_daemon(b, {"cmd": "add", "domains": ["bbc.com"]}, uid=0)["ok"])

    def test_macos_says_no_when_nobody_can_answer(self):
        sec = ctypes.CDLL("/System/Library/Frameworks/Security.framework/Security")
        ref, form = ctypes.c_void_p(), (ctypes.c_ubyte * 32)()
        self.assertEqual(sec.AuthorizationCreate(None, None, 0, ctypes.byref(ref)), 0)
        self.assertEqual(sec.AuthorizationMakeExternalForm(ref, form), 0)
        self.assertNotEqual(hb.ask_owner(bytes(form), "Test?", dialog=False), 0)
        # With no rule installed, macOS uses its general rule. That one can say yes by itself.
        missing = b"io.github.esoteric-frog.hostblock.not-installed"
        self.assertEqual(hb.ask_owner(bytes(form), "Test?", right=missing, dialog=False), -60005)
        self.assertEqual(hb.ask_owner(bytes(form), "Test?", right=b"system.burn", dialog=False), 0)
        self.assertNotEqual(hb.ask_owner(b"\0" * 32, "Test?", right=b"system.burn", dialog=False), 0)

    def test_the_installed_right_never_passes_root_or_an_old_approval(self):
        with open(os.path.join(HERE, "..", "agents", "approval-right.plist"), "rb") as fh:
            right = plistlib.load(fh)
        self.assertEqual((right["allow-root"], right["shared"], right["timeout"]), (False, False, 0))


class Groups(unittest.TestCase):
    def test_every_big_site_name_is_valid_and_listed_once(self):
        ids = [i for group in hb.SITE_IDS.values() for i in group]
        self.assertGreater(len(ids), 20)
        self.assertEqual(len(ids), len(set(ids)))
        for group in hb.GROUPS.values():
            for site in group["sites"]:
                for domain in site["domains"]:
                    self.assertEqual(hb.normalize(domain), (domain, None))

    def test_the_old_porn_switch_becomes_the_porn_group(self):
        b = fresh_blocker(on=False)
        del b.state["groups"]
        b.state["autoblock"] = {"enabled": "2026-12-12T00:00:00Z", "byUid": 501}
        hb.save_state(b.state)
        self.assertEqual(hb.Blocker().status()["groups"], ["porn"])

    def test_unknown_group_or_site_changes_nothing(self):
        b = fresh_blocker(on=False)
        for bad in ({}, {"games": []}, {"social": ["fanduel"]}, {"social": "x"}, ["social"]):
            with self.assertRaises(ValueError):
                b.setup(bad, UID)
        self.assertEqual(b.status()["groups"], [])


if __name__ == "__main__":
    unittest.main()
