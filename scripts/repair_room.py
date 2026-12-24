"""Phase B: fix the rough spots of the scanned room.

    scripts/blender.sh scripts/repair_room.py

Everything new is coloured from the scan's own texture. In order:
  1. unwarp    the scanned floor dips by up to 7 cm; pull it (and what stands on it) back to y = 0
  2. floor     replace the floor by one flat quad, baked from above, holes and smears painted over
  3. tables    replace the ragged tables by modeled ones: tops baked the same way, T-legs where the scan shows them
  4. shell     closed walls and ceiling just behind the scanned ones, so cracks show wall, not void
  5. ceiling   repaint the tile the projector hung from, as if it had never been there
  6. tidy      drop geometry outside the walls (window reflections) and stubs hanging mid-air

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
from mathutils import Matrix  # noqa: E402
import scanlib as sl  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets/source/repair")
CFG = json.load(open(os.path.join(ROOT, "scripts/room.config.json")))
OUTLINE = np.array(CFG["outline"])
SPAN = 6.4            # baked top views cover x, z in -SPAN/2..SPAN/2
SHELL_GAP = 0.07
SHELL_TOP = 2.63
SHELL_CELL = 0.05
SLAB = 0.032
CORNER = 0.04         # radius of the table tops' corners
FOOT = 0.56           # length of the bar a table leg stands on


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


def bake_top(obj, keep, px, name, from_below=False):
    """Straight-down (or straight-up) view of some triangles, as (rgb, valid); rows run along z either way."""
    part = obj.copy()
    part.data = obj.data.copy()
    bpy.context.collection.objects.link(part)
    sl.delete_tris(part, ~keep)
    obj.hide_render = True
    s = sl.setup_render(px, px)
    s.render.film_transparent = True
    s.render.image_settings.color_mode = "RGBA"
    cam = sl.add_camera((0, 30, 0), None, ortho=SPAN, up_north=True)
    if from_below:
        cam.matrix_world = Matrix(((1, 0, 0, 0), (0, -1, 0, 0), (0, 0, -1, -30), (0, 0, 0, 1)))
    path = os.path.join(OUT, f"{name}-raw.png")
    sl.render(path)
    obj.hide_render = False
    bpy.data.objects.remove(part)
    bpy.data.objects.remove(cam)
    a = read_image(path)[::-1 if from_below else 1]
    os.remove(path)
    return a[..., :3], a[..., 3] > 0.99


def bake_floor(obj, keep):
    px = 2048
    rgb, valid = bake_top(obj, keep, px, "floor")
    at = lambda v: int((v + SPAN / 2) / SPAN * px)  # noqa: E731
    hole = grow_mask(~valid, 4)
    mid = (np.arange(px) + 0.5) / px * SPAN - SPAN / 2
    spots = np.stack(np.meshgrid(mid, mid), -1).reshape(-1, 2)
    for table in CFG["tables"]:                             # smeared table feet; the modeled ones stand there now
        for at_foot, along, across in table_feet(table):
            d = spots - at_foot
            hole |= ((np.abs(d @ across) < FOOT / 2 + 0.1) & (np.abs(d @ along) < 0.08)).reshape(px, px)
    for x0, z0, x1, z1 in CFG["floorRedo"]:
        hole[at(z0):at(z1), at(x0):at(x1)] = True
    return write_image("floor", paint_over(rgb, hole, [at(v) for v in CFG["carpetSample"]]))


def paint_over(rgb, hole, sample):
    """Continue the surroundings into the hole, with the grain of a clean sample [x0, y0, x1, y1] on top."""
    x0, y0, x1, y1 = sample
    grain = rgb[y0:y1, x0:x1]
    grain = grain - blur(grain, 12)
    grain = np.concatenate([grain, grain[::-1]], 0)
    grain = np.concatenate([grain, grain[:, ::-1]], 1)
    h, w = hole.shape
    grain = np.tile(grain, (math.ceil(h / grain.shape[0]), math.ceil(w / grain.shape[1]), 1))[:h, :w]
    soft = blur(hole.astype(float), 3)[..., None]
    smooth = fill(rgb, ~hole)
    return rgb * (1 - soft) * ~hole[..., None] + (smooth + grain) * np.where(hole[..., None], 1, soft)


def redo_ceiling(obj, c, n, a, flat):
    """A new sheet for one ceiling tile: (image, faces, uvs) and the scanned triangles it replaces."""
    px, margin = 4096, 0.05
    ceiling = (n[:, 1] < -0.5) & (c[:, 1] > 2.35) & (c[:, 1] < 2.6)
    rgb, valid = bake_top(obj, ceiling, px, "ceiling", from_below=True)
    at = lambda v: int((v + SPAN / 2) / SPAN * px)  # noqa: E731
    x0, z0, x1, z1 = CFG["ceilingRedo"]
    hole = ~valid
    hole[at(z0):at(z1), at(x0):at(x1)] = True
    # only the tile's surroundings matter: work on a crop that also holds the sample
    s0, t0, s1, t1 = CFG["ceilingSample"]
    left, top = at(min(x0, s0) - 0.2), at(min(z0, t0) - 0.2)
    crop = np.s_[top:at(max(z1, t1) + 0.2), left:at(max(x1, s1) + 0.2)]
    done = paint_over(rgb[crop], hole[crop], [at(s0) - left, at(t0) - top, at(s1) - left, at(t1) - top])
    u0, v0, u1, v1 = at(x0 - margin), at(z0 - margin), at(x1 + margin), at(z1 + margin)
    image = write_image("ceiling", done[v0 - top:v1 - top, u0 - left:u1 - left])

    # follow the scanned ceiling at the rim, a hair behind it, so that the ragged cut does not show
    near = lambda x, z: ceiling & (np.abs(flat[:, 0] - x) < 0.09) & (np.abs(flat[:, 1] - z) < 0.09)  # noqa: E731
    world = lambda k: k / px * SPAN - SPAN / 2  # noqa: E731
    xs, zs = np.linspace(world(u0), world(u1), 5), np.linspace(world(v0), world(v1), 9)
    y = np.zeros((9, 5, 1))
    rim = np.ones((9, 5), bool)
    rim[1:-1, 1:-1] = False
    for i, j in zip(*np.nonzero(rim)):
        t = near(xs[j], zs[i])
        y[i, j] = np.average(c[t, 1], weights=a[t])
    y = fill(y, rim)[..., 0] + 0.003
    faces, uvs = [], []
    for i in range(8):
        for j in range(4):
            k = [(i, j), (i, j + 1), (i + 1, j + 1), (i + 1, j)]
            faces.append([(xs[q], y[p, q], zs[p]) for p, q in k])
            uvs.append([(q / 4, 1 - p / 8) for p, q in k])
    print(f"ceiling tile: rim at {y[rim].min():.3f} to {y[rim].max():.3f} m")
    gone = (flat[:, 0] > x0) & (flat[:, 0] < x1) & (flat[:, 1] > z0) & (flat[:, 1] < z1) & (c[:, 1] > 1.7)
    return image, faces, uvs, gone


def bake_shell(c, n, a, colour):
    """Colours of the shell: one strip of walls on top, the ceiling below, and flat swatches for the tables."""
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
    h, w = rows + side, max(at, side + 24)
    image = np.full((h, w, 3), 0.45)
    image[:rows, :at], image[rows:, :side] = walls, ceiling
    swatches = {}
    for i, (name, rgb) in enumerate(PALETTE.items()):
        row, col = rows + 3 + 6 * (i % 20), side + 6 + 6 * (i // 20)
        image[row - 3:row + 3, col - 3:col + 3] = rgb
        swatches[name] = (col / w, 1 - row / h)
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
    return im, quads, uvs, swatches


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


def add_mesh(name, image, faces, uvs):
    me = bpy.data.meshes.new(name)
    ends = np.cumsum([len(f) for f in faces])
    me.from_pydata([tuple(p) for p in sl.g2b(np.concatenate(faces))], [], [tuple(range(e - len(f), e)) for f, e in zip(faces, ends)])
    me.uv_layers.new(name="UVMap").data.foreach_set("uv", np.concatenate(uvs).astype(np.float32).ravel())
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


# ------------------------------------------------------------------------ tables

# The room is drawn unlit, so the modeled parts bring their own shading: five tones per metal, dark to light.
METALS = {"grey": ((0.17, 0.165, 0.16), (0.52, 0.51, 0.49)), "black": ((0.035, 0.037, 0.045), (0.24, 0.25, 0.28))}
PALETTE = {f"{m}{i}": np.array(lo) + (np.array(hi) - lo) * i / 4 for m, (lo, hi) in METALS.items() for i in range(5)}
PALETTE |= {"edge0": (0.30, 0.29, 0.28), "edge1": (0.52, 0.51, 0.49), "edge2": (0.64, 0.62, 0.59), "edge3": (0.72, 0.70, 0.67), "under": (0.2, 0.19, 0.18)}


def table_frame(table):
    """Start of the long middle line, its direction and length, and the direction across."""
    q = np.array(table["corners"])
    if np.linalg.norm(q[1] - q[0]) < np.linalg.norm(q[2] - q[1]):
        q = np.roll(q, -1, 0)
    a, b = (q[0] + q[3]) / 2, (q[1] + q[2]) / 2
    if (b - a).sum() < 0:                                   # "legs" are measured from the end nearer the back left
        a, b = b, a
    length = np.linalg.norm(b - a)
    along = (b - a) / length
    return a, along, length, np.array([-along[1], along[0]])


def table_feet(table):
    a, along, length, across = table_frame(table)
    first, last = table["legs"]
    return [(a + along * first, along, across), (a + along * (length - last), along, across)]


def tone(metal, normal):
    shade = 0.45 + 0.45 * normal[1] + 0.25 * normal[0] + 0.15 * normal[2]
    return f"{metal}{int(np.clip(round(shade * 4), 0, 4))}"


def tube(points, rings, metal):
    """Side faces between consecutive rings of 3D points, toned by the way they face."""
    out = []
    for lo, hi in zip(rings, rings[1:]):
        for i in range(len(lo)):
            j = (i + 1) % len(lo)
            f = np.array([lo[i], lo[j], hi[j], hi[i]])
            n = np.cross(f[2] - f[0], f[3] - f[1])
            n = n / max(np.linalg.norm(n), 1e-12)
            n = n * (np.sign(n @ (f.mean(0) - points)) or 1)
            out.append((f, tone(metal, n)))
    return out


def table_leg(at, along, across, top, metal):
    """A round column on a long low foot with two glides, and the bracket that holds the top."""
    out = []
    place = lambda u, v, y: np.array([*(at + along * u + across * v), 0.0])[[0, 2, 1]] + (0, y, 0)  # noqa: E731
    turn = np.arange(12) / 12 * math.tau

    def cylinder(u, v, r, y0, y1):
        rings = [[place(u + r * math.cos(t), v + r * math.sin(t), y) for t in turn] for y in (y0, y1)]
        mid = place(u, v, 0)
        for f, name in tube(mid, rings, metal):
            out.append((f, name))

    cylinder(0, 0, 0.028, 0.05, top - 0.012)
    for end in (-1, 1):
        cylinder(0, end * (FOOT / 2 - 0.035), 0.016, 0, 0.016)
    # the foot: an arched profile, tapering at both ends
    arch = [(-0.029, 0), (-0.029, 0.022), (-0.021, 0.038), (-0.008, 0.045), (0.008, 0.045), (0.021, 0.038), (0.029, 0.022), (0.029, 0)]
    stations = [(-1, 0.78, 0.0), (-1, 0.94, 0.007), (-1, 1.0, 0.02), (1, 1.0, 0.02), (1, 0.94, 0.007), (1, 0.78, 0.0)]
    rings = [[place(u * k, s * (FOOT / 2 - back), 0.012 + y * k) for u, y in arch] for s, k, back in stations]
    out += tube(place(0, 0, 0.02), rings, metal)
    out += [(np.array(rings[0]), f"{metal}1"), (np.array(rings[-1]), f"{metal}2")]
    # bracket
    box = [[place(u, v, y) for u, v in ((-0.03, -0.2), (0.03, -0.2), (0.03, 0.2), (-0.03, 0.2))] for y in (top - 0.022, top)]
    out += [(f, f"{metal}0") for f, _ in tube(place(0, 0, top), box, metal)] + [(np.array(box[0]), f"{metal}0")]
    return out


def table_top(corners, y):
    """The top face (to be textured from the scan), and the rounded rim and underside in flat colours."""
    q = np.array(corners)[::-1]                             # counter-clockwise from above
    outline, outward = [], []
    for p, before, after in zip(q, np.roll(q, 1, 0), np.roll(q, -1, 0)):
        u, v = ((o - p) / np.linalg.norm(o - p) for o in (before, after))
        centre = p + (u + v) * CORNER
        for t in np.linspace(0, math.pi / 2, 5):
            d = -v * math.cos(t) - u * math.sin(t)
            outline.append(centre + d * CORNER)
            outward.append(d)
    outline, outward = np.array(outline), np.array(outward)
    ring = lambda inset, dy: [(x, y - dy, z) for x, z in outline - outward * inset]  # noqa: E731
    rings = [ring(0.009, 0), ring(0.0025, 0.0035), ring(0, 0.011), ring(0, 0.021), ring(0.0025, 0.0285), ring(0.009, SLAB)]
    parts = []
    for (a, b), name in zip(zip(rings, rings[1:]), ("edge3", "edge3", "edge2", "edge1", "edge0")):
        parts += [(np.array([b[i], b[(i + 1) % len(a)], a[(i + 1) % len(a)], a[i]]), name) for i in range(len(a))]
    return np.array(rings[0]), parts + [(np.array(rings[-1][::-1]), "under")]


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

    # 3. tables
    top_like = (n[:, 1] > 0.9) & (c[:, 1] > 0.66) & (c[:, 1] < 0.84)
    on_table = np.zeros(len(c), bool)
    for table in CFG["tables"]:
        on_table |= top_like & inside(flat, np.array(table["corners"]))
    rgb, valid = bake_top(room, on_table, 1024, "tables")
    table_image = write_image("tables", fill(rgb, ~grow_mask(~valid, 2)))
    shell_image, faces, uvs, swatches = bake_shell(c, n, a, colour)
    x0, z0, x1, z1 = CFG["couch"]
    couch = (flat[:, 0] > x0) & (flat[:, 0] < x1) & (flat[:, 1] > z0) & (flat[:, 1] < z1)
    white = (np.ptp(colour, axis=1) < 0.12) & (colour.mean(1) > 0.45) & ~couch         # the ragged rim, not a chair
    tops, top_uvs, parts = [], [], []
    for table in CFG["tables"]:
        q = np.array(table["corners"])
        t = top_like & inside(flat, q)
        o = np.argsort(c[t, 1])
        cum = np.cumsum(a[t][o])
        y = float(c[t, 1][o][np.searchsorted(cum, cum[-1] / 2)])
        print(f"table at {q.mean(0).round(2)}: top {y * 100:.1f} cm")
        drop |= inside(flat, q) & (c[:, 1] > y - 0.07) & (c[:, 1] < y + 0.03)
        drop |= white & inside(flat, grown(q, 0.07)) & (c[:, 1] > y - 0.12) & (c[:, 1] < y + 0.04)
        drop |= inside(flat, grown(q, 0.05)) & ~couch & (colour.mean(1) > 0.33) & (c[:, 1] > y - 0.25) & (c[:, 1] < y)   # shreds underneath
        for at, along, across in table_feet(table):          # what the scan caught of the legs
            u, v = np.abs((flat - at) @ along), np.abs((flat - at) @ across)
            drop |= (u < 0.07) & (v < FOOT / 2 + 0.08) & (c[:, 1] < 0.09) | (np.hypot(u, v) < 0.06) & (c[:, 1] < y)
            drop |= (u < 0.18) & (v < FOOT / 2 + 0.05) & (colour.mean(1) > 0.33) & (c[:, 1] > 0.02) & (c[:, 1] < y) & ~couch
            parts += table_leg(at, along, across, y - SLAB, table["metal"])
        top, rim = table_top(q, y)
        tops.append(top)
        top_uvs.append([(x / SPAN + 0.5, 0.5 - z / SPAN) for x, _, z in top])
        parts += rim
    ceiling_image, tile, tile_uvs, gone = redo_ceiling(room, c, n, a, flat)
    drop |= gone
    ceiling = add_mesh("ceiling", ceiling_image, tile, tile_uvs)
    floor = add_mesh("floor", floor_image, *floor_quad)      # only now: the bakes must not see it
    tables = add_mesh("tables", table_image, tops, top_uvs)

    # 4. shell (the tables' legs and rims share its texture)
    shell = add_mesh("shell", shell_image, faces + [f for f, _ in parts], uvs + [[swatches[name]] * len(f) for f, name in parts])

    # 6. tidy
    hallway = (c[:, 2] > 3.0) & (flat[:, 0] > -1.6) & (flat[:, 0] < 2.6) & ~((flat[:, 0] > 0.68) & (c[:, 2] < 3.3))
    outside = ~inside(flat, grown(OUTLINE, SHELL_GAP - 0.005)) & ~hallway
    outside |= (c[:, 1] > SHELL_TOP - 0.01) & ~hallway
    stub = (c[:, 1] > 1.7) & (c[:, 1] < 2.445) & inside(flat, OUTLINE) & (edge_distance(flat, OUTLINE) > 0.7)
    drop |= outside | stub

    # whatever small bits still float under the tables
    left = np.flatnonzero(~drop)
    part, _ = sl.components(verts, tris[left])
    low, high = np.full((part.max() + 1, 3), np.inf), np.full((part.max() + 1, 3), -np.inf)
    for k in range(3):
        np.minimum.at(low, part, verts[tris[left, k]])
        np.maximum.at(high, part, verts[tris[left, k]])
    under = np.zeros(len(left), bool)
    for table in CFG["tables"]:
        under |= inside(flat[left], grown(np.array(table["corners"]), 0.1)) & (c[left, 1] < 0.8)
    small = np.linalg.norm(high - low, axis=1) < 0.35
    hanging = (low[:, 1] > 0.45) & (high[:, 1] < 0.8)
    scrap = under & (small | hanging)[part] & ~couch[left]
    drop[left[scrap]] = True
    sl.delete_tris(room, drop)
    print(f"removed {drop.sum()} of {len(drop)} triangles ({outside.sum()} outside the walls, {stub.sum()} hanging mid-room, {scrap.sum()} scraps under tables)")

    # drop the preview emission nodes, so that the exporter sees a normal textured material again
    for mat in room.data.materials:
        t = mat.node_tree
        tex = next(x for x in t.nodes if x.type == "TEX_IMAGE")
        bsdf = next(x for x in t.nodes if x.type == "BSDF_PRINCIPLED")
        t.links.new(tex.outputs[0], bsdf.inputs["Base Color"])
        t.links.new(bsdf.outputs[0], next(x for x in t.nodes if x.type == "OUTPUT_MATERIAL").inputs[0])
    room.data.materials[0].name = "scan"
    bpy.ops.object.select_all(action="DESELECT")
    for o in (floor, tables, ceiling, shell, room):
        o.select_set(True)
    bpy.context.view_layer.objects.active = room
    bpy.ops.object.join()
    room.name = room.data.name = "room"
    bpy.ops.export_scene.gltf(filepath=os.path.join(ROOT, "assets/source/room-repaired.glb"), export_format="GLB",
                              export_normals=False, export_yup=True)


main()
