#!/bin/sh
# Run Blender headless. A /usr/local/bin symlink to the app breaks Blender's
# lookup of its bundled Python modules, so call the binary inside the app.
# Usage: scripts/blender.sh scripts/process_scan.py [-- args]
BLENDER="${BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
script="$1"; shift
exec "$BLENDER" -b --python-exit-code 1 -P "$script" "$@"
