"""GNOME 51 appearance installer. All modifications are opt-in and per user."""
import argparse
from contextlib import ExitStack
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


BROWSER_APPS = ("com.brave.Browser", "com.google.Chrome", "org.chromium.Chromium",
                "com.microsoft.Edge", "com.vivaldi.Vivaldi", "com.microsoft.VSCode")


def flatpak_config(app):
    require(re.fullmatch(r"[A-Za-z0-9_-]+(?:[.][A-Za-z0-9_-]+){2,}", app), "Invalid Flatpak ID")
    root = Path.home() / ".var/app" / app / "config"
    require(root.resolve() == root, f"Refusing linked Flatpak config: {root}")
    return root


def asset_path(name):
    if name.startswith("flatpak/"):
        return flatpak_config(name.split("/", 1)[1]) / "mac26-controls"
    return DATA / ASSETS[name]


def control_css(version, asset="controls"):
    from base64 import b64encode
    chunks = ["", CSS_MARKER.decode()]
    for name in ("close", "minimize", "maximize", "restore"):
        selectors = (["windowcontrols button." + name, "windowcontrols button." + name + ".image-button"]
                     if version == "4.0" else ["button.titlebutton." + name,
                                              "headerbar button.titlebutton." + name])
        if name == "restore":
            selectors.extend("window.maximized " + item.replace(".restore", ".maximize")
                             for item in list(selectors))
        def rule(suffix, body):
            chunks.append(",\n".join(s + suffix for s in selectors) + " { " + body + " }")
        def image(hover):
            icon = "maximize" if name == "restore" and not hover else name
            filename = icon + ("-hover" if hover else "") + ".svg"
            # GTK 3 needs file URLs, GTK 4 can embed SVG data directly.
            if version == "3.0":
                url = (asset_path(asset) / filename).as_uri()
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
    root = CONFIG
    if "/" in version:
        app, version = version.split("/", 1)
        root = flatpak_config(app)
    require(version in ("3.0", "4.0"), "Unknown GTK version")
    path = root / ("gtk-" + version) / "gtk.css"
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


def load_layer(path):
    if not path.exists():
        return dict(version=1, data=str(DATA), config=str(CONFIG), assets={}, changes=[], css={})
    record = json.loads(path.read_text())
    require(record.get("version") == 1 and record.get("data") == str(DATA)
            and record.get("config") == str(CONFIG), "Use the original account and XDG paths.")
    return record


def stock_subset(dst, stage, name):
    # Allow recovery from an interrupted copy, but never discard extra or edited files.
    legacy = json.loads((ROOT / "reference/widgets-v1.json").read_text()) if name == "widgets" else {}
    for path in dst.rglob("*"):
        rel = path.relative_to(dst)
        source = stage / rel
        if path.is_symlink():
            return False
        if path.is_dir() and source.is_dir():
            continue
        if not path.is_file():
            return False
        data = path.read_bytes()
        if source.is_file() and data == source.read_bytes():
            continue
        known = legacy.get(str(rel), [])
        if isinstance(known, str):
            known = [known]
        if hashlib.sha256(data).hexdigest() not in known:
            return False
    return True


