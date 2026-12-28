"""Integration tests. No DBus access, live settings, or extension JavaScript."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BLUR = "blur-my-shell@aunetx"
DOCK = "dash-to-dock@micxgx.gmail.com"
WM = "org.gnome.desktop.wm.preferences"
UI = "org.gnome.desktop.interface"
MINIMAL = ("--icons", "keep", "--wallpaper", "keep", "--keep-gtk")


class Appearance(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="mac26 test ")
        self.addCleanup(temp.cleanup)
        self.home = home = Path(temp.name)
        self.data = home / "data"
        self.state = home / "state/macos26-gnome51/active.json"
        self.env = dict(HOME=str(home), PATH=f"{home}:/usr/bin:/bin", LANG="C.UTF-8",
                        XDG_DATA_HOME=str(self.data), XDG_CONFIG_HOME=str(home / "config"),
                        XDG_STATE_HOME=str(home / "state"), GSETTINGS_BACKEND="keyfile",
                        XDG_CURRENT_DESKTOP="GNOME", DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent")
        self.fake("gnome-shell", "GNOME Shell 51.0")
        self.fake("gnome-extensions", f"{DOCK}\n{BLUR}")

    def fake(self, name, output):
        tool = self.home / name
        tool.write_text(f"#!/bin/sh\nprintf '%s\\n' '{output}'\n")
        tool.chmod(0o700)

    def cli(self, *cmd, fail=False):
        result = subprocess.run(cmd, cwd=ROOT, env=self.env, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual(result.returncode == 0, not fail, result.stdout)
        return result.stdout

    def get(self, schema, key):
        return self.cli("gsettings", "get", schema, key).strip()

    def test_default_preview_and_wrong_shell(self):
        for entry in ("install", "install-arch", "install-fedora", "customize-mactahoe"):
            self.assertIn("Preview only", self.cli(f"./{entry}.sh"))
        self.assertFalse(self.data.exists())
        self.assertFalse(self.state.exists())
        self.fake("gnome-shell", "GNOME Shell 50.1")
        self.assertIn("Expected GNOME Shell 51", self.cli("./install.sh", "--apply", fail=True))
        self.assertFalse(self.state.exists())

    def test_collision(self):
        dst = self.data / "themes/Mac26-Local"
        dst.parent.mkdir(parents=True)
        dst.symlink_to(self.home / "not-there")
        self.assertIn("Refusing to overwrite", self.cli("./install.sh", "--apply", fail=True))
        self.assertTrue(dst.is_symlink())
        self.assertFalse(self.state.exists())

    def test_preserve_existing_and_later_edits(self):
        sentinels = []
        for path in ("config/gtk-3.0/gtk.css", "config/gtk-4.0/gtk.css",
                     ".mozilla/firefox/u.default/user.js", "data/applications/obsidian.desktop"):
            sentinel = self.home / path
            sentinel.parent.mkdir(parents=True, exist_ok=True)
            sentinel.write_text("untouched")
            sentinels.append(sentinel)
        self.cli("gsettings", "set", WM, "button-layout", "menu:close")
        self.cli("gsettings", "set", UI, "gtk-theme", "MyTheme")
        self.cli("./install.sh", "--icons", "keep", "--apply")
        self.assertEqual(self.get(WM, "button-layout"), "'close,minimize,maximize:'")
        self.assertIn("Already installed", self.cli("./install.sh", "--apply", fail=True))
        self.cli("./uninstall.sh")
        self.assertEqual(self.get(UI, "gtk-theme"), "'Mac26-Local'")
        self.cli("gsettings", "set", UI, "gtk-theme", "LaterTheme")
        added = self.data / "themes/Mac26-Local/user-file"
        added.write_text("keep")
        self.cli("./uninstall.sh", "--apply")
        self.assertEqual(added.read_text(), "keep")
        self.assertEqual(self.get(WM, "button-layout"), "'menu:close'")
        self.assertEqual(self.get(UI, "gtk-theme"), "'LaterTheme'")
        self.assertFalse(self.state.exists())
        self.assertFalse((self.data / "backgrounds/Mac26-Local").exists())
        self.assertIn("Nothing to restore", self.cli("./uninstall.sh", "--apply"))
        for sentinel in sentinels:
            self.assertEqual(sentinel.read_text(), "untouched")

    def test_interrupted_install(self):
        # Inject a failure after the first settings write, in a disposable clone of the entry point.
        source = (ROOT / "appearance.py").read_text()
        hook = "            write(obj, key, new)"
        self.assertEqual(source.count(hook), 1)
        entry = self.home / "broken.py"
        entry.write_text(source.replace(hook, hook + '\n            raise RuntimeError("injected")'))
        (self.home / "themes").mkdir()
        shutil.copytree(ROOT / "themes/MacTahoe-Dark-alt/gtk-3.0",
                        self.home / "themes/MacTahoe-Dark-alt/gtk-3.0")
        original = self.get(UI, "color-scheme")
        self.assertIn("injected", self.cli("/usr/bin/python3", "-I", str(entry), "install",
                      "--icons", "keep", "--wallpaper", "keep", "--apply", fail=True))
        self.assertEqual(self.get(UI, "color-scheme"), original)
        self.assertFalse(self.state.exists())
        self.assertFalse((self.data / "themes/Mac26-Local").exists())

    def test_upgrade_preserves_previous_install_and_other_extensions(self):
        css = self.home / "config/gtk-4.0/gtk.css"
        css.parent.mkdir(parents=True)
        css.write_bytes(b"/* original */")
        self.cli("./install.sh", *MINIMAL, "--apply")
        base = self.state.read_bytes()
        self.cli("./upgrade.sh")
        self.assertEqual(css.read_bytes(), b"/* original */")
        self.cli("./upgrade.sh", "--apply")
        self.assertIn("Mac26 traffic lights", css.read_text())
        self.assertEqual(self.state.read_bytes(), base)
        self.assertIn("mac26-widgets@local", self.get("org.gnome.shell", "enabled-extensions"))
        folder = self.data / "gnome-shell/extensions/mac26-widgets@local"
        self.assertTrue((folder / "schemas/gschemas.compiled").is_file())
        self.assertIn("montclair_dark", self.get("org.gnome.desktop.background", "picture-uri-dark"))
        self.cli("gsettings", "set", "org.gnome.shell", "enabled-extensions",
                 "['mac26-widgets@local','user@local']")
        with css.open("ab") as f:
            f.write(b"/* later */")
        self.cli("./upgrade.sh", "--undo", "--apply")
        self.assertEqual(css.read_bytes(), b"/* original *//* later */")
        self.assertFalse((self.home / "config/gtk-3.0/gtk.css").exists())
        self.assertFalse(folder.exists())
        self.assertEqual(self.get("org.gnome.shell", "enabled-extensions"), "['user@local']")
        self.assertEqual(self.state.read_bytes(), base)
        self.cli("./uninstall.sh", "--apply")

    def test_buttons_only_and_linked_css(self):
        css = self.home / "config/gtk-3.0/gtk.css"
        css.parent.mkdir(parents=True)
        css.symlink_to(self.home / "other.css")
        self.assertIn("linked", self.cli("./upgrade.sh", "--buttons-only", "--apply", fail=True))
        self.assertTrue(css.is_symlink())
        css.unlink()
        self.cli("./upgrade.sh", "--buttons-only", "--apply")
        self.assertFalse((self.data / "gnome-shell/extensions/mac26-widgets@local").exists())
        self.assertIn("button.titlebutton.maximize:hover", css.read_text())
        self.cli("./uninstall.sh", "--apply")
        self.assertFalse(css.exists())

    def test_optional_extensions(self):
        base = self.data / "gnome-shell/extensions"
        for uuid in (DOCK, BLUR):
            folder = base / uuid
            folder.mkdir(parents=True)
            (folder / "metadata.json").write_text(json.dumps({"uuid": uuid, "shell-version": ["51"]}))
        schemas = base / BLUR / "schemas"
        schemas.mkdir()
        for xml in (ROOT / "extensions" / BLUR / "schemas").glob("*.xml"):
            shutil.copyfile(xml, schemas / xml.name)
        self.cli("glib-compile-schemas", "--strict", str(schemas))
        self.fake("gnome-extensions", DOCK)
        self.assertIn("Enable " + BLUR, self.cli("./install.sh", "--glass", "--apply", fail=True))
        self.fake("gnome-extensions", f"{DOCK}\n{BLUR}")
        (base / DOCK / "metadata.json").write_text(json.dumps({"uuid": DOCK, "shell-version": ["50"]}))
        self.assertIn("does not declare", self.cli("./install.sh", "--dock", "--apply", fail=True))
        (base / DOCK / "metadata.json").write_text(json.dumps({"uuid": DOCK, "shell-version": ["51"]}))
        self.cli("./install.sh", *MINIMAL, "--dock", "--glass", "--apply")
        self.assertEqual(self.get("org.gnome.shell.extensions.dash-to-dock", "dock-position"), "'BOTTOM'")
        for section in ("panel", "dash-to-dock"):
            setting = "org.gnome.shell.extensions.blur-my-shell." + section
            self.assertIn("pipeline_liquid_glass", self.cli("gsettings", "--schemadir", str(schemas),
                                                           "get", setting, "pipeline"))
        schemas.rename(base / "unavailable")
        self.assertIn("Other changes restored", self.cli("./uninstall.sh", "--apply", fail=True))
        self.assertTrue(self.state.exists())
        (base / "unavailable").rename(schemas)
        self.cli("./uninstall.sh", "--apply")
        self.assertFalse(self.state.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
