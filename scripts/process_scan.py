"""Phase A: level, centre and clean the room scan, then render it for review.

    scripts/blender.sh scripts/process_scan.py [-- --min-part 250]

Writes assets/source/room.glb, assets/source/room-transform.json and
assets/review/{topdown.png,topdown.json,room-*.png,report.json}.
"""
import argparse
import json
import math
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy  # noqa: E402
import numpy as np  # noqa: E402
import scanlib as sl  # noqa: E402
from asset_inputs import ROOM_SCAN, input_file  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(ROOT, "assets/source")
REVIEW = os.path.join(ROOT, "assets/review")
EYE = json.load(open(os.path.join(ROOT, "config/camera.json")))["eyeHeight"]
TOPDOWN_PX = 2048
TOPDOWN_CUT = 2.1    # hide everything above this height so the ceiling is gone
CELL = 0.05          # footprint raster, metres


def rough_floor(verts, tris):
    """Lowest strong peak in the area of near-horizontal, upward faces."""
    c, n, a = sl.tri_geometry(verts, tris)
    up = n[:, 1] > 0.95
    hist, edges = np.histogram(c[up, 1], bins=np.arange(verts[:, 1].min(), verts[:, 1].max(), 0.05), weights=a[up])
    hist = np.convolve(hist, np.ones(3), "same")
    return edges[np.flatnonzero(hist > hist.max() * 0.5)[0]] + 0.075


def room_footprint(verts, tris):
    """Boolean x/z grid of the room, from its ceiling. The door header separates
    the room's ceiling from the hallway's, so the largest connected ceiling patch
    is the room and nothing outside the doorway."""
    c, n, a = sl.tri_geometry(verts, tris)
    down = n[:, 1] < -0.9
    high = down & (c[:, 1] > np.percentile(verts[:, 1], 50))
    hist, edges = np.histogram(c[high, 1], bins=40, weights=a[high])
    level = edges[hist.argmax()]
    sel = high & (np.abs(c[:, 1] - level) < 0.25)
    rng = np.random.default_rng(0)
    pick = rng.choice(np.flatnonzero(sel), 400_000, p=a[sel] / a[sel].sum())
    w = rng.dirichlet((1, 1, 1), len(pick))
    p = (verts[tris[pick]] * w[:, :, None]).sum(1)
    lo = verts.min(0)[[0, 2]] - 0.2
    ij = ((p[:, [0, 2]] - lo) / CELL).astype(int)
    grid = np.zeros(ij.max(0) + 3, bool)
    grid[ij[:, 0], ij[:, 1]] = True

    best, seen = np.zeros_like(grid), np.zeros_like(grid)
    for start in zip(*np.nonzero(grid)):
        if seen[start]:
            continue
        part, front = np.zeros_like(grid), np.zeros_like(grid)
        front[start] = True
        while front.any():
            part |= front
            grow = np.zeros_like(grid)
            grow[1:] |= front[:-1]
            grow[:-1] |= front[1:]
            grow[:, 1:] |= front[:, :-1]
            grow[:, :-1] |= front[:, 1:]
            front = grow & grid & ~part
        seen |= part
        if part.sum() > best.sum():
            best = part
    return best, lo


def in_footprint(points, footprint, lo):
    ij = np.floor((points[:, [0, 2]] - lo) / CELL).astype(int)
    ok = (ij >= 0).all(1) & (ij < footprint.shape).all(1)
    out = np.zeros(len(points), bool)
    out[ok] = footprint[ij[ok, 0], ij[ok, 1]]
    return out


def footprint_bounds(footprint, lo):
    """Extents, ignoring rows/columns only a sliver of ceiling reaches."""
    i = np.flatnonzero(footprint.sum(1) > 0.5 / CELL)
    j = np.flatnonzero(footprint.sum(0) > 0.5 / CELL)
    return (lo + np.array([i[0], j[0]]) * CELL), (lo + np.array([i[-1] + 1, j[-1] + 1]) * CELL)


def wall_yaw(verts, tris, inside):
    """Smallest rotation about +Y that squares the walls to the axes."""
    c, n, a = sl.tri_geometry(verts, tris)
    w = (np.abs(n[:, 1]) < 0.2) & inside(c)
    ang = np.arctan2(n[w, 2], n[w, 0])
    return np.angle((np.exp(4j * ang) * a[w]).sum()) / 4


