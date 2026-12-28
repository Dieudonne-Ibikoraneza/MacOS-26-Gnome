#!/usr/bin/python3 -I
"""Start the local copy only while the tested system package is installed."""
import hashlib
import json
import os
from pathlib import Path
import sys

SYSTEM = Path("/usr/lib/chatgpt")
ROOT = Path(__file__).resolve().parent
OFFICIAL = "/usr/bin/chatgpt"


def stamp(path):
    st = path.stat()
    return [st.st_dev, st.st_ino, st.st_size, st.st_ctime_ns]


def command(root, system):
    try:
        record = json.loads((root / "source.json").read_text())
        binary = root / "app/ChatGPT"
        archive = root / "app/resources/app.asar"
        if (all(stamp(system / name) == expected for name, expected in record["system"].items())
                and os.access(binary, os.X_OK) and stamp(binary) == record["binary"]
                and hashlib.sha256(archive.read_bytes()).hexdigest() == record["archive"]):
            return [str(binary), *record["flags"]]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return [OFFICIAL]


if __name__ == "__main__":
    args = command(ROOT, SYSTEM)
    if sys.argv[1:] == ["--mac26-check"]:
        print(*args)
    else:
        try:
            os.execv(args[0], args + sys.argv[1:])
        except OSError:
            os.execv(OFFICIAL, [OFFICIAL] + sys.argv[1:])
