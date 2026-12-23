"""Shared Blender helpers for the scan pipeline.

Every coordinate passed in or out of these helpers is in glTF / three.js space
(metres, +Y up, right-handed). Blender is Z-up; b2g / g2b are the only places
the two conventions meet.
"""
import math
import os

import bpy
import numpy as np
from mathutils import Matrix, Vector

UP = np.array([0.0, 1.0, 0.0])
BG = (0.012, 0.014, 0.02)


def b2g(p):
    p = np.asarray(p, float)
    return np.stack([p[..., 0], p[..., 2], -p[..., 1]], -1)


def g2b(p):
    p = np.asarray(p, float)
    return np.stack([p[..., 0], -p[..., 2], p[..., 1]], -1)


# ---------------------------------------------------------------- mesh access

def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def import_scan(path):
    """Import a .glb or .obj as one mesh object with an identity transform."""
    before = set(bpy.context.scene.objects)
    if path.lower().endswith(".obj"):
        bpy.ops.wm.obj_import(filepath=path, forward_axis="NEGATIVE_Z", up_axis="Y")
    else:
        bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.context.scene.objects if o not in before]
    meshes = [o for o in new if o.type == "MESH"]
    for o in meshes:
        world = o.matrix_world.copy()
        o.parent = None
        o.data.transform(world)
        o.matrix_world = Matrix()
    for o in [o for o in new if o.type != "MESH"]:
        bpy.data.objects.remove(o)
    bpy.ops.object.select_all(action="DESELECT")
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:
        bpy.ops.object.join()
    return bpy.context.view_layer.objects.active


def get_verts(obj):
    co = np.empty(len(obj.data.vertices) * 3, np.float32)
    obj.data.vertices.foreach_get("co", co)
    return b2g(co.reshape(-1, 3))


def set_verts(obj, verts):
    obj.data.vertices.foreach_set("co", g2b(verts).astype(np.float32).ravel())
    obj.data.update()


def get_tris(obj):
    n = len(obj.data.polygons)
    if len(obj.data.loops) != n * 3:
        raise SystemExit(f"{obj.name}: expected a pure triangle mesh")
    idx = np.empty(n * 3, np.int32)
    obj.data.loops.foreach_get("vertex_index", idx)
    return idx.reshape(-1, 3)


def tri_geometry(verts, tris):
    """Per-triangle centroid, unit normal and area."""
    a, b, c = verts[tris[:, 0]], verts[tris[:, 1]], verts[tris[:, 2]]
    n = np.cross(b - a, c - a)
    length = np.linalg.norm(n, axis=1)
    return (a + b + c) / 3, n / np.maximum(length, 1e-12)[:, None], length / 2


def components(verts, tris):
    """Label triangles by connected part. Vertices are welded by position first:
    scans duplicate them along every UV seam."""
    _, weld = np.unique(np.round(verts, 5), axis=0, return_inverse=True)
    f = weld.ravel()[tris]
    parent = np.arange(f.max() + 1)
    while True:
        low = parent[f].min(1)
        nxt = parent.copy()
        for k in range(3):
            np.minimum.at(nxt, f[:, k], low)
        nxt = nxt[nxt]
        if (nxt == parent).all():
            break
        parent = nxt
    _, labels, counts = np.unique(parent[f[:, 0]], return_inverse=True, return_counts=True)
    return labels.ravel(), counts


def delete_tris(obj, mask):
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.faces.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[bm.faces[i] for i in np.flatnonzero(mask)], context="FACES")
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()


def fit_plane(points, weights, tolerances, normal_hint=UP):
    """Weighted least-squares plane, re-fitted on the inliers of each tolerance."""
    keep = np.ones(len(points), bool)
    for tol in (None, *tolerances):
        if tol is not None:
            keep = np.abs((points - origin) @ normal) < tol
        w = weights[keep]
        origin = np.average(points[keep], axis=0, weights=w)
        q = (points[keep] - origin) * np.sqrt(w)[:, None]
        normal = np.linalg.eigh(q.T @ q)[1][:, 0]
        normal = normal * (np.sign(normal @ normal_hint) or 1)
    return normal, origin, keep


def rotation_between(a, b):
    v, c = np.cross(a, b), float(np.dot(a, b))
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + k + k @ k / (1 + c)


# ------------------------------------------------------------------ rendering