class Upgrade:
    """Check live state and preserve the first rollback value for each managed item."""
    def __init__(self, args, stack):
        self.args = args
        self.stack = stack
        self.layers = {path: load_layer(path) for path in (EXTRA, COMPAT)}
        self.changed = False
        self.widgets = False
        self.default = COMPAT if args.action == "compat" else EXTRA

    def owner(self, section, key, default=None):
        for record in self.layers.values():
            if key in record[section]:
                return record
        return self.layers[default or self.default]

    def asset(self, name, src, default=None):
        dst = asset_path(name)
        require(src.exists() and not src.is_symlink() and src.resolve().is_relative_to(ROOT),
                f"Missing or unsafe source: {src}")
        require(not dst.is_symlink() and (not dst.exists() or dst.is_dir()),
                f"Refusing to overwrite {dst}")
        record = self.owner("assets", name, default)
        # Compile in scratch space so even a missing compiled schema is detected.
        scratch = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        stage = scratch / "new"
        stage.mkdir()
        copy_asset(name, src, stage)
        expected = tree_digest(stage)
        current = tree_digest(dst) if dst.exists() else None
        if current == expected:
            return
        if current is not None and current != record["assets"].get(name):
            require(name in record["assets"] and stock_subset(dst, stage, name),
                    f"Keeping unmanaged or edited files in {dst}. Check them before updating.")
        print(f"{'Repair' if current else 'Install'} {dst}")
        self.changed = True
        self.widgets |= name == "widgets"
        if not self.args.apply:
            return
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = Path(self.stack.enter_context(tempfile.TemporaryDirectory(dir=dst.parent)))
        shutil.copytree(stage, tmp / "new", symlinks=True)
        require((tree_digest(dst) if os.path.lexists(dst) else None) == current,
                f"Files changed during upgrade: {dst}")
        if current is not None:
            dst.rename(tmp / "old")
            self.undo.callback((tmp / "old").rename, dst)
        (tmp / "new").rename(dst)
        self.undo.callback(dst.rename, tmp / "new")
        record["assets"][name] = expected

    def file(self, path, before, after):
        print(f"Update {path}")
        self.changed = True
        if self.args.apply:
            existed = path.exists()
            require((path.read_bytes() if existed else b"") == before, f"Changed during upgrade: {path}")
            replace_css(path, after)
            if existed:
                self.undo.callback(replace_css, path, before)
            else:
                self.undo.callback(path.unlink, missing_ok=True)

    def styles(self, app=None):
        asset = "flatpak/" + app if app else "controls"
        default = COMPAT if app else self.default
        for version in ("3.0", "4.0"):
            key = app + "/" + version if app else version
            path = css_path(key)
            data = path.read_bytes() if path.exists() else b""
            record = self.owner("css", key, default)
            prev = record["css"].get(key, {})
            block = control_css(version, asset)
            if block in data:
                continue
            if CSS_MARKER in data:
                old = prev.get("block", "").encode()
                if not old or data.count(old) != 1 or data.count(CSS_MARKER) != 1:
                    print(f"Keeping edited control rules in {path}")
                    continue
                after = data.replace(old, block, 1)
            else:
                after = data + block
            record["css"][key] = dict(block=block.decode(), existed=prev.get("existed", path.exists()),
                                       digest=hashlib.sha256(data).hexdigest())
            self.file(path, data, after)
        self.asset(asset, ROOT / "reference/controls", default)

    def setting(self, schema, key, target):
        obj = settings(schema)
        if obj.get_value(key).unpack() == target:
            return
        validate(obj, key, target)
        old = user_value(obj, key)
        print(f"Set {schema} {key} to {target}")
        self.changed = True
        if not self.args.apply:
            return
        for record in self.layers.values():
            for change in record["changes"]:
                if change[:2] == [schema, key]:
                    # The extension list may contain newly enabled third-party extensions.
                    if schema == SHELL:
                        change[2] = old
                    change[3] = target
                    break
            else:
                continue
            break
        else:
            self.layers[self.default]["changes"].append([schema, key, old, target])
        self.undo.callback(write, obj, key, old)
        write(obj, key, target)

    def desktop(self):
        shell = settings(SHELL)
        enabled = list(shell.get_strv("enabled-extensions"))
        require("liquidglass-widgets@local" not in enabled, "Disable the older Liquid Glass Widgets first.")
        require(shutil.which("glib-compile-schemas"), "Install libglib2.0-bin for glib-compile-schemas.")
        require(extension_dir(UUID) in (None, asset_path("widgets")), "Conflicting system widget extension.")
        self.asset("widgets", ROOT / "reference/widgets")
        if shell.get_boolean("disable-user-extensions") or UUID in shell.get_strv("disabled-extensions"):
            print("Widgets disabled by user settings. Enable Mac26 Desktop Widgets in Extensions.")
        elif UUID not in enabled:
            self.setting(SHELL, "enabled-extensions", [*enabled, UUID])
        if "ding@rastersoft.com" in enabled:
            print("Desktop Icons NG detected. Widgets track the desktop window as it starts.")
        calendar_dependencies()
        if self.args.keep_wallpaper:
            self.layers[EXTRA]["keep_wallpaper"] = True
            return
        if self.layers[EXTRA].get("keep_wallpaper"):
            return
        src = ROOT / "reference/montclair_dark.webp"
        installed = "montclair" in self.layers[EXTRA]["assets"]
        self.asset("montclair", src)
        if not installed:
            for key in ("picture-uri", "picture-uri-dark"):
                self.setting(BG, key, (asset_path("montclair") / src.name).as_uri())
            self.setting(BG, "picture-options", "zoom")

    def applications(self):
        record = self.layers[COMPAT]
        helper = compat_module()
        for app in sorted(set(BROWSER_APPS).union(self.args.flatpak)):
            cfg = flatpak_config(app)
            if cfg.is_dir():
                self.styles(app)
            elif app in self.args.flatpak:
                raise RuntimeError(f"No existing Flatpak configuration at {cfg}")
        edits = helper.plan_apps(ROOT, CONFIG, self.args, record)
        for info, after in edits:
            path = helper.edit_path(info, CONFIG)
            before = helper.regular(path)
            require(helper.digest(before) == info["before"], f"Changed while checking {path}")
            self.file(path, before, after)
            existing = record.setdefault("edits", [])
            existing[:] = [e for e in existing if e["path"] != info["path"]]
            existing.append(info)
        if not COMPAT.exists():
            self.changed = True

    def run(self):
        args = self.args
        full = args.action == "upgrade"
        apps = not full or not (args.buttons_only or args.widgets_only)
        if apps and retire_panel(self.layers[COMPAT], args.apply):
            self.changed = True
        with ExitStack() as undo:
            self.undo = undo
            if not full or not args.widgets_only:
                self.styles()
                self.setting(WM, "button-layout", "close,minimize,maximize:")
            if full and not args.buttons_only:
                self.desktop()
            if apps:
                self.applications()
            if args.apply:
                for path, record in self.layers.items():
                    if record == load_layer(path) and (path.exists() or path != COMPAT or not apps):
                        continue
                    if path.exists():
                        undo.callback(replace_css, path, path.read_bytes())
                    else:
                        undo.callback(path.unlink, missing_ok=True)
                    save(record, path)
            undo.pop_all()
        if not self.changed:
            print("Requested upgrades already applied. No files need updating.")
        elif args.apply:
            print("Applied. Fully quit and reopen affected applications.")
            if self.widgets:
                print("Sign out and back in once to load the updated widget code.")


