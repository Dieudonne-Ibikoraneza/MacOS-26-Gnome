"""Optional, reversible native frame for one tested Linux desktop package."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

SOURCE = Path("/usr/lib/chatgpt")
DESKTOP = Path("/usr/share/applications/chatgpt.desktop")
SUPPORTED = "21dec494a78eafd78dee4ea1e73305b91fc7745d53ebc7bd9d362ad014f381bc"
TOOLS = Path(__file__).resolve().parent / "compatibility/codex"


def stamp(path):
    st = path.stat()
    return [st.st_dev, st.st_ino, st.st_size, st.st_ctime_ns]


def sources():
    return {name: stamp(SOURCE / name) for name in (
        "ChatGPT", "resources/app.asar", "resources/webview.asar", "resources/codex",
        "resources/linux-package-metadata.json", "resources/owl-app.ini")}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def desktop_text(target):
    launcher = str(target / "launch.py")
    if not re.fullmatch(r"[/A-Za-z0-9._ +@-]+", launcher):
        raise RuntimeError("Unsupported characters in launcher path")
    original = DESKTOP.read_text()
    if [line for line in original.splitlines() if line.startswith("Exec=")] != ["Exec=chatgpt %U"]:
        raise RuntimeError("The original ChatGPT launcher has changed.")
    return original.replace("Exec=chatgpt %U", f'Exec="{launcher}" %U')


def install(data, state, apply, save, tree_digest, flags):
    target = data / "mac26-codex"
    desktop = data / "applications/chatgpt.desktop"
    journal = state / "codex-native.json"
    if any(os.path.lexists(p) for p in (journal, target, desktop)) or desktop.parent.is_symlink():
        raise RuntimeError("A local launcher or copy already exists. Refusing to replace it.")
    before = sources()
    if digest(SOURCE / "resources/app.asar") != SUPPORTED:
        raise RuntimeError("Unsupported Codex build. Keep the system launcher.")
    text = desktop_text(target)
    print(f"Build an unofficial local copy of ChatGPT/Codex 26.1201.41126 at {target}.")
    print(f"Use {desktop} for the application menu. The original package and profiles stay in place.")
    print("Requires Node, npm and about 1.5 GB. npm may download the locked build tools.")
    if not apply:
        return
    data.mkdir(parents=True, exist_ok=True)
    desktop.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=data, prefix=".mac26-build-") as tmp:
        tools = Path(tmp) / "tools"
        tools.mkdir()
        for name in ("package.json", "package-lock.json", "build.cjs"):
            shutil.copyfile(TOOLS / name, tools / name)
        subprocess.run(["npm", "ci", "--prefer-offline", "--ignore-scripts", "--no-audit", "--no-fund"],
                       cwd=tools, check=True)
        stage = Path(tmp) / "bundle"
        stage.mkdir(mode=0o700)
        app = stage / "app"
        subprocess.run(["cp", "-a", "--reflink=auto", str(SOURCE), str(app)], check=True)
        subprocess.run(["node", "build.cjs", str(app)], cwd=tools, check=True)
        if before != sources():
            raise RuntimeError("The installed app changed during the build.")
        shutil.copyfile(TOOLS / "launch.py", stage / "launch.py")
        (stage / "launch.py").chmod(0o700)
        manifest = dict(system=before, flags=flags, binary=stamp(app / "ChatGPT"),
                        archive=digest(app / "resources/app.asar"))
        (stage / "source.json").write_text(json.dumps(manifest))
        entry = Path(tmp) / desktop.name
        entry.write_text(text)
        subprocess.run(["desktop-file-validate", str(entry)], check=True)
        record = dict(data=str(data), desktop=digest(entry), bundle=tree_digest(stage))
        if any(os.path.lexists(p) for p in (target, desktop, journal)):
            raise RuntimeError("Launcher destination changed during installation.")
        save(record, journal)
        try:
            stage.rename(target)
            os.link(entry, desktop)
        except (OSError, KeyboardInterrupt):
            if target.exists() and not stage.exists() and not desktop.exists():
                target.rename(stage)
            if stage.exists():
                journal.unlink()
            raise
    print("Installed. Quit the app completely, then open ChatGPT from the applications menu.")


def undo(data, state, apply, tree_digest):
    journal = state / "codex-native.json"
    if not journal.exists():
        return
    target = data / "mac26-codex"
    desktop = data / "applications/chatgpt.desktop"
    record = json.loads(journal.read_text())
    if (record["data"] != str(data) or desktop.is_symlink() or desktop.parent.is_symlink()
            or (desktop.exists() and digest(desktop) != record["desktop"])):
        raise RuntimeError("Keeping a changed ChatGPT launcher. Check your user applications directory.")
    print("Restore the official ChatGPT launcher and remove the unchanged local build.")
    if apply:
        desktop.unlink(missing_ok=True)
        if os.path.lexists(target):
            if target.is_symlink() or tree_digest(target, check_links=False) != record["bundle"]:
                raise RuntimeError(f"Keeping the changed local build at {target}")
            shutil.rmtree(target)
        journal.unlink()
