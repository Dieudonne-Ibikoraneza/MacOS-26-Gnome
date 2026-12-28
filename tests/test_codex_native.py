"""Exercise the launcher and rollback with small disposable packages."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


launcher = load("launcher", "compatibility/codex/launch.py")
native = load("native", "codex_native.py")
appearance = load("appearance", "appearance.py")


class NativeLauncher(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = data = Path(tmp.name)
        self.root = root = data / "mac26-codex"
        self.system = data / "system"
        self.system.mkdir()
        self.source = self.system / "ChatGPT"
        self.source.write_text("original binary")
        self.binary = root / "app/ChatGPT"
        self.archive = root / "app/resources/app.asar"
        self.archive.parent.mkdir(parents=True)
        self.binary.write_text("test binary")
        self.binary.chmod(0o700)
        self.archive.write_text("local archive")
        (root / "source.json").write_text(json.dumps(dict(
            binary=native.stamp(self.binary), system={"ChatGPT": native.stamp(self.source)},
            archive=native.digest(self.archive), flags=["--ozone-platform=x11", "--gtk-version=3"])))
        self.desktop = data / "applications/chatgpt.desktop"
        self.desktop.parent.mkdir()
        self.desktop.write_text("local launcher")
        (data / "codex-native.json").write_text(json.dumps(dict(data=str(data),
            desktop=native.digest(self.desktop), bundle=appearance.tree_digest(root))))

    def test_update_falls_back(self):
        self.assertEqual(launcher.command(self.root, self.system),
                         [str(self.binary), "--ozone-platform=x11", "--gtk-version=3"])
        self.source.write_text("updated app")
        self.assertEqual(launcher.command(self.root, self.system), ["/usr/bin/chatgpt"])

    def test_bad_copy_falls_back(self):
        self.archive.write_text("changed")
        self.assertEqual(launcher.command(self.root, self.system), ["/usr/bin/chatgpt"])

    def test_undo_preview_then_remove(self):
        native.undo(self.data, self.data, False, appearance.tree_digest)
        self.assertTrue(self.binary.exists())
        self.assertTrue(self.desktop.exists())
        native.undo(self.data, self.data, True, appearance.tree_digest)
        self.assertFalse(self.desktop.exists())
        self.assertFalse(self.root.exists())
        self.assertTrue(self.source.exists())

    def test_keep_edited_launcher(self):
        self.desktop.write_text("user changed launcher")
        with self.assertRaises(RuntimeError):
            native.undo(self.data, self.data, True, appearance.tree_digest)
        self.assertTrue(self.binary.exists())
        self.assertTrue(self.desktop.exists())
