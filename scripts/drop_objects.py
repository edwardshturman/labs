"""Fill the open boxes that were never in the scan. Run after align_objects.py, before assemble.py:

    scripts/blender.sh scripts/drop_objects.py

For objects placed by "drop" in placements.json. Each box stands where "near" says. What it "holds" is let go
over it one piece at a time and left to settle, with real weights, so nothing floats and nothing overlaps.
"at" is in the box's own frame: x to its right and z towards its front, in mm. "tilt" is degrees from upright,
towards "lean" (0 its front, 90 its right); "turn" spins the piece about its own axis, and at 0 the label faces
the front, or up if the piece is tilted. "fixed" pieces stay as they are put. Another "seed" makes another mess.
Adds the result to assets/source/alignment.json. Anything more than 2 mm into something else is flagged,
and so are neighbouring boxes that touch.
"""
import itertools
import json
import math
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy  # noqa: E402
import numpy as np  # noqa: E402
import scanlib as sl  # noqa: E402
from mathutils import Matrix, Quaternion, Vector  # noqa: E402
from mathutils.bvhtree import BVHTree  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(ROOT, "assets/source")
SHAPES = json.load(open(os.path.join(SOURCE, "standins/layout.json")))
BIG = 10                                                 # the solver dislikes small things, so the world is ten times life size
GRAMS = {"green": 330, "gold": 210, "cup": 80, "can": 80}     # a real cup is 9 g, but the solver squashes anything that light
FRAMES = 110


def profile(model):
    """Outline of a piece from its base up, (radius, height) in metres."""
    shape = SHAPES[model]["shape"]
    if "outside" in shape:
        p = shape["outside"]
    elif model == "cup":
        p = [(shape["bottom"], 0), (shape["top"], shape["height"] - 4), (shape["top"] + 3, shape["height"] - 1.5), (shape["top"], shape["height"])]
    else:
        p = [(shape["radius"] - 6, 0), (shape["radius"], 8), (shape["radius"], shape["height"])]
    p = np.array(p, float) / 1000
    p[0, 1] = 0
    return p


def turned(p, sides=24):
    """Mesh of an outline, in Blender's axes and the big world."""
    a = np.arange(sides) / sides * math.tau
    v = np.stack([p[:, :1] * np.cos(a), p[:, :1] * np.sin(a), np.repeat(p[:, 1:], sides, 1)], -1).reshape(-1, 3) * BIG
    n = len(p)
    f = [(i * sides + j, i * sides + (j + 1) % sides, (i + 1) * sides + (j + 1) % sides, (i + 1) * sides + j) for i in range(n - 1) for j in range(sides)]
    return v, [*f, tuple(range(sides))[::-1], tuple((n - 1) * sides + j for j in range(sides))]


def body(name, verts, faces, shape, active, mass=1.0, parent=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], faces)
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    if parent:
        o.parent = parent
    bpy.context.view_layer.objects.active = o
    bpy.ops.rigidbody.object_add(type="ACTIVE" if active else "PASSIVE")
    r = o.rigid_body
    r.collision_shape, r.mass, r.friction, r.restitution = shape, mass, 0.45, 0.05
    r.use_margin, r.collision_margin = True, 0.0
    r.linear_damping, r.angular_damping = 0.15, 0.35
    return o


def piece(model, name):
    """A solid of convex slices, because a bottle is not convex. Its origin is its centre of mass."""
    p = profile(model)
    dense = np.linspace(0, p[-1, 1], 400)
    r = np.interp(dense, p[:, 1], p[:, 0])
    centre = float((dense * r).sum() / r.sum())            # thin walls: weight follows the circumference
    if model.startswith(("green", "gold")):
        centre *= 0.85                                      # and glass is thickest at the base
    v, f = turned(p)
    v = v - (0, 0, centre * BIG)
    if not model.startswith(("green", "gold")):
        return body(name, v, f, "CONVEX_HULL", True, GRAMS[model] / 1000), centre
    whole = body(name, v, f, "COMPOUND", True, GRAMS[model.split("-")[0]] / 1000)
    cuts = np.linspace(0, p[-1, 1], 8)
    for a, b in zip(cuts[:-1], cuts[1:]):
        ys = np.unique(np.r_[a, p[(p[:, 1] > a) & (p[:, 1] < b), 1], b])
        sv, sf = turned(np.c_[np.interp(ys, p[:, 1], p[:, 0]), ys])
        body(f"{name}.slice", sv - (0, 0, centre * BIG), sf, "CONVEX_HULL", True, 0.01, whole)
    return whole, centre


