# Open the exported map in an engine

In the 3D view pick **Industrial** or **Desert** and press **Download .glb**, then drop the file into your engine. Tested in Godot 4.7 (screenshot below).

- **Units:** metres (1 unit = 1 m). **Up** is +y.
- **Origin:** the top-left corner of the sketch, on the floor. The map runs along +x (to the right) and +z (down the sketch, toward you); the floor reaches 4 m past the map on every side, so a few coordinates are negative.
- **Collision:** the floor, walls, low cover, full cover and the bodies of props (crate, barrel, sandbag, rock, lamp pole) are named `…-col`. Godot turns that into solid collision on import and drops the suffix. Rails, trim, roofs, prop straps, bands and lamp heads, an approved fence's posts and rails, and the spawn and objective pads are look-only. Invisible blockers are named `…-colonly` (Godot keeps only their collision): the barrier across an opening or along an open edge of the map, and a fence's hidden 1 m block of its footprint. Other engines ignore the suffix (not tested there); switch on their "generate colliders" import option.
- **Markers:** the spawns and objective are flat pads named `spawn_a`, `spawn_b` and `objective`.

![The exported map imported in Godot 4.7](images/godot-import.png)

Why `-col` and not `-colonly`: [decisions/scene.md](decisions/scene.md).
