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


CONFIG = Path(GLib.get_user_config_dir())
EXTRA = STATE / "reference.json"
SHELL = "org.gnome.shell"
UUID = "mac26-widgets@local"
ASSETS.update(controls="mac26/controls", widgets="gnome-shell/extensions/" + UUID, montclair="backgrounds/Mac26-Montclair")
ALLOWED[SHELL] = {"enabled-extensions"}
COMPAT = STATE / "compatibility.json"
PANEL_ID = "mac26-controls@local"
ASSETS["panel"] = "gnome-shell/extensions/" + PANEL_ID
CSS_MARKER = b"/* Mac26 traffic lights v1 */"


def control_css(version):
    from base64 import b64encode
    chunks = ["", CSS_MARKER.decode()]
    for name in ("close", "minimize", "maximize"):
        selectors = (["windowcontrols button." + name, "windowcontrols button." + name + ".image-button"]
                     if version == "4.0" else ["button.titlebutton." + name,
                                              "headerbar button.titlebutton." + name])
        def rule(suffix, body):
            chunks.append(",\n".join(s + suffix for s in selectors) + " { " + body + " }")
        def image(hover):
            filename = name + ("-hover" if hover else "") + ".svg"
            # GTK 3 needs file URLs, GTK 4 can embed SVG data directly.
            if version == "3.0":
                url = (DATA / ASSETS["controls"] / filename).as_uri()
            else:
                svg = (ROOT / "reference/controls" / filename).read_bytes()
                url = "data:image/svg+xml;base64," + b64encode(svg).decode()
            return f'background-image: url("{url}");'
        rule("", "min-height: 20px; min-width: 20px; padding: 0; margin: 0 2px; "
             "border: none; border-radius: 50%; box-shadow: none; background-color: transparent; "
             "background-position: center; background-size: 16px 16px; background-repeat: no-repeat; "
             "opacity: 1; color: transparent; transition: none; " + image(False))
        rule(" image", "opacity: 0;")
        rule(":backdrop", "opacity: 1; " + image(False))
        for state in (":hover", ":backdrop:hover", ":active"):
            rule(state, "background-color: transparent; box-shadow: none; " + image(True))
    return ("\n".join(chunks) + "\n/* End Mac26 traffic lights */\n").encode()


def css_path(version):
    require(version in ("3.0", "4.0"), "Unknown GTK version")
    path = CONFIG / ("gtk-" + version) / "gtk.css"
    require(not path.is_symlink() and not path.parent.is_symlink() and
            (not path.exists() or (path.is_file() and path.stat().st_nlink == 1)),
            f"Refusing to replace linked or special GTK config: {path}")
    return path


