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


if __name__ == "__main__":
    unittest.main()
