"""Modeled stand-ins for the objects, built to measured or published sizes.

    python3 scripts/standin_textures.py
    scripts/blender.sh scripts/build_standins.py [-- od11 guitar whiteboard]

Writes assets/source/standins/<id>.glb (one mesh, one atlas material, soft shading in COLOR_0
because the room is drawn unlit) and assets/review/standin-<id>.png.

Origins: od11 and guitar at the centre of their footprint, on the ground; whiteboard at the board's
centre, on the wall plane. +Y is up and +Z is the front, into the room.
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

    def add(self, verts, faces, uvs, smooth=False, lit=False):
        """lit: the texture is a photo with its own lighting, so leave it alone."""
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
            verts, uvs = verts[flat], uvs[flat]
            ends = np.cumsum([0] + [len(f) for f in faces])
            faces = [tuple(range(a, b)) for a, b in zip(ends[:-1], ends[1:])]
        else:
            for f, n in zip(faces, out):
                normals[list(f)] += n
        nx, ny, _ = (normals / np.maximum(np.linalg.norm(normals, axis=1), 1e-9)[:, None]).T
        # ceiling light (linear values): full on top, dimmer on the sides, dark underneath; left and
        # right sides a little darker than front and back so that corners read
        shade = np.ones(len(verts)) if lit else np.where(ny > 0, 0.7 + 0.3 * ny, 0.7 + 0.42 * ny) * (1 - 0.18 * nx ** 2)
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


# ---------------------------------------------------------------- the three objects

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


def lower_edge(body, x):
    """y of the body outline at half width x, on its lower side."""
    low = body[body[:, 0].argmax():]                      # widest point down to the tail
    return float(np.interp(x, low[::-1, 0], low[::-1, 1]))


# ---------------------------------------------------------------- export and review

VIEWS = {  # yaw of each copy, spacing (m), camera eye, target, horizontal field of view
    "od11": ([25, 205], 0.55, (0, 0.75, 1.9), (0, 0.12, 0), 36),
    "guitar": ([0, -38, -90, 180, 145], 0.62, (0, 0.95, 5.2), (0, 0.55, 0), 36),
    "whiteboard": ([0, 50], 1.9, (0, 0.1, 5.5), (0, 0, 0), 42),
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
        {"od11": od11, "guitar": guitar, "whiteboard": whiteboard}[name](b, LAYOUT[name]["shape"])
        obj = b.finish(name)
        v = sl.get_verts(obj)
        size = (v.max(0) - v.min(0)) * 1000
        print(f"{name}: {len(obj.data.polygons)} triangles, {size.round()} mm, lowest point {v[:, 1].min() * 1000:.1f} mm")
        path = os.path.join(DIR, f"{name}.glb")
        bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", export_yup=True, export_normals=False,
                                  export_vertex_color="ACTIVE", export_all_vertex_colors=False)
        review(name, obj)


main()
