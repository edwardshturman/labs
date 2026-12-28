"""Resolve user-supplied filenames consistently, even on case-sensitive filesystems."""
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / "assets"
ROOM_SCAN = ASSETS / "raw/lab.glb"
PHOTOS = {
    "guitar": ASSETS / "objects/guitar/front.jpg",
    "od11": ASSETS / "objects/od11/top.jpg",
    "whiteboard": ASSETS / "objects/whiteboard/front.jpg",
}


def input_file(path):
    """Return the actual spelling on disk. Never guess between case-only duplicates."""
    path = Path(path)
    if path.parent.is_dir():
        name = path.name.casefold()
        matches = [p for p in path.parent.iterdir() if p.name.casefold() == name and p.is_file()]
        if len(matches) == 1:
            return str(matches[0].absolute())
        if matches:
            names = ", ".join(sorted(p.name for p in matches))
            raise ValueError(f"Ambiguous input in {path.parent}: {names}. Keep only one.")
    raise FileNotFoundError(f"Missing input: {path}")


if __name__ == "__main__":
    # Fail before starting Blender if any original lab inputs are missing.
    try:
        for path in (ROOM_SCAN, *PHOTOS.values()):
            input_file(path)
    except (FileNotFoundError, ValueError) as error:
        raise SystemExit(f"{error}\nSee README.md for the four required originals.")
