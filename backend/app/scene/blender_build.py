"""Runs INSIDE Blender: turns a scene spec into meshes, optionally exports a .glb and a preview."""

import json
import math
import sys
import time

import bmesh
import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

PREVIEW_PX = (1200, 800)
PREVIEW_SAMPLES = 16
WALL_TOP_M = 4.0  # frame the camera so walls this tall fit

# Parts a player bumps into; Godot's `-col` suffix gives them collision on import.
LAYOUT_SOLID_PARTS = frozenset({"floor", "wall", "low_cover", "container"})
# Prop bodies; straps, bands and the lamp's base, arm and light stay look-only.
PROP_SOLID_PARTS = frozenset({"crate", "barrel", "sandbag", "rock", "lamp_pole"})
SOLID_PARTS = LAYOUT_SOLID_PARTS | PROP_SOLID_PARTS

# Invisible parts that only block walking; Godot keeps the collision of `-colonly`, not the mesh.
COLLISION_ONLY_PARTS = frozenset({"barrier", "fence"})

_mats: dict = {}
_name_counts: dict = {}


def mat(m):
    key = (tuple(m["rgb"]), m["rough"], m["metal"], m["emit"])
    if key not in _mats:
        bm = bpy.data.materials.new(f"m{len(_mats)}")
        bm.use_nodes = True
        b = bm.node_tree.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = (*m["rgb"], 1)
        b.inputs["Roughness"].default_value = m["rough"]
        b.inputs["Metallic"].default_value = m["metal"]
        if m["emit"]:
            b.inputs["Emission Color"].default_value = (*m["rgb"], 1)
            b.inputs["Emission Strength"].default_value = m["emit"]
        _mats[key] = bm
    return _mats[key]


def node_name(name):
    """`wall`, `wall_001`, ...; solid parts end in `-col`, collision-only ones in `-colonly`."""
    n = _name_counts.get(name, 0)
    _name_counts[name] = n + 1
    unique = name if n == 0 else f"{name}_{n:03d}"
    if name in COLLISION_ONLY_PARTS:
        return f"{unique}-colonly"
    return f"{unique}-col" if name in SOLID_PARTS else unique


def finish(name, bm, material, location=(0, 0, 0), rot_z=0.0):
    name = node_name(name)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    ob.location = location
    ob.rotation_euler = (0, 0, rot_z)
    me.materials.append(mat(material))
    ob.hide_render = name.endswith("-colonly")  # the preview never shows it
    bpy.context.collection.objects.link(ob)


def bevel(bm, offset, segments):
    if offset:
        bmesh.ops.bevel(
            bm,
            geom=bm.edges[:],
            offset=offset,
            segments=segments,
            affect="EDGES",
            clamp_overlap=True,
        )


def box(s):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * s["size"][0], v.co.y * s["size"][1], v.co.z * s["size"][2]))
    bevel(bm, s["bevel"], 2)
    finish(s["name"], bm, s["material"], s["center"], s["rot_z"])


def prism(s):
    bm = bmesh.new()
    vs = [bm.verts.new((x, y, s["z0"])) for x, y in s["points"]]
    f = bm.faces.new(vs)
    if f.normal.z < 0:
        f.normal_flip()
    ext = bmesh.ops.extrude_face_region(bm, geom=[f])
    top = [e for e in ext["geom"] if isinstance(e, bmesh.types.BMVert)]
    bmesh.ops.translate(bm, verts=top, vec=(0, 0, s["height"]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bevel(bm, s["bevel"], 1)
    finish(s["name"], bm, s["material"])


def disc(s):
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm, cap_ends=True, segments=32, radius1=s["radius"], radius2=s["radius"], depth=s["depth"]
    )
    finish(s["name"], bm, s["material"], s["center"])


BUILDERS = {"box": box, "prism": prism, "disc": disc}


def _arg(name):
    args = sys.argv[sys.argv.index("--") + 1 :]
    return args[args.index(name) + 1] if name in args else None


def _fits(scene, cam, corners):
    bpy.context.view_layer.update()
    for c in corners:
        v = world_to_camera_view(scene, cam, c)
        if not (0.02 < v.x < 0.98 and 0.02 < v.y < 0.98 and v.z > 0):
            return False
    return True


def render_preview(spec, path):
    """Three-quarter view from the bottom edge of the map, framed to fit the whole map."""
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_EEVEE"
    sc.render.resolution_x, sc.render.resolution_y = PREVIEW_PX
    sc.render.resolution_percentage = 100
    sc.eevee.taa_render_samples = PREVIEW_SAMPLES
    sc.view_settings.look = "AgX - Medium High Contrast"
    light = spec["lighting"]
    sc.view_settings.exposure = light["exposure"]
    world = bpy.data.worlds.new("world")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (*spec["sky"], 1)
    bg.inputs["Strength"].default_value = light["ambient"]
    sc.world = world
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy = light["sun_energy"]
    sun.data.color = light["sun_color"]
    sun.data.angle = math.radians(light["sun_softness_deg"])
    sun.rotation_euler = (
        math.radians(90 - light["sun_elevation_deg"]),
        0,
        math.radians(light["sun_azimuth_deg"]),
    )
    sc.collection.objects.link(sun)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    cam.data.lens = 28
    sc.collection.objects.link(cam)
    sc.camera = cam
    w, d = spec["size_m"]
    target = Vector((w / 2, -d / 2, 0))
    toward = Vector((-0.08, -0.78, 0.9)).normalized()
    corners = [Vector((x, -y, z)) for x in (0, w) for y in (0, d) for z in (0, WALL_TOP_M)]
    dist = max(w, d) * 0.3
    for _ in range(200):
        cam.location = target + toward * dist
        cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
        if _fits(sc, cam, corners):
            break
        dist *= 1.02
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)


def main():
    path = sys.argv[sys.argv.index("--") + 1]
    with open(path) as f:
        spec = json.load(f)
    t0 = time.time()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for s in spec["primitives"]:
        BUILDERS[s["kind"]](s)
    objects = len(bpy.context.scene.objects)
    t_build = time.time()
    glb, preview = _arg("--glb"), _arg("--preview")
    if glb:
        bpy.ops.export_scene.gltf(filepath=glb, export_format="GLB", export_yup=True)
    t_glb = time.time()
    if preview:
        render_preview(spec, preview)
    t_end = time.time()
    seconds = {"build_s": t_build - t0, "glb_s": t_glb - t_build, "preview_s": t_end - t_glb}
    print(json.dumps({"objects": objects, **{k: round(v, 2) for k, v in seconds.items()}}))


if __name__ == "__main__":
    main()
