"""Isolated GNOME 51 compatibility, app preferences and rollback tests."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
UUID = "mac26-controls@local"


class Compatibility(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="Mac26 compatibility ")
        self.addCleanup(tmp.cleanup)
        self.home = h = Path(tmp.name)
        self.config = h / "config"
        self.data = h / "data"
        self.state = h / "state/macos26-gnome51"
        self.panel = self.data / "gnome-shell/extensions" / UUID
        self.env = dict(HOME=str(h), PATH=f"{h}:/usr/bin:/bin", LANG="C.UTF-8",
                        XDG_DATA_HOME=str(self.data), XDG_CONFIG_HOME=str(self.config),
                        XDG_STATE_HOME=str(h / "state"), GSETTINGS_BACKEND="keyfile",
                        XDG_CURRENT_DESKTOP="GNOME", DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent")
        (h / "gnome-shell").write_text("#!/bin/sh\necho 'GNOME Shell 51.0'\n")
        (h / "gnome-shell").chmod(0o700)
        self.code = self.config / "Code/User/settings.json"
        self.code.parent.mkdir(parents=True)
        self.original = b'{\r\n  // test\r\n  "editor.fontSize": 12,\r\n}\r\n'
        self.code.write_bytes(self.original)
        self.profile = self.config / "mozilla/firefox/test.default-release"
        self.profile.mkdir(parents=True)
        (self.profile.parent / "profiles.ini").write_text("[InstallX]\nDefault=test.default-release\n")
        self.prefs = self.profile / "prefs.js"
        self.prefs.write_text('user_pref("browser.tabs.inTitlebar", 0);\n')
        self.sheet = self.profile / "chrome/userChrome.css"

    def cli(self, *args, fail=False):
        result = subprocess.run(args, cwd=ROOT, env=self.env, text=True, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT)
        self.assertEqual(result.returncode == 0, not fail, result.stdout)
        return result.stdout

    def test_standalone_and_undo(self):
        self.cli("./compat.sh", "--firefox")
        self.assertFalse(self.data.exists())
        self.assertFalse(self.state.exists())
        self.assertEqual(self.code.read_bytes(), self.original)
        self.cli("./compat.sh", "--apply", "--firefox")
        self.assertFalse(self.panel.exists())
        self.assertIn("native", self.code.read_text())
        self.assertIn('browser.tabs.inTitlebar", 1', self.prefs.read_text())
        self.assertIn("titlebar-close:hover", self.sheet.read_text())
        self.assertIn("already applied", self.cli("./compat.sh", "--apply"))
        with self.prefs.open("a") as out:
            out.write('user_pref("unrelated", true);\n')
        with self.sheet.open("a") as out:
            out.write("/* custom */")
        self.cli("./compat.sh", "--undo", "--apply")
        self.assertEqual(self.sheet.read_text(), "/* custom */")
        self.assertEqual(self.code.read_bytes(), self.original)
        self.assertEqual(self.prefs.read_text(), 'user_pref("browser.tabs.inTitlebar", 0);\nuser_pref("unrelated", true);\n')
        self.assertFalse(self.panel.exists())
        self.assertFalse((self.config / "gtk-4.0/gtk.css").exists())

    def test_layered_settings(self):
        self.cli("./upgrade.sh", "--apply")
        journal = (self.state / "reference.json").read_bytes()
        gtk = (self.config / "gtk-4.0/gtk.css").read_bytes()
        self.cli("./compat.sh", "--apply")
        self.assertFalse(self.sheet.exists())
        self.assertFalse(self.panel.exists())
        self.cli("gsettings", "set", "org.gnome.shell", "enabled-extensions",
                 "['mac26-widgets@local','other@local']")
        self.cli("./compat.sh", "--undo", "--apply")
        self.assertEqual((self.state / "reference.json").read_bytes(), journal)
        self.assertEqual((self.config / "gtk-4.0/gtk.css").read_bytes(), gtk)
        self.assertEqual(self.cli("gsettings", "get", "org.gnome.shell", "enabled-extensions").strip(),
                         "['mac26-widgets@local', 'other@local']")
        self.cli("./uninstall.sh", "--apply")

    def test_no_conflicting_changes(self):
        self.code.write_text('{"window.titleBarStyle":"custom"}')
        self.cli("./compat.sh", "--apply")
        self.assertEqual(json.loads(self.code.read_text())["window.titleBarStyle"], "custom")
        self.cli("./uninstall.sh", "--apply")
        self.assertFalse(self.panel.exists())
        self.assertEqual(json.loads(self.code.read_text())["window.titleBarStyle"], "custom")

    def test_profile_lock_and_inactive_css(self):
        lock = self.profile / "lock"
        lock.symlink_to("in-use")
        self.assertIn("locked", self.cli("./compat.sh", "--firefox", "--apply", fail=True))
        self.assertFalse(self.panel.exists())
        lock.unlink()
        self.sheet.parent.mkdir()
        self.sheet.write_text("/* third party CSS */")
        self.assertIn("inactive", self.cli("./compat.sh", "--firefox", "--apply", fail=True))
        self.assertEqual(self.sheet.read_text(), "/* third party CSS */")
        self.assertEqual(self.code.read_bytes(), self.original)

    def test_migrate_old_panel(self):
        self.cli("./compat.sh", "--apply")
        path = self.state / "compatibility.json"
        record = json.loads(path.read_text())
        self.panel.mkdir(parents=True)
        import hashlib
        record["assets"]["panel"] = hashlib.sha256().hexdigest()
        record["changes"].append(["org.gnome.shell", "enabled-extensions", [], [UUID]])
        path.write_text(json.dumps(record))
        self.cli("gsettings", "set", "org.gnome.shell", "enabled-extensions",
                 "['mac26-widgets@local','mac26-controls@local','other@local']")
        self.cli("./compat.sh")
        self.assertTrue(self.panel.exists())
        self.cli("./compat.sh", "--apply")
        self.assertFalse(self.panel.exists())
        self.assertIn("native", self.code.read_text())
        self.assertEqual(self.cli("gsettings", "get", "org.gnome.shell", "enabled-extensions").strip(),
                         "['mac26-widgets@local', 'other@local']")
        self.cli("./compat.sh", "--firefox", "--apply")
        self.assertTrue(self.sheet.is_file())
        self.cli("./compat.sh", "--undo", "--apply")
        self.assertFalse(self.sheet.exists())
        self.assertEqual(self.code.read_bytes(), self.original)

    def test_no_panel_even_with_old_options(self):
        self.cli("./compat.sh", "--panel-only", "--apply", fail=True)
        self.assertFalse(self.panel.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