def align(verts, tris, report):
    """4x4 raw -> room matrix."""
    m = np.eye(4)

    def apply(rot=np.eye(3), move=(0, 0, 0)):
        nonlocal verts, m
        step = np.eye(4)
        step[:3, :3], step[:3, 3] = rot, move
        verts = verts @ rot.T + np.asarray(move, float)
        m = step @ m

    # Which way is up? The scanned floor is the obvious reference but a poor one: it is
    # patchy under the furniture and warps by several cm. Phone scans are already
    # gravity-aligned, so keep the scan's own +Y when the ceiling (large, unobstructed)
    # backs it up, and only fall back to the floor fit when it does not.
    fp, lo = room_footprint(verts, tris)
    c, n, a = sl.tri_geometry(verts, tris)
    inside = in_footprint(c, fp, lo)
    near_floor = inside & (np.abs(c[:, 1] - rough_floor(verts, tris)) < 0.2) & (n[:, 1] > 0.95)
    ceiling = inside & (n[:, 1] < -0.95) & (c[:, 1] > c[near_floor, 1].mean() + 2)
    floor_n, _, _ = sl.fit_plane(c[near_floor], a[near_floor], (0.12, 0.06, 0.03, 0.03))
    ceil_n, _, _ = sl.fit_plane(c[ceiling], a[ceiling], (0.1, 0.05, 0.03, 0.03))
    tilt = lambda v: math.degrees(math.acos(min(1, v[1])))  # noqa: E731
    use_gravity = tilt(ceil_n) < 0.5
    report["level"] = {"floorFitVsGravityDeg": round(tilt(floor_n), 2), "ceilingFitVsGravityDeg": round(tilt(ceil_n), 2),
                       "levelledTo": "gravity (ceiling agrees)" if use_gravity else "floor fit"}
    if not use_gravity:
        apply(sl.rotation_between(floor_n, sl.UP))
        c = c @ sl.rotation_between(floor_n, sl.UP).T
    order = np.argsort(c[near_floor, 1])
    cum = np.cumsum(a[near_floor][order])
    apply(move=(0, -c[near_floor, 1][order][np.searchsorted(cum, cum[-1] / 2)], 0))

    fp, lo = room_footprint(verts, tris)
    yaw = wall_yaw(verts, tris, lambda p: in_footprint(p, fp, lo))
    cy, sy = math.cos(yaw), math.sin(yaw)
    apply(np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]))
    report["yawRemovedDeg"] = round(math.degrees(yaw), 3)

    lo2, hi2 = footprint_bounds(*room_footprint(verts, tris))
    mid = (lo2 + hi2) / 2
    apply(move=(-mid[0], 0, -mid[1]))
    return m, verts


def measure(verts, tris, report):
    fp, lo = room_footprint(verts, tris)
    lo2, hi2 = footprint_bounds(fp, lo)
    c, n, a = sl.tri_geometry(verts, tris)
    inside = in_footprint(c, fp, lo)
    f = inside & (n[:, 1] > 0.95) & (np.abs(c[:, 1]) < 0.12)
    ceil = inside & (n[:, 1] < -0.95) & (c[:, 1] > 2)
    cn, co, _ = sl.fit_plane(c[ceil], a[ceil], (0.1, 0.05), -sl.UP)
    order = np.argsort(c[f, 1])
    cum = np.cumsum(a[f][order]) / a[f].sum()
    pct = [float(c[f, 1][order][np.searchsorted(cum, q)]) for q in (0.05, 0.5, 0.95)]
    report["room"] = {
        "footprintMin": [round(float(v), 3) for v in lo2], "footprintMax": [round(float(v), 3) for v in hi2],
        "widthX": round(float(hi2[0] - lo2[0]), 2), "depthZ": round(float(hi2[1] - lo2[1]), 2),
        "ceilingHeight": round(float(np.average(c[ceil, 1], weights=a[ceil])), 3),
        "ceilingTiltVsFloorDeg": round(math.degrees(math.acos(min(1, -cn[1]))), 2),
        "footprintAreaM2": round(float(fp.sum() * CELL ** 2), 1),
    }
    report["floorHeightCm_p5_p50_p95"] = [round(v * 100, 1) for v in pct]
    report["fullScanBounds"] = {"min": verts.min(0).round(3).tolist(), "max": verts.max(0).round(3).tolist()}
    return lo2, hi2, fp, lo


