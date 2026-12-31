"""Unit checks for hostblockd's automatic list.

Run: python3 -m unittest tests/test_autoblock.py
"""
import importlib.machinery
import importlib.util
import os
import tempfile
import unittest

ROOT = tempfile.mkdtemp(prefix="hba.")
os.environ["HOSTBLOCK_TEST_ROOT"] = ROOT
os.makedirs(os.path.join(ROOT, "etc"), exist_ok=True)
_HERE = os.path.dirname(os.path.abspath(__file__))
_loader = importlib.machinery.SourceFileLoader(
    "hostblockd", os.path.join(_HERE, "..", "daemon", "hostblockd"))
hb = importlib.util.module_from_spec(importlib.util.spec_from_loader("hostblockd", _loader))
_loader.exec_module(hb)

UID = 501


def fresh_blocker(on=True):
    for path in (hb.STATE_FILE, hb.AUTO_FILE):
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
    with open(hb.HOSTS, "w") as fh:
        fh.write("127.0.0.1\tlocalhost\n")
    blocker = hb.Blocker()
    if on:
        blocker.setup({"porn": []}, UID)
    return blocker


def hosts():
    with open(hb.HOSTS) as fh:
        return fh.read()


class Switch(unittest.TestCase):
    def test_off_after_install_and_refuses_names(self):
        b = fresh_blocker(on=False)
        self.assertFalse(b.status()["groups"])
        resp = b.autoadd("porn", ["adult-zero.example"], UID)
        self.assertFalse(resp["ok"])
        self.assertNotIn("adult-zero.example", hosts())

    def test_turning_on_twice_keeps_the_first_time(self):
        b = fresh_blocker()
        b.state["groups"]["porn"]["enabled"] = "first"
        b.setup({"porn": []}, UID)
        self.assertEqual(b.state["groups"]["porn"]["enabled"], "first")
        self.assertEqual(b.status()["groups"], ["porn"])


class AutoAdd(unittest.TestCase):
    def test_writes_name_and_www_twin_on_both_addresses(self):
        b = fresh_blocker()
        resp = b.autoadd("porn", ["adult-one.example"], UID)
        self.assertEqual((resp["added"], resp["already"], resp["rejected"], resp["total"]), (1, 0, 0, 1))
        text = hosts()
        for line in ("127.0.0.1\tadult-one.example\n", "127.0.0.1\twww.adult-one.example\n",
                     "::1\tadult-one.example\n", "::1\twww.adult-one.example\n",
                     "127.0.0.1\tlocalhost\n"):
            self.assertIn(line, text)
        self.assertEqual(b.status()["autoDomains"], 1)

    def test_www_name_also_blocks_the_bare_name(self):
        b = fresh_blocker()
        b.autoadd("porn", ["www.adult-bare.example"], UID)
        self.assertIn("127.0.0.1\tadult-bare.example\n", hosts())

    def test_same_list_again_changes_nothing(self):
        b = fresh_blocker()
        b.autoadd("porn", ["adult-two.example", "www.adult-two.example"], UID)
        before = hosts()
        resp = b.autoadd("porn", ["adult-two.example", "www.adult-two.example"], UID)
        self.assertEqual((resp["added"], resp["already"]), (0, 2))
        self.assertEqual(hosts(), before)

    def test_protected_names_are_refused(self):
        b = fresh_blocker()
        resp = b.autoadd("porn", ["github.com", "raw.githubusercontent.com", "www.apple.com",
                          "sub.agency.gov", "adult-three.example"], UID)
        self.assertEqual((resp["added"], resp["rejected"]), (1, 4))
        text = hosts()
        for name in ("github.com", "githubusercontent.com", "apple.com", "agency.gov"):
            self.assertNotIn(name, text)
        self.assertIn("adult-three.example", text)

    def test_bad_rows_are_refused_and_good_rows_still_land(self):
        b = fresh_blocker()
        resp = b.autoadd("porn", ["localhost", "0.0.0.0", "not a name", 7, None, "adult-four.example"], UID)
        self.assertEqual((resp["added"], resp["rejected"]), (1, 5))
        self.assertIn("127.0.0.1\tadult-four.example\n", hosts())

    def test_list_is_capped(self):
        b = fresh_blocker()
        old = hb.MAX_AUTO
        hb.MAX_AUTO = 2
        self.addCleanup(setattr, hb, "MAX_AUTO", old)
        resp = b.autoadd("porn", ["cap-a.example", "cap-b.example", "cap-c.example"], UID)
        self.assertEqual((resp["added"], resp["rejected"], resp["total"]), (2, 1, 2))
        again = b.autoadd("porn", ["cap-d.example"], UID)
        self.assertEqual((again["added"], again["rejected"]), (0, 1))


