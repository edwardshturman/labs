"""Phase A: one annotated review render per object scan, measured vs. expected.

    scripts/blender.sh scripts/render_objects.py [-- od11 guitar ...]

Objects are listed in objects.config.json. "box-on-plane" objects are measured
automatically; "picks" are pairs of points in the scan file's own coordinates and
must be re-picked if that scan is replaced.
Writes assets/review/object-<id>.png and merges into assets/review/objects.json.
"""
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy  # noqa: E402
import numpy as np  # noqa: E402
import scanlib as sl  # noqa: E402
from asset_inputs import input_file  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REVIEW = os.path.join(ROOT, "assets/review")
CONFIG = json.load(open(os.path.join(ROOT, "scripts/objects.config.json")))
COLORS = [(1, 0.12, 0.1), (0.1, 0.75, 1), (1, 0.75, 0.05), (0.35, 1, 0.3)]
W, H = 1800, 1200


def box_on_plane(verts, tris, expected):
    """Size of a box standing on a table: opposite side faces, and its top above the table."""
    c, n, a = sl.tri_geometry(verts, tris)
    flat = n[:, 1] > 0.9
    hist, edges = np.histogram(c[flat, 1], bins=np.arange(verts[:, 1].min(), verts[:, 1].max() + 0.02, 0.02), weights=a[flat])
    table = flat & (np.abs(c[:, 1] - edges[hist.argmax()] - 0.01) < 0.03)
    up, origin, _ = sl.fit_plane(c[table], a[table], (0.015, 0.01))
    above = (c - origin) @ up
    e1 = np.cross(up, (1, 0, 0))
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(up, e1)
    flatpos = np.stack([(c - origin) @ e1, (c - origin) @ e2], 1)
    body = above > 0.04
    body &= np.linalg.norm(flatpos - np.median(flatpos[body], axis=0), axis=1) < 0.3
    n2 = np.stack([n @ e1, n @ e2], 1)
    side = body & (np.abs(n @ up) < 0.2)
    ang = np.arctan2(n2[side, 1], n2[side, 0])
    theta = np.angle((np.exp(4j * ang) * a[side]).sum()) / 4
    top = body & (n @ up > 0.95) & (above > 0.15)
    height = np.average(above[top], weights=a[top])
    span, axes = [], []
    for k in (0, 1):
        d = np.array([math.cos(theta + k * math.pi / 2), math.sin(theta + k * math.pi / 2)])
        axes.append(d)
        lo, hi = (np.average(flatpos[s] @ d, weights=a[s]) for s in (side & (n2 @ d < -0.9), side & (n2 @ d > 0.9)))
        span.append((lo, hi))

    def at(u, v, h):
        p = u * axes[0] + v * axes[1]
        return origin + p[0] * e1 + p[1] * e2 + h * up

    (u0, u1), (v0, v1) = span
    return [
        {"label": "Width", "a": at(u0, v0, height), "b": at(u1, v0, height), "expectedMm": expected["width"]},
        {"label": "Depth", "a": at(u1, v0, height), "b": at(u1, v1, height), "expectedMm": expected["depth"]},
        {"label": "Height incl. base", "a": at(u1, v0, 0), "b": at(u1, v0, height), "expectedMm": expected["height"]},
    ]