def setup_render(width, height, bg=BG):
    s = bpy.context.scene
    s.render.engine = "BLENDER_EEVEE"
    s.render.resolution_x, s.render.resolution_y = width, height
    s.render.resolution_percentage = 100
    s.render.image_settings.file_format = "PNG"
    s.view_settings.view_transform = "Standard"
    s.world = s.world or bpy.data.worlds.new("world")
    s.world.use_nodes = True
    s.world.node_tree.nodes["Background"].inputs[0].default_value = (*bg, 1)
    return s


def unlit(obj, gamma=1.0, gain=1.0):
    """Show the scan texture as emission (its lighting is already baked in)."""
    for mat in obj.data.materials:
        t = mat.node_tree
        tex = next(n for n in t.nodes if n.type == "TEX_IMAGE")
        out = next(n for n in t.nodes if n.type == "OUTPUT_MATERIAL")
        g = t.nodes.new("ShaderNodeGamma")
        g.inputs[1].default_value = gamma
        e = t.nodes.new("ShaderNodeEmission")
        e.inputs[1].default_value = gain
        t.links.new(tex.outputs[0], g.inputs[0])
        t.links.new(g.outputs[0], e.inputs[0])
        t.links.new(e.outputs[0], out.inputs[0])
        mat.use_backface_culling = False


def flat_material(rgb, alpha=1.0):
    name = f"flat-{rgb}-{alpha}"
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    t = m.node_tree
    t.nodes.clear()
    out = t.nodes.new("ShaderNodeOutputMaterial")
    e = t.nodes.new("ShaderNodeEmission")
    e.inputs[0].default_value = (*rgb, 1)
    if alpha < 1:
        mix, clear = t.nodes.new("ShaderNodeMixShader"), t.nodes.new("ShaderNodeBsdfTransparent")
        mix.inputs[0].default_value = alpha
        t.links.new(clear.outputs[0], mix.inputs[1])
        t.links.new(e.outputs[0], mix.inputs[2])
        t.links.new(mix.outputs[0], out.inputs[0])
        m.surface_render_method = "BLENDED"
    else:
        t.links.new(e.outputs[0], out.inputs[0])
    return m


def add_camera(eye, target, fov_deg=None, ortho=None, up_north=False):
    """fov_deg is horizontal. up_north: straight down, image up = -Z."""
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    bpy.context.collection.objects.link(cam)
    bpy.context.scene.camera = cam
    cam.location = Vector(g2b(eye))
    if not up_north:
        d = Vector(g2b(np.subtract(target, eye)))
        cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    if ortho:
        cam.data.type, cam.data.ortho_scale = "ORTHO", ortho
    else:
        cam.data.sensor_fit = "HORIZONTAL"
        cam.data.angle = math.radians(fov_deg)
    cam.data.clip_start, cam.data.clip_end = 0.02, 100
    bpy.context.view_layer.update()
    return cam


def add_text(text, location, size, rgb, align=("CENTER", "CENTER"), parent=None):
    """Flat text. Without a parent it lies on the floor plane facing up (glTF
    coordinates); with a camera parent, location is in camera space."""
    c = bpy.data.curves.new("text", "FONT")
    c.body, c.size = text, size
    c.align_x, c.align_y = align
    c.materials.append(flat_material(rgb))
    o = bpy.data.objects.new("text", c)
    bpy.context.collection.objects.link(o)
    if parent:
        o.parent = parent
        o.location = location
    else:
        o.location = Vector(g2b(location))
    return o


def add_quad(corners, mat):
    m = bpy.data.meshes.new("quad")
    m.from_pydata([tuple(g2b(c)) for c in corners], [], [(0, 1, 2, 3)])
    m.materials.append(mat)
    o = bpy.data.objects.new("quad", m)
    bpy.context.collection.objects.link(o)
    return o


def add_floor_line(x0, z0, x1, z1, width, y, mat):
    d = np.array([x1 - x0, z1 - z0], float)
    n = np.array([-d[1], d[0]]) / np.linalg.norm(d) * width / 2
    return add_quad([(x0 + n[0], y, z0 + n[1]), (x1 + n[0], y, z1 + n[1]),
                     (x1 - n[0], y, z1 - n[1]), (x0 - n[0], y, z0 - n[1])], mat)


def add_tube(a, b, radius, mat):
    c = bpy.data.curves.new("tube", "CURVE")
    c.dimensions, c.bevel_depth = "3D", radius
    s = c.splines.new("POLY")
    s.points.add(1)
    s.points[0].co = (*g2b(a), 1)
    s.points[1].co = (*g2b(b), 1)
    c.materials.append(mat)
    o = bpy.data.objects.new("tube", c)
    bpy.context.collection.objects.link(o)
    return o


def render(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    bpy.context.scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    print("wrote", path)
