"""Phase B: fix the rough spots of the scanned room.

    scripts/blender.sh scripts/repair_room.py

Everything new is coloured from the scan's own texture. In order:
  1. unwarp    the scanned floor dips by up to 7 cm; pull it (and what stands on it) back to y = 0
  2. floor     replace the floor by one flat quad, baked from above, holes and smears painted over
  3. desks     replace the ragged desk tops by clean slabs, baked the same way
  4. shell     closed walls and ceiling just behind the scanned ones, so cracks show wall, not void
  5. tidy      drop geometry outside the walls (window reflections) and stubs hanging mid-air

Reads assets/source/room.glb and room.config.json (positions in metres, x/z).
Writes assets/source/room-repaired.glb and the baked textures in assets/source/repair/.
"""
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy  # noqa: E402
import numpy as np  # noqa: E402
import scanlib as sl  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets/source/repair")
CFG = json.load(open(os.path.join(ROOT, "scripts/room.config.json")))
OUTLINE = np.array(CFG["outline"])
SPAN = 6.4            # baked top views cover x, z in -SPAN/2..SPAN/2
SHELL_GAP = 0.07
SHELL_TOP = 2.63
SHELL_CELL = 0.05
SLAB = 0.03


# ------------------------------------------------------------------- 2D helpers

def inside(p, poly):
    """Point in polygon, for an (n, 2) array of x, z."""
    hit = np.zeros(len(p), bool)
    for (x0, z0), (x1, z1) in zip(poly, np.roll(poly, -1, 0)):
        cross = (z0 > p[:, 1]) != (z1 > p[:, 1])
        with np.errstate(divide="ignore", invalid="ignore"):
            hit ^= cross & (p[:, 0] < (x1 - x0) * (p[:, 1] - z0) / (z1 - z0) + x0)
    return hit


def edge_distance(p, poly):
    best = np.full(len(p), np.inf)
    for a, b in zip(poly, np.roll(poly, -1, 0)):
        t = np.clip(((p - a) @ (b - a)) / max((b - a) @ (b - a), 1e-12), 0, 1)
        best = np.minimum(best, np.linalg.norm(p - a - t[:, None] * (b - a), axis=1))
    return best


def grown(poly, d):
    """Polygon with every side moved outwards by d."""
    e = np.roll(poly, -1, 0) - poly
    e = e / np.linalg.norm(e, axis=1)[:, None]
    n = np.c_[e[:, 1], -e[:, 0]]
    area = (poly[:, 0] * np.roll(poly[:, 1], -1) - np.roll(poly[:, 0], -1) * poly[:, 1]).sum()
    n *= np.sign(area)
    prev = np.roll(n, 1, 0)
    return poly + d * (n + prev) / (1 + (n * prev).sum(1))[:, None]


def blur(a, r):
    """Box blur, three passes; edges repeat."""
    for _ in range(3):
        for axis in (0, 1):
            pad = [(0, 0)] * a.ndim
            pad[axis] = (r + 1, r)
            c = np.cumsum(np.pad(a, pad, "edge"), axis=axis, dtype=np.float64)
            hi, lo = np.take(c, range(2 * r + 1, c.shape[axis]), axis), np.take(c, range(0, c.shape[axis] - 2 * r - 1), axis)
            a = (hi - lo) / (2 * r + 1)
    return a


