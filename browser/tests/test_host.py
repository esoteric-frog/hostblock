"""Run: python3 -m unittest browser/tests/test_host.py"""
import importlib.util
import os
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("host", os.path.join(_HERE, "..", "host", "hostblock_host.py"))
assert _spec and _spec.loader
host = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(host)


class AppPath(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.apps = os.path.join(self.root, "Applications")
        os.makedirs(os.path.join(self.apps, "Notes.app"))
        os.makedirs(os.path.join(self.apps, "Sub", "Deep.app"))
        open(os.path.join(self.apps, "File.app"), "w").close()
        self.dirs = [self.apps]

    def test_real_app(self):
        self.assertEqual(host.app_path("Notes", self.dirs), os.path.join(self.apps, "Notes.app"))

    def test_refusals(self):
        for bad in ["../Notes", "Sub/Deep", "..", ".hidden", "", "x" * 61, "File", "Missing", None, 7, "Notes;rm"]:
            self.assertIsNone(host.app_path(bad, self.dirs), repr(bad))


class Links(unittest.TestCase):
    def test_link_in_a_user_owned_folder_is_refused(self):
        root = tempfile.mkdtemp()
        apps, elsewhere = os.path.join(root, "Applications"), os.path.join(root, "elsewhere")
        os.makedirs(os.path.join(elsewhere, "Evil.app"))
        os.makedirs(apps)
        os.symlink(os.path.join(elsewhere, "Evil.app"), os.path.join(apps, "Evil.app"))
        self.assertIsNone(host.app_path("Evil", [apps]))

    def test_system_link_in_root_owned_applications_is_allowed(self):
        link = "/Applications/Safari.app"
        if not os.path.islink(link):
            self.skipTest("Safari is not a link on this macOS")
        self.assertEqual(host.app_path("Safari"), link)


class Utilities(unittest.TestCase):
    def test_terminal_in_system_utilities_is_found(self):
        if not os.path.isdir("/System/Applications/Utilities/Terminal.app"):
            self.skipTest("no Terminal.app on this macOS")
        self.assertEqual(host.app_path("Terminal"), "/System/Applications/Utilities/Terminal.app")


class Apps(unittest.TestCase):
    def test_lists_only_apps_that_open_would_accept(self):
        r = host.handle({"cmd": "apps"})
        self.assertTrue(r["ok"], r)
        self.assertIn("Notes", r["apps"])
        self.assertEqual(r["apps"], sorted(set(r["apps"]), key=str.lower))
        for name in r["apps"]:
            self.assertIsNotNone(host.app_path(name), name)

    def test_skips_hidden_nested_and_linked_out_apps(self):
        root = tempfile.mkdtemp()
        apps, elsewhere = os.path.join(root, "Applications"), os.path.join(root, "elsewhere")
        for d in ["Good.app", ".Hidden.app", "Sub/Deep.app", "Bad+Name.app", "folder"]:
            os.makedirs(os.path.join(apps, d))
        os.makedirs(os.path.join(elsewhere, "Evil.app"))
        os.symlink(os.path.join(elsewhere, "Evil.app"), os.path.join(apps, "Evil.app"))
        self.assertEqual(host.app_names([apps]), ["Good"])


class Handle(unittest.TestCase):
    def test_unknown_command(self):
        self.assertFalse(host.handle({"cmd": "unblock"})["ok"])

    def test_blocked_without_cli(self):
        os.environ["HOSTBLOCK_CLI"] = "/nonexistent/hostblock"
        try:
            self.assertFalse(host.handle({"cmd": "blocked"})["ok"])
        finally:
            del os.environ["HOSTBLOCK_CLI"]

    def test_open_refuses_bad_name(self):
        self.assertFalse(host.handle({"cmd": "open", "app": "../../bin/sh"})["ok"])


class Icon(unittest.TestCase):
    def test_real_app_gives_a_png(self):
        r = host.handle({"cmd": "icon", "app": "Notes"})
        self.assertTrue(r["ok"], r)
        import base64
        png = base64.b64decode(r["png"])
        self.assertTrue(png.startswith(b"\x89PNG"))
        self.assertLess(len(png), 200 * 1024)

    def test_bad_name_gives_no_icon(self):
        self.assertFalse(host.handle({"cmd": "icon", "app": "../../bin/sh"})["ok"])

    def test_app_without_icon_fails_cleanly(self):
        root = tempfile.mkdtemp()
        os.makedirs(os.path.join(root, "Empty.app", "Contents"))
        self.assertIsNone(host.icon_png(os.path.join(root, "Empty.app")))


if __name__ == "__main__":
    unittest.main()
