"""Phase B: put the room and the objects together, and render the result for confirmation.

    scripts/blender.sh scripts/assemble.py [-- --triangles 150000 --collision 16000]

Writes assets/source/lab.glb          room, plus one node per object with { objectId, interactive } extras
       assets/source/lab-collision.glb   one plain low-poly mesh; barriers are added by the site at load time
       assets/source/extras.glb          easter eggs, only for signed-in visitors; the site also collides with their { solid } boxes
       assets/review/confirm-*.png     top-down with the parsed layout, and eye-height views
"""
import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy  # noqa: E402
import numpy as np  # noqa: E402
import scanlib as sl  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE, REVIEW = os.path.join(ROOT, "assets/source"), os.path.join(ROOT, "assets/review")
CAMERA = json.load(open(os.path.join(ROOT, "config/camera.json")))
EYE = CAMERA["eyeHeight"]
COLORS = {"od11-a": (1, 0.35, 0.05), "od11-b": (1, 0.1, 0.6), "guitar": (0.1, 0.9, 0.3), "whiteboard": (0.1, 0.55, 1)}
VIEWS = {
    "back-right": ((1.35, EYE, -2.55), (-1.2, 0.95, 0.6)),
    "back-left": ((-2.35, EYE, -0.1), (2.6, 0.75, 0.35)),
    "speaker-a": ((-1.9, EYE, -1.0), (-2.5, 0.45, -2.6)),
    "speaker-b": ((-2.45, EYE, 0.75), (-2.65, 0.45, 2.15)),
    "extras": ((0.98, EYE, 0.98), (0.95, 0.25, 2.2)),
}


def export(path, objects):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objects:
        o.select_set(True)
    bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", use_selection=True, export_normals=False, export_yup=True,
                              export_extras=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False)


def decimate(obj, target):
    count = len(obj.data.polygons)
    if count > target:
        mod = obj.modifiers.new("decimate", "DECIMATE")
        mod.ratio = target / count
        mod.use_collapse_triangulate = True
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.modifier_apply(modifier=mod.name)
    return len(obj.data.polygons)


def separate_printer(room):
    """Keep the printer's original scan and UVs, but give it its own interaction mesh."""
    faces = sl.get_verts(room)[sl.get_tris(room)]
    # Bounds in lab coordinates, short of the wall behind it and above the repaired floor.
    inside = np.all((faces >= (-2.18, -0.02, 1.62)) & (faces <= (-1.47, 1.19, 2.46)), axis=(1, 2))
    if not inside.any():
        raise ValueError("Printer missing from the scan")
    printer = room.copy()
    printer.data = room.data.copy()
    printer.name, printer.data.name = "objects/printer", "printer"
    printer["objectId"], printer["interactive"] = "printer", True
    bpy.context.collection.objects.link(printer)
    sl.delete_tris(printer, ~inside)
    sl.delete_tris(room, inside)
    return printer


def solid_copy(objects):
    """One welded mesh with no materials, for collision."""
    import bmesh
    bm = bmesh.new()
    for o in objects:
        me = o.data.copy()
        me.transform(o.matrix_world)
        bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.004)
    far = [f for f in bm.faces if f.calc_center_median().y < -3.6]      # hallway, out of reach (Blender -Y is +Z)
    bmesh.ops.delete(bm, geom=far, context="FACES")
    me = bpy.data.meshes.new("collision")
    for layer in list(bm.loops.layers.uv):
        bm.loops.layers.uv.remove(layer)
    for layer in list(bm.verts.layers.float_color):
        bm.verts.layers.float_color.remove(layer)
    bm.to_mesh(me)
    bm.free()
    me.materials.clear()
    o = bpy.data.objects.new("collision", me)
    bpy.context.collection.objects.link(o)
    return o


def highlight(obj, rgb):
    """Tint an object's texture so that it stands out but stays recognisable."""
    for m in obj.data.materials:
        t = m.node_tree
        emit = next(x for x in t.nodes if x.type == "EMISSION")
        mix = t.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.inputs[0].default_value = 0.6
        t.links.new(emit.inputs[0].links[0].from_socket, mix.inputs[6])
        mix.inputs[7].default_value = (*rgb, 1)
        t.links.new(mix.outputs[2], emit.inputs[0])


