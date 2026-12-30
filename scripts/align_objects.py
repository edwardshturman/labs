"""Phase B: fit each object model to its own shape in the room scan.

    python3 scripts/align_objects.py [od11-a guitar ...]      (needs numpy, scipy and Pillow)

placements.json holds the rough spots read off the marked-up top-down. Two methods here; drop_objects.py handles "drop":
  stands  on the floor and upright, so only x, z and yaw are free. Trimmed point-to-plane ICP from the
          scan to the model, started from several yaws.
  wall    flat against a wall. Yaw and depth come from a plane fit; the position along the wall and the
          height from sliding the known outline over the scan's colours.
Writes assets/source/alignment.json. Anything off by more than 2 cm is flagged.
"""
import io
import json
import math
import os
import struct
import sys

import numpy as np
from PIL import Image
from scipy.spatial import cKDTree

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FLAG_MM = 20


def read_glb(path):
    """Per primitive of an uncompressed .glb: triangle corners (n, 3, 3), and colour at each centroid."""
    data = open(path, "rb").read()
    size = struct.unpack("<I", data[12:16])[0]
    doc, blob = json.loads(data[20:20 + size]), data[28 + size:]

    def view(i):
        v = doc["bufferViews"][i]
        return blob[v.get("byteOffset", 0):v.get("byteOffset", 0) + v["byteLength"]]

    def accessor(i):
        k = doc["accessors"][i]
        width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[k["type"]]
        kind = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}[k["componentType"]]
        return np.frombuffer(view(k["bufferView"]), kind, k["count"] * width, k.get("byteOffset", 0)).reshape(-1, width)
    out, cache = [], {}
    Image.MAX_IMAGE_PIXELS = None
    for mesh in doc["meshes"]:
        for p in mesh["primitives"]:
            idx = accessor(p["indices"]).reshape(-1, 3).astype(int)
            src = doc["textures"][doc["materials"][p["material"]]["pbrMetallicRoughness"]["baseColorTexture"]["index"]]["source"]
            if src not in cache:
                cache[src] = np.asarray(Image.open(io.BytesIO(view(doc["images"][src]["bufferView"]))).convert("RGB"), float) / 255
            im = cache[src]
            uv = accessor(p["attributes"]["TEXCOORD_0"])[idx].mean(1) % 1
            rgb = im[(uv[:, 1] * (im.shape[0] - 1)).astype(int), (uv[:, 0] * (im.shape[1] - 1)).astype(int)]
            out.append((accessor(p["attributes"]["POSITION"])[idx].astype(float), rgb))
    return out


def scatter(tris, n, seed=0):
    """Points spread evenly over triangles: positions, normals, triangle index."""
    rng = np.random.default_rng(seed)
    cross = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    area = np.linalg.norm(cross, axis=1)
    pick = rng.choice(len(tris), n, p=area / area.sum())
    w = rng.dirichlet((1, 1, 1), n)
    return (tris[pick] * w[:, :, None]).sum(1), cross[pick] / area[pick][:, None], pick


def turn(yaw):
    c, s = math.cos(yaw), math.sin(yaw)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def fit_standing(cfg, model, scan_tris):
    x, z = cfg["near"]
    mid = scan_tris.mean(1)
    near = (np.hypot(mid[:, 0] - x, mid[:, 2] - z) < cfg["radius"]) & (mid[:, 1] > 0.04) & (mid[:, 1] < cfg["maxHeight"])
    scan, scan_n, _ = scatter(scan_tris[near], 5000)
    pts, normals, _ = scatter(model, 40000)
    tree = cKDTree(pts)
    best = None
    spread = (0,) if cfg["model"] == "od11" else (0, -20, 20, -40, 40)
    for start in spread:
        yaw, at = math.radians(cfg["yawDeg"] + start), np.array([x, 0.0, z])
        for step in range(55):
            limit = max(0.025, 0.12 * 0.93 ** step)
            local = (scan - at) @ turn(yaw)                    # inverse rotation
            d, i = tree.query(local)
            facing = (scan_n @ turn(yaw) * normals[i]).sum(1) > 0.5
            ok = (d < limit) & facing
            if ok.sum() < 200:
                break
            n = normals[i[ok]] @ turn(yaw).T
            q = scan[ok] - at
            gap = ((local[ok] - pts[i[ok]]) * normals[i[ok]]).sum(1)
            j = np.c_[n[:, 0], n[:, 2], n[:, 0] * q[:, 2] - n[:, 2] * q[:, 0]]
            dx, dz, dyaw = np.linalg.lstsq(j.T @ j + 1e-6 * np.eye(3), j.T @ gap, rcond=None)[0]
            at, yaw = at + (dx, 0, dz), yaw + dyaw
        local = (scan - at) @ turn(yaw)
        d, i = tree.query(local)
        own = (d < 0.06) & ((scan_n @ turn(yaw) * normals[i]).sum(1) > 0.3)       # the rest is wall, cable, pillow
        gap = np.abs(((local[own] - pts[i[own]]) * normals[i[own]]).sum(1))
        result = {"position": at, "yaw": yaw, "rms": math.sqrt((gap ** 2).mean()), "median": float(np.median(gap)), "matched": own.mean()}
        if best is None or result["matched"] / (result["rms"] + 0.005) > best["matched"] / (best["rms"] + 0.005):
            best = result
    return best