def tree(o, matrix=None):
    m = matrix or o.matrix_world
    return BVHTree.FromPolygons([m @ v.co for v in o.data.vertices], [tuple(p.vertices) for p in o.data.polygons])


def fill(box):
    """Returns the pieces in the box's own frame: model, position in metres and rotation, glTF axes."""
    sl.reset()
    scene = bpy.context.scene
    rng = np.random.default_rng(box["seed"])
    w, d, h = np.array(SHAPES[box["model"]]["shape"]["size"]) / 1000 * BIG
    shell = sl.import_scan(os.path.join(SOURCE, "standins", f"{box['model']}.glb"))
    shell.data.transform(Matrix.Scale(BIG, 4))
    bpy.ops.rigidbody.world_add()
    world = scene.rigidbody_world
    world.substeps_per_frame, world.solver_iterations = 10, 40
    scene.gravity = (0, 0, -9.81 * BIG)
    scene.frame_start, scene.frame_end = 1, FRAMES
    world.point_cache.frame_end = FRAMES
    bpy.context.view_layer.objects.active = shell
    bpy.ops.rigidbody.object_add(type="PASSIVE")
    shell.rigid_body.collision_shape, shell.rigid_body.friction = "MESH", 0.6
    shell.rigid_body.use_margin, shell.rigid_body.collision_margin = True, 0.0
    t, thick = 0.003 * BIG, 0.6                           # the board is too thin for the solver: back it with thick walls
    cube = lambda lo, hi: ([(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])],  # noqa: E731
                           [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)])
    x, y = w / 2 - t, d / 2 - t
    walls = [cube(*k) for k in (((-x - thick, -y - thick, 0), (-x, y + thick, h)), ((x, -y - thick, 0), (x + thick, y + thick, h)),
                               ((-x - thick, -y - thick, 0), (x + thick, -y, h)), ((-x - thick, y, 0), (x + thick, y + thick, h)), ((-x, -y, -thick), (x, y, t)))]
    for v, f in walls:
        body("wall", v, f, "CONVEX_HULL", False)
    still, board = [tree(shell)], surface(shell)
    placed = []

    def settle():
        """Runs the clock, then makes where everything came to rest the new start."""
        scene.frame_set(1)
        before, calm = None, 0
        for k in range(2, FRAMES + 1):
            scene.frame_set(k)
            graph = bpy.context.evaluated_depsgraph_get()
            now = np.array([o.evaluated_get(graph).matrix_world for _, o, _, _ in placed])
            calm = calm + 1 if before is not None and np.abs(now - before).max() < 4e-4 else 0
            before = now
            if calm == 10:                                  # everything has been still for a while
                break
        graph = bpy.context.evaluated_depsgraph_get()
        rest = [o.evaluated_get(graph).matrix_world.copy() for _, o, _, _ in placed]
        scene.frame_set(1)
        for (_, o, _, fixed), m in zip(placed, rest):
            if not fixed:
                o.matrix_world = m
        bpy.context.view_layer.update()
    for i, item in enumerate(box["holds"]):
        o, centre = piece(item["model"], f"piece{i}")
        fixed = item.get("fixed", False)
        spin = lambda key: math.radians(item.get(key, 0) + (0 if fixed else rng.uniform(-4, 4)))  # noqa: E731, B023
        lean = math.radians(item.get("lean", 0))
        upright = "tilt" not in item
        rot = Matrix.Rotation(lean, 4, "Z") @ Matrix.Rotation(0 if upright else spin("tilt"), 4, "X") @ Matrix.Rotation(spin("turn") + (0 if upright else math.pi), 4, "Z")
        ax, az = item["at"]
        if fixed:                                        # on whatever covers the bottom
            foot = profile(item["model"])[0, 0] * BIG
            under = [(foot * k * math.cos(a), foot * k * math.sin(a)) for k in (0, 0.5, 1) for a in np.arange(24) / 24 * math.tau]
            floor = max(still[0].ray_cast(Vector((ax / 100 + x, -az / 100 + y, h)), Vector((0, 0, -1)))[0].z for x, y in under)
            at = Vector((ax / 100, -az / 100, floor + item.get("lift", 0) / 100)) + rot @ Vector((0, 0, centre * BIG))
            o.rigid_body.kinematic = True
        else:                                            # lowest clear height straight above the spot
            others = still + [tree(k) for _, k, _, _ in placed]
            clear = lambda z: not any(tree(o, Matrix.Translation((ax / 100, -az / 100, z)) @ rot).overlap(k) for k in others)  # noqa: E731, B023
            z = h + 4.5
            for step in (0.4, 0.05):
                while z > step and clear(z - step):
                    z -= step
            at = Vector((ax / 100, -az / 100, z))
        o.matrix_world = Matrix.Translation(at) @ rot
        placed.append((item["model"], o, centre, fixed))
        bpy.context.view_layer.update()
        if not upright or i + 1 == len(box["holds"]) or "tilt" in box["holds"][i + 1]:       # those that stand can all settle at once
            settle()

    out, lost = [], []
    for model, o, centre, _ in placed:
        m = o.matrix_world
        base = m @ Vector((0, 0, -centre * BIG)) / BIG
        r = np.array(m.to_3x3().normalized())
        out.append((model, np.array(base), r))
        if base.z < -0.01 or abs(m.translation.x) > w / 2 or abs(m.translation.y) > d / 2:
            lost.append(model)
    deepest, where = overlap(out, board, [w / 2 / BIG - 0.003, d / 2 / BIG - 0.003, h / BIG])
    top = max(float((np.array([o.matrix_world @ v.co for v in o.data.vertices])[:, 2]).max()) for _, o, _, _ in placed) / BIG
    print(f"{box['model']}: {len(out)} pieces, up to {top * 1000:.0f} mm, overlapping by {deepest * 1000:.1f} mm at most"
          + (f"  <-- CHECK {where}" if deepest > 0.002 else "") + (f"  <-- FELL OUT: {lost}" if lost else ""))
    axes = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]])     # Blender to glTF
    return [(model, axes @ p, axes @ r @ axes.T) for model, p, r in out]