class WithHandBlocks(unittest.TestCase):
    def test_hand_add_of_a_list_name_is_already(self):
        b = fresh_blocker()
        b.autoadd("porn", ["adult-five.example"], UID)
        resp = b.add(["adult-five.example"], UID)
        self.assertEqual(resp["already"], ["adult-five.example"])
        self.assertEqual(hosts().count("127.0.0.1\tadult-five.example\n"), 1)

    def test_name_blocked_by_hand_first_is_written_once(self):
        b = fresh_blocker()
        b.add(["adult-six.example"], UID)
        b.autoadd("porn", ["adult-six.example"], UID)
        self.assertEqual(hosts().count("127.0.0.1\tadult-six.example\n"), 1)
        self.assertEqual(hosts().count("::1\twww.adult-six.example\n"), 1)

    def test_timed_rule_on_a_list_name_is_already_permanent(self):
        b = fresh_blocker()
        b.autoadd("porn", ["adult-seven.example"], UID)
        resp = b.schedule({"domain": "adult-seven.example", "days": "mon-fri",
                           "from": "09:00", "to": "17:00", "block": "during"}, UID)
        self.assertEqual(resp.get("already"), "permanently blocked")

    def test_blocked_reply_leaves_list_out(self):
        b = fresh_blocker()
        b.autoadd("porn", ["adult-eight.example"], UID)
        b.add(["by-hand.example"], UID)
        self.assertEqual(sorted(b.blocked()["names"]), ["by-hand.example", "www.by-hand.example"])
        self.assertEqual(b.listing()["autoDomains"], 1)


class Durable(unittest.TestCase):
    def test_list_is_back_after_restart_and_after_a_wiped_hosts_file(self):
        b = fresh_blocker()
        b.autoadd("porn", ["adult-nine.example"], UID)
        restarted = hb.Blocker()
        with open(hb.HOSTS, "w") as fh:
            fh.write("")
        restarted.reconcile(reason="watch")
        text = hosts()
        self.assertIn("127.0.0.1\tadult-nine.example\n", text)
        self.assertIn("127.0.0.1\tlocalhost\n", text)

    def test_names_stay_blocked_when_the_switch_field_is_lost(self):
        b = fresh_blocker()
        b.autoadd("porn", ["adult-ten.example"], UID)
        b.state["groups"] = {}
        hb.save_state(b.state)
        restarted = hb.Blocker()
        with open(hb.HOSTS, "w") as fh:
            fh.write("127.0.0.1\tlocalhost\n")
        restarted.reconcile(reason="watch")
        self.assertIn("127.0.0.1\tadult-ten.example\n", hosts())

    def test_bad_saved_list_is_fatal(self):
        fresh_blocker()
        with open(hb.AUTO_FILE, "w") as fh:
            fh.write("good.example\nbad line here\n")
        with self.assertRaises(SystemExit):
            hb.load_auto()

    def test_saved_list_ignores_machine_name(self):
        fresh_blocker()
        old = hb.SELF_NAMES
        hb.SELF_NAMES = set(old) | {"blog"}
        self.addCleanup(setattr, hb, "SELF_NAMES", old)
        with open(hb.AUTO_FILE, "w") as fh:
            fh.write("blog.adult.example\n")
        self.assertEqual(hb.load_auto(), ["blog.adult.example"])

    def test_full_size_list(self):
        b = fresh_blocker()
        names = ["n%05d.bulk.example" % i for i in range(80000)]
        resp = b.autoadd("porn", names, UID)
        self.assertEqual(resp["added"], 80000)
        self.assertEqual(hb.load_auto(), sorted(names))
        with open(hb.HOSTS, "w") as fh:
            fh.write("")
        hb.Blocker().reconcile(reason="watch")
        self.assertEqual(hosts().count(".bulk.example\n"), 80000 * 2 * 2)


if __name__ == "__main__":
    unittest.main()
