"""App-specific title bar configuration. Only journal the values we change."""
import configparser
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re

CODE_KEY = "window.titleBarStyle"
FIREFOX_PREFS = {
    "toolkit.legacyUserProfileCustomizations.stylesheets": "true",
    "browser.tabs.inTitlebar": "1",
}


def regular(path):
    if path.is_symlink() or path.parent.is_symlink() or (path.exists() and
            (not path.is_file() or path.stat().st_nlink != 1 or path.stat().st_uid != os.getuid())):
        raise RuntimeError(f"Refusing linked, shared or special file: {path}")
    return path.read_bytes() if path.exists() else b""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def firefox_dirs(config):
    return (config / "mozilla/firefox", Path.home() / ".mozilla/firefox")


def firefox_profile(config):
    for root in firefox_dirs(config):
        ini = root / "profiles.ini"
        if not ini.is_file() or root.is_symlink():
            continue
        profiles = configparser.ConfigParser(interpolation=None)
        profiles.read_string(regular(ini).decode("utf-8-sig"))
        defaults = {profiles[s].get("Default") for s in profiles
                    if s.startswith("Install") and profiles[s].get("Default")}
        if not defaults:
            defaults = {profiles[s].get("Path") for s in profiles
                        if s.startswith("Profile") and profiles[s].get("Default") == "1"}
        if len(defaults) != 1:
            continue
        name = defaults.pop()
        if not name or Path(name).name != name or name in (".", ".."):
            continue
        folder = root / name
        if not folder.is_symlink() and (folder / "prefs.js").is_file():
            return folder
    return None