def surface(o, every=0.005):
    """Points all over a mesh in the big world, in metres."""
    o.data.calc_loop_triangles()
    v = np.array([tuple(k.co) for k in o.data.vertices]) / BIG
    points = []
    for a, b, c in (v[list(k.vertices)] for k in o.data.loop_triangles):
        n = max(1, math.ceil(max(np.linalg.norm(b - a), np.linalg.norm(c - a), np.linalg.norm(c - b)) / every))
        i, j = np.array([(i, j) for i in range(n + 1) for j in range(n + 1 - i)]).T[..., None] / n
        points.append(a + (b - a) * i + (c - a) * j)
    return np.concatenate(points)


def overlap(pieces, board, inner):
    """How far the pieces reach into each other, or into the box and what covers its bottom, and which."""
    found = [(0.0, "")]
    skins = []
    for model, at, r in pieces:
        p = profile(model)
        y = np.linspace(0, p[-1, 1], 160)
        a = np.arange(48) / 48 * math.tau
        wide = np.interp(y, p[:, 1], p[:, 0])[:, None]
        skins.append(np.stack([wide * np.cos(a), wide * np.sin(a), np.repeat(y[:, None], 48, 1)], -1).reshape(-1, 3) @ r.T + at)
    for i, (one, _, _) in enumerate(pieces):
        s = skins[i]
        low = s[s[:, 2] < inner[2]]
        found += [(max(float((np.abs(low[:, k]) - inner[k]).max(initial=0)) for k in (0, 1)), f"{i} {one} in a wall"), (0.003 - float(s[:, 2].min()), f"{i} {one} in the floor")]
        p, q = profile(one), (board - pieces[i][1]) @ pieces[i][2]
        deep = np.minimum.reduce([np.interp(q[:, 2], p[:, 1], p[:, 0]) - np.hypot(q[:, 0], q[:, 1]), q[:, 2], p[-1, 1] - q[:, 2]])
        found.append((float(deep.max(initial=0)), f"the box in {i} {one}"))
        for j, (other, at, r) in enumerate(pieces):
            if i == j or (one, other) == ("cup", "can"):
                continue
            p, q = profile(other), (s - at) @ r
            if (one, other) == ("can", "cup"):               # it stands in the cup, which is hollow: see cup() in build_standins.py
                bottom, high = p[0, 0], q[q[:, 2] < p[-1, 1]]
                room = bottom - 0.0012 + (SHAPES["cup"]["shape"]["top"] / 1000 - bottom) * high[:, 2] / p[-1, 1]
                found.append((float(max((np.hypot(high[:, 0], high[:, 1]) - room).max(initial=0), 0.004 - q[:, 2].min())), f"{i} {one} through {j} {other}"))
                continue
            k = (q[:, 2] > 0) & (q[:, 2] < p[-1, 1])
            found.append((float((np.interp(q[k, 2], p[:, 1], p[:, 0]) - np.hypot(q[k, 0], q[k, 1])).max(initial=0)), f"{i} {one} in {j} {other}"))
    return max(found)