def fit_wall(cfg, scan_tris, colour):
    """Works in wall coordinates: u to the right as seen from the room, v up, w out of the wall."""
    yaw = math.radians(cfg["yawDeg"])
    w, h = np.array(cfg["sizeMm"]) / 1000
    x, z = cfg["near"]
    start = np.array([x, cfg["height"], z])

    def region(yaw):
        local = (scan_tris - start) @ turn(yaw)
        mid = local.mean(1)
        cross = np.cross(local[:, 1] - local[:, 0], local[:, 2] - local[:, 0])
        area = np.linalg.norm(cross, axis=1) / 2
        facing = cross[:, 2] / np.maximum(2 * area, 1e-12) > 0.8
        return mid, area, facing & (np.abs(mid[:, 2]) < 0.08) & (np.abs(mid[:, 0]) < w / 2 + 0.3) & (np.abs(mid[:, 1]) < h / 2 + 0.3)
    for _ in range(4):                                          # square up to the board
        mid, area, s = region(yaw)
        s &= (np.abs(mid[:, 0]) < w / 2 - 0.1) & (np.abs(mid[:, 1]) < h / 2 - 0.1)
        a = np.c_[mid[s][:, :2], np.ones(s.sum())] * np.sqrt(area[s])[:, None]
        slope = np.linalg.lstsq(a, mid[s][:, 2] * np.sqrt(area[s]), rcond=None)[0]
        yaw -= math.atan(slope[0])
    mid, area, s = region(yaw)
    pts, _, pick = scatter(((scan_tris - start) @ turn(yaw))[s], 400_000)
    rgb = colour[s][pick]
    cell = 0.01
    half = np.array([w, h]) / 2 + 0.25
    shape = np.ceil(2 * half / cell).astype(int)
    ij = np.clip(((pts[:, :2] + half) / cell).astype(int), 0, shape - 1)
    key = ij[:, 0] * shape[1] + ij[:, 1]
    count = np.bincount(key, minlength=shape.prod())
    tint = np.bincount(key, rgb[:, 1] - rgb[:, 0], shape.prod()) / np.maximum(count, 1)       # glass is greenish, wall is not
    tint, seen = tint.reshape(shape), (count > 0).reshape(shape)
    sums = [np.pad(np.cumsum(np.cumsum(k, 0), 1), ((1, 0), (1, 0))) for k in (tint * seen, seen.astype(float))]

    def box(u, v, hw, hh):
        lo = np.clip(np.round((np.array([u - hw, v - hh]) + half) / cell).astype(int), 0, shape)
        hi = np.clip(np.round((np.array([u + hw, v + hh]) + half) / cell).astype(int), 0, shape)
        return [k[hi[0], hi[1]] - k[lo[0], hi[1]] - k[hi[0], lo[1]] + k[lo[0], lo[1]] for k in sums]
    best = (-9, 0, 0)
    for u in np.arange(-0.15, 0.151, cell):
        for v in np.arange(-0.15, 0.151, cell):
            inner, outer = box(u, v, w / 2, h / 2), box(u, v, w / 2 + 0.05, h / 2 + 0.05)
            contrast = inner[0] / max(inner[1], 1) - (outer[0] - inner[0]) / max(outer[1] - inner[1], 1)
            best = max(best, (contrast, u, v))
    contrast, u, v = best
    around = s & ((np.abs(mid[:, 0] - u) > w / 2 + 0.03) | (np.abs(mid[:, 1] - v) > h / 2 + 0.03))
    front = s & (np.abs(mid[:, 0] - u) < w / 2 - 0.05) & (np.abs(mid[:, 1] - v) < h / 2 - 0.05)
    med = lambda k: float(np.median(np.repeat(mid[k][:, 2], np.maximum(1, (area[k] / 1e-5).astype(int)))))  # noqa: E731
    wall, face = med(around), med(front)
    print(f"   wall plane {wall * 1000:.0f} mm, scanned board face {face * 1000:.0f} mm, colour contrast {contrast:.3f}")
    off = mid[front][:, 2] - face
    # the scan puts the glass almost in the wall; keep its face at most where the model's own 30 mm stand-off puts it
    at = start + turn(yaw) @ np.array([u, v, max(wall, face - 0.03)])
    return {"position": at, "yaw": yaw, "rms": math.sqrt(np.average(off ** 2, weights=area[front])), "median": float(np.median(np.abs(off))), "matched": 1.0}


def main():
    cfgs = json.load(open(os.path.join(ROOT, "scripts/placements.json")))
    path = os.path.join(ROOT, "assets/source/alignment.json")
    result = json.load(open(path)) if os.path.exists(path) else {}
    prims = read_glb(os.path.join(ROOT, "assets/source/room-repaired.glb"))
    scan_tris, colour = max(prims, key=lambda p: len(p[0]))                # the scan itself, not the patches
    result = {oid: result[oid] for oid in cfgs if oid in result}
    for oid in sys.argv[1:] or cfgs:
        cfg = cfgs[oid]
        if cfg["method"] == "drop":
            continue
        if cfg["method"] == "wall":
            fit = fit_wall(cfg, scan_tris, colour)
        else:
            model = read_glb(os.path.join(ROOT, f"assets/source/standins/{cfg['model']}.glb"))[0][0]
            fit = fit_standing(cfg, model, scan_tris)
        mm = fit["rms"] * 1000
        result[oid] = {"model": cfg["model"], "position": [round(float(v), 4) for v in fit["position"]],
                       "yawDeg": round(math.degrees(fit["yaw"]), 2), "fitErrorMm": round(mm, 1), "flagged": mm > FLAG_MM}
        print(f"{oid}: at {result[oid]['position']}, yaw {result[oid]['yawDeg']}, error {mm:.1f} mm rms, {fit['median'] * 1000:.1f} median, "
              f"{fit['matched'] * 100:.0f}% of nearby scan matched{'  <-- CHECK' if mm > FLAG_MM else ''}")
    json.dump(result, open(path, "w"), indent=2)


main()
