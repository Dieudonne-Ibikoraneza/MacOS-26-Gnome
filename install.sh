#!/bin/sh
# Preview by default. Never run as root.
set -eu
exec /usr/bin/python3 -I "$(dirname "$0")/appearance.py" install "$@"