def check_closed(folder):
    lock = folder / ".parentlock"
    if lock.is_file() and not lock.is_symlink():
        with lock.open("rb") as f:
            try:
                fcntl.lockf(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError("Quit Firefox completely before changing its profile.") from None
    if os.path.lexists(folder / "lock") or lock.is_symlink():
        raise RuntimeError("Firefox profile is locked. Quit Firefox and retry.")


def preference(text, key):
    return re.search(r'(?m)^user_pref\("' + re.escape(key) + r'",\s*(true|false|-?\d+)\);[ \t]*\r?$', text)


def firefox_edits(root, config):
    profile = firefox_profile(config)
    if not profile:
        raise RuntimeError("Could not identify one local default Firefox profile.")
    check_closed(profile)
    css = profile / "chrome/userChrome.css"
    prefs = profile / "prefs.js"
    content = regular(css)
    settings = regular(prefs).decode()
    userjs = regular(profile / "user.js").decode()
    if any(k in userjs for k in FIREFOX_PREFS):
        raise RuntimeError("Firefox user.js already manages the title bar or custom CSS.")
    if b"Mac26 Firefox title controls" in content:
        raise RuntimeError("Firefox already has Mac26 title bar rules.")
    custom = preference(settings, next(iter(FIREFOX_PREFS)))
    if not (custom and custom[1] == "true") and (content.strip() or
            regular(css.with_name("userContent.css")).strip()):
        raise RuntimeError("Existing inactive Firefox custom styles found. Leaving them disabled.")
    if settings and not settings.endswith("\n"):
        raise RuntimeError("Unexpected Firefox preferences format.")
    block = "\n" + (root / "compatibility/userChrome.css").read_text() + "\n"
    edits = [make_edit(css, content, content + block.encode(), {"block": block})]
    old = {}
    original = settings
    for key, value in FIREFOX_PREFS.items():
        found = preference(settings, key)
        if found and found[1] == value:
            continue
        if not found and key in settings:
            raise RuntimeError(f"Unexpected preference format for {key}")
        old[key] = found[0] if found else None
        line = f'user_pref("{key}", {value});'
        settings = (settings[:found.start()] + line + settings[found.end():]
                    if found else settings + line + "\n")
    if old:
        edits.append(make_edit(prefs, original.encode(), settings.encode(), {"preferences": old}))
    return edits


def make_edit(path, before, after, info):
    return (dict(info, path=str(path), before=digest(before), existed=path.exists()), after)


def code_edit(config):
    """Insert one property without rewriting JSONC comments, indentation or trailing commas."""
    path = config / "Code/User/settings.json"
    if not path.is_file():
        raise RuntimeError("No regular VS Code user settings file found.")
    data = regular(path)
    text = data.decode()
    # Ignore comments while retaining exact source offsets for the insertion.
    lexer = r'"(?:[^"\\]|\\.)*"|//[^\n]*|/\*.*?\*/'
    clean = re.sub(lexer, lambda m: m[0] if m[0].startswith('"') else ' ' * len(m[0]),
                   text, flags=re.S)
    start = re.match(r'^\ufeff?\s*\{', clean)
    if not start or not clean.rstrip().endswith("}"):
        raise RuntimeError("Unknown VS Code settings format.")
    found = re.search(r'"window\.titleBarStyle"\s*:\s*"([^"]+)"', clean)
    if found and found[1] == "native":
        return []
    if CODE_KEY in clean:
        raise RuntimeError("Keeping your explicit VS Code title bar setting.")
    nl = "\r\n" if "\r\n" in text else "\n"
    comma = "" if clean[start.end():].strip() == "}" else ","
    block = nl + '    "window.titleBarStyle": "native"' + comma
    after = text[:start.end()] + block + text[start.end():]
    return [make_edit(path, data, after.encode(), {"block": block})]


def edit_path(info, config):
    path = Path(info["path"])
    if path == config / "Code/User/settings.json":
        return path
    folder = path.parent if path.name == "prefs.js" else path.parent.parent
    if (folder.parent not in firefox_dirs(config) or folder.is_symlink() or
            folder.parent.is_symlink() or folder.name in ("", ".", "..") or
            path not in (folder / "prefs.js", folder / "chrome/userChrome.css")):
        raise RuntimeError("Unexpected compatibility rollback path")
    check_closed(folder)
    return path


def restore_edits(record, config, apply, replace):
    # Validate all file locations and profile locks before making any change.
    edits = [(info, edit_path(info, config)) for info in reversed(record.get("edits", []))]
    for info, path in edits:
        if not path.exists():
            continue
        data = regular(path)
        if digest(data) == info["before"]:
            continue
        text = data.decode()
        if "preferences" in info:
            for key, old in info["preferences"].items():
                found = preference(text, key)
                if found and found[1] == FIREFOX_PREFS[key]:
                    end = found.end()
                    if old is None and text[end:end + 1] == "\n":
                        end += 1
                    text = text[:found.start()] + (old or "") + text[end:]
        else:
            block = info["block"]
            if text.count(block) != 1:
                print(f"Keeping edited or reformatted settings in {path}")
                continue
            text = text.replace(block, "", 1)
        print(f"Restore Mac26 changes in {path}")
        if apply:
            if not text and not info["existed"]:
                path.unlink()
            else:
                replace(path, text.encode())


def plan_apps(root, config, args, record):
    edits = []
    try:
        edits.extend(code_edit(config))
        print("VS Code will use the native GTK title bar.")
    except RuntimeError as exc:
        print(f"Skipping VS Code: {exc}")
    # Only touch Firefox with explicit opt-in. Upgrade an older managed block
    # in place, retaining the original preference rollback entries.
    prior = next((i for i in record.get("edits", [])
                  if i["path"].endswith("/chrome/userChrome.css")), None)
    if args.firefox and not prior:
        edits.extend(firefox_edits(root, config))
    elif prior:
        try:
            path = edit_path(prior, config)
            before = regular(path)
            block = "\n" + (root / "compatibility/userChrome.css").read_text() + "\n"
            old = prior["block"].encode()
            if before.count(old) == 1:
                after = before.replace(old, block.encode(), 1)
            elif b"Mac26 Firefox title controls" not in before:
                after = before + block.encode()
            else:
                raise RuntimeError("Keeping modified Firefox rules.")
            if before != after:
                edits.append((dict(prior, block=block, before=digest(before)), after))
        except RuntimeError as exc:
            if args.firefox:
                raise
            print(f"Firefox deferred: {exc}")
    else:
        print("Firefox unchanged. Quit Firefox and use --firefox to opt in.")
    return edits
