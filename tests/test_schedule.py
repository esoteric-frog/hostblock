"""Unit checks for hostblockd's timed rules.

Run: python3 -m unittest tests/test_schedule.py
"""
import importlib.machinery
import importlib.util
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta

# The daemon reads HOSTBLOCK_TEST_ROOT at import time: set it first.
ROOT = tempfile.mkdtemp(prefix="hbt.")
os.environ["HOSTBLOCK_TEST_ROOT"] = ROOT
os.makedirs(os.path.join(ROOT, "etc"), exist_ok=True)
_HERE = os.path.dirname(os.path.abspath(__file__))
_loader = importlib.machinery.SourceFileLoader(
    "hostblockd", os.path.join(_HERE, "..", "daemon", "hostblockd"))
hb = importlib.util.module_from_spec(importlib.util.spec_from_loader("hostblockd", _loader))
_loader.exec_module(hb)

MON = datetime(2026, 11, 30)  # a Monday


def at(day_offset, hh, mm):
    return MON.replace(hour=hh, minute=mm) + timedelta(days=day_offset)


def rule(**kw):
    base = {"domain": "reddit.com", "days": "mon-fri", "from": "09:00",
            "to": "17:00", "block": "during"}
    base.update(kw)
    r, reason = hb.validate_rule(base)
    assert reason is None, reason
    return r


class ParseDays(unittest.TestCase):
    def test_forms(self):
        self.assertEqual(hb.parse_days("mon-fri"), ["mon", "tue", "wed", "thu", "fri"])
        self.assertEqual(hb.parse_days("sat,sun"), ["sat", "sun"])
        self.assertEqual(hb.parse_days("daily"), hb.DAYS)
        self.assertEqual(hb.parse_days(["sun", "mon", "mon"]), ["mon", "sun"])
        self.assertEqual(hb.parse_days("fri-mon"), ["mon", "fri", "sat", "sun"])

    def test_refused(self):
        for bad in ("", "funday", "mon-xyz", [], ","):
            with self.assertRaises(ValueError, msg=repr(bad)):
                hb.parse_days(bad)


class ValidateRule(unittest.TestCase):
    def test_good_rule_is_normalized(self):
        r = rule(domain="https://Reddit.com/r/x", days="sat,sun")
        self.assertEqual(r["domain"], "reddit.com")
        self.assertEqual(r["names"], ["reddit.com", "www.reddit.com"])
        self.assertEqual(r["days"], ["sat", "sun"])

    def test_refusals(self):
        cases = [
            {"from": "09:00", "to": "09:00"},
            {"from": "9:00"},
            {"to": "24:00"},
            {"block": "sometimes"},
            {"domain": "203.0.113.7"},
            {"days": "funday"},
        ]
        for change in cases:
            base = {"domain": "reddit.com", "days": "mon", "from": "09:00",
                    "to": "17:00", "block": "during"}
            base.update(change)
            r, reason = hb.validate_rule(base)
            self.assertIsNone(r, change)
            self.assertTrue(reason, change)
        self.assertIsNone(hb.validate_rule("not a dict")[0])


class BlockedNow(unittest.TestCase):
    def test_during_edges(self):
        r = rule()
        self.assertFalse(hb.blocked_now(r, at(0, 8, 59)))
        self.assertTrue(hb.blocked_now(r, at(0, 9, 0)))     # start is inside
        self.assertTrue(hb.blocked_now(r, at(0, 16, 59)))
        self.assertFalse(hb.blocked_now(r, at(0, 17, 0)))   # end is outside
        self.assertFalse(hb.blocked_now(r, at(5, 10, 0)))   # Saturday not in days

    def test_outside_is_the_opposite(self):
        r = rule(block="outside")
        self.assertTrue(hb.blocked_now(r, at(0, 8, 59)))
        self.assertFalse(hb.blocked_now(r, at(0, 9, 0)))
        self.assertTrue(hb.blocked_now(r, at(0, 17, 0)))
        self.assertTrue(hb.blocked_now(r, at(5, 10, 0)))    # whole Saturday blocked

    def test_overnight(self):
        r = rule(days="mon", **{"from": "22:00", "to": "07:00"})
        self.assertFalse(hb.blocked_now(r, at(0, 21, 59)))
        self.assertTrue(hb.blocked_now(r, at(0, 22, 0)))
        self.assertTrue(hb.blocked_now(r, at(1, 6, 59)))    # Tuesday morning
        self.assertFalse(hb.blocked_now(r, at(1, 7, 0)))
        self.assertFalse(hb.blocked_now(r, at(1, 22, 0)))   # Tuesday night not in days

    def test_overnight_wraps_sunday_to_monday(self):
        r = rule(days="sun", **{"from": "22:00", "to": "07:00"})
        self.assertTrue(hb.blocked_now(r, at(7, 6, 59)))    # next Monday 06:59
        self.assertFalse(hb.blocked_now(r, at(7, 7, 0)))

    def test_any_rule_blocks(self):
        rules = [rule(), rule(days="sat,sun", **{"from": "20:00", "to": "23:00"})]
        self.assertTrue(hb.any_blocked(rules, at(5, 21, 0)))
        self.assertTrue(hb.any_blocked(rules, at(0, 10, 0)))
        self.assertFalse(hb.any_blocked(rules, at(0, 18, 0)))