def fill(a, valid):
    """Smoothly continue an (h, w, c) image into its invalid pixels, coarse to fine."""
    if valid.all() or not valid.any():
        return a
    h, w = valid.shape
    if min(h, w) <= 2:
        return np.where(valid[..., None], a, a[valid].mean(0))
    ph, pw = h + h % 2, w + w % 2
    m = np.pad(valid.astype(float), ((0, ph - h), (0, pw - w)), "edge")
    v = np.pad(a * valid[..., None], ((0, ph - h), (0, pw - w), (0, 0)), "edge")
    pool = lambda q: q.reshape(ph // 2, 2, pw // 2, 2, -1).sum((1, 3))  # noqa: E731
    den = pool(m)[..., 0]
    small = fill(pool(v) / np.maximum(den, 1e-9)[..., None], den > 0)
    up = blur(np.repeat(np.repeat(small, 2, 0), 2, 1), 1)[:h, :w]
    return np.where(valid[..., None], a, up)


def grow_mask(m, r):
    return blur(m.astype(float), r) > 1e-6


def read_image(path):
    im = bpy.data.images.load(path, check_existing=False)
    w, h = im.size
    a = np.empty(w * h * 4, np.float32)
    im.pixels.foreach_get(a)
    bpy.data.images.remove(im)
    return a.reshape(h, w, 4)[::-1].astype(float)          # top row first


def write_image(name, a):
    h, w = a.shape[:2]
    im = bpy.data.images.new(name, w, h)
    im.pixels.foreach_set(np.dstack([np.clip(a, 0, 1), np.ones((h, w))])[::-1].astype(np.float32).ravel())
    im.filepath_raw, im.file_format = os.path.join(OUT, f"{name}.png"), "PNG"
    im.save()
    return im


# --------------------------------------------------------------------- the steps

def floor_height(c, n, a):
    """Height of the scanned carpet as a smooth map: sampler(x, z)."""
    redo = np.zeros(len(c), bool)
    for x0, z0, x1, z1 in CFG["floorRedo"]:
        redo |= (c[:, 0] > x0) & (c[:, 0] < x1) & (c[:, 2] > z0) & (c[:, 2] < z1)
    s = np.flatnonzero((n[:, 1] > 0.9) & (np.abs(c[:, 1]) < 0.1) & ~redo & inside(c[:, [0, 2]], OUTLINE))
    cell, m = 0.2, int(SPAN / 0.2)
    ij = np.clip(((c[s][:, [2, 0]] + SPAN / 2) / cell).astype(int), 0, m - 1)
    key = ij[:, 0] * m + ij[:, 1]
    grid, seen = np.zeros((m, m, 1)), np.zeros((m, m), bool)
    for k in np.unique(key):
        t = s[key == k]
        if a[t].sum() < 0.3 * cell ** 2:
            continue
        o = np.argsort(c[t, 1])                         # area-weighted median: ignores casters and cables
        cum = np.cumsum(a[t][o])
        grid[k // m, k % m], seen[k // m, k % m] = c[t, 1][o][np.searchsorted(cum, cum[-1] / 2)], True
    g = blur(fill(grid, seen), 1)[..., 0]

    def sample(x, z):
        u, v = (np.clip((q + SPAN / 2) / cell - 0.5, 0, m - 1.001) for q in (x, z))
        i, j = v.astype(int), u.astype(int)
        fv, fu = v - i, u - j
        return (g[i, j] * (1 - fv) + g[i + 1, j] * fv) * (1 - fu) + (g[i, j + 1] * (1 - fv) + g[i + 1, j + 1] * fv) * fu
    return sample


def bake_top(obj, keep, px, name):
    """Straight-down view of some triangles, as (rgb, valid)."""
    part = obj.copy()
    part.data = obj.data.copy()
    bpy.context.collection.objects.link(part)
    sl.delete_tris(part, ~keep)
    obj.hide_render = True
    s = sl.setup_render(px, px)
    s.render.film_transparent = True
    s.render.image_settings.color_mode = "RGBA"
    cam = sl.add_camera((0, 30, 0), None, ortho=SPAN, up_north=True)
    path = os.path.join(OUT, f"{name}-raw.png")
    sl.render(path)
    obj.hide_render = False
    bpy.data.objects.remove(part)
    bpy.data.objects.remove(cam)
    a = read_image(path)
    os.remove(path)
    return a[..., :3], a[..., 3] > 0.99


def bake_floor(obj, keep):
    px = 2048
    rgb, valid = bake_top(obj, keep, px, "floor")
    at = lambda v: int((v + SPAN / 2) / SPAN * px)  # noqa: E731
    hole = grow_mask(~valid, 4)
    for x0, z0, x1, z1 in CFG["floorRedo"]:
        hole[at(z0):at(z1), at(x0):at(x1)] = True
    x0, z0, x1, z1 = map(at, CFG["carpetSample"])
    grain = rgb[z0:z1, x0:x1]
    grain = grain - blur(grain, 12)
    grain = np.concatenate([grain, grain[::-1]], 0)
    grain = np.concatenate([grain, grain[:, ::-1]], 1)
    tiles = [math.ceil(px / k) for k in grain.shape[:2]]
    grain = np.tile(grain, (*tiles, 1))[:px, :px]
    soft = blur(hole.astype(float), 3)[..., None]
    smooth = fill(rgb, ~hole)
    return write_image("floor", rgb * (1 - soft) * ~hole[..., None] + (smooth + grain) * np.where(hole[..., None], 1, soft))


def bake_shell(c, n, a, colour):
    """Colours of the shell: one strip of walls on top, the ceiling below, and a swatch for desk edges."""
    shell = grown(OUTLINE, SHELL_GAP)
    rows = round(SHELL_TOP / SHELL_CELL)
    strips, segs, at = [], [], 0
    for p, q, p0, q0 in zip(shell, np.roll(shell, -1, 0), OUTLINE, np.roll(OUTLINE, -1, 0)):
        if sorted([p0.tolist(), q0.tolist()]) == sorted(CFG["doorway"]):
            continue
        length = np.linalg.norm(q - p)
        d = (q - p) / length
        cols = max(2, round(length / SHELL_CELL))
        rel = c[:, [0, 2]] - p
        s, off = rel @ d, np.abs(rel @ (-d[1], d[0]))
        near = (off < 0.3) & (s > 0) & (s < length) & (np.abs(n[:, [0, 2]] @ (-d[1], d[0])) > 0.7) & (c[:, 1] > 0) & (c[:, 1] < SHELL_TOP)
        strips.append(rasterise(s[near] / length, 1 - c[near, 1] / SHELL_TOP, a[near], colour[near], cols, rows))
        segs.append((p, q, at, at + cols))
        at += cols
    walls = np.concatenate(strips, 1)
    side = round(SPAN / SHELL_CELL)
    up = (n[:, 1] < -0.7) & (c[:, 1] > 2.3) & inside(c[:, [0, 2]], OUTLINE)
    ceiling = rasterise(c[up, 0] / SPAN + 0.5, c[up, 2] / SPAN + 0.5, a[up], colour[up], side, side)
    h, w = rows + side, max(at, side + 8)
    image = np.full((h, w, 3), 0.45)
    image[:rows, :at], image[rows:, :side] = walls, ceiling
    im = write_image("shell", np.repeat(np.repeat(image, 2, 0), 2, 1))
    half = 0.75
    uv = lambda col, row: (col / w, 1 - row / h)  # noqa: E731
    quads, uvs = [], []
    for p, q, c0, c1 in segs:
        quads.append([(p[0], 0, p[1]), (q[0], 0, q[1]), (q[0], SHELL_TOP, q[1]), (p[0], SHELL_TOP, p[1])])
        uvs.append([uv(c0 + half, rows - half), uv(c1 - half, rows - half), uv(c1 - half, half), uv(c0 + half, half)])
    k = SPAN / 2
    quads.append([(-k, SHELL_TOP, -k), (k, SHELL_TOP, -k), (k, SHELL_TOP, k), (-k, SHELL_TOP, k)])
    uvs.append([uv(half, rows + half), uv(side - half, rows + half), uv(side - half, h - half), uv(half, h - half)])
    return im, quads, uvs, uv(w - 4, h - 20)


def rasterise(u, v, weight, colour, cols, rows):
    ij = np.clip((v * rows).astype(int), 0, rows - 1) * cols + np.clip((u * cols).astype(int), 0, cols - 1)
    w = np.bincount(ij, weight, rows * cols)
    rgb = np.stack([np.bincount(ij, weight * colour[:, k], rows * cols) for k in range(3)], 1) / np.maximum(w, 1e-12)[:, None]
    return blur(fill(rgb.reshape(rows, cols, 3), (w > 0).reshape(rows, cols)), 1)


def triangle_colours(obj):
    im = next(x for x in obj.data.materials[0].node_tree.nodes if x.type == "TEX_IMAGE").image
    w, h = im.size
    px = np.empty(w * h * 4, np.float32)
    im.pixels.foreach_get(px)
    px = px.reshape(h, w, 4)[..., :3]
    uv = np.empty(len(obj.data.loops) * 2, np.float32)
    obj.data.uv_layers[0].data.foreach_get("uv", uv)
    mid = uv.reshape(-1, 3, 2).mean(1) % 1
    return px[(mid[:, 1] * (h - 1)).astype(int), (mid[:, 0] * (w - 1)).astype(int)].astype(float)


def add_mesh(name, image, quads, uvs):
    me = bpy.data.meshes.new(name)
    pts = np.array(quads, float).reshape(-1, 3)
    me.from_pydata([tuple(p) for p in sl.g2b(pts)], [], [tuple(range(i, i + 4)) for i in range(0, len(pts), 4)])
    me.uv_layers.new(name="UVMap").data.foreach_set("uv", np.array(uvs, np.float32).ravel())
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    tex = m.node_tree.nodes.new("ShaderNodeTexImage")
    tex.image = image
    bsdf = next(x for x in m.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
    m.node_tree.links.new(tex.outputs[0], bsdf.inputs["Base Color"])
    m.use_backface_culling = False
    me.materials.append(m)
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    return o


def main():
    os.makedirs(OUT, exist_ok=True)
    sl.reset()
    room = sl.import_scan(os.path.join(ROOT, "assets/source/room.glb"))
    verts, tris = sl.get_verts(room), sl.get_tris(room)
    c, n, a = sl.tri_geometry(verts, tris)

    # 1. unwarp: full correction at the floor, none at the (already level) ceiling
    height = floor_height(c, n, a)
    verts = verts - np.outer(height(verts[:, 0], verts[:, 2]) * (1 - np.clip(verts[:, 1] / 2.4, 0, 1)), sl.UP)
    sl.set_verts(room, verts)
    c, n, a = sl.tri_geometry(verts, tris)
    flat = c[:, [0, 2]]
    indoors = inside(flat, grown(OUTLINE, 0.25))
    colour = triangle_colours(room)
    sl.unlit(room)

    # 2. floor
    is_floor = (n[:, 1] > 0.75) & (np.abs(c[:, 1]) < 0.1) & indoors & (c[:, 2] < CFG["floorEnd"] + 0.05)
    err = np.abs(c[is_floor, 1])
    print(f"floor after unwarping: {np.average(err, weights=a[is_floor]) * 100:.1f} cm mean height error")
    k, end = SPAN / 2, CFG["floorEnd"]
    floor_image = bake_floor(room, is_floor)
    floor_quad = ([[(-k, 0, end), (k, 0, end), (k, 0, -k), (-k, 0, -k)]],
                  [[(0, 0.5 - end / SPAN), (1, 0.5 - end / SPAN), (1, 1), (0, 1)]])
    drop = (np.abs(c[:, 1]) < 0.045) & (n[:, 1] > 0.8) | (np.abs(c[:, 1]) < 0.02) & (n[:, 1] > 0.6) | (verts[tris][:, :, 1].max(1) < 0.012)
    x0, z0, x1, z1 = CFG["rug"]
    drop |= is_floor & (flat[:, 0] > x0) & (flat[:, 0] < x1) & (flat[:, 1] > z0) & (flat[:, 1] < z1)
    drop &= indoors & (c[:, 2] < end)
    for x0, z0, x1, z1 in CFG["floorRedo"]:                # smears of whoever held the phone
        drop |= (flat[:, 0] > x0) & (flat[:, 0] < x1) & (flat[:, 1] > z0) & (flat[:, 1] < z1) & (c[:, 1] < 0.35) & (edge_distance(flat, OUTLINE) > 0.1)

    # 3. desks
    desk_like = (n[:, 1] > 0.9) & (c[:, 1] > 0.66) & (c[:, 1] < 0.84)
    on_desk = np.zeros(len(c), bool)
    for q in CFG["desks"]:
        on_desk |= desk_like & inside(flat, np.array(q))
    rgb, valid = bake_top(room, on_desk, 1024, "desks")
    desk_image = write_image("desks", fill(rgb, ~grow_mask(~valid, 2)))
    shell_image, quads, uvs, swatch = bake_shell(c, n, a, colour)
    tops, top_uvs, sides = [], [], []
    for q in CFG["desks"]:
        q = np.array(q)
        t = desk_like & inside(flat, q)
        o = np.argsort(c[t, 1])
        cum = np.cumsum(a[t][o])
        y = float(c[t, 1][o][np.searchsorted(cum, cum[-1] / 2)])
        print(f"desk at {q.mean(0).round(2)}: top {y * 100:.1f} cm")
        drop |= inside(flat, q) & (c[:, 1] > y - 0.07) & (c[:, 1] < y + 0.03)
        x0, z0, x1, z1 = CFG["couch"]
        couch = (flat[:, 0] > x0) & (flat[:, 0] < x1) & (flat[:, 1] > z0) & (flat[:, 1] < z1)
        white = (np.ptp(colour, axis=1) < 0.12) & (colour.mean(1) > 0.45) & ~couch     # the ragged rim, not a chair
        drop |= white & inside(flat, grown(q, 0.07)) & (c[:, 1] > y - 0.12) & (c[:, 1] < y + 0.04)
        drop |= inside(flat, grown(q, 0.05)) & ~couch & (colour.mean(1) > 0.33) & (c[:, 1] > y - 0.25) & (c[:, 1] < y)   # shreds underneath
        ring = q[::-1]                                       # counter-clockwise from above
        tops.append([(x, y, z) for x, z in ring])
        top_uvs.append([(x / SPAN + 0.5, 0.5 - z / SPAN) for x, z in ring])
        tops_down = [(x, y - SLAB, z) for x, z in ring]
        sides.append(tops_down[::-1])
        sides += [[tops_down[i], tops_down[(i + 1) % 4], tops[-1][(i + 1) % 4], tops[-1][i]] for i in range(4)]
    floor = add_mesh("floor", floor_image, *floor_quad)      # only now: the bakes must not see it
    desks = add_mesh("desks", desk_image, tops, top_uvs)

    # 4. shell (desk edges share its texture)
    shell = add_mesh("shell", shell_image, quads + sides, uvs + [[swatch] * 4] * len(sides))

    # 5. tidy
    hallway = (c[:, 2] > 3.0) & (flat[:, 0] > -1.6) & (flat[:, 0] < 2.6) & ~((flat[:, 0] > 0.68) & (c[:, 2] < 3.3))
    outside = ~inside(flat, grown(OUTLINE, SHELL_GAP - 0.005)) & ~hallway
    outside |= (c[:, 1] > SHELL_TOP - 0.01) & ~hallway
    stub = (c[:, 1] > 1.7) & (c[:, 1] < 2.445) & inside(flat, OUTLINE) & (edge_distance(flat, OUTLINE) > 0.7)
    drop |= outside | stub
    sl.delete_tris(room, drop)
    print(f"removed {drop.sum()} of {len(drop)} triangles ({outside.sum()} outside the walls, {stub.sum()} hanging mid-room)")

    # drop the preview emission nodes, so that the exporter sees a normal textured material again
    for mat in room.data.materials:
        t = mat.node_tree
        tex = next(x for x in t.nodes if x.type == "TEX_IMAGE")
        bsdf = next(x for x in t.nodes if x.type == "BSDF_PRINCIPLED")
        t.links.new(tex.outputs[0], bsdf.inputs["Base Color"])
        t.links.new(bsdf.outputs[0], next(x for x in t.nodes if x.type == "OUTPUT_MATERIAL").inputs[0])
    room.data.materials[0].name = "scan"
    bpy.ops.object.select_all(action="DESELECT")
    for o in (floor, desks, shell, room):
        o.select_set(True)
    bpy.context.view_layer.objects.active = room
    bpy.ops.object.join()
    room.name = room.data.name = "room"
    bpy.ops.export_scene.gltf(filepath=os.path.join(ROOT, "assets/source/room-repaired.glb"), export_format="GLB",
                              export_normals=False, export_yup=True)


main()
