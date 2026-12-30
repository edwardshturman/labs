"""Modeled stand-ins for the objects, built to measured or published sizes.

    python3 scripts/standin_textures.py
    scripts/blender.sh scripts/build_standins.py [-- od11 guitar whiteboard green-plum box-gold ...]

Writes assets/source/standins/<id>.glb (one mesh, one atlas material, soft shading in COLOR_0
because the room is drawn unlit) and assets/review/standin-<id>.png.

Origins: at the centre of the footprint, on the ground, except the whiteboard's: the board's centre, on the
wall plane. +Y is up and +Z is the front, into the room.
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
DIR = os.path.join(ROOT, "assets/source/standins")
LAYOUT = json.load(open(os.path.join(DIR, "layout.json")))


class Builder:
    """Collects parts in millimetres. Each vertex gets a position, a UV and a baked shade."""

    def __init__(self, rects):
        self.rects, self.verts, self.uvs, self.shades, self.faces = rects, [], [], [], []
        self.place = lambda p: p

    def uv(self, rect, s, t):
        """s, t in 0..1 across the rect, t upwards; kept off the border so filtering cannot bleed."""
        r = self.rects[rect]
        s, t = (np.clip(np.asarray(k, float), 0.004, 0.996) for k in (s, t))
        return np.stack([r["u0"] + s * (r["u1"] - r["u0"]), r["vBottom"] + t * (r["vTop"] - r["vBottom"])], -1)

    def photo_uv(self, rect, x, y):
        r = self.rects[rect]
        return self.uv(rect, (x - r["x0"]) / (r["x1"] - r["x0"]), (y - r["y0"]) / (r["y1"] - r["y0"]))

    def add(self, verts, faces, uvs, smooth=False, lit=False, dim=1.0):
        """lit: the texture is a photo with its own lighting, so leave it alone. dim darkens each vertex, for the inside of things."""
        dim = np.broadcast_to(np.asarray(dim, float), len(verts))
        verts, uvs = self.place(np.asarray(verts, float)), np.asarray(uvs, float)
        normals = np.zeros_like(verts)
        out = []
        for f in faces:
            p = verts[list(f)]
            q = np.roll(p, -1, axis=0)
            out.append(np.cross(p, q).sum(0))            # Newell: works for concave polygons too
        if not smooth:                                    # split so every face has its own shade
            flat = [i for f in faces for i in f]
            normals = np.repeat(np.array(out), [len(f) for f in faces], axis=0)
            verts, uvs, dim = verts[flat], uvs[flat], dim[flat]
            ends = np.cumsum([0] + [len(f) for f in faces])
            faces = [tuple(range(a, b)) for a, b in zip(ends[:-1], ends[1:])]
        else:
            for f, n in zip(faces, out):
                normals[list(f)] += n
        nx, ny, _ = (normals / np.maximum(np.linalg.norm(normals, axis=1), 1e-9)[:, None]).T
        # ceiling light (linear values): full on top, dimmer on the sides, dark underneath; left and
        # right sides a little darker than front and back so that corners read
        shade = np.ones(len(verts)) if lit else np.where(ny > 0, 0.7 + 0.3 * ny, 0.7 + 0.42 * ny) * (1 - 0.18 * nx ** 2)
        shade = shade * dim
        base = len(self.verts)
        self.verts += verts.tolist()
        self.uvs += uvs.tolist()
        self.shades += shade.tolist()
        self.faces += [tuple(base + i for i in f) for f in faces]

    def box(self, lo, hi, rect):
        x, y, z = zip(lo, hi)
        v = [(x[i & 1], y[i >> 1 & 1], z[i >> 2 & 1]) for i in range(8)]
        f = [(4, 5, 7, 6), (1, 0, 2, 3), (5, 1, 3, 7), (0, 4, 6, 2), (6, 7, 3, 2), (0, 1, 5, 4)]
        self.add(v, f, self.uv(rect, [0.1 + 0.8 * (i & 1) for i in range(8)], [0.1 + 0.8 * (i >> 1 & 1) for i in range(8)]))

    def tube(self, path, radius, rect, sides=8, closed=False, squash=1.0):
        """squash flattens the section across its second axis."""
        path = np.asarray(path, float)
        n = len(path)
        tan = np.roll(path, -1, 0) - np.roll(path, 1, 0) if closed else np.gradient(path, axis=0)
        tan /= np.linalg.norm(tan, axis=1)[:, None]
        ref = np.eye(3)[np.abs(tan).max(0).argmin()]      # the axis the path follows least
        a = np.cross(tan, ref)
        a /= np.linalg.norm(a, axis=1)[:, None]
        b = np.cross(tan, a)
        ang = np.arange(sides) / sides * 2 * math.pi + math.pi / sides
        radius = np.broadcast_to(radius, n)[:, None, None]
        rings = path[:, None] + radius * (np.cos(ang)[None, :, None] * a[:, None] + squash * np.sin(ang)[None, :, None] * b[:, None])
        verts = rings.reshape(-1, 3)
        at = lambda i, j: (i % n) * sides + j % sides  # noqa: E731
        faces = [(at(i, j), at(i, j + 1), at(i + 1, j + 1), at(i + 1, j)) for i in range(n if closed else n - 1) for j in range(sides)]
        s = np.tile(np.abs(np.linspace(-1, 1, sides, endpoint=False)), n)
        t = np.repeat(np.linspace(0, 1, n), sides)
        uv = self.uv(rect, 0.1 + 0.8 * s, 0.1 + 0.8 * t)
        self.add(verts, faces, uv, smooth=True)
        if not closed:
            for i, order in ((0, range(sides - 1, -1, -1)), (n - 1, range(sides))):
                self.add(rings[i], [tuple(order)], uv[:sides])

    def finish(self, name):
        me = bpy.data.meshes.new(name)
        me.from_pydata([tuple(p) for p in sl.g2b(np.array(self.verts) / 1000)], [], self.faces)
        idx = np.empty(len(me.loops), np.int32)
        me.loops.foreach_get("vertex_index", idx)
        me.uv_layers.new(name="UVMap").data.foreach_set("uv", np.array(self.uvs, np.float32)[idx].ravel())
        col = me.color_attributes.new("Shade", "FLOAT_COLOR", "POINT")
        s = np.array(self.shades, np.float32)
        col.data.foreach_set("color", np.stack([s, s, s, np.ones_like(s)], 1).ravel())
        me.color_attributes.active_color = col
        me.materials.append(atlas_material(name))
        obj = bpy.data.objects.new(name, me)
        bpy.context.collection.objects.link(obj)
        mod = obj.modifiers.new("tri", "TRIANGULATE")
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.modifier_apply(modifier=mod.name)
        return obj


def atlas_material(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    t = m.node_tree
    tex = t.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(os.path.join(DIR, f"{name}.png"))
    bsdf = next(n for n in t.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Metallic"].default_value, bsdf.inputs["Roughness"].default_value = 0, 1
    t.links.new(tex.outputs[0], bsdf.inputs["Base Color"])
    m.use_backface_culling = True
    return m


# ---------------------------------------------------------------- the objects

def od11(b, _):
    half, height, base = 131.0, 281.0, 10.0
    b.box((-half + 12, 0, -half + 12), (half - 12, base, half - 12), "black")

    def ring(inset, y, radius=5.0, steps=4):
        c, pts = half - inset - radius, []
        for q, (sx, sz) in enumerate([(1, 1), (-1, 1), (-1, -1), (1, -1)]):
            for k in range(steps + 1):
                a = math.pi / 2 * (q + k / steps)
                pts.append((sx * c + radius * math.cos(a), y, sz * c + radius * math.sin(a)))
        return pts
    rings = [ring(2, base), ring(0, base + 2), ring(0, height - 3), ring(0.9, height - 0.9), ring(3, height)]
    n = len(rings[0])
    faces = [(i * n + j, (i + 1) * n + j, (i + 1) * n + (j + 1) % n, i * n + (j + 1) % n) for i in range(4) for j in range(n)]
    verts = np.array(rings).reshape(-1, 3)
    b.add(verts, faces, b.uv("white", np.full(len(verts), 0.5), np.full(len(verts), 0.5)))
    top = np.array(rings[-1])
    b.add(top, [tuple(range(n))[::-1]], b.uv("top", 0.5 + top[:, 0] / (2 * half), 0.5 - top[:, 2] / (2 * half)), lit=True)
    b.add(np.array(rings[0]), [tuple(range(n))], b.uv("black", np.full(n, 0.5), np.full(n, 0.5)))


def whiteboard(b, _):
    w, h, gap, thick = 914.5, 609.5, 25.0, 5.0
    b.box((-w, -h, gap), (w, h, gap + thick), "edge")
    z = gap + thick + 0.4
    b.add([(-w, -h, z), (w, -h, z), (w, h, z), (-w, h, z)], [(0, 1, 2, 3)], b.uv("face", [0, 1, 1, 0], [0, 0, 1, 1]), lit=True)
    for x in (-w + 42, 0, w - 42):
        for y in (-h + 42, h - 42):
            b.tube([(x, y, 0), (x, y, gap)], 10, "chrome", 12)


def guitar(b, shape):
    lean, z_front = math.radians(15.8), 6.0
    body, head = np.array(shape["body"]), np.array(shape["head"])
    nut, joint, board_end = shape["nut"], shape["neckJoint"], shape["boardEnd"]
    tail = body[:, 1].min()
    depth = lambda y: np.interp(y, [tail, joint], [120, 95])  # noqa: E731
    c, s = math.cos(lean), math.sin(lean)
    ground, back_z = 62.0, 90.0                           # where the lower back edge rests

    def place(p):
        y, z = p[:, 1] * c + p[:, 2] * s, -p[:, 1] * s + p[:, 2] * c
        y0, z0 = tail * c - depth(tail) * s, -tail * s - depth(tail) * c
        return np.stack([p[:, 0], y - y0 + ground, z - z0 + back_z], 1)
    b.place = place

    # body: counter-clockwise from the front, starting at the tail
    loop = np.r_[body[::-1], body * (-1, 1)]
    n, (x, y) = len(loop), loop.T
    front, back = np.c_[x, y, np.zeros(n)], np.c_[x, y, -depth(y)]
    b.add(front, [tuple(range(n))], b.photo_uv("top", x, y), lit=True)
    b.add(back, [tuple(range(n))[::-1]], b.uv("back", 0.5 - x / 424, (y + 212) / 514))
    along = np.r_[0, np.cumsum(np.linalg.norm(np.diff(loop, axis=0), axis=1))]
    along = np.abs((along / along[-1] * 4) % 2 - 1)        # mirrored repeat, so no seam
    ring = np.r_[front, back]
    uv = np.r_[b.uv("wood", np.full(n, 0.03), along), b.uv("wood", np.full(n, 0.97), along)]
    b.add(ring, [(i, i + n, (i + 1) % n + n, (i + 1) % n) for i in range(n)], uv, smooth=True)
    b.tube(front + (0, 0, -1.5), 2.6, "cream", 6, closed=True)
    b.tube(back + (0, 0, 1.5), 2.6, "cream", 6, closed=True)

    # fretboard, nut, neck and heel
    half = lambda y: np.interp(y, [board_end, nut], [28.2, 21.5])  # noqa: E731
    ys = np.array([board_end, joint, nut])
    top = np.r_[np.c_[-half(ys), ys, np.full(3, z_front)], np.c_[half(ys), ys, np.full(3, z_front)]]
    b.add(top, [(0, 3, 4, 1), (1, 4, 5, 2)], b.photo_uv("board", top[:, 0] * 0.985, top[:, 1]), lit=True)
    under = top - (0, 0, z_front)
    b.add(np.r_[top, under], [(0, 1, 7, 6), (1, 2, 8, 7), (4, 3, 9, 10), (5, 4, 10, 11), (3, 0, 6, 9)], b.uv("black", np.full(12, 0.5), np.full(12, 0.5)))
    b.box((-21.5, nut - 1, -2), (21.5, nut + 4, z_front + 2.5), "white")
    rows = [(nut + 10, 20, 15), (nut - 30, 22, 20), (joint + 120, 26, 23), (joint + 70, 26.6, 26), (joint + 40, 27, 38), (joint + 18, 26, 62), (joint + 4, 24, 86), (joint - 6, 23, 92)]
    m, arc = 11, np.linspace(0, math.pi, 11)
    neck = np.array([[(-w * math.cos(a), yy, -d * math.sin(a) ** 0.8) for a in arc] for yy, w, d in rows]).reshape(-1, 3)
    faces = [(i * m + j, i * m + j + 1, (i + 1) * m + j + 1, (i + 1) * m + j) for i in range(len(rows) - 1) for j in range(m - 1)]
    b.add(neck, faces, b.uv("wood", np.tile(np.linspace(0.1, 0.9, m), len(rows)), np.repeat(np.linspace(1, 0, len(rows)), m)), smooth=True)

    # headstock, tilted back about the nut; its outline is already as seen from the front
    face_z = lambda y: 4 - (np.asarray(y) - nut) * math.tan(math.radians(14))  # noqa: E731
    loop = np.r_[head, head[::-1] * (-1, 1)]
    n, (x, y) = len(loop), loop.T
    f, k = np.c_[x, y, face_z(y)], np.c_[x, y, face_z(y) - 15]
    b.add(f, [tuple(range(n))], b.photo_uv("head", x, y), lit=True)
    b.add(k, [tuple(range(n))[::-1]], b.uv("wood", 0.5 - x / 120, (y - nut) / 180))
    b.add(np.r_[f, k], [(i, i + n, (i + 1) % n + n, (i + 1) % n) for i in range(n)], b.uv("wood", np.full(2 * n, 0.3), np.r_[y, y] / 200 - 3.25))
    for tx, ty in shape["tuners"]:
        z, side = float(face_z(ty)), math.copysign(1, tx)
        edge = side * float(np.interp(ty, head[:, 1], head[:, 0]))
        b.tube([(tx, ty, z), (tx, ty, z + 9)], 3.2, "chrome", 8)
        b.box((min(tx - 7, tx + 7), ty - 11, z - 24), (max(tx - 7, tx + 7), ty + 11, z - 15), "chrome")
        b.tube([(tx, ty, z - 19), (edge + side * 10, ty, z - 19)], 2.2, "chrome", 6)
        b.tube([(edge + side * d, ty, z - 19) for d in (9, 13, 22, 25)], [5, 9.5, 9.5, 6], "chrome", 10, squash=0.5)

    # stand (K&M 17541): legs in the plane z = 0
    b.place = lambda p: p
    wedge = [(-20, 422), (20, 422), (42, 352), (-42, 352)]
    v = [(x, y, z) for z in (16, -24) for x, y in wedge]
    b.add(v, [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)], b.uv("cork", [0, 1, 1, 0] * 2, [1, 1, 0, 0] * 2))
    for sx in (-1, 1):
        leg = lambda y, z=0.0: (sx * np.interp(y, [20, 380], [138, 26]), y, z)  # noqa: E731, B023
        b.tube([leg(380, -4), leg(20, 0)], 12, "black", 8)
        foot = sx * 138
        b.tube([(foot, 20, -125), (foot, 20, 125)], 13, "black", 8)
        for end in (-1, 1):
            b.tube([(foot, 20, end * 92), (foot, 20, end * 137)], 19, "black", 10)
        # hooks follow the underside of the tilted body
        under = place(np.array([[122.0, lower_edge(body, 122.0), -depth(tail)], [122.0, lower_edge(body, 122.0), 0]])) - (0, 12, 0)
        (_, y0, z0), (_, y1, z1) = under
        b.tube([leg(y0 + 26, 6), (sx * 118, y0 + 20, z0 - 40), (sx * 122, y0 + 2, z0 - 14), (sx * 122, y0, z0), (sx * 122, y1, z1 + 4),
                (sx * 122, y1 + 8, z1 + 17), (sx * 122, y1 + 62, z1 + 22)], 8.5, "cork", 8)


SIDES = 32
TURN = np.linspace(-math.pi, math.pi, SIDES + 1)              # the seam, at the back, has its vertices twice


def lathe(b, profile, rect, t, **shading):
    """Turns (radius, height) pairs around the y axis; outside is to the right of the way up. Returns its rings."""
    m = SIDES + 1
    r, y = np.repeat(np.array(profile, float), m, 0).T
    a = np.tile(TURN, len(profile))
    faces = [(i * m + j, i * m + j + 1, (i + 1) * m + j + 1, (i + 1) * m + j) for i in range(len(profile) - 1) for j in range(SIDES)]
    verts = np.c_[r * np.sin(a), y, r * np.cos(a)]
    dim = np.repeat(shading.pop("dim", np.ones(len(profile))), m)
    b.add(verts, faces, b.uv(rect, a / (2 * math.pi) + 0.5, np.repeat(t, m)), smooth=True, dim=dim, **shading)
    return verts.reshape(len(profile), m, 3)


def disc(b, ring, rect, up=True, **shading):
    ring = ring[:-1]
    b.add(ring, [tuple(range(SIDES))[::1 if up else -1]], b.uv(rect, np.full(SIDES, 0.5), np.full(SIDES, 0.5)), **shading)


def bottle(b, shape):
    outside, inside = shape["outside"], shape["inside"]
    outside[0][1] = 0
    around = lathe(b, outside, "wrap", [y / outside[-1][1] for _, y in outside], lit=True)
    disc(b, around[0], "base", up=False)
    mouth = lathe(b, inside, "mouth", [1, 0.9, 0.8, 0], lit=True)
    b.add(mouth[-1][:-1], [tuple(range(SIDES))], b.uv("mouth", np.full(SIDES, 0.5), np.zeros(SIDES)), lit=True)


def cup(b, shape):
    top, bottom, h = shape["top"], shape["bottom"], shape["height"]
    at = lambda y, inset=0.0: (bottom + (top - bottom) * y / h - inset, y)  # noqa: E731
    wall = lathe(b, [at(0), at(h / 2), at(h - 3)], "wall", [0, 0.5, 1], lit=True)
    disc(b, wall[0], "red", up=False)
    lathe(b, [at(h - 3), (top + 2, h - 3.5), (top + 3, h - 1.5), (top + 1.5, h), at(h, 1), at(h / 2, 1.2)], "white", [0.1, 0.2, 0.4, 0.6, 0.8, 0.9],
          dim=[0.8, 0.8, 1.2, 1, 1.25, 0.95])
    floor = lathe(b, [at(h / 2, 1.2), at(4, 1.2)], "white", [0.5, 0.1], dim=[0.95, 0.65])
    disc(b, floor[-1], "white", dim=0.6)


def can(b, shape):
    r, h = shape["radius"], shape["height"]
    low = lathe(b, [(r - 7, 0), (r - 1, 6), (r, 9)], "metal", [0, 0.2, 0.4])
    disc(b, low[0], "metal", up=False)
    lathe(b, [(r, 9), (r, h - 12)], "face", [0, 1], dim=[1.25, 1.25])
    lid = lathe(b, [(r, h - 12), (r - 4, h - 2), (r - 4, h), (r - 6, h), (r - 7, h - 4)], "metal", [0.4, 0.6, 0.7, 0.8, 0.9])
    disc(b, lid[-1], "metal", dim=0.9)
    x, y, z = np.array([(math.cos(a) * 9, h - 3.6, 10 + math.sin(a) * 7) for a in np.linspace(0, math.tau, 12, endpoint=False)]).T      # where it opens
    b.add(np.c_[x, y, z], [tuple(range(12))[::-1]], b.uv("dark", np.full(12, 0.5), np.full(12, 0.5)), lit=True)


# Flaps of the open cartons: side, length, how far they lean out from upright (degrees), what is printed outside,
# and optionally a torn upper edge and a hand hole.
FLAPS = {
    "brown": [("front", 165, 141, "front", {}), ("right", 150, 171, "side", {}), ("back", 140, 14, "front", {}), ("left", 140, 166, "side", {})],
    "gold": [("back", 46, 4, "ink", {"torn": 12}), ("right", 92, 52, "ink", {"torn": 16, "hole": True}), ("left", 52, 7, "ink", {"torn": 10}),
               ("front", 24, 6, "inside", {"torn": 9})],
    "light": [("front", 74, 4, "inside", {"hole": True}), ("right", 74, 48, "ink", {}), ("left", 70, 24, "ink", {}), ("back", 60, 5, "ink", {"torn": 8})],
    "green": [("back", 88, 10, "ink", {}), ("left", 60, 20, "ink", {"torn": 6}), ("right", 66, 62, "ink", {}), ("front", 16, 6, "ink", {"torn": 7})],
}
FILL = {"brown": [("paper", 40)], "gold": [("bag", 62)], "light": [("paper", 156)], "green": [("paper", 84)]}       # what covers the bottom, and how deep
LUMPS = [("paper", (-181, -84), (-30, 88), 190), ("bag", (-181, -25), (-161, -22), 200)]                  # the brown box: x and z range, height


def heights(x, z, size, depth):
    """A crumpled surface: height over the floor of a carton."""
    rng = np.random.default_rng(size)
    waves = sum(k * np.sin(rng.normal(0, f, 2) @ np.array([x.ravel(), z.ravel()]) + rng.uniform(0, 6)) for f, k in ((0.02, 1), (0.05, 0.8), (0.09, 0.5)))
    return depth + 9 * np.clip(waves.reshape(x.shape), -1.5, 1.5)


def carton(b, shape, kind):
    w, d, h = shape["size"]
    t, rng = 3.0, np.random.default_rng(len(kind))
    # each side seen from outside: where its lower left corner is, which way is right, which way is out, how wide
    sides = {"front": ((-w / 2, d / 2), (1, 0), (0, 1), w), "right": ((w / 2, d / 2), (0, -1), (1, 0), d),
             "back": ((w / 2, -d / 2), (-1, 0), (0, -1), w), "left": ((-w / 2, -d / 2), (0, 1), (-1, 0), d)}
    flaps = {f[0]: f[1:] for f in FLAPS[kind]}
    for side, ((x0, z0), (rx, rz), (ox, oz), wide) in sides.items():
        at = lambda u, y, inset=0.0: np.stack([x0 + rx * u - ox * inset, np.broadcast_to(y, np.shape(u)).astype(float), z0 + rz * u - oz * inset], -1)  # noqa: E731, B023
        u = np.array([0, wide, wide, 0], float)
        b.add(at(u, [0, 0, h, h]), [(0, 1, 2, 3)], b.uv("front" if side in ("front", "back") else "side", [0, 1, 1, 0], [0, 0, 1, 1]), dim=1.22)
        v, y = np.array([t, wide - t] * 3), np.repeat([t, h * 0.6, h], 2)
        b.add(at(v, y, t), [(1, 0, 2, 3), (3, 2, 4, 5)], b.uv("inside" if kind != "brown" or side == "back" else "side", v / wide, y / h), dim=np.repeat([0.5, 0.85, 1.15], 2))
        b.add(np.r_[at(u[:2], [h, h]), at(np.array([wide - t, t]), [h, h], t)], [(0, 1, 2, 3)], b.uv("edge", [0, 1, 1, 0], [0, 0, 1, 1]))

        long, lean, printed, extra = flaps[side]
        lean = math.radians(lean)
        up, out = np.array([ox * math.sin(lean), math.cos(lean), oz * math.sin(lean)]), np.array([ox * math.cos(lean), -math.sin(lean), oz * math.cos(lean)])
        along = np.array([rx, 0, rz])
        hinge = np.array([x0, h, z0]) - np.array([ox, 0, oz]) * t / 2
        if lean > math.pi / 2:                               # folded over: keep clear of the wall it hangs against
            hinge = hinge + np.array([ox, 0, oz]) * (t + 2)
        rim = [(3.0, 0.0), (wide - 3, 0.0)]
        if "torn" in extra:
            n = 14
            rim += [(wide - 3 - (wide - 6) * k / n, long + rng.uniform(-1, 0.6) * extra["torn"]) for k in range(n + 1)]
        else:
            rim += [(wide - 5, long - 3), (wide - 8, long), (8, long), (5, long - 3)]
        outline = list(rim)
        if "hole" in extra:                                 # cut from the hinge side, so the outline stays one polygon
            c, reach, r = wide / 2, min(38, wide / 5), 13
            y0 = long * 0.5
            hole = [(c + reach * sx + r * math.sin(a), y0 + r * math.cos(a)) for sx, start in ((1, 0), (-1, math.pi)) for a in np.linspace(start, start + math.pi, 7)]
            first = min(range(len(hole)), key=lambda k: abs(hole[k][0] - c) + hole[k][1])
            hole = hole[first:] + hole[:first + 1]
            outline = [rim[0], (hole[0][0], 0.0), *hole, (hole[0][0], 0.0), *rim[1:]]
        p = np.array(outline)
        face = lambda q, lift: hinge + q[:, :1] * along + q[:, 1:] * up + lift * out  # noqa: E731, B023
        uv = lambda rect: b.uv(rect, p[:, 0] / wide, p[:, 1] / long)  # noqa: E731, B023
        order = tuple(range(len(p)))
        b.add(face(p, t / 2), [order], uv(printed), dim=1.15)
        b.add(face(p, -t / 2), [order[::-1]], uv("flap" if kind != "brown" or side == "front" else "side"), dim=1.12)
        q, n = np.array(rim), len(rim)
        b.add(np.r_[face(q, t / 2), face(q, -t / 2)], [(i, i + n, (i + 1) % n + n, (i + 1) % n) for i in range(1, n)], b.uv("edge", np.full(2 * n, 0.5), np.full(2 * n, 0.5)))
    flat = np.array([(-w / 2, 0, -d / 2), (w / 2, 0, -d / 2), (w / 2, 0, d / 2), (-w / 2, 0, d / 2)]) * (0.98, 1, 0.98)
    b.add(flat + (0, t, 0), [(3, 2, 1, 0)], b.uv("inside", [0, 1, 1, 0], [0, 0, 1, 1]), dim=0.42)

    def sheet(rect, xs, zs, height):
        """Crumpled stuff, faceted so its creases catch the light."""
        n = 15
        x, z = np.meshgrid(np.linspace(*xs, n), np.linspace(*zs, n))
        y = height(x, z)
        k = lambda i, j: i * n + j  # noqa: E731
        faces = [f for i in range(n - 1) for j in range(n - 1) for f in ((k(i, j), k(i + 1, j), k(i + 1, j + 1)), (k(i, j), k(i + 1, j + 1), k(i, j + 1)))]
        b.add(np.c_[x.ravel(), y.ravel(), z.ravel()], faces, b.uv(rect, (x - xs[0]).ravel() / (xs[1] - xs[0]), (z - zs[0]).ravel() / (zs[1] - zs[0])),
              dim=(0.55 + 0.45 * np.clip(y / (h * 0.7), 0, 1)).ravel())
    for rect, depth in FILL[kind]:
        sheet(rect, (-w / 2 + t, w / 2 - t), (-d / 2 + t, d / 2 - t), lambda x, z: heights(x, z, len(kind), depth))  # noqa: B023
    for k, (rect, xs, zs, tall) in enumerate(LUMPS if kind == "brown" else []):
        mid, half = (np.mean(xs), np.mean(zs)), ((xs[1] - xs[0]) / 2, (zs[1] - zs[0]) / 2)
        def lump(x, z):
            far = np.maximum(np.abs(x - mid[0]) / half[0], np.abs(z - mid[1]) / half[1])  # noqa: B023
            return np.maximum(t + 1, heights(x, z, 40 + k, tall) * np.sqrt(np.clip(1 - far ** 3, 0, 1)))  # noqa: B023
        sheet(rect, xs, zs, lump)


def lower_edge(body, x):
    """y of the body outline at half width x, on its lower side."""
    low = body[body[:, 0].argmax():]                      # widest point down to the tail
    return float(np.interp(x, low[::-1, 0], low[::-1, 1]))


# ---------------------------------------------------------------- export and review

VIEWS = {  # yaw of each copy, spacing (m), camera eye, target, horizontal field of view
    "od11": ([25, 205], 0.55, (0, 0.75, 1.9), (0, 0.12, 0), 36),
    "guitar": ([0, -38, -90, 180, 145], 0.62, (0, 0.95, 5.2), (0, 0.55, 0), 36),
    "whiteboard": ([0, 50], 1.9, (0, 0.1, 5.5), (0, 0, 0), 42),
    **{k: ([0, -50, 50, 180], 0.12, (0, 0.42, 0.88), (0, 0.108, 0), 32)
       for k in ("green-plum", "green-strawberry", "green-peach", "gold-light", "gold", "gold-dark", "cup", "can")},
    **{f"box-{k}": ([-25, 40, 160], 0.62, (0, 1.05, 1.35), (0, 0.15, 0), 62) for k in ("brown", "gold", "light", "green")},
}


def review(name, obj):
    yaws, step, eye, target, fov = VIEWS[name]
    t = obj.data.materials[0].node_tree
    tex = next(n for n in t.nodes if n.type == "TEX_IMAGE")
    shade, mix, emit = (t.nodes.new(k) for k in ("ShaderNodeVertexColor", "ShaderNodeMix", "ShaderNodeEmission"))
    shade.layer_name = "Shade"
    mix.data_type, mix.blend_type = "RGBA", "MULTIPLY"
    mix.inputs[0].default_value = 1
    t.links.new(tex.outputs[0], mix.inputs[6])
    t.links.new(shade.outputs[0], mix.inputs[7])
    t.links.new(mix.outputs[2], emit.inputs[0])
    t.links.new(emit.outputs[0], next(n for n in t.nodes if n.type == "OUTPUT_MATERIAL").inputs[0])
    for i, yaw in enumerate(yaws):
        copy = obj if i == 0 else obj.copy()
        if i:
            bpy.context.collection.objects.link(copy)
        copy.rotation_euler = (0, 0, math.radians(yaw))
        copy.location = ((i - (len(yaws) - 1) / 2) * step, 0, 0)
    sl.setup_render(2000, 900, (0.16, 0.17, 0.19))
    sl.add_camera(eye, target, fov)
    sl.render(os.path.join(ROOT, f"assets/review/standin-{name}.png"))


def main():
    names = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else list(VIEWS)
    for name in names:
        sl.reset()
        b = Builder(LAYOUT[name]["rects"])
        kind, _, variant = name.partition("-")
        make = {"od11": od11, "guitar": guitar, "whiteboard": whiteboard, "green": bottle, "gold": bottle, "cup": cup, "can": can, "box": carton}[kind]
        make(b, LAYOUT[name]["shape"], *([variant] if kind == "box" else []))
        obj = b.finish(name)
        v = sl.get_verts(obj)
        size = (v.max(0) - v.min(0)) * 1000
        print(f"{name}: {len(obj.data.polygons)} triangles, {size.round()} mm, lowest point {v[:, 1].min() * 1000:.1f} mm")
        path = os.path.join(DIR, f"{name}.glb")
        bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", export_yup=True, export_normals=False,
                                  export_vertex_color="ACTIVE", export_all_vertex_colors=False)
        review(name, obj)


main()