class FirstChange(unittest.TestCase):
    def test_opens_at_end_of_window(self):
        self.assertEqual(hb.first_change([rule()], at(0, 9, 30)), at(0, 17, 0))

    def test_friday_evening_waits_for_monday(self):
        self.assertEqual(hb.first_change([rule()], at(4, 18, 0)), at(7, 9, 0))

    def test_two_rules_back_to_back_open_only_at_the_end(self):
        rules = [rule(**{"from": "09:00", "to": "12:00"}),
                 rule(**{"from": "12:00", "to": "17:00"})]
        self.assertEqual(hb.first_change(rules, at(0, 10, 0)), at(0, 17, 0))


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


class BlockerTest(unittest.TestCase):
    def setUp(self):
        for name in ("var/blocklist.json", "now"):
            try:
                os.unlink(os.path.join(ROOT, name))
            except FileNotFoundError:
                pass
        _write(os.path.join(ROOT, "etc", "hosts"), "127.0.0.1\tlocalhost\n")
        self.set_now("2026-11-30T08:30")          # Monday, before the window
        self.b = hb.Blocker()

    def set_now(self, iso):
        _write(os.path.join(ROOT, "now"), iso)

    def hosts(self):
        with open(os.path.join(ROOT, "etc", "hosts"), encoding="utf-8") as fh:
            return fh.read()

    def add_rule(self, **kw):
        base = {"domain": "reddit.com", "days": "mon-fri", "from": "09:00",
                "to": "17:00", "block": "during"}
        base.update(kw)
        return self.b.schedule(base, uid=501)

    def test_lines_follow_the_window(self):
        resp = self.add_rule()
        self.assertTrue(resp["ok"])
        self.assertFalse(resp["blockedNow"])
        self.assertNotIn("reddit.com", self.hosts())
        self.set_now("2026-11-30T09:00")
        self.b.reconcile(reason="tick")
        self.assertIn("127.0.0.1\treddit.com", self.hosts())
        self.assertIn("::1\twww.reddit.com", self.hosts())
        self.set_now("2026-11-30T17:00")
        self.b.reconcile(reason="tick")
        self.assertNotIn("reddit.com", self.hosts())
        self.assertIn("127.0.0.1\tlocalhost", self.hosts())

    def test_a_lost_end_line_keeps_only_lines_that_are_not_ours(self):
        self.add_rule()                                    # open at 08:30
        self.add_rule(domain="c.com", block="outside")     # blocked at 08:30
        before_end = self.hosts().replace(hb.END + "\n", "")
        _write(os.path.join(ROOT, "etc", "hosts"),
               before_end + "127.0.0.1\treddit.com\n192.0.2.5 nas.home  # reddit.com is not here\n")
        self.b.reconcile(reason="watch")
        after = self.hosts().split(hb.END + "\n")[1]
        # a stale line of a rule that is now open goes, so the site can open
        self.assertEqual(after, "192.0.2.5 nas.home  # reddit.com is not here\n")
        self.assertEqual(self.b.state["unmanaged"]["before"], ["127.0.0.1\tlocalhost", ""])

    def test_rule_survives_restart(self):
        self.add_rule()
        again = hb.Blocker()
        self.assertEqual(len(again.state["schedules"]), 1)

    def test_check_saves_nothing(self):
        resp = self.b.schedule({"domain": "reddit.com", "days": "mon", "from": "09:00",
                                "to": "17:00", "block": "during"}, uid=501, check=True)
        self.assertTrue(resp["check"])
        self.assertEqual(self.b.state["schedules"], [])

    def test_same_rule_twice_is_already(self):
        self.add_rule()
        resp = self.add_rule()
        self.assertEqual(resp["already"], "this rule exists")
        self.assertEqual(len(self.b.state["schedules"]), 1)

    def test_permanent_site_ignores_timed_rule(self):
        self.b.add(["reddit.com"], uid=501)
        resp = self.add_rule()
        self.assertEqual(resp["already"], "permanently blocked")
        self.assertEqual(self.b.state["schedules"], [])

    def test_bad_rule_is_refused(self):
        resp = self.add_rule(**{"from": "09:00", "to": "09:00"})
        self.assertFalse(resp["ok"])
        self.assertIn("same time", resp["error"])

    def test_bad_saved_rule_is_fatal(self):
        _write(os.path.join(ROOT, "var", "blocklist.json"), json.dumps({
            "entries": [], "schedules": [{"domain": "x.com", "days": "funday",
                                          "from": "09:00", "to": "17:00", "block": "during"}]}))
        with self.assertRaises(SystemExit):
            hb.load_state()

    def test_schedules_not_a_list_is_fatal(self):
        _write(os.path.join(ROOT, "var", "blocklist.json"),
               json.dumps({"entries": [], "schedules": "oops"}))
        with self.assertRaises(SystemExit):
            hb.load_state()

    def test_blocked_answer(self):
        self.b.add(["example.com"], uid=501)
        self.add_rule()
        self.set_now("2026-11-30T09:30")
        resp = self.b.blocked()
        self.assertIn("reddit.com", resp["names"])
        self.assertEqual(resp["until"]["reddit.com"], "2026-11-30T17:00")
        self.assertIsNone(resp["until"]["example.com"])

    def test_listing_shows_rule_state(self):
        self.add_rule()
        rows = self.b.listing()["schedules"]
        self.assertFalse(rows[0]["blockedNow"])
        self.assertEqual(rows[0]["nextChange"], "2026-11-30T09:00")

    def test_tick_audits_as_schedule_not_revert(self):
        self.add_rule()
        self.set_now("2026-11-30T09:00")
        self.b.reconcile(reason="tick")
        with open(os.path.join(ROOT, "var", "audit.log"), encoding="utf-8") as fh:
            last = fh.read().splitlines()[-1]
        self.assertIn("\tschedule\t", last)
        self.assertIsNone(self.b.last_revert)


