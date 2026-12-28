"""Turn the marked-up top-down into config/layout.json.

    python3 scripts/parse_layout.py [assets/review/topdown-marked.png]     (needs numpy and Pillow)

Pure green dot: spawn. Pure green arrow: facing. Pure red bars: barriers. The markup must be the same
size as topdown.png, uncropped. Object labels are read by eye and live in placements.json.
"""
import json
import math
import os
import sys

import numpy as np
from PIL import Image

from asset_inputs import input_file

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REVIEW = os.path.join(ROOT, "assets/review")


def blobs(mask, smallest=150):
    """Connected groups of pixels as (n, 2) x, y arrays, largest first."""
    left, out = mask.copy(), []
    while left.any():
        part = np.zeros_like(left)
        part[tuple(np.argwhere(left)[0])] = True
        while True:
            y, x = np.nonzero(part)
            y0, y1, x0, x1 = max(y.min() - 40, 0), y.max() + 41, max(x.min() - 40, 0), x.max() + 41
            win, allowed = part[y0:y1, x0:x1], left[y0:y1, x0:x1]
            count = win.sum()
            for _ in range(40):
                grow = win.copy()
                grow[1:] |= win[:-1]
                grow[:-1] |= win[1:]
                grow[:, 1:] |= win[:, :-1]
                grow[:, :-1] |= win[:, 1:]
                win = grow & allowed
            part[y0:y1, x0:x1] = win
            if win.sum() == count:
                break
        left &= ~part
        if part.sum() >= smallest:
            out.append(np.argwhere(part)[:, ::-1].astype(float))
    return sorted(out, key=len, reverse=True)


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(REVIEW, "topdown-marked.png")
    info = json.load(open(os.path.join(REVIEW, "topdown.json")))
    image = Image.open(input_file(path)).convert("RGB")
    if image.size != (info["widthPx"], info["heightPx"]):
        raise SystemExit(f"{path} is {image.size}, expected {info['widthPx']} px square: was it cropped or resized?")
    a = np.asarray(image, int)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    world = lambda p: [round(info["bounds"][k] + (v + 0.5) / info["pixelsPerMeter"], 3) for k, v in zip(("xMin", "zMin"), p)]  # noqa: E731
    point = lambda p: dict(zip("xz", world(p)))  # noqa: E731

    green = blobs((g > 200) & (r < 90) & (b < 90))
    if len(green) != 2:
        raise SystemExit(f"expected a green dot and a green arrow, found {len(green)} green marks")
    dot, arrow = green
    centre = dot.mean(0)
    tip = arrow[np.linalg.norm(arrow - centre, axis=1).argmax()]
    dx, dz = tip - centre
    # three.js: yaw 0 looks along -Z, positive turns left. Hand-drawn arrows are read to the nearest 5 degrees.
    yaw = round(math.degrees(math.atan2(-dx, -dz)) / 5) * 5

    barriers = []
    for bar in blobs((r > 220) & (g < 70) & (b < 40), 600):
        c = bar.mean(0)
        axis = np.linalg.eigh(np.cov((bar - c).T))[1][:, 1]
        t = (bar - c) @ axis
        ends = sorted((c + t.min() * axis, c + t.max() * axis), key=tuple)
        barriers.append({"a": point(ends[0]), "b": point(ends[1])})
    if not barriers:
        raise SystemExit("Mark the hallway door with a red barrier before importing the layout.")
    barriers.sort(key=lambda s: s["a"]["x"])
    layout = {"spawn": {**point(centre), "yawDeg": yaw}, "barriers": barriers}
    with open(os.path.join(ROOT, "config/layout.json"), "w") as f:
        json.dump(layout, f, indent=2)
        f.write("\n")
    print(json.dumps(layout, indent=1))


main()