def arrow(x, z, yaw, y, mat):
    d = np.array([-math.sin(yaw), -math.cos(yaw)])
    s = np.array([-d[1], d[0]])
    p = np.array([x, z])
    disc = [p + 0.13 * np.array([math.cos(k / 24 * math.tau), math.sin(k / 24 * math.tau)]) for k in range(24)]
    shapes = [disc, [p + d * 0.1 + s * 0.03, p + d * 0.42 + s * 0.03, p + d * 0.42 - s * 0.03, p + d * 0.1 - s * 0.03],
              [p + d * 0.6, p + d * 0.4 - s * 0.1, p + d * 0.4 + s * 0.1]]
    for shape in shapes:
        me = bpy.data.meshes.new("mark")
        me.from_pydata([tuple(sl.g2b((a, y, b))) for a, b in shape], [], [tuple(range(len(shape)))])
        me.materials.append(mat)
        bpy.context.collection.objects.link(bpy.data.objects.new("mark", me))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--triangles", type=int, default=150_000)
    ap.add_argument("--collision", type=int, default=16_000)
    args = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    placed = json.load(open(os.path.join(SOURCE, "alignment.json")))

    sl.reset()
    room = sl.import_scan(os.path.join(SOURCE, "room-cut.glb"))
    room.name = room.data.name = "room"
    meshes, objects, pieces = {}, {}, []

    def stand_in(name, model):
        if model not in meshes:
            first = sl.import_scan(os.path.join(SOURCE, "standins", f"{model}.glb"))
            first.data.name = model
            meshes[model] = first.data
            bpy.data.objects.remove(first)
        o = bpy.data.objects.new(name, meshes[model])       # copies of a model share one mesh, e.g. both speakers
        bpy.context.collection.objects.link(o)
        return o
    for oid, p in placed.items():
        if "pile" in p:                                      # one object made of many
            o = bpy.data.objects.new(f"objects/{oid}", None)
            bpy.context.collection.objects.link(o)
            for i, piece in enumerate(p["pile"]):
                part = stand_in(f"{oid}-{i + 1}", piece["model"])
                part.parent = o
                if piece["model"].startswith("box-"):
                    part["solid"] = True                        # stops visitors; what lies in it need not
                x, y, z, w = piece["rotation"]
                part.rotation_mode, part.rotation_quaternion = "QUATERNION", (w, x, -z, y)
                part.location = sl.g2b(piece["position"])
                pieces.append(part)
        else:
            o = stand_in(f"objects/{oid}", p["model"])
            o.rotation_euler = (0, 0, math.radians(p["yawDeg"]))
            o.location = sl.g2b(p["position"])
        o["objectId"], o["interactive"] = oid, True
        objects[oid] = o
    bpy.context.view_layer.update()

    everyone = [o for o in objects.values() if o.data]
    signed_in = [*(o for o in objects.values() if not o.data), *pieces]
    solid = solid_copy([room, *everyone])
    print("collision triangles:", decimate(solid, args.collision))
    # Clean up any degenerate geometry left by welding and decimation before glTF export.
    if solid.data.validate():
        solid.data.update()
    export(os.path.join(SOURCE, "lab-collision.glb"), [solid])
    bpy.data.objects.remove(solid)
    print("room triangles:", decimate(room, args.triangles))
    printer = separate_printer(room)
    export(os.path.join(SOURCE, "lab.glb"), [room, printer, *everyone])
    export(os.path.join(SOURCE, "extras.glb"), signed_in)

    # ---- confirmation renders
    layout = json.load(open(os.path.join(ROOT, "config/layout.json")))
    topdown = json.load(open(os.path.join(REVIEW, "topdown.json")))
    for m in room.data.materials:
        t = m.node_tree
        if not any(x.type == "TEX_IMAGE" for x in t.nodes):
            e = t.nodes.new("ShaderNodeEmission")
            e.inputs[0].default_value = next(x for x in t.nodes if x.type == "BSDF_PRINCIPLED").inputs["Base Color"].default_value
            t.links.new(e.outputs[0], next(x for x in t.nodes if x.type == "OUTPUT_MATERIAL").inputs[0])
        else:
            tex = next(x for x in t.nodes if x.type == "TEX_IMAGE")
            e = t.nodes.new("ShaderNodeEmission")
            t.links.new(tex.outputs[0], e.inputs[0])
            t.links.new(e.outputs[0], next(x for x in t.nodes if x.type == "OUTPUT_MATERIAL").inputs[0])
    # Only the scan material is used. Tint its copy without changing the rest of the room.
    printer.data.materials.clear()
    printer.data.materials.append(room.data.materials["scan"].copy())
    highlight(printer, (0.95, 0.55, 0.1))
    for o in {o.data: o for o in pieces}.values():
        sl.unlit(o)
    for oid, o in objects.items():
        if not o.data:
            continue
        o.data = o.data.copy()
        o.data.materials[0] = o.data.materials[0].copy()
        sl.unlit(o)
        highlight(o, COLORS.get(oid, (1, 1, 0)))

    spawn = layout["spawn"]
    yaw = math.radians(spawn["yawDeg"])
    eye = np.array([spawn["x"], EYE, spawn["z"]])
    pitch = math.radians(CAMERA["pitchDeg"])
    views = {**VIEWS, "spawn": (eye, eye + (-math.sin(yaw), math.tan(pitch), -math.cos(yaw)))}
    sl.setup_render(1600, 1000)
    for name, (e, target) in views.items():
        cam = sl.add_camera(e, target, fov_deg=88)
        sl.render(os.path.join(REVIEW, f"confirm-{name}.png"))
        bpy.data.objects.remove(cam)

    span = topdown["widthPx"] / topdown["pixelsPerMeter"]
    cut = topdown["cutHeight"]
    y = cut - 0.05
    red, green = sl.flat_material((1, 0.05, 0.03)), sl.flat_material((0.05, 1, 0.1))
    for b in layout["barriers"]:
        sl.add_floor_line(b["a"]["x"], b["a"]["z"], b["b"]["x"], b["b"]["z"], 0.08, y, red)
    arrow(spawn["x"], spawn["z"], yaw, y, green)
    for oid, o in objects.items():
        if not o.data:
            continue
        x, _, z = placed[oid]["position"]
        rgb = COLORS.get(oid, (1, 1, 0))
        if oid == "whiteboard":
            sl.add_floor_line(x, z - 0.914, x, z + 0.914, 0.07, y, sl.flat_material(rgb))
        else:
            sl.add_quad([(x + a, y - 0.02, z + b) for a, b in ((-0.13, 0.13), (0.13, 0.13), (0.13, -0.13), (-0.13, -0.13))], sl.flat_material(rgb))
        right = x > 0                                       # labels go on the room's side
        sl.add_text(oid, (x + (-0.25 if right else 0.2), y, z), 0.19, rgb, ("RIGHT" if right else "LEFT", "CENTER"))
    s = sl.setup_render(topdown["widthPx"], topdown["heightPx"])
    s.camera = None
    cam = sl.add_camera((0, 30, 0), None, ortho=span, up_north=True)
    cam.data.clip_start = 30 - cut
    sl.render(os.path.join(REVIEW, "confirm-topdown.png"))


main()
