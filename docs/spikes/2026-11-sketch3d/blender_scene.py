"""THROWAWAY SPIKE - layout.json -> themed 3D scene in Blender (headless) -> .glb (+ preview render).

Every asset comes from a small generator function with parameters (no free modelling). These functions are what
the real app would expose as tools: the AI picks theme, kind and height; the generator builds the geometry.

Usage:  blender -b -P blender_scene.py -- <layout.json> <out.glb> --theme industrial|desert --aspect 0.75 [--render out.png]
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
import time

import bmesh
import bpy
from mathutils import Vector

U = 1000.0
T0 = time.time()

THEMES = {
    "industrial": {
        "floor": (0.32, 0.33, 0.34), "wall": [(0.55, 0.56, 0.57), (0.50, 0.51, 0.52), (0.60, 0.60, 0.60)],
        "trim": (0.85, 0.65, 0.10), "rail": (0.20, 0.22, 0.24),
        "crate": [(0.55, 0.38, 0.20), (0.48, 0.33, 0.18), (0.60, 0.43, 0.24)],
        "container": [(0.12, 0.35, 0.55), (0.65, 0.20, 0.15), (0.20, 0.45, 0.25)],
        "sky": (0.55, 0.62, 0.70),
    },
    "desert": {
        "floor": (0.78, 0.66, 0.45), "wall": [(0.80, 0.64, 0.44), (0.74, 0.58, 0.40), (0.84, 0.70, 0.50)],
        "trim": (0.62, 0.48, 0.32), "rail": (0.62, 0.48, 0.32),
        "crate": [(0.70, 0.62, 0.42), (0.64, 0.57, 0.38), (0.75, 0.66, 0.46)],  # sandbags
        "container": [(0.86, 0.74, 0.56), (0.80, 0.68, 0.50)],  # adobe blocks
        "sky": (0.85, 0.75, 0.60),
    },
}

_mats: dict = {}


def mat(rgb, rough=0.8, metal=0.0):
    key = (rgb, rough, metal)
    if key not in _mats:
        m = bpy.data.materials.new(f"m{len(_mats)}")
        m.use_nodes = True
        b = m.node_tree.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = (*rgb, 1)
        b.inputs["Roughness"].default_value = rough
        b.inputs["Metallic"].default_value = metal
        _mats[key] = m
    return _mats[key]


def box(name, center, size, rot_z=0.0, material=None, bevel=0.0):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * size[0], v.co.y * size[1], v.co.z * size[2]))
    if bevel:
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=bevel, segments=2, affect="EDGES")
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    ob.location = center
    ob.rotation_euler = (0, 0, rot_z)
    if material:
        me.materials.append(material)
    bpy.context.collection.objects.link(ob)
    return ob


def prism(name, pts, z0, h, material, bevel=0.0):
    bm = bmesh.new()
    vs = [bm.verts.new((x, y, z0)) for x, y in pts]
    f = bm.faces.new(vs)
    if f.normal.z < 0:
        f.normal_flip()
    ext = bmesh.ops.extrude_face_region(bm, geom=[f])
    top = [e for e in ext["geom"] if isinstance(e, bmesh.types.BMVert)]
    bmesh.ops.translate(bm, verts=top, vec=(0, 0, h))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    if bevel:
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=bevel, segments=1, affect="EDGES", clamp_overlap=True)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    me.materials.append(material)
    bpy.context.collection.objects.link(ob)
    return ob


# ------------------------------------------------------------- generators ----
def gen_wall(theme, a, b, height=3.5, thick=0.4, rng=random):
    """Wall along a->b, split into panels; industrial: concrete panels + hazard trim + rail, desert: sandstone blocks + coping."""
    t = THEMES[theme]
    d = b - a
    length = d.length
    if length < 0.05:
        return
    ang = math.atan2(d.y, d.x)
    u = d.normalized()
    total = length + thick  # overlap at corners
    n = max(1, round(total / (2.5 if theme == "industrial" else 1.2)))
    seg = total / n
    start = a - u * (thick / 2)
    for i in range(n):
        c = start + u * (seg * (i + 0.5))
        if theme == "industrial":
            box("wall", (c.x, c.y, height / 2), (seg - 0.04, thick, height), ang, mat(rng.choice(t["wall"]), 0.9), 0.02)
            box("trim", (c.x, c.y, 0.15), (seg, thick + 0.04, 0.3), ang, mat(t["trim"], 0.6))
        else:
            hh = height - rng.uniform(0, 0.35)  # weathered, uneven top
            box("wall", (c.x, c.y, hh / 2), (seg - 0.03, thick, hh), ang, mat(rng.choice(t["wall"]), 0.95), 0.04)
    mid = start + u * (total / 2)
    if theme == "industrial":
        box("rail", (mid.x, mid.y, height + 0.05), (total, thick + 0.1, 0.1), ang, mat(t["rail"], 0.4, 0.8))
    else:
        box("coping", (mid.x, mid.y, height - 0.3), (total, thick + 0.12, 0.12), ang, mat(t["trim"], 0.9), 0.02)


def inside(pt, poly):
    x, y, c = pt[0], pt[1], False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1:
            c = not c
    return c


def gen_low_cover(theme, poly, rng=random):
    """Fill the footprint: industrial = crates (some stacked), desert = rows of sandbags."""
    t = THEMES[theme]
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    step = 1.1 if theme == "industrial" else 0.7
    x = min(xs) + step / 2
    while x < max(xs):
        y = min(ys) + step / 2
        while y < max(ys):
            if inside((x, y), poly):
                if theme == "industrial":
                    s = rng.uniform(0.9, 1.05)
                    box("crate", (x, y, s / 2), (s, s, s), rng.uniform(-0.15, 0.15), mat(rng.choice(t["crate"]), 0.85), 0.03)
                    if rng.random() < 0.25:
                        s2 = s * 0.8
                        box("crate", (x, y, s + s2 / 2), (s2, s2, s2), rng.uniform(-0.4, 0.4), mat(rng.choice(t["crate"]), 0.85), 0.03)
                else:
                    for k in range(3):  # three bags high = ~1 m
                        box("bag", (x + rng.uniform(-0.05, 0.05), y, 0.17 + k * 0.3), (0.68, 0.45, 0.3), rng.uniform(-0.1, 0.1), mat(rng.choice(t["crate"]), 1.0), 0.1)
            y += step
        x += step


def gen_full_cover(theme, poly, height=3.0, rng=random):
    """Full-height block: industrial = container-like box with ribs, desert = adobe block with parapet."""
    t = THEMES[theme]
    if theme == "industrial":
        prism("container", poly, 0, 2.6, mat(rng.choice(t["container"]), 0.5, 0.4), 0.03)
        cx = sum(p[0] for p in poly) / len(poly)
        cy = sum(p[1] for p in poly) / len(poly)
        prism("roof", [((x - cx) * 0.97 + cx, (y - cy) * 0.97 + cy) for x, y in poly], 2.6, 0.08, mat(t["rail"], 0.4, 0.8))
    else:
        prism("adobe", poly, 0, height, mat(rng.choice(t["container"]), 0.95), 0.08)
        cx = sum(p[0] for p in poly) / len(poly)
        cy = sum(p[1] for p in poly) / len(poly)
        prism("parapet", [((x - cx) * 1.03 + cx, (y - cy) * 1.03 + cy) for x, y in poly], height, 0.25, mat(t["trim"], 0.95), 0.03)


def gen_marker(kind, x, y):
    col = {"spawn_a": (0.15, 0.4, 0.95), "spawn_b": (0.9, 0.2, 0.15), "objective": (1.0, 0.8, 0.1)}.get(kind)
    if not col:
        return
    if kind == "objective":
        for r in (math.pi / 4, -math.pi / 4):
            box("obj", (x, y, 0.03), (3.0, 0.5, 0.06), r, mat(col, 0.4))
    else:
        bpy.ops.mesh.primitive_cylinder_add(radius=2.0, depth=0.06, location=(x, y, 0.03))
        bpy.context.object.data.materials.append(mat(col, 0.4))


def gen_floor(theme, w, h):
    t = THEMES[theme]
    box("floor", (w / 2, -h / 2, -0.05), (w + 8, h + 8, 0.1), 0, mat(t["floor"], 0.95))


# ------------------------------------------------------------------ main ----
def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("layout")
    ap.add_argument("out")
    ap.add_argument("--theme", default="industrial", choices=list(THEMES))
    ap.add_argument("--aspect", type=float, default=0.75, help="image height / width")
    ap.add_argument("--width", type=float, default=None, help="map width in metres (default: layout's estimate)")
    ap.add_argument("--render", default=None)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args(argv)
    rng = random.Random(a.seed)
    lay = json.load(open(a.layout))
    W = a.width or lay.get("map_width_m") or 60
    H = W * a.aspect
    P = lambda x, y: Vector((x / U * W, -y / U * H, 0))  # image y points down; Blender y points up

    bpy.ops.wm.read_factory_settings(use_empty=True)
    gen_floor(a.theme, W, H)
    for s in lay["walls"]:
        gen_wall(a.theme, P(s["x1"], s["y1"]), P(s["x2"], s["y2"]), rng=rng)
    for b in lay["blocks"]:
        poly = [tuple(P(x, y))[:2] for x, y in b["points"]]
        (gen_low_cover if b["height"] == "low" else gen_full_cover)(a.theme, poly, rng=rng)
    for m in lay["markers"]:
        p = P(m["x"], m["y"])
        gen_marker(m["kind"], p.x, p.y)
    n_obj = len(bpy.context.scene.objects)
    t_build = time.time() - T0

    bpy.ops.export_scene.gltf(filepath=a.out, export_format="GLB", export_apply=True, export_yup=True)
    t_export = time.time() - T0 - t_build

    if a.render:
        sc = bpy.context.scene
        for eng in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
            try:
                sc.render.engine = eng
                break
            except TypeError:
                continue
        sc.render.resolution_x, sc.render.resolution_y = 1400, 900
        world = bpy.data.worlds.new("w")
        world.use_nodes = True
        world.node_tree.nodes["Background"].inputs["Color"].default_value = (*THEMES[a.theme]["sky"], 1)
        world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.35
        for look in ("AgX - Medium High Contrast", "Medium High Contrast"):
            try:
                sc.view_settings.look = look
                break
            except TypeError:
                continue
        try:
            sc.eevee.use_gtao = True
        except AttributeError:
            pass
        sc.world = world
        sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
        sun.data.energy = 5.0
        sun.data.angle = math.radians(3)
        sun.rotation_euler = (math.radians(50), 0, math.radians(35))
        sc.collection.objects.link(sun)
        cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
        cam.data.lens = 28
        target = Vector((W * 0.48, -H * 0.5, 0))
        cam.location = target + Vector((-W * 0.08, -H * 0.78, W * 0.38))
        cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
        sc.collection.objects.link(cam)
        sc.camera = cam
        sc.render.filepath = a.render
        bpy.ops.render.render(write_still=True)
    t_render = time.time() - T0 - t_build - t_export
    print(json.dumps({"theme": a.theme, "objects": n_obj, "build_s": round(t_build, 2), "export_s": round(t_export, 2),
                      "render_s": round(t_render, 2), "width_m": W}))


main()
