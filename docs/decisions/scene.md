# Scene generators

- Module layout (`backend/app/scene/`): `themes.py` (theme as data), `primitives.py` (shapes: box, prism, disc), `generators.py` (the library), `build.py` (layout to shapes; `build_in_blender`), `blender_build.py` (the only file that imports `bpy`; runs inside Blender via the runner, see `blender-runner.md`).
- Generators are pure Python: `(theme, params, rng) -> list[Primitive]`. They never touch Blender, so signatures, schemas and geometry are tested without it. The Blender script only turns shapes into meshes. Only a `blender`-marked test needs a real Blender.
- Five generators: `wall`, `low_cover`, `full_cover`, `marker`, `floor`, ported from `docs/spikes/2026-11-sketch3d/blender_scene.py` (industrial only; desert is #69).
- Schemas: each generator has a pydantic params model; the tool's JSON Schema is `Params.model_json_schema()` (`Generator.tool_schema()`, `tool_schemas()`). Nothing is hand-written. Params reject unknown fields and use the layout's metre types. Tool calls pass a dict to `Generator.run`, which validates it.
- Theme as data: colours, materials, heights and sizes live in `Theme` (`THEMES["industrial"]`); generator bodies read them. Param `height` overrides the theme default. Desert may need extra theme fields or a generator variant.
- Axis mapping: params use layout coordinates (metres, origin top-left, y down). Shapes are in Blender space: `x = layout x`, `y = -layout y`, z up, so the map sits in the x-positive, y-negative quadrant. The floor is centred at `(w/2, -d/2)`. glTF export (#70) converts to y-up with Blender's exporter.
- Randomness: each generator gets a `random.Random(seed)`; same seed, same shapes.
