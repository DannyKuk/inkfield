"""Runs INSIDE Blender (`blender --background --python blender_build.py -- scene.json`).

Turns the shapes in a scene spec (see primitives.py) into meshes. Not imported by the app.
Prints one JSON line: {"objects": <count>}.
"""

import json
import sys

import bmesh
import bpy
from mathutils import Vector

_mats: dict = {}


def mat(m):
    key = (tuple(m["rgb"]), m["rough"], m["metal"])
    if key not in _mats:
        bm = bpy.data.materials.new(f"m{len(_mats)}")
        bm.use_nodes = True
        b = bm.node_tree.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = (*m["rgb"], 1)
        b.inputs["Roughness"].default_value = m["rough"]
        b.inputs["Metallic"].default_value = m["metal"]
        _mats[key] = bm
    return _mats[key]


def finish(name, bm, material, location=(0, 0, 0), rot_z=0.0):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    ob.location = location
    ob.rotation_euler = (0, 0, rot_z)
    me.materials.append(mat(material))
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


def main():
    path = sys.argv[sys.argv.index("--") + 1]
    with open(path) as f:
        spec = json.load(f)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for s in spec["primitives"]:
        BUILDERS[s["kind"]](s)
    print(json.dumps({"objects": len(bpy.context.scene.objects)}))


if __name__ == "__main__":
    main()