def review(oid, cfg):
    sl.reset()
    path = os.path.join(ROOT, "assets/raw/objects", cfg["scan"])
    obj = sl.import_scan(input_file(path))
    verts, tris = sl.get_verts(obj), sl.get_tris(obj)
    checks = box_on_plane(verts, tris, cfg["expectedMm"]) if cfg["method"] == "box-on-plane" else cfg["picks"]
    rows = []
    for k in checks:
        mm = float(np.linalg.norm(np.subtract(k["a"], k["b"])) * 1000)
        rows.append({"label": k["label"], "scanMm": round(mm, 1), "expectedMm": k["expectedMm"],
                     "errorPct": round((mm / k["expectedMm"] - 1) * 100, 1)})

    sl.setup_render(W, H)
    sl.unlit(obj)
    frame = verts
    if cfg["method"] == "box-on-plane":      # close in on the box, not the whole table patch
        centre = np.mean([p for k in checks for p in (k["a"], k["b"])], axis=0)
        frame = verts[np.linalg.norm(verts - centre, axis=1) < 0.32]
    lo, hi = frame.min(0), frame.max(0)
    mid, size = (lo + hi) / 2, hi - lo
    radius = float(np.linalg.norm(size)) * 0.0028
    lines = [sl.add_tube(k["a"], k["b"], radius, sl.flat_material(COLORS[i % 4])) for i, k in enumerate(checks)]

    # two views of the same scan side by side: each half gets its own camera, composited by border render
    frames = []
    for i, yaw in enumerate(cfg["views"]):
        y, p = math.radians(yaw), math.radians(14)
        d = np.array([math.sin(y) * math.cos(p), math.sin(p), math.cos(y) * math.cos(p)])
        half_w = W // 2
        bpy.context.scene.render.resolution_x, bpy.context.scene.render.resolution_y = half_w, H - 60 - 44 * (len(rows) + 1)
        aspect = half_w / bpy.context.scene.render.resolution_y
        right = np.array([math.cos(y), 0, -math.sin(y)])
        upv = np.cross(d, right)
        pts = frame - mid
        need_w, need_h = np.ptp(pts @ right), np.ptp(pts @ upv)
        off = right * ((pts @ right).max() + (pts @ right).min()) / 2 \
            + upv * ((pts @ upv).max() + (pts @ upv).min()) / 2
        scale = max(need_w, need_h * aspect) * 1.06          # width of the frame in metres
        cam = sl.add_camera(mid + off + d * 10, mid + off, ortho=scale if aspect >= 1 else scale / aspect)
        f = os.path.join(bpy.app.tempdir, f"{oid}-{i}.png")
        sl.render(f)
        frames.append((f, half_w, bpy.context.scene.render.resolution_y))
        bpy.data.objects.remove(cam)

    # final sheet: the two views above a measurement table, in a 1 unit = 1 px ortho scene
    for o in list(bpy.context.scene.objects):
        bpy.data.objects.remove(o)
    sl.setup_render(W, H)
    sheet = sl.add_camera((0, 0, 100), (0, 0, 0), ortho=W)
    sheet.data.clip_end = 1000

    def text(s, x, y, px, rgb):
        t = sl.add_text(s, (x - W / 2, H / 2 - y, -50), px, rgb, ("LEFT", "CENTER"), parent=sheet)
        return t

    for i, (f, w, h) in enumerate(frames):
        mat = sl.flat_material((0.5, 0.5, 0.5 + i / 1000))
        img = mat.node_tree.nodes.new("ShaderNodeTexImage")
        img.image = bpy.data.images.load(f)
        e = next(n for n in mat.node_tree.nodes if n.type == "EMISSION")
        mat.node_tree.links.new(img.outputs[0], e.inputs[0])
        x0, y1 = -W / 2 + i * w, H / 2 - 60
        q = sl.add_quad([(x0, y1 - h, 0), (x0 + w, y1 - h, 0), (x0 + w, y1, 0), (x0, y1, 0)], mat)
        uv = q.data.uv_layers.new()
        for loop, co in zip(uv.data, ((0, 0), (1, 0), (1, 1), (0, 1))):
            loop.uv = co
    text(f"{cfg['title']}   ({oid})", 24, 30, 30, (1, 1, 1))
    text(f"expected: {cfg['expectedFrom']}", W / 2, 30, 22, (0.6, 0.6, 0.65))
    top = H - 44 * (len(rows) + 1) + 18
    for x, s in ((60, "measurement"), (700, "scan"), (950, "expected"), (1200, "difference")):
        text(s, x, top, 22, (0.6, 0.6, 0.65))
    for i, r in enumerate(rows):
        y = top + 44 * (i + 1)
        ok = abs(r["errorPct"]) <= 2
        text("—", 24, y, 30, COLORS[i % 4])
        text(r["label"], 60, y, 26, (1, 1, 1))
        text(f"{r['scanMm']:.0f} mm", 700, y, 26, (1, 1, 1))
        text(f"{r['expectedMm']:.0f} mm", 950, y, 26, (1, 1, 1))
        text(f"{r['scanMm'] - r['expectedMm']:+.0f} mm  ({r['errorPct']:+.1f}%)", 1200, y, 26, (0.35, 1, 0.4) if ok else (1, 0.55, 0.1))
    sl.render(os.path.join(REVIEW, f"object-{oid}.png"))
    return {"scan": cfg["scan"], "triangles": len(tris), "measurements": rows}


def main():
    wanted = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else list(CONFIG)
    out = os.path.join(REVIEW, "objects.json")
    results = json.load(open(out)) if os.path.exists(out) else {}
    for oid in wanted:
        results[oid] = review(oid, CONFIG[oid])
    with open(out, "w") as f:
        json.dump(results, f, indent=2)
    print("REPORT", json.dumps(results, indent=2))


main()