def calendar_dependencies():
    try:
        import gi
        for namespace, version in (("ECal", "2.0"), ("EDataServer", "1.2"), ("ICalGLib", "3.0")):
            gi.require_version(namespace, version)
    except (ValueError, RuntimeError) as error:
        print(f"Calendar unavailable: {error}. On Kali install evolution-data-server and gir1.2-ecal-2.0.")
        return False
    return True


def check_calendar():
    require(calendar_dependencies(), "Calendar dependencies are missing.")
    days = 30
    schema = asset_path("widgets") / "schemas"
    if (schema / "gschemas.compiled").is_file():
        key = "org.gnome.shell.extensions.mac26-widgets"
        def read(name):
            return int(command("gsettings", "--schemadir", str(schema), "get", key, name))
        if not read("calendar-layout"):
            print("Month-only layout selected. Select Wide in Widget Settings to see events.")
        days = {0: 7, 1: 14, 2: 30, 3: 60}.get(read("calendar-lookahead"), 30)
    today = GLib.DateTime.new_now_local()
    start = GLib.DateTime.new_local(today.get_year(), today.get_month(), today.get_day_of_month(), 0, 0, 0)
    result = subprocess.run(["/usr/bin/python3", "-I", "-B", str(ROOT / "reference/widgets/helpers/calendar_events.py"),
                             str(start.to_unix()), str(start.add_days(days).to_unix()), "--counts"],
                            capture_output=True, text=True, timeout=95)
    require(result.returncode == 0, "Cannot query Evolution Data Server. Check your GNOME session and calendar services.")
    counts = json.loads(result.stdout)
    print(f"Selected calendars: {counts['sources']}. Failed reads: {counts['failures']}. "
          f"Events over {days} days: {counts['count']}.")
    if not counts["sources"] or not counts["count"]:
        print("Check selected calendars, account sync and upcoming dates in GNOME Calendar.")
    require(not counts["failures"], "Some calendars could not be read. Check account connectivity.")


def upgrade(args):
    with ExitStack() as stack:
        Upgrade(args, stack).run()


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
    if name == "controls" or name.startswith("flatpak/"):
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
        dst = asset_path(name)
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
    apply_plan(assets, changes, BACKUP)


def apply_plan(assets, changes, journal):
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
    extra.add_argument("--check-calendar", action="store_true", help="read only calendar status and event counts")
    extra.add_argument("--keep-wallpaper", action="store_true")
    extra.add_argument("--undo", action="store_true", help="restore only the upgrade")
    extra.add_argument("--firefox", action="store_true", help="include the closed default Firefox profile")
    compat = commands.add_parser("compat", description="Preview compatibility changes unless --apply is given.")
    compat.add_argument("--undo", action="store_true", help="remove only the compatibility upgrade")
    compat.add_argument("--codex", action="store_true", help="install a local native-frame copy for the tested Linux Codex package")
    compat.add_argument("--xwayland", action="store_true", help="use XWayland for the local Codex copy only (less isolation)")
    compat.add_argument("--firefox", action="store_true", help="style the closed default Firefox profile directly")
    for cmd in (extra, compat):
        cmd.add_argument("--flatpak", action="append", default=[], metavar="APP_ID",
                         help="also install GTK rules in this existing Flatpak config")
    for cmd in (setup, undo, extra, compat):
        cmd.add_argument("--apply", action="store_true", help="make the displayed changes")
    args = parser.parse_args()
    require(os.geteuid() != 0, "Run as your desktop user, never with sudo.")
    if args.action == "upgrade" and args.check_calendar:
        require(not args.apply and not args.undo, "--check-calendar is read-only. Use it separately.")
        check_calendar()
        return
    if args.action == "upgrade" and (args.buttons_only or args.widgets_only):
        require(not args.firefox and not args.flatpak, "Use app options with a full upgrade.")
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
                    upgrade(args)
        elif COMPAT.exists() and args.action == "install":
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