def replace_css(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        if path.exists():
            os.fchmod(temp.fileno(), path.stat().st_mode & 0o777)
        temp.write(data)
        temp.flush()
        os.fsync(temp.fileno())
    os.replace(temp.name, path)


def restore_controls(record, apply):
    require(record.get("config") == str(CONFIG), "Use the original XDG config directory")
    for version, info in record.get("css", {}).items():
        path = css_path(version)
        if not path.exists():
            continue
        data = path.read_bytes()
        block = info["block"].encode()
        if block not in data:
            if CSS_MARKER in data:
                print(f"Keeping edited control rules in {path}")
            continue
        print(f"Remove only Mac26 control rules from {path}")
        if apply:
            remaining = data.replace(block, b"", 1)
            if not remaining and not info["existed"]:
                path.unlink()
            else:
                replace_css(path, remaining)


def compat_module(name="compat_support"):
    # Standalone older upgrade packages don't include the compatibility module.
    import importlib.util
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location(name, ROOT / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def retire_panel(record, apply):
    """Migrate the old compatibility layer without reverting app settings."""
    if "panel" not in record["assets"]:
        return False
    shell = settings(SHELL)
    enabled = list(shell.get_strv("enabled-extensions"))
    print("Retire the old Mac26 panel controls, keeping other extensions.")
    if PANEL_ID in enabled:
        remaining = [item for item in enabled if item != PANEL_ID]
        validate(shell, "enabled-extensions", remaining)
        if apply:
            write(shell, "enabled-extensions", remaining)
    dst = DATA / ASSETS["panel"]
    if os.path.lexists(dst):
        if dst.is_symlink() or not dst.is_dir() or tree_digest(dst, check_links=False) != record["assets"]["panel"]:
            print(f"Keeping modified extension files at {dst}")
        elif apply:
            shutil.rmtree(dst)
    del record["assets"]["panel"]
    record["changes"] = [c for c in record["changes"] if c[:2] != [SHELL, "enabled-extensions"]]
    if apply:
        save(record, COMPAT)
    return True


def compatibility(args):
    if COMPAT.exists():
        record = json.loads(COMPAT.read_text())
        require(record.get("version") == 1 and record["data"] == str(DATA)
                and record.get("config") == str(CONFIG), "Use the original account and XDG paths.")
        migrated = retire_panel(record, args.apply)
        if args.firefox and not any("preferences" in e for e in record.get("edits", [])):
            edits = compat_module().firefox_edits(ROOT, CONFIG)
            for info, _ in edits:
                print("Update " + info["path"])
            if args.apply:
                previous = list(record.get("edits", []))
                try:
                    for info, after in edits:
                        record.setdefault("edits", []).append(info)
                        save(record, COMPAT)
                        compat_module().apply_edit(info, after, CONFIG, replace_css)
                except (Exception, KeyboardInterrupt):
                    compat_module().restore_edits({"edits": record["edits"][len(previous):]},
                                                  CONFIG, True, replace_css)
                    record["edits"] = previous
                    save(record, COMPAT)
                    raise
        elif not migrated:
            print("In-window compatibility already applied.")
        return
    assets, changes, css = {}, [], {}
    for version in ("3.0", "4.0"):
        path = css_path(version)
        data = path.read_bytes() if path.exists() else b""
        if CSS_MARKER not in data:
            css[version] = {"block": control_css(version).decode(), "existed": path.exists(),
                            "digest": hashlib.sha256(data).hexdigest()}
            print(f"Add Mac26 controls to {path}")
    if "3.0" in css:
        require(not os.path.lexists(DATA / ASSETS["controls"]), "Existing GTK control files found.")
        assets["controls"] = ROOT / "reference/controls"
    wm = settings(WM)
    layout = "close,minimize,maximize:"
    if wm.get_string("button-layout") != layout:
        validate(wm, "button-layout", layout)
        changes.append([WM, "button-layout", user_value(wm, "button-layout"), layout])
        print("Place GTK window controls on the left.")
    edits = compat_module().plan_apps(ROOT, CONFIG, args)
    for info, _ in edits:
        print("Update " + info["path"])
    if args.apply:
        apply_plan(assets, changes, COMPAT, css, edits)


def upgrade(args):
    require(not EXTRA.exists(), "Upgrade already applied. Use ./upgrade.sh --undo first.")
    assets, changes, css = {}, [], {}
    def add(schema, key, target):
        obj = settings(schema)
        validate(obj, key, target)
        if obj.get_value(key).unpack() != target:
            changes.append([schema, key, user_value(obj, key), target])
            print(f"Set {key} to {target}")
    if not args.widgets_only:
        assets["controls"] = ROOT / "reference/controls"
        for version in ("3.0", "4.0"):
            path = css_path(version)
            data = path.read_bytes() if path.exists() else b""
            require(CSS_MARKER not in data, f"Control rules already present: {path}")
            css[version] = {"block": control_css(version).decode(), "existed": path.exists(),
                            "digest": hashlib.sha256(data).hexdigest()}
            print(f"Append colored buttons and hover symbols to {path}")
        add(WM, "button-layout", "close,minimize,maximize:")
    if not args.buttons_only:
        shell = settings(SHELL)
        enabled = list(shell.get_strv("enabled-extensions"))
        require("liquidglass-widgets@local" not in enabled,
                "Disable the older Liquid Glass Widgets extension first to avoid conflicting widgets.")
        require(not shell.get_boolean("disable-user-extensions"),
                "User extensions are turned off. Enable them in Extensions or use --buttons-only.")
        require(UUID not in shell.get_strv("disabled-extensions"),
                "Mac26 Widgets is explicitly disabled. Remove its disabled entry before reinstalling.")
        require(shutil.which("glib-compile-schemas"), "Install libglib2.0-bin for glib-compile-schemas.")
        require(not extension_dir(UUID), "An existing Mac26 Widgets installation was found.")
        assets["widgets"] = ROOT / "reference/widgets"
        command("glib-compile-schemas", "--strict", "--dry-run", str(assets["widgets"] / "schemas"))
        print("Add 13 desktop widgets. Calendar and player data are local. Weather uses Open-Meteo (Paris).")
        if "ding@rastersoft.com" in enabled:
            print("Desktop Icons NG can intercept widget clicks. It will be left enabled.")
        if not args.keep_wallpaper:
            assets["montclair"] = ROOT / "reference/montclair_dark.webp"
            uri = (DATA / ASSETS["montclair"] / assets["montclair"].name).as_uri()
            for key in ("picture-uri", "picture-uri-dark"):
                add(BG, key, uri)
            add(BG, "picture-options", "zoom")
        if UUID not in enabled:
            add(SHELL, "enabled-extensions", [*enabled, UUID])
    for name, src in assets.items():
        require(src.exists() and not src.is_symlink() and src.resolve().is_relative_to(ROOT),
                f"Missing or unsafe source: {src}")
        require(not os.path.lexists(DATA / ASSETS[name]), f"Refusing to overwrite {DATA / ASSETS[name]}")
    if args.apply:
        apply_plan(assets, changes, EXTRA, css)
        print("Reopen GTK apps for the buttons. Sign out and back in once for new widgets.")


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
    if name == "controls":
        shutil.copytree(src, stage, dirs_exist_ok=True, symlinks=True)
    elif name == "widgets":
        shutil.copytree(src, stage, dirs_exist_ok=True, symlinks=True)
        command("glib-compile-schemas", "--strict", str(stage / "schemas"))
    elif name in ("wallpaper", "montclair"):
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


def save(record, journal):
    with tempfile.NamedTemporaryFile(mode="w", dir=STATE, delete=False) as out:
        json.dump(record, out, indent=2)
        out.flush()
        os.fsync(out.fileno())
    os.replace(out.name, journal)


def restore(apply, journal=BACKUP):
    if not journal.exists():
        print("No active installation from this version. Nothing to restore.")
        return
    record = json.loads(journal.read_text())
    require(record.get("version") == 1 and record["data"] == str(DATA),
            "Unexpected backup or XDG data directory. Keep the original environment.")
    if journal == COMPAT:
        require(record.get("config") == str(CONFIG), "Use the original config directory.")
        compat_module().restore_edits(record, CONFIG, apply, replace_css)
    if journal in (EXTRA, COMPAT):
        restore_controls(record, apply)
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
        if schema == SHELL:
            require(journal in (EXTRA, COMPAT) and key == "enabled-extensions", "Unexpected extension change")
            uuid = PANEL_ID if journal == COMPAT else UUID
            if uuid not in (current or []):
                continue
            if current != installed:
                old = [item for item in current if item != uuid]
                installed = current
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
            save(record, journal)
            raise RuntimeError("Other changes restored. Restore missing extension schemas and retry")
        journal.unlink()
        print("Restored. Other GNOME settings and extensions were left alone.")


def install(args):
    require(not BACKUP.exists(), "Already installed. Run ./uninstall.sh before changing presets.")
    assets, changes = plan(args)
    if not args.apply:
        return
    apply_plan(assets, changes, BACKUP, {})


def apply_plan(assets, changes, journal, css, edits=()):
    record = {"version": 1, "data": str(DATA), "changes": [], "assets": {},
              "config": str(CONFIG), "css": {}}
    save(record, journal)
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
                save(record, journal)
                stage.rename(dst)
        for version, info in css.items():
            path = css_path(version)
            data = path.read_bytes() if path.exists() else b""
            require(hashlib.sha256(data).hexdigest() == info["digest"] and path.exists() == info["existed"],
                    f"Settings changed during installation: {path}")
            record["css"][version] = info
            save(record, journal)
            replace_css(path, data + info["block"].encode())
        for info, after in edits:
            record.setdefault("edits", []).append(info)
            save(record, journal)
            compat_module().apply_edit(info, after, CONFIG, replace_css)
        for schema, key, old, new in changes:
            obj = settings(schema)
            require(user_value(obj, key) == old, f"{key} changed during installation.")
            # Journal only attempted writes, including an interrupted last write.
            record["changes"].append([schema, key, old, new])
            save(record, journal)
            write(obj, key, new)
    except (Exception, KeyboardInterrupt):
        print("Install interrupted. Attempting automatic rollback.", file=sys.stderr)
        restore(True, journal)
        raise
    print(f"Applied. Rollback record: {journal}")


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
    extra = commands.add_parser("upgrade", description="Add the 01-desktop-widgets layout and colored GTK buttons.")
    choice = extra.add_mutually_exclusive_group()
    choice.add_argument("--buttons-only", action="store_true", help="skip the wallpaper and widgets")
    choice.add_argument("--widgets-only", action="store_true", help="leave GTK controls alone")
    extra.add_argument("--keep-wallpaper", action="store_true")
    extra.add_argument("--undo", action="store_true", help="restore only the upgrade")
    compat = commands.add_parser("compat", description="Preview compatibility changes unless --apply is given.")
    compat.add_argument("--undo", action="store_true", help="remove only the compatibility upgrade")
    compat.add_argument("--codex", action="store_true", help="install a local native-frame copy for the tested Linux Codex package")
    compat.add_argument("--xwayland", action="store_true", help="use XWayland for the local Codex copy only (less isolation)")
    compat.add_argument("--firefox", action="store_true", help="style the closed default Firefox profile directly")
    for cmd in (setup, undo, extra, compat):
        cmd.add_argument("--apply", action="store_true", help="make the displayed changes")
    args = parser.parse_args()
    require(os.geteuid() != 0, "Run as your desktop user, never with sudo.")
    def dispatch():
        if args.action == "compat":
            require(not args.xwayland or args.codex, "--xwayland requires --codex")
            require(not (args.codex and args.firefox), "Apply Firefox and Codex separately.")
        if args.action == "restore" or (args.action == "compat" and args.undo):
            if (STATE / "codex-native.json").exists():
                compat_module("codex_native").undo(DATA, STATE, args.apply, tree_digest)
            if args.action == "compat" and args.codex:
                return
        if args.action == "restore":
            had_compat = COMPAT.exists()
            if had_compat:
                restore(args.apply, COMPAT)
            had_extra = EXTRA.exists()
            if had_extra:
                restore(args.apply, EXTRA)
            if BACKUP.exists() or not (had_extra or had_compat):
                restore(args.apply)
        elif args.action == "compat":
            if args.undo:
                restore(args.apply, COMPAT)
            else:
                check_session()
                if args.codex:
                    require(COMPAT.exists(), "Run ./compat.sh --apply first.")
                    require("panel" not in json.loads(COMPAT.read_text())["assets"],
                            "Retire old controls with ./compat.sh --apply first.")
                    mode = "x11" if args.xwayland else "wayland"
                    if args.xwayland:
                        print("Only this copy uses XWayland. Other X11 clients can access its window and input.")
                    compat_module("codex_native").install(DATA, STATE, args.apply, save, tree_digest,
                                                         ["--ozone-platform=" + mode, "--gtk-version=3"])
                else:
                    compatibility(args)
        elif COMPAT.exists():
            raise RuntimeError("Undo the compatibility layer with ./compat.sh --undo --apply first")
        elif args.action == "upgrade" and args.undo:
            restore(args.apply, EXTRA)
        else:
            check_session()
            if args.action == "install":
                require(not EXTRA.exists(), "Apply the base theme before the upgrade.")
                install(args)
            else:
                upgrade(args)
    if args.apply:
        STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
        require(not STATE.is_symlink() and STATE.stat().st_uid == os.getuid(), "Unsafe state path")
        with (STATE / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            dispatch()
    else:
        dispatch()
        print("Preview only. Add --apply to make changes.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, GLib.Error, ValueError, KeyError, subprocess.SubprocessError,
            KeyboardInterrupt) as exc:
        sys.exit(f"Stopped: {exc or 'interrupted'}. Preview rollback with ./compat.sh --undo, ./upgrade.sh --undo or ./uninstall.sh as appropriate.")
