# follow-up · share object measurements across the build

the scan checks, photo textures, replacement models, and object alignment all use the same physical dimensions. today, changing the whiteboard size means editing several files, and the different steps can disagree.

## proposed change

keep each measurement once in `scripts/objects.config.json`, in millimeters. preserve the current values and their sources.

| object | measurements | detail to preserve |
| --- | --- | --- |
| od11 | 262 × 262 × 281 mm | both speakers use the same model |
| guitar | 647.7 mm scale length, 43 mm nut width | the photo calibration adds 2.3 mm of saddle compensation |
| whiteboard | 1828.8 × 1219.2 mm | scan checks use full precision. modelling & alignment round to 1829 × 1219 mm |

- give each object named dimensions under `expectedMm`. have the measurement points reference those names so both edges of the whiteboard use the same width or height.
- add a small python helper in `scripts/object_specs.py` to read the config and share the rounding rule.
- use those dimensions in `scripts/render_objects.py` for scan checks, `scripts/standin_textures.py` for photo calibration, and `scripts/build_standins.py` for modelling.
- remove the duplicate whiteboard `sizeMm` from `scripts/placements.json`. look it up by model in `scripts/align_objects.py`. keep positions, rotations, and cutouts in the placements file.

## verification

run `./build.sh` before and after the change with the same four originals. compare the two files in `public/models/` byte for byte and check that `assets/source/alignment.json` reports the same positions, rotations, and fit errors.

if the optional close-up scans are available, run `scripts/blender.sh scripts/render_objects.py` and compare the expected dimensions & errors in `assets/review/objects.json`. the standard build should continue to work without those scans.