def render_topdown(lo, hi):
    span = next(s for s in (8.192, 10.24, 12.8, 16.384) if s >= max(hi - lo) + 1.6)
    half = span / 2
    ppm = TOPDOWN_PX / span
    sl.setup_render(TOPDOWN_PX, TOPDOWN_PX)
    cam = sl.add_camera((0, 30, 0), None, ortho=span, up_north=True)
    cam.data.clip_start = 30 - TOPDOWN_CUT
    extras = []
    y = TOPDOWN_CUT - 0.05
    grid, axis = sl.flat_material((0.25, 0.75, 1), 0.38), sl.flat_material((1, 0.75, 0.1), 0.8)
    reach = int(half)
    for k in range(-reach, reach + 1):
        mat, w = (axis, 0.016) if k == 0 else (grid, 0.008)
        extras.append(sl.add_floor_line(k, -half, k, half, w, y, mat))
        extras.append(sl.add_floor_line(-half, k, half, k, w, y, mat))
        for edge in (-half + 0.1, half - 0.1):
            if abs(k) < half - 0.25:
                extras.append(sl.add_text(f"x {k}", (k + 0.03, y + 0.02, edge), 0.12, (1, 1, 1), ("LEFT", "CENTER")))
                extras.append(sl.add_text(f"z {k}", (edge, y + 0.02, k - 0.08), 0.12, (1, 1, 1)))
    red = sl.flat_material((1, 0.05, 0.05))
    for d in ((0.15, 0), (0, 0.15)):
        extras.append(sl.add_floor_line(-d[0], -d[1], d[0], d[1], 0.03, y + 0.02, red))
    extras.append(sl.add_text("origin (0, 0)", (0.06, y + 0.02, -0.1), 0.11, (1, 0.25, 0.25), ("LEFT", "CENTER")))
    sl.render(os.path.join(REVIEW, "topdown.png"))
    for o in (*extras, cam):
        bpy.data.objects.remove(o)
    with open(os.path.join(REVIEW, "topdown.json"), "w") as f:
        json.dump({
            "image": "topdown.png", "widthPx": TOPDOWN_PX, "heightPx": TOPDOWN_PX,
            "bounds": {"xMin": -half, "xMax": half, "zMin": -half, "zMax": half},
            "pixelsPerMeter": ppm, "imageRight": "+x", "imageDown": "+z", "cutHeight": TOPDOWN_CUT,
            "pixelToWorld": "x = xMin + px / pixelsPerMeter; z = zMin + py / pixelsPerMeter (px, py from the top-left image corner)",
        }, f, indent=2)


def render_corners(lo, hi, footprint, fp_lo, verts):
    sl.setup_render(1600, 1000)
    names = {(-1, -1): "back-left", (1, -1): "back-right", (-1, 1): "front-left", (1, 1): "front-right"}
    # A blocked view must not leave the previous scan's image behind.
    for name in names.values():
        Path(REVIEW, f"room-{name}.png").unlink(missing_ok=True)
    for (sx, sz), name in names.items():
        eye = np.array([(lo[0], hi[0])[sx > 0] - sx * 0.35, EYE, (lo[1], hi[1])[sz > 0] - sz * 0.35])
        # walk toward the middle until inside the (non-rectangular) footprint and clear of furniture
        step = -np.array([sx, 0, sz]) * 0.05
        ring = np.array([[dx, 0, dz] for dx in (-.3, 0, .3) for dz in (-.3, 0, .3)])
        while (not in_footprint(eye + ring, footprint, fp_lo).all()
               or np.linalg.norm(verts - eye, axis=1).min() < 0.55):
            eye = eye + step
            if np.dot(eye[[0, 2]], step[[0, 2]]) > 0:
                # A crowded or irregular room may have no clear view on this diagonal.
                break
        else:
            cam = sl.add_camera(eye, (0, 1.05, 0), fov_deg=88)
            sl.render(os.path.join(REVIEW, f"room-{name}.png"))
            bpy.data.objects.remove(cam)
            continue
        print(f"Skipping obstructed corner: {name}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-part", type=int, default=250, help="delete loose parts with fewer triangles than this")
    args = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    for d in (SOURCE, REVIEW):
        os.makedirs(d, exist_ok=True)

    sl.reset()
    obj = sl.import_scan(input_file(ROOM_SCAN))
    obj.name = obj.data.name = "room"
    verts, tris = sl.get_verts(obj), sl.get_tris(obj)
    report = {"rawBounds": {"min": verts.min(0).round(3).tolist(), "max": verts.max(0).round(3).tolist()},
              "rawTriangles": len(tris)}

    matrix, verts = align(verts, tris, report)
    sl.set_verts(obj, verts)

    labels, counts = sl.components(verts, tris)
    drop = counts[labels] < args.min_part
    report["cleanup"] = {"minPartTriangles": args.min_part, "partsRemoved": int((counts < args.min_part).sum()),
                         "partsKept": int((counts >= args.min_part).sum()), "trianglesRemoved": int(drop.sum())}
    sl.delete_tris(obj, drop)
    verts, tris = sl.get_verts(obj), sl.get_tris(obj)
    report["triangles"] = len(tris)
    lo, hi, fp, fp_lo = measure(verts, tris, report)

    bpy.ops.export_scene.gltf(filepath=os.path.join(SOURCE, "room.glb"), export_format="GLB",
                              export_normals=False, export_yup=True)
    with open(os.path.join(SOURCE, "room-transform.json"), "w") as f:
        json.dump({"description": "assets/raw/lab.glb -> assets/source/room.glb, row-major, column vectors",
                   "matrix": matrix.round(9).tolist()}, f, indent=2)

    sl.unlit(obj, gamma=0.62, gain=1.15)
    render_topdown(lo, hi)
    sl.reset()
    obj = sl.import_scan(os.path.join(SOURCE, "room.glb"))   # corner views show the exported file itself
    sl.unlit(obj)
    render_corners(lo, hi, fp, fp_lo, verts)

    with open(os.path.join(REVIEW, "report.json"), "w") as f:
        json.dump(report, f, indent=2)
    print("REPORT", json.dumps(report, indent=2))


main()
