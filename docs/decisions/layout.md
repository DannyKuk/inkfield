# The layout model and the sample fixtures

**Decision (2026-11-25):** one pydantic model, `backend/app/layout.py`, is the layout of [design §5](../design.md#5-layout-contract). Its JSON Schema is committed as [`../layout.schema.json`](../layout.schema.json) for the frontend (`cd backend && uv run python -m scripts.export_layout_schema`; a test fails if the file is stale).

**Validation** (all errors name the field): exactly the keys of §5 (extra keys refused); `version` is 1; `size_m` has two positive numbers; every wall end, cover point, marker and `outside` point is inside `0..width` × `0..depth` (edges allowed); `height` is `low` or `full`; a cover has at least 3 points; numbers are finite JSON numbers (`12` and `12.0` are fine; strings and booleans are rejected, never coerced, and `version` must be the integer 1, not `true` or `1.0`); `markers` has `spawn_a`, `spawn_b` and `objective`, each one point.

- **"Exactly one of each marker"** is kept by the shape: a keyed object with three required single points. Two of one marker (a list of points, an extra key) is rejected. Two identical keys in raw JSON text are collapsed by every JSON parser before the model sees them, so that case can't be caught here.
- "Points inside `size_m`" is a code check; it isn't in the JSON Schema (the schema only has types, `low`/`full`, and the required keys).
- **`outside` (optional, 2026-11-26, #182):** a point in each piece of ground behind a closed gap that the user called outside the map; missing or empty means no such answer, so layouts without it load unchanged. Only the map area reads it ([map-area.md](map-area.md)).
- **`fence` on a cover (optional, 2026-11-30, #407):** `true` marks a fence the fix round's Openings step added (`add_fence`, `add_border`); a JSON boolean, never coerced. Default false, and then left out when the layout is written, so every layout, recording and recorded run without fences is byte-for-byte the same. Only the scene reads it ([railing](scene.md#a-fence-looks-like-a-railing-407)); rules and bots see low cover. The editor and fix actions keep it when the cover is moved, reshaped or raised.
- No other geometry rules (zero-length walls, self-crossing covers): those belong to the map rules (design §6) and the sketch reader.

## Sample fixtures

`backend/tests/fixtures/{digital,paper}-sketch.layout.json`, made by `cd backend && uv run python -m scripts.spike_to_layout`; a test checks the committed files equal its output.

- **Scale: the photo or image is 80 m wide** (the spike's `map_width_m`, and §5's 80 × 60 example), and `80 × height / width` deep: digital 80 × 45 m, paper 80 × 60 m. `size_m` is the whole image; the drawn map sits inside it (the drawn walls end at about 60 m of the 80). One depth value scales y and is written as `size_m`.
- **Input:** `docs/spikes/2026-11-sketch3d/results/0{1,2}-code-trace-*.layout.json`, the spike's own format (0–1000 per axis). They come from a 25 Nov rerun of `codetrace.py` **without the model question** (the original outputs weren't committed), so A, B and X are not marked in them.
- **Curation, only as index lists in the script:** letter strokes are dropped and the centre of their bounding box becomes A, B or X (paper A and X use the spike's own "other" parts); on the paper photo the paper edge (wall 0) is dropped. The paper sample carries the user's answer "outside" for the ground behind its bottom-left gap (one point in `outside`). Rounded to 0.1 m. Paper A is `[18.1, 25.9]` like §5's example, B and X within 0.3 m of it.
- **Known defects, left as the spike made them** (nothing repaired; the sketch reader ticket fixes these): paper top wall has a gap (a faint pencil stretch), two paper cover shapes read as walls, the cover heights are the spike's size guess (digital: all `full`, paper: all `low`), and a marker sits on the letter's stroke centre, so B may touch its stroke.

## Frontend types

`frontend/src/lib/layout/types.ts` is generated from `docs/layout.schema.json` by `npm run gen:layout-types` (json-schema-to-typescript) and committed; a vitest test fails if it is out of date. The same test validates both sample fixtures against the schema with ajv. The script rewrites the schema's 2020-12 `prefixItems` to `items` arrays first, so points come out as `[number, number]`.