def crossings(pile):
    """Which things in different boxes touch. Each box is filled on its own, so only this sees its neighbours."""
    sl.reset()
    models, skins, box = {}, [], 0
    for item in pile:
        model = item["model"]
        if model not in models:
            data = sl.import_scan(os.path.join(SOURCE, "standins", f"{model}.glb")).data
            models[model] = [v.co.copy() for v in data.vertices], [tuple(p.vertices) for p in data.polygons]
        if model.startswith("box-"):
            box += 1
        x, y, z, w = item["rotation"]
        m = Matrix.Translation(sl.g2b(item["position"])) @ Quaternion((w, x, -z, y)).to_matrix().to_4x4()
        skins.append((box, model, BVHTree.FromPolygons([m @ v for v in models[model][0]], models[model][1])))
    return [f"{a} in box {i} and {b} in box {j}" for (i, a, s), (j, b, t) in itertools.combinations(skins, 2) if i != j and s.overlap(t)]


def main():
    if "--" in sys.argv:                                     # one box, in a process of its own
        oid, i, out = sys.argv[sys.argv.index("--") + 1:]
        cfg = json.load(open(os.path.join(ROOT, "scripts/placements.json")))[oid]
        json.dump([(m, p.tolist(), r.tolist()) for m, p, r in fill(cfg["boxes"][int(i)])], open(out, "w"))
        return
    path = os.path.join(SOURCE, "alignment.json")
    placed = json.load(open(path))
    for oid, cfg in json.load(open(os.path.join(ROOT, "scripts/placements.json"))).items():
        if cfg["method"] != "drop":
            continue
        pile = []
        with tempfile.TemporaryDirectory() as tmp:
            parts = [os.path.join(tmp, f"{i}.json") for i in range(len(cfg["boxes"]))]
            jobs = [subprocess.Popen([bpy.app.binary_path, "-b", "--factory-startup", "--python-exit-code", "1", "-P", os.path.abspath(__file__), "--", oid, str(i), part])
                    for i, part in enumerate(parts)]
            if any([job.wait() for job in jobs]):
                raise SystemExit(f"{oid}: a box failed")
            contents = [json.load(open(part)) for part in parts]
        for box, inside in zip(cfg["boxes"], contents):
            (x, z), a = box["near"], math.radians(box["yawDeg"])
            turn = np.array([[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]])
            for model, at, r in [(box["model"], np.zeros(3), np.eye(3)), *((m, np.array(p), np.array(r)) for m, p, r in inside)]:
                q = Matrix((turn @ r).tolist()).to_quaternion()
                pile.append({"model": model, "position": (turn @ at + (x, 0, z)).round(4).tolist(), "rotation": [round(k, 5) for k in (q.x, q.y, q.z, q.w)]})
        for pair in crossings(pile):
            print(f"{oid}: {pair} touch  <-- CHECK")
        placed[oid] = {"pile": pile}
    json.dump(placed, open(path, "w"), indent=2)


main()
