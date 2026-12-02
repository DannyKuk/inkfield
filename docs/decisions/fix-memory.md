# Fix memory: what a stored fix holds and what counts as similar

**Draft (2026-12-02, #507).** The example table is still to confirm with the user. Builds: #508 (store), #509 (lookup and prompt), #510 (eval). Evidence: [spike](../spikes/2026-12-fix-memory/).

**In short**
1. Each fix-round card the user approves is stored once the playtest after it has run. A record holds the problem before the fix, the fix in words without coordinates or indices, and what the check and bots measured after it.
2. Two problems are similar when they are in the same round and the past fix cured something that fails now: a must rule, or a side cause (X nearer the winning side, more cover on the winning side). Code decides this, not the embedding.
3. At most 3 are shown: fixes that helped, from other runs, one per kind of fix. When nothing matches, the request is byte-identical to today's.
4. The store is ChromaDB under `DATA_DIR/fix-memory`. bge-m3 runs through ONNX Runtime (no torch), fetched once by a script, offline at run time. It is the last tie-break.
5. Eval: seed the store from the three recorded runs ($0), then run mirrored variants of the maps with memory off and on, 3 times each. About $0.21 for the two planted maps, $0.41 with the paper map.

## Experiment (this machine, 2026-12-02)

Scratch venv with `uv`, Python 3.14.7, outside `backend/pyproject.toml`. Apple M4 Pro, CPU only. Scripts and output: [spike](../spikes/2026-12-fix-memory/).

| What | Measured |
|---|---|
| Install | `chromadb` 1.5.9 has Python 3.14 wheels for macOS arm64 and manylinux x86_64. It brings `onnxruntime` 1.32 and `tokenizers` 0.23. venv 341 MB. It resolves together with the backend's dependencies. |
| With sentence-transformers | Adds `torch` 2.15 (577 MB) and `transformers` 5.25: venv 1.1 GB. On Linux, PyPI's torch pulls about 19 CUDA packages (`nvidia-*`, `triton`), several GB. |
| Model | `BAAI/bge-m3` from the Hugging Face Hub, cached in `~/.cache/huggingface/hub`. The ONNX folder (`onnx/*`) is 2.29 GB and took 31 s to download. sentence-transformers fetched both `pytorch_model.bin` and `model.safetensors`, 4.5 GB, unless the files are pinned. |
| Load | ONNX 0.7–0.9 s, sentence-transformers 0.8 s plus 2–3 s of imports. Both from the file cache; the first download-and-load took 59 s. |
| Lookup | Embedding one problem text takes 44–45 ms (ONNX) or 58 ms (sentence-transformers). A Chroma query over 50 items with a metadata filter takes 0.7 ms. Adding 50 items takes 13 ms. The store is 1.0 MB on disk. |
| ONNX vs sentence-transformers | Same vectors: cosine 1.0000 with CLS pooling, normalised, 1024 dims. |
| Similarity on code-made problem texts | Every text scores 0.75–1.0 against every other. The median is 0.85–0.90. An unrelated problem still scores 0.95 (case 6). |

**What the similarity test showed** (38 approved fixes from every version in [fix runs](../evals/fix-runs.md), 9 query problems):
- **Embedding alone picks the wrong fixes.** It puts the same map's own fixes first at 0.998–1.000, which is a leak in an eval. It ranks fixes that did not help first (cases 4 and 8). It cannot tell causes apart: a far play from missing cover scores 0.99 against a far play from X being nearer one side.
- **A rule-id filter plus the embedding is still not enough.** Sharing "unfair" pulls in fixes for another cause (case 9 found the no-cover map's spawn moves for an X-near-the-winner problem).
- **The cause tags work.** Filter on the causes a past fix cured, then rank by measured gain. That picked the expected fixes in all 9 cases. The embedding decided none of the orders: every tie was broken earlier.
- **Leave one map out finds almost nothing** with three maps of three different kinds (see the eval below).

## What is stored per approved fix

One record per approved card, written once, after the `check` and `playtest` that follow `apply`. A resumed run does not store it twice: id `<run_id>:<pass>:<round>`, upserted. Not stored: skips, retries, stops, cards shown but not chosen, and Openings fences (not a fix round, no Luna).

| Part | Fields | Shown to Luna |
|---|---|---|
| Where | `run_id`, `map_id` (SHA-256 of the as-drawn layout, `layout_versions[0]`, canonical JSON), `pass`, `round`, `stored_at`, `map_size_m` | Round and size only |
| Problem before | Failing must and suggest rule ids with value, threshold and unit. The three win shares, gap and band (fair, unfair or far, as in [fix rounds](fix-rounds.md#a-play-far-from-fair-counts-as-two-misses-decided-2026-12-01-402)). The losing side. Cover by side (low and full counts). Walk to X by side. **Cause tags** (below) | Yes, as one code-made line |
| Problem text | That line, made by code from the fields above. Sides are named by role, so a mirrored map reads the same | It is the line shown, and the text embedded |
| Fix | The actions as approved, kept for the record and the eval, never shown. The action kinds and the change cost. A code-made line in role words, without coordinates or indices | The line |
| Card | The re-test shares the card showed | No |
| Outcome | Failing must rules and the three shares after the fix. Misses before and after. **Fixed tags.** `helped`. Goal met after | Rules and shares after |

**Cause tags** are made by code from the problem:
- `rule_<id>` for each failing must rule.
- When the play is unfair (gap over 5 points):
  - `x_nearer_winner` when the losing side's walk to X is more than 10% longer (rule 11's band).
  - `cover_with_winner` when the winning side has at least 2 more covers nearer its spawn.
  - `unfair_other` when neither applies.

**Fixed tags** are the rule tags that pass after the fix, plus the side tags when the play got at least 3 points fairer.

**Helped** uses the card rule ("improves", [fix rounds](fix-rounds.md#the-rules-2026-11-26-confirmed-by-the-user)), measured on the playtest after approval, not on the card's re-test: fewer misses, or as many and at least 3 points fairer. The two numbers can differ. v1's paper round 3 card re-tested fair, then played 44.1% after approval. A fix that did not help is kept as a record but never shown. In the experiment that was 3 of 38: #358's paper round 1, v2's paper round 2 and v1's paper round 3.

**Role words.** When the play was unfair before the fix, sides are "the losing side" and "the winning side". When it was fair, they are "spawn A" and "spawn B". A place is the nearest marker and its distance, as on the cards, with "beside the narrow passage" or "along the camping screen" when the shape lies within 2 m of that failing rule's spot. Examples:
- "add 2 low covers 1.6 x 1.6 m, 9 m from the losing side's spawn"
- "move X 10.5 m, 8 m nearer the losing side's spawn"
- "shrink a low cover beside the narrow passage to 50%"

**Only numbers and fixed words.** No Luna text (reason, diagnosis) is stored for showing, and the layout has no free text, as in the [map description](fix-map-description.md#only-numbers-reach-the-text).

## What counts as similar

A past fix is a candidate for the current round when all of these hold. Code checks them all:
1. **Same round.** Each round allows its own action kinds, so a round 3 cover fix can't be used in round 4.
2. **It helped.**
3. **It cured a cause that fails now:** its fixed tags share at least one tag with the current problem's cause tags.
4. **Not from this run.** In the eval, also not from this map (`map_id`).

Candidates are ranked by, in order:
1. Shared fixed tags (more first).
2. Overlap of the whole problem's tags (Jaccard).
3. Misses cured.
4. Points of gap cured.
5. bge-m3 cosine between the problem texts.
6. Newer first, then id.

Ranking is done in code over Chroma's `get(where=...)` result, not with Chroma's approximate nearest-neighbour search, so the same store gives the same order every time.

**Why code and not the embedding:** this is the project's rule (code does everything checkable, [models](models.md)), and the experiment backs it. The problem texts are made by code from one template, so bge-m3 sees them as near copies and misses the numbers that carry the cause. The embedding stays as the last tie-break, as the user chose. Dropping it would also drop the 2.3 GB model (question 1).

## What is shown and how

- **At most 3**, one per kind of fix: the same action kinds and place words count as one kind, and only the best-ranked of them is shown. Three matches Luna's 3 proposals and adds about 200 tokens, about $0.00002 per request.
- **Looked up once per round**, before call 1, and the same block goes into call 2. The model loads at the first lookup and stays loaded (about 1 s once, then about 50 ms a lookup).
- **The block** is code-made lines under a heading. The heading and the "hints only" wording live in their own prompt file (`prompts/fix_memory.md`, per [prompts](prompts.md)). Each line gives the problem, then "Fix:", then "After:". For example: "Round 3, 60 x 40 m: the losing side won 9.6% (far), cover by side: losing side none, winning side 8 low; no must rule failed. Fix: add 2 low covers 1.6 x 1.6 m, 9 m from the losing side's spawn, and a low cover 2 x 2 m, 5 m from X. After: the losing side won 29.5%; no must rule failed."
- **Empty means unchanged.** With no candidate, or with memory off, the request is byte-identical to today's. The block goes in through one placeholder that renders as an empty string, with its own line breaks inside it. A test renders the recorded maps' requests and compares them byte for byte, and the recorded runs replay with an empty store.
- **Tests never load the model.** The store takes an embedder object. Tests pass a small fake (a fixed vector per text) and a temporary store folder. CI and `scripts/test.sh` download nothing.

## Where the store lives

- ChromaDB `PersistentClient` at `DATA_DIR/fix-memory` (per user, outside the repo: [settings](../../backend/app/settings.py) refuses a `DATA_DIR` inside it). One collection, `approved_fixes`, cosine space. Telemetry off (`anonymized_telemetry=False`).
- Embedding: bge-m3 dense vectors through `onnxruntime` and `tokenizers`, which `chromadb` already brings. CLS pooling, normalised. No torch and no sentence-transformers.
- The model is fetched once by a script (`onnx/*` only, 2.29 GB) into the Hugging Face cache. At run time `HF_HUB_OFFLINE=1`. When the model is missing, memory is off for the run with one log line; a run never starts a download.
- Docker (#30), not tested on Linux: bake the 2.29 GB `onnx/` folder into the image or mount the cache, and set `HF_HUB_OFFLINE=1`. The wheels exist for manylinux x86_64 on 3.14.
- The store holds only numbers and code-made words from the user's maps. Records carry `run_id`, so deleting a run can delete its records.

## Example cases (to confirm with the user)

Measured with the spike's store: the 38 approved fixes of every recorded version, other runs of the same map allowed. The ids name map, version and round: P paper, N no cover on A, X X near B; "now" is 2026-12-02. Not every candidate is listed.

| # | Problem now | Finds, in order | Must not find, and why |
|---|---|---|---|
| 1 | **No cover on B** (the no-cover map mirrored, spawn letters swapped), round 3. Losing side 12% (far), cover: losing none, winning 8 low | N-323-3 "add 2 low covers near the losing side's spawn" (gap 18 → 2.5), N-v2-3 (3 low covers, mirrored), N-now-3 (2 low near the spawn, 1 near X) | v1's full cover 2.4 x 2.4 m: it matched, but ranked fourth (the smallest gain), past the 3 shown. Paper round 3 fixes: they cured rules 3 and 9, not the cover cause |
| 2 | **X near the winner**, round 2, losing side 38% | X-323-2 "move X 11.8 m towards the losing side" (the other four X moves of X near B and paper are the same kind of fix, best one shown) | Round 1 spawn moves: other round |
| 3 | **Paper round 3**, rules 3 and 9 fail, fair | P-323-3 "shrink the cover beside the narrow passage to 70%" (cured 9), P-v2-3 "full cover along the camping screen" (cured 3), P-358-3 "full covers near both spawns, low near X" (cured 3; third, because its problem was also a far play) | P-v1-3 (low cover + shrink): the re-test was fair, but after approval it played 44.1% and did not help |
| 4 | **Paper round 1**, rules 1, 2, 3, 5, 9 fail, fair | One spawn move "move spawn B about 12 m away from spawn A" (cured 1, 2, 5; the four such moves are one kind) | P-358-1 "move spawn A 9.6 m": approved, but misses 5 → 5 (far play), did not help |
| 5 | **Rule 3 only**, round 4, fair | P-323-4 "a 6.2 m wall along the camping screen, 5 m from the camped spawn" (cured 3) | P-v2-3, the full cover that cured rule 3 in round 3: other round, other action kinds |
| 6 | **Rule 10 only** (a sealed area), round 1 | Nothing, so the request is unchanged | Every round 1 spawn move: embedding alone scores them 0.95, but none cured rule 10 |
| 7 | **No cover on A**, round 1, far | N-v2-1 "move the winning side's spawn 2.7 m" (gap 34 → 18) | X near B's spawn moves: they cured `x_nearer_winner`, a cause this map lacks. The rule-id filter alone picked them |
| 8 | **Paper round 2 as now**, rules 1, 2, 3, 5, 9 fail, fair | P-358-2 "move X 12.5 m" (cured rule 5, though the play stayed far, on the other side) | P-v2-2 "move X 0.8 m": cured nothing (3, 9 → 3, 9), did not help |
| 9 | **In the eval**, any of the above on its own map | Nothing from its own `map_id` | The map's own fixes: embedding alone puts them first at 0.998–1.000 |

Questions in this table: case 8 shows a fix that cured a rule but left the play far. That is allowed by the [far-play rule](fix-rounds.md#a-play-far-from-fair-counts-as-two-misses-decided-2026-12-01-402) (row 3), and the "After:" line shows it. Case 2 shows one X move where five exist; showing the best of a kind leaves room for other kinds.

## Eval design (#510, #29's last criterion)

**Question:** with past fixes in the prompt, does a run reach the goal in fewer rounds, or with fewer Luna requests and less spend, on a map it has never seen?

**Why not plain leave-one-out:** the three recorded maps have three different problems (rules 1, 2, 3, 5, 9 on paper; cover on the no-cover map; X position on the X-near-B map). With each map's own fixes kept out, the lookup finds almost nothing (spike, `cases.py loo`), so the eval would show no effect by construction.

**Seeding ($0):** replay the three recorded runs (2026-12-02 recordings) through the graph with memory writes on. That gives 5 approved fixes:
- paper round 3 (shrink cover 1)
- no cover on A, rounds 3 and 4 (low covers, two walls)
- X near B, rounds 1 and 2 (spawn A, then X)

The store is then frozen: no writes during the eval, so no run sees another run's fixes.

**Eval maps:** variants made by code, so each is a new `map_id` with the same kind of problem:
- **No cover on B:** the no-cover map mirrored left to right, spawn letters swapped.
- **X near A:** the X-near-B map, done the same way.
- Optional, **paper mirrored**.

The bots confirm each variant's start numbers ($0). This is the easy case: the same problem on a new drawing. A redrawn variant (another size, the covers placed differently) is the harder follow-up if the easy case shows an effect.

**Arms and repeats:** memory off and memory on (the frozen seed store), 3 runs each per map. Each run follows [fix runs](../evals/fix-runs.md): the best card approved, a round with no card skipped. Bots are seeded, so the spread comes from Luna; re-records of one map already differ (X near B moved spawn B in one recording and spawn A in another). Every run is recorded, so the eval replays later for $0.

**Measures, per run:**
- rounds until the goal is met (5 if never), and misses at the end
- Luna requests, spend and seconds
- change cost of the approved fixes
- whether call 1 proposed a kind of fix that was shown (checked in code)

All runs are reported, not just means. Three runs per arm can show a large effect, such as the goal in round 3 instead of round 4 every time, but not a small one.

**Cost:** Luna spend per run from the 2026-12-02 re-record: no cover $0.022, X near B $0.012, paper $0.033. The memory block adds under $0.002 a run.

| Scope | Runs | Luna |
|---|---|---|
| Two planted variants × 2 arms × 3 | 12 | about **$0.21** |
| Plus paper mirrored × 2 arms × 3 | 18 | about **$0.41** |

Cap it at $0.50 through the record script's cap. Runs with memory may be cheaper if they finish sooner. The user approves the cost before #510 runs.

## Questions for the user

1. **Keep bge-m3?** It decided no order in the 9 cases; code made every choice. Recommended: keep it as the last tie-break (the user's choice, about 45 ms a lookup with ONNX, no torch). Alternative: drop it. Chroma then stores metadata only, and there is no 2.3 GB model to fetch or bake into Docker (#30).
2. **The same drawing in another run:** show its earlier approved fixes in the app? Recommended: yes in the app (the strongest hint a user can get), never in the eval.
3. **Memory on by default** once the model is fetched? Recommended: on. Tests and recorded runs always run with it off or with an empty store.
4. **Eval scope:** two planted variants (about $0.21) or with the paper map (about $0.41)?