class ReviewFixes(BlockerTest):
    def _saved(self, rule):
        _write(os.path.join(ROOT, "var", "blocklist.json"),
               json.dumps({"entries": [], "schedules": [rule]}))

    def _good(self):
        return {"domain": "c.com", "names": ["c.com", "www.c.com"], "days": ["mon", "tue"],
                "from": "09:00", "to": "17:00", "block": "during"}

    def test_saved_rule_with_empty_names_is_fatal(self):
        self._saved(dict(self._good(), names=[]))
        with self.assertRaises(SystemExit):
            hb.load_state()

    def test_saved_rule_with_days_as_text_is_fatal(self):
        self._saved(dict(self._good(), days="mon-fri"))
        with self.assertRaises(SystemExit):
            hb.load_state()

    def test_saved_good_rule_loads(self):
        self._saved(dict(self._good(), added="2026-11-28T10:00:00Z", addedByUid=501))
        self.assertEqual(len(hb.load_state()["schedules"]), 1)

    def test_blocked_now_reports_the_whole_site(self):
        self.set_now("2026-11-30T12:00")              # Monday noon
        self.add_rule()                                # weekday rule blocks now
        resp = self.add_rule(days="sat")               # new rule alone is open now
        self.assertTrue(resp["blockedNow"])

    def test_second_daemon_cannot_take_the_lock(self):
        first = hb.acquire_lock()
        self.assertIsNotNone(first)
        try:
            self.assertIsNone(hb.acquire_lock())
        finally:
            os.close(first)
        again = hb.acquire_lock()
        self.assertIsNotNone(again)
        os.close(again)


class TickDue(unittest.TestCase):
    def test_tick_due_when_time_reached(self):
        self.assertTrue(hb.tick_due(100.0, 100.0))
        self.assertFalse(hb.tick_due(99.0, 100.0))

    def test_tick_due_after_clock_jumps_back(self):
        # wall clock set back an hour: next_tick is far ahead, run now
        self.assertTrue(hb.tick_due(1000.0, 1000.0 + 3600))


if __name__ == "__main__":
    unittest.main()
