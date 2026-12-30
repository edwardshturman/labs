"""Phase B: take the scanned copies of the objects out of the room.

    scripts/blender.sh scripts/cut_objects.py

For every object in placements.json, "cut" is the box to clear, in metres, in the object's own frame as
placed by align_objects.py (x right, y up, z out of its front). The floor is already whole underneath and
the shell already closes the walls behind; "patch" adds a plain wall panel [x0, y0, x1, y1] where a flat
object hangs. Objects that were never scanned have no "cut". Reads room-repaired.glb and alignment.json, writes room-cut.glb.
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
SOURCE = os.path.join(ROOT, "assets/source")


def turn(deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def main():
    cfgs = json.load(open(os.path.join(ROOT, "scripts/placements.json")))
    placed = json.load(open(os.path.join(SOURCE, "alignment.json")))
    sl.reset()
    room = sl.import_scan(os.path.join(SOURCE, "room-repaired.glb"))
    verts, tris = sl.get_verts(room), sl.get_tris(room)
    slot = np.empty(len(tris), np.int32)
    room.data.polygons.foreach_get("material_index", slot)
    scan = slot == next(i for i, m in enumerate(room.data.materials) if m.name.startswith("scan"))
    c, n, a = sl.tri_geometry(verts, tris)
    drop, patches = np.zeros(len(tris), bool), []
    for oid, cfg in cfgs.items():
        if "cut" not in cfg:
            continue
        at, r = np.array(placed[oid]["position"]), turn(placed[oid]["yawDeg"])
        local = (c - at) @ r
        hit = scan & (local > cfg["cut"]["min"]).all(1) & (local < cfg["cut"]["max"]).all(1)
        drop |= hit
        print(f"{oid}: cut {hit.sum()} triangles")
        if "patch" in cfg:
            x0, y0, x1, y1 = cfg["patch"]
            corners = np.array([(x0, y0, -0.004), (x1, y0, -0.004), (x1, y1, -0.004), (x0, y1, -0.004)]) @ r.T + at
            m = bpy.data.materials.new(f"patch-{oid}")
            m.use_nodes = True
            bsdf = next(x for x in m.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
            bsdf.inputs["Base Color"].default_value = (0.62, 0.55, 0.45, 1)          # the wall's cream, in linear light
            patches.append(sl.add_quad(corners, m))
    sl.delete_tris(room, drop)
    bpy.ops.object.select_all(action="DESELECT")
    for o in (*patches, room):
        o.select_set(True)
    bpy.context.view_layer.objects.active = room
    bpy.ops.object.join()
    bpy.ops.export_scene.gltf(filepath=os.path.join(SOURCE, "room-cut.glb"), export_format="GLB", export_normals=False, export_yup=True)


main()
