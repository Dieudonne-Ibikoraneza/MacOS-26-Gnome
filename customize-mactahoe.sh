#!/bin/sh
# The old distribution-specific and GTK override scripts were retired.
set -eu
exec "$(dirname "$0")/install.sh" "$@"
