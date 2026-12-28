#!/bin/sh
# Run from the repo root.
set -eu

if [ "$#" -eq 1 ] && [ "$1" = preview ]; then
  exec bun scripts/build-assets.ts --preview
elif [ "$#" -ne 0 ]; then
  echo "Usage: ./build.sh [preview]" >&2
  exit 2
fi

# Check inputs and preview dependencies before starting Blender.
python3 scripts/asset_inputs.py
python3 -c 'import numpy, scipy, PIL' || {
  echo "Use a Python environment with NumPy, SciPy, and Pillow installed." >&2
  exit 1
}
bun scripts/capture.ts --check

scripts/blender.sh scripts/process_scan.py
python3 scripts/standin_textures.py
scripts/blender.sh scripts/build_standins.py
exec bun run scene
