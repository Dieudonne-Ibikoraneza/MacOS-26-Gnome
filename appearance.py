"""GNOME 51 appearance installer. All modifications are opt-in and per user."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

try:
    from gi.repository import Gio, GLib
except ImportError:
    sys.exit("System Python requires PyGObject (python3-gi on Kali).")

ROOT = Path(__file__).resolve().parent
DATA = Path(GLib.get_user_data_dir())
STATE = Path(GLib.get_user_state_dir()) / "macos26-gnome51"
BACKUP = STATE / "active.json"
INTERFACE = "org.gnome.desktop.interface"
BG = "org.gnome.desktop.background"
WM = "org.gnome.desktop.wm.preferences"
DOCK = "org.gnome.shell.extensions.dash-to-dock"
BLUR = "org.gnome.shell.extensions.blur-my-shell"
EXTENSIONS = {DOCK: "dash-to-dock@micxgx.gmail.com", BLUR: "blur-my-shell@aunetx"}
WALLPAPERS = {"red": "red-black-material-8k-t2.jpeg", "bridge": "27-Golden-Gate-Bridge.jpg",
              "abstract": "ipad-abstract-5k-m2.jpeg", "wwdc": "WWDC26_Mac.png"}
ICONS = {"dark": "MacOS-Like-Dark", "clear": "MacOS-26-Glass-Clear"}
ASSETS = {"gtk": "themes/Mac26-Local", "wallpaper": "backgrounds/Mac26-Local",
          **{key: "icons/Mac26-Local-" + key for key in ICONS}}
DOCK_VALUES = {"dock-position": "BOTTOM", "extend-height": False, "dock-fixed": False,
               "intellihide": True, "autohide": True, "dash-max-icon-size": 48,
               "force-straight-corner": False}
GLASS_VALUES = {"blur": True, "pipeline": "pipeline_liquid_glass", "pipeline-auto-mode": False,
                "static-blur": True, "override-background": True}
ALLOWED = {INTERFACE: {"color-scheme", "gtk-theme", "icon-theme", "cursor-theme"},
           WM: {"button-layout"}, BG: {"picture-uri", "picture-uri-dark", "picture-options"},
           DOCK: set(DOCK_VALUES), BLUR + ".panel": set(GLASS_VALUES),
           BLUR + ".dash-to-dock": set(GLASS_VALUES)}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def command(*args):
    return subprocess.check_output(args, text=True, env={**os.environ, "LC_ALL": "C"},
                                   timeout=12).strip()


def check_session():
    require("gnome" in os.getenv("XDG_CURRENT_DESKTOP", "").lower().split(":"),
            "Run from your GNOME desktop session.")
    version = command("gnome-shell", "--version")
    require(re.search(r"\b51(?:\.|$)", version), f"Expected GNOME Shell 51, found {version}.")
    print(version)


def extension_dir(uuid):
    roots = [DATA, *map(Path, GLib.get_system_data_dirs())]
    return next((root / "gnome-shell/extensions" / uuid for root in roots
                 if (root / "gnome-shell/extensions" / uuid / "metadata.json").is_file()), None)


def require_active(schema):
    uuid = EXTENSIONS[schema]
    folder = extension_dir(uuid)
    require(folder, f"{uuid} is missing. Install and enable a GNOME 51 version or omit this option.")
    meta = json.loads((folder / "metadata.json").read_text())
    require(meta.get("uuid") == uuid and "51" in meta.get("shell-version", []),
            f"{uuid} does not declare GNOME 51 support.")
    require(uuid in command("gnome-extensions", "list", "--active").splitlines(),
            f"Enable {uuid} in Extensions first, or omit this option.")


def settings(schema):
    source = Gio.SettingsSchemaSource.get_default()
    for prefix, uuid in EXTENSIONS.items():
        if schema == prefix or schema.startswith(prefix + "."):
            folder = extension_dir(uuid)
            if folder and (folder / "schemas/gschemas.compiled").is_file():
                source = Gio.SettingsSchemaSource.new_from_directory(
                    str(folder / "schemas"), source, False)
    spec = source.lookup(schema, True)
    require(spec and spec.get_path() == "/" + schema.replace(".", "/") + "/",
            f"Missing or unexpected schema for {schema}. Check the installed extension version.")
    return Gio.Settings.new_full(spec, None, None)


def user_value(obj, key):
    value = obj.get_user_value(key)
    return None if value is None else value.unpack()


def validate(obj, key, value):
    spec = obj.props.settings_schema
    require(key in ALLOWED.get(spec.get_id(), ()) and spec.has_key(key),
            f"Unsupported setting {spec.get_id()}.{key}")
    require(obj.is_writable(key), f"Setting locked by policy: {key}")
    if value is not None:
        field = spec.get_key(key)
        variant = GLib.Variant(field.get_value_type().dup_string(), value)
        require(field.range_check(variant), f"Unsupported value for {key}: {value!r}")
        return variant


def write(obj, key, value):
    variant = validate(obj, key, value)
    if variant is None:
        obj.reset(key)
    else:
        require(obj.set_value(key, variant), f"Cannot set {key}")
    Gio.Settings.sync()
    require(user_value(obj, key) == value, f"Could not verify {key}")


def plan(args):
    assets, changes = {}, []
    def add(schema, values):
        obj = settings(schema)
        for key, value in values.items():
            validate(obj, key, value)
            if obj.get_value(key).unpack() != value:
                changes.append([schema, key, user_value(obj, key), value])

    if args.dock:
        require_active(DOCK)
        add(DOCK, DOCK_VALUES)
    if args.glass:
        require_active(BLUR)
        base = settings(BLUR)
        require(base.props.settings_schema.has_key("pipelines") and
                "pipeline_liquid_glass" in base.get_value("pipelines").unpack(),
                "Blur my Shell has no Liquid Glass preset. Omit --glass or update the extension.")
        add(BLUR + ".panel", GLASS_VALUES)
        if args.dock:
            add(BLUR + ".dash-to-dock", GLASS_VALUES)

    interface = {"color-scheme": "prefer-dark"}
    if not args.keep_gtk:
        assets["gtk"] = ROOT / "themes/MacTahoe-Dark-alt/gtk-3.0"
        interface["gtk-theme"] = Path(ASSETS["gtk"]).name
    if args.icons != "keep":
        assets[args.icons] = ROOT / "icons" / ICONS[args.icons]
        interface["icon-theme"] = Path(ASSETS[args.icons]).name
        if not args.keep_cursor:
            interface["cursor-theme"] = interface["icon-theme"]
    add(INTERFACE, interface)
    if not args.keep_buttons:
        add(WM, {"button-layout": "close,minimize,maximize:"})
    if args.wallpaper != "keep":
        assets["wallpaper"] = ROOT / "wallpapers" / WALLPAPERS[args.wallpaper]
        uri = (DATA / ASSETS["wallpaper"] / assets["wallpaper"].name).as_uri()
        add(BG, {"picture-uri": uri, "picture-uri-dark": uri, "picture-options": "zoom"})

    for name, src in assets.items():
        dst = DATA / ASSETS[name]
        if name in ICONS or name == "gtk":
            legacy = Path.home() / (".themes" if name == "gtk" else ".icons") / dst.name
            require(not os.path.lexists(legacy), f"Conflicting theme at {legacy}")
        require(src.exists() and not src.is_symlink() and src.resolve().is_relative_to(ROOT),
                f"Missing or unsafe source: {src}")
        require(not os.path.lexists(dst), f"Refusing to overwrite {dst}")
        print(f"Copy {src.relative_to(ROOT)} -> {dst}")
    for schema, key, old, new in changes:
        before = "system default" if old is None else repr(old)
        print(f"{schema} {key}: {before} -> {new!r}")
    return assets, changes


def tree_digest(root, *, check_links=True):
    """Record names, file contents and link targets without following symlinks."""
    digest = hashlib.sha256()
    require(root.is_dir() and not root.is_symlink(), f"Unexpected asset location: {root}")
    for directory, dirs, files in os.walk(root, onerror=raise_error):
        dirs.sort()
        for entry in sorted(dirs + files):
            path = Path(directory) / entry
            digest.update(os.fsencode(path.relative_to(root)) + b"\0")
            if path.is_symlink():
                target = os.readlink(path)
                if check_links:
                    require(not os.path.isabs(target) and path.resolve().is_relative_to(root.resolve()),
                            f"External asset link: {path}")
                digest.update(b"L" + os.fsencode(target) + b"\0")
            elif path.is_dir():
                digest.update(b"D")
            else:
                require(path.is_file(), f"Unexpected asset file: {path}")
                with path.open("rb") as stream:
                    digest.update(b"F" + hashlib.file_digest(stream, "sha256").digest())
    return digest.hexdigest()


def raise_error(error):
    raise error


def copy_asset(name, src, stage):
    if name == "wallpaper":
        shutil.copyfile(src, stage / src.name)
    elif name == "gtk":
        shutil.copytree(src, stage / "gtk-3.0", symlinks=True)
    else:
        shutil.copytree(src, stage, dirs_exist_ok=True, symlinks=True,
                        ignore=shutil.ignore_patterns("icon-theme.cache", ".macos-like"))
        index = stage / "index.theme"
        require(not index.is_symlink(), "Unexpected icon index link")
        text = index.read_text().replace("Inherits=MacTahoe-blue-light,hicolor",
                                         "Inherits=Adwaita,hicolor")
        index.write_text(text.replace("Name=" + ICONS[name], "Name=" + Path(ASSETS[name]).name, 1))


def save(record):
    with tempfile.NamedTemporaryFile(mode="w", dir=STATE, delete=False) as out:
        json.dump(record, out, indent=2)
        out.flush()
        os.fsync(out.fileno())
    os.replace(out.name, BACKUP)


def restore(apply):
    if not BACKUP.exists():
        print("No active installation from this version. Nothing to restore.")
        return
    record = json.loads(BACKUP.read_text())
    require(record.get("version") == 1 and record["data"] == str(DATA),
            "Unexpected backup or XDG data directory. Keep the original environment.")
    pending = []
    for schema, key, old, installed in reversed(record["changes"]):
        require(key in ALLOWED.get(schema, ()), "Unknown setting in backup")
        try:
            obj = settings(schema)
        except (RuntimeError, GLib.Error) as exc:
            if not schema.startswith("org.gnome.shell.extensions."):
                raise
            print(f"Deferred {schema} {key}: {exc}")
            pending.append([schema, key, old, installed])
            continue
        current = user_value(obj, key)
        if current == old:
            continue
        if current != installed:
            print(f"Keeping your later change to {schema} {key}")
            continue
        before = "system default" if old is None else repr(old)
        print(f"Restore {schema} {key} -> {before}")
        if apply:
            write(obj, key, old)
    for name, expected in record["assets"].items():
        dst = DATA / ASSETS[name]
        if not os.path.lexists(dst):
            continue
        if dst.is_symlink() or not dst.is_dir() or tree_digest(dst, check_links=False) != expected:
            print(f"Keeping modified assets at {dst}")
            continue
        print(f"Remove unchanged assets at {dst}")
        if apply:
            shutil.rmtree(dst)
    if apply:
        if pending:
            record.update(changes=pending[::-1], assets={})
            save(record)
            raise RuntimeError("Other changes restored. Restore missing extension schemas and retry")
        BACKUP.unlink()
        print("Restored. Other GNOME settings and extensions were left alone.")


def install(args):
    require(not BACKUP.exists(), "Already installed. Run ./uninstall.sh before changing presets.")
    assets, changes = plan(args)
    if not args.apply:
        return
    record = {"version": 1, "data": str(DATA), "changes": [], "assets": {}}
    save(record)
    try:
        for name, src in assets.items():
            dst = DATA / ASSETS[name]
            dst.parent.mkdir(parents=True, exist_ok=True)
            print(f"Preparing {name}…", flush=True)
            with tempfile.TemporaryDirectory(dir=dst.parent, prefix=".mac26-") as tmp:
                stage = Path(tmp) / "payload"
                stage.mkdir()
                copy_asset(name, src, stage)
                fingerprint = tree_digest(stage)
                require(not os.path.lexists(dst), f"Destination appeared: {dst}")
                record["assets"][name] = fingerprint
                save(record)
                stage.rename(dst)
        for schema, key, old, new in changes:
            obj = settings(schema)
            require(user_value(obj, key) == old, f"{key} changed during installation.")
            # Journal only attempted writes, including an interrupted last write.
            record["changes"].append([schema, key, old, new])
            save(record)
            write(obj, key, new)
    except (Exception, KeyboardInterrupt):
        print("Install interrupted. Attempting automatic rollback.", file=sys.stderr)
        restore(True)
        raise
    print(f"Applied. Rollback record: {BACKUP}")


def main():
    parser = argparse.ArgumentParser(description="Preview changes unless --apply is given.")
    commands = parser.add_subparsers(dest="action", required=True)
    setup = commands.add_parser("install", description="GNOME 51 appearance • preview by default")
    setup.add_argument("--icons", choices=[*ICONS, "keep"], default="dark")
    setup.add_argument("--wallpaper", choices=[*WALLPAPERS, "keep"], default="red")
    setup.add_argument("--keep-gtk", action="store_true", help="keep current GTK theme")
    setup.add_argument("--keep-buttons", action="store_true", help="keep current button layout")
    setup.add_argument("--keep-cursor", action="store_true", help="keep current cursor")
    setup.add_argument("--dock", action="store_true", help="style an already active Dash to Dock")
    setup.add_argument("--glass", action="store_true", help="style an active Blur my Shell")
    undo = commands.add_parser("restore", description="Preview rollback by default")
    for cmd in (setup, undo):
        cmd.add_argument("--apply", action="store_true", help="make the displayed changes")
    args = parser.parse_args()
    require(os.geteuid() != 0, "Run as your desktop user, never with sudo.")
    if args.action == "install":
        check_session()
    if args.apply:
        STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
        require(not STATE.is_symlink() and STATE.stat().st_uid == os.getuid(), "Unsafe state path")
        with (STATE / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if args.action == "install":
                install(args)
            else:
                restore(True)
    else:
        if args.action == "install":
            install(args)
        else:
            restore(False)
        print("Preview only. Add --apply to make changes.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, GLib.Error, ValueError, KeyError, subprocess.SubprocessError,
            KeyboardInterrupt) as exc:
        sys.exit(f"Stopped: {exc or 'interrupted'}. If needed, retry ./uninstall.sh --apply.")
