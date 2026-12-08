# Fix memory: what a stored fix holds and what counts as similar

**Decided 2026-12-02 (#507), example table confirmed by the user.** Builds: #508 (store), #509 (lookup and prompt), #510 (eval). Evidence: [spike](../spikes/2026-12-fix-memory/).

**In short**
1. Each fix-round card the user approves is stored once the playtest after it has run. A record holds the problem before the fix, the fix in words without coordinates or indices, and what the check and bots measured after it.
2. Two problems are similar when they are in the same round and the past fix cured something that fails now: a must rule, or a side cause (X nearer the winning side, more cover on the winning side). Code decides this, not the embedding.
3. At most 3 are shown: fixes that helped, from other runs, one per kind of fix. When nothing matches, the request is byte-identical to today's.
4. The store is ChromaDB under `DATA_DIR/fix-memory`. bge-m3 runs through ONNX Runtime (no torch), fetched once by a script, offline at run time. It is the last tie-break.
5. Eval: seed the store from the three recorded runs ($0). Then run mirrored variants of the two planted maps with memory off and on, 3 times each. About $0.18 in Luna (the user's choice; $0.35 with the paper map).

## Experiment (this machine, 2026-12-02)

Scratch venv with `uv`, Python 3.14.7, outside `backend/pyproject.toml`. Apple M4 Pro, CPU only. Scripts and output: [spike](../spikes/2026-12-fix-memory/).

| What | Measured |
|---|---|
| Install | `chromadb` 1.5.9 has Python 3.14 wheels for macOS arm64 and for manylinux x86_64 and aarch64 (Linux resolved only, not run). It brings `onnxruntime` 1.32 and `tokenizers` 0.23. venv 341 MB. It resolves together with the backend's dependencies. The fetch script also needs `huggingface_hub`. |
| A trap | Chroma embeds by itself whenever a record comes without a vector, even with `embedding_function=None`. It then downloaded all-MiniLM-L6-v2 (79 MB) into `~/.cache/chroma`. So every add must pass its own vector. |
| With sentence-transformers | Adds `torch` 2.15 (577 MB) and `transformers` 5.25: venv 1.1 GB. On Linux, PyPI's torch pulls about 19 CUDA packages (`nvidia-*`, `triton`), several GB. |
| Model | `BAAI/bge-m3` from the Hugging Face Hub, cached in `~/.cache/huggingface/hub`. The ONNX folder (`onnx/*`) is 2.29 GB and took 31 s to download. sentence-transformers fetched both `pytorch_model.bin` and `model.safetensors`, 4.5 GB, unless the files are pinned. |
| Load | ONNX 0.7–0.9 s, sentence-transformers 0.8 s plus 2–3 s of imports. Both from the file cache; the first download-and-load took 59 s. |
| Lookup | Embedding one problem text takes 44–45 ms (ONNX) or 58 ms (sentence-transformers). A Chroma query over 50 items with a metadata filter takes 0.7 ms. Adding 50 items takes 13 ms. The store is 1.0 MB on disk. |
| ONNX vs sentence-transformers | Same vectors: cosine 1.0000 with CLS pooling, normalised, 1024 dims. |
| Similarity on code-made problem texts | Every text scores 0.74–1.0 against every other. The median is 0.85–0.90. An unrelated problem still scores 0.95 (table row 6). |

**What the similarity test showed.** The store held 38 approved fixes from every version in [fix runs](../evals/fix-runs.md), typed in by hand. Cover by side comes from the fixtures; walks to X are approximate. There were 9 query problems; table rows 1–8 below are the spike's cases C1–C8.
- **Embedding alone picks the wrong fixes.** It puts the same map's own fixes first at 0.998–1.000, which is a leak in an eval. It ranks fixes that did not help first (rows 4 and 8). It cannot tell causes apart: a far play from missing cover scores 0.99 against a far play from X being nearer one side.
- **A rule-id filter plus the embedding is still not enough.** Sharing "unfair" pulls in fixes for another cause. An X-near-the-winner problem in round 1 found the no-cover map's spawn moves.
- **The cause tags work.** Filter on the causes a past fix cured, then rank by measured gain. That picked the expected fixes in all 9 cases. The embedding decided none of the orders: every tie was broken earlier.
- **Leave one map out finds almost nothing** with three maps of three different kinds (see the eval below).

## What is stored per approved fix

One record per approved card, written once, after the `check` and `playtest` that follow `apply`. A resumed run does not store it twice: id `<run_id>:<pass>:<round>`, upserted. Not stored: skips, retries, stops, cards shown but not chosen, and Openings fences (not a fix round, no Luna).

**When the before numbers are taken.** By the time the playtest after the fix has run, the state's `check` and `playtest` hold the after values. So #508 builds the problem part in `apply`, where `state["check"]` and `state["playtest"]` are still the round's before values, and keeps it in the state with the chosen card. It writes the record after the next `playtest`. A run that stops between the two writes nothing.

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

**Helped** uses the card rule ("improves", [fix rounds](fix-rounds.md#the-rules-2026-11-26-confirmed-by-the-user)), measured on the playtest after approval, not on the card's re-test: fewer misses, or as many and at least 3 points fairer. The two numbers can differ. v1's paper round 3 card re-tested fair, then played 44.1% after approval. A fix that did not help is kept as a record but never shown. In the experiment that was 3 of 38: paper round 1 with the bots that play for X, and paper round 2 of v2 and round 3 of v1.

**Role words.** When the play was unfair before the fix, sides are "the losing side" and "the winning side". When it was fair, they are "spawn A" and "spawn B". A place is the nearest marker and its distance, as on the cards, with "beside the narrow passage" or "along the camping screen" when the shape lies within 2 m of that failing rule's spot. Examples:
- "add 2 low covers 1.6 x 1.6 m, 9 m from the losing side's spawn"
- "move X 10.5 m, 8 m nearer the losing side's spawn"
- "shrink a low cover beside the narrow passage to 50%"

**Only numbers and fixed words.** No Luna text (reason, diagnosis) is stored for showing, and the layout has no free text, as in the [map description](fix-map-description.md).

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
- The model is fetched once by a script (`onnx/*` only, 2.29 GB, with `huggingface_hub`) into the Hugging Face cache. At run time `HF_HUB_OFFLINE=1`, and a run never starts a download.
- When the model is missing, memory is off for the run, with one log line. The embedding only breaks ties, so this is not about the order. Every record's vector must come from the same model, and Chroma would embed a record with MiniLM by itself if none were given (see the trap above).
- Docker (#30), not tested on Linux: bake the 2.29 GB `onnx/` folder into the image or mount the cache, and set `HF_HUB_OFFLINE=1`. The wheels resolve for manylinux x86_64 and aarch64 on 3.14.
- The store holds only numbers and code-made words from the user's maps. Records carry `run_id`, so deleting a run can delete its records.

## Settled while building the store (#508)

The code is `backend/app/memory/`. Choices the sections above leave open:
- **Only real fix rounds are stored.** With `FIX_ROUNDS=stub` the cards are fixtures, so memory is off. `FIX_MEMORY=off` turns it off too.
- **The losing side comes from the pooled share** and only when it is outside the fair band. An unfair play with the pooled share in the band (team A wins both arrangements) reads by spawn letter and gets `unfair_other`.
- **`x_nearer_winner`** is rule 11's result: it fails and the losing side's walk is the longer one. The walks only name the side.
- **The problem line holds the walk to X as a relation, not metres:** "X is nearer the winning side" when rule 11 fails, else "X is about as near for both sides" (by spawn letter when no side lost). A grid cell can't flip it, so a mirrored map reads the same (tested on the whole line). The metres stay in the record's `walk_to_x_m`.
- **Fixed side tags** are only those the problem had, when the play got at least 3 points fairer.
- **The place words** "beside the narrow passage" (rule 9) and "along the camping screen" (rule 3) are used for a shape within 2 m of that failing rule's spot.
- **What #509 filters on**, as flat Chroma metadata: `round`, `helped`, `run_id`, `map_id`, `cause_<tag>`, `fixed_<tag>` (all true), `action_kinds`, `misses_before`, `misses_after`, `gap_before`, `gap_after`. The whole record is in `record` (JSON), the embedded text in the document.
- **Fetching the model:** `cd backend && uv run python -m scripts.fetch_bge_m3`.

## Settled while building the lookup (#509)

The code is `backend/app/memory/lookup.py`, `FixMemory.similar` and the `fix_memory` prompt. Choices the sections above leave open:
- **Nothing to show means no section at all**, not the word "none": the slot renders as an empty string and the request is byte-identical to the one without memory. A test compares the request with an empty store, a store that fails and memory off; the recorded runs replay unchanged.
- **One kind of fix** is the fix line with its numbers masked, which replaces "the same action kinds and place words" above. The same moves, cover heights, place words, role words and the same shape of line are one kind. Five moves of X are one kind; a full cover, a cover near X, or a line with a second clause is another. Two low covers and three low covers near the spawn are one kind only when the line has the same shape (different sizes give two clauses, unequal distances a list). This is how the spike told kinds apart, and it is what the example table needs (row 1 shows three cover fixes, rows 2 and 4 one move each). The user can still change it.
- **Chroma filters** on `round`, `helped`, `run_id` (not this run) and `map_id` (not the excluded maps); the tag check and the ranking run in code on the stored record. The embedding is asked for only when records tie on all four code keys, and the model loads at that first embedding, not at the first lookup. A missing store folder is not created and loads nothing.
- **Once per round, before call 1**, in `propose_fixes`; both calls of the round get the same lines. A retry looks up again.
- **The eval's own maps** are left out with `FixMemory(..., exclude_map_ids=...)`; the app leaves it empty, so the same drawing in another run is shown.
- **A failing lookup** (store, model, numbers) gives no section and one warning line, and the round goes on.
- **The "After:" line** names the side that lost before the fix, the band when the play is not fair, and the must rules still failing: "After: the losing side won 81.9% (far); must rules still failing: rule 3, rule 9."
- **Prompt files:** the section's wording is `prompts/fix_memory.md`; `prompts/fix_round.md` (now version 5) has the `{past_fixes}` slot in its request, after the map. The version is not part of the recording key (the request body is), so no re-record is needed.

## Example cases (confirmed by the user, 2026-12-02)

Run with the spike's store, the 38 hand-typed approved fixes, with other runs of the same map allowed. #509's tests recompute these cases from real records.

Ids are map, version and round. Maps: P paper, N no cover on A, X X near B. Versions, as in [fix runs](../evals/fix-runs.md):
- v1 and v2: the prompt versions
- 4k: 4000 rounds per side
- bx: bots that play for X
- far: a far play counts two misses
- scr: the camping screen is checked
- now: 2026-12-02

Not every candidate is listed.

| # | Problem now | Finds, in order | Must not find, and why |
|---|---|---|---|
| 1 | **No cover on B** (the no-cover map mirrored, spawn letters swapped), round 3. Losing side 12% (far), cover: losing none, winning 8 low | N-4k-3 "add 2 low covers near the losing side's spawn" (gap 18 → 2.5), N-v2-3 (3 low covers, mirrored), N-now-3 (2 low near the spawn, 1 near X) | v1's full cover 2.4 x 2.4 m: it matched, but ranked fourth (the smallest gain), past the 3 shown. Paper round 3 fixes: they cured rules 3 and 9, not the cover cause |
| 2 | **X near the winner**, round 2, losing side 38% | X-4k-2 "move X 11.8 m towards the losing side" (the other four X moves of X near B and paper are the same kind of fix, best one shown) | Round 1 spawn moves: other round |
| 3 | **Paper round 3**, rules 3 and 9 fail, fair | P-4k-3 "shrink the cover beside the narrow passage to 70%" (cured 9), P-v2-3 "full cover along the camping screen" (cured 3), P-bx-3 "full covers near both spawns, low near X" (cured 3; third, because its problem was also a far play) | P-v1-3 (low cover + shrink): the re-test was fair, but after approval it played 44.1% and did not help |
| 4 | **Paper round 1**, rules 1, 2, 3, 5, 9 fail, fair | One spawn move "move spawn B about 12 m away from spawn A" (cured 1, 2, 5; the four such moves are one kind) | P-bx-1 "move spawn A 9.6 m": approved, but misses 5 → 5 (far play), did not help |
| 5 | **Rule 3 only**, round 4, fair | P-4k-4 "a 6.2 m wall along the camping screen, 5 m from the camped spawn" (cured 3) | P-v2-3, the full cover that cured rule 3 in round 3: other round, other action kinds |
| 6 | **Rule 10 only** (a sealed area), round 1 | Nothing, so the request is unchanged | Every round 1 spawn move: embedding alone scores them 0.95, but none cured rule 10 |
| 7 | **No cover on A**, round 1, far | N-v2-1 "move the winning side's spawn 2.7 m" (gap 34 → 18) | X near B's spawn moves: they cured `x_nearer_winner`, a cause this map lacks. The rule-id filter alone picked them |
| 8 | **Paper round 2 as now**, rules 1, 2, 3, 5, 9 fail, fair | P-bx-2 "move X 12.5 m" (cured rule 5, though the play stayed far, on the other side) | P-v2-2 "move X 0.8 m": cured nothing (3, 9 → 3, 9), did not help |
| 9 | **In the eval**, any of the above on its own map | Nothing from its own `map_id` | The map's own fixes: embedding alone puts them first at 0.998–1.000 |

Two rows to check:
- **Row 8** shows a fix that cured a rule but left the play far. The [far-play rule](fix-rounds.md#a-play-far-from-fair-counts-as-two-misses-decided-2026-12-01-402) allows that (its row 3), and the "After:" line shows it.
- **Row 2** shows one X move where five exist. Showing the best of each kind leaves room for other kinds.

## Eval design (#510, #29's last criterion)

**Question:** on a map it has never seen, does a run with past fixes in the prompt need fewer Luna requests, less spend or fewer rounds?

**Why not plain leave-one-out:** the three recorded maps have three different problems:
- paper: rules 1, 2, 3, 5 and 9
- no cover on A: cover
- X near B: where X is

With each map's own fixes kept out, the lookup finds almost nothing (spike, `cases.py loo`). The eval would show no effect by construction.

**Seeding ($0):** replay the three recorded runs (the 2026-12-02 recordings) through the graph with memory **writes on and lookups off**, so every request stays as recorded. That gives 5 approved fixes:
- paper round 3 (shrink cover 1)
- no cover on A, rounds 3 and 4 (low covers, two walls)
- X near B, rounds 1 and 2 (spawn A, then X)

The store is then frozen: no writes during the eval, so no run sees another run's fixes.

**What this seed can show:** each seeded fix is one that Luna already found without help, and none met the goal in its own round (no cover reached gap 20.5 in round 3, X near B gap 10.2 in round 1). So fewer rounds are unlikely. The primary measures are Luna requests and spend per round, refusals, and whether call 1 already found a card. A stronger seed is possible for $0, bots only: re-apply the older fixes [fix runs](../evals/fix-runs.md) gives exactly, such as 4k's two low covers on the no-cover map (fair in round 3), on their maps, measure them with today's bots, and store those that help. #510 decides whether to add it.

**Eval maps:** variants made by code, so each is a new `map_id` with the same kind of problem:
- **No cover on B:** the no-cover map mirrored left to right, spawn letters swapped.
- **X near A:** the X-near-B map, done the same way.
- Paper mirrored is left out. Its run never meets the goal, and its only seeded fix (shrink cover 1) is one every paper recording already finds.

The bots confirm each variant's start numbers ($0). This is the easy case: the same problem on a new drawing. A redrawn variant (another size, the covers placed differently) is the harder follow-up if the easy case shows an effect.

**Arms and repeats:** memory off and memory on (the frozen seed store), 3 runs per map in each arm. Each run follows [fix runs](../evals/fix-runs.md): the best card approved, a round with no card skipped. Bots are seeded, so the spread comes from Luna. Re-records of one map already differ: X near B moved spawn B in one recording and spawn A in another.

**Recordings:** record mode replays any request it already holds, and the key is the request body. So:
- **Each repeat gets its own recordings folder.** In one shared folder, repeats 2 and 3 would replay repeat 1 for $0.
- **Both arms of a repeat share that folder, memory off first.** Until the first request with a memory block, the two arms send the same requests, so the memory-on arm replays them. The arms differ only from the first lookup with a hit.

Every run is recorded, so the eval replays later for $0.

**Measures, per run:**
- Luna requests, spend and seconds, per round and in total
- refusals, and whether call 1 found a card (so no call 2)
- whether call 1 proposed a kind of fix that was shown (checked in code)
- rounds until the goal is met (5 if never), misses at the end, and the change cost of the approved fixes

All runs are reported, not just means. Three runs per arm can show a large effect but not a small one.

**Cost:** Luna spend per run from the 2026-12-02 re-record: no cover $0.022 (rounds 1–2 $0.010), X near B $0.012, paper $0.033 (rounds 1–2 $0.012). The memory block adds under $0.002 a run.
- **X near A:** hits from round 1 on, so both arms pay in full: 3 × 2 × $0.012 ≈ $0.075.
- **No cover on B:** no seeded fix matches rounds 1–2, so the memory-on arm replays them: 3 × ($0.022 + $0.012) ≈ $0.10.

| Scope | Runs | Luna |
|---|---|---|
| Two planted variants (recommended) | 12 | about **$0.18** |
| Plus paper mirrored | 18 | about **$0.35** |

Cap it at $0.25 (or $0.40 with paper) through the record script's cap. Runs with memory may be cheaper if they finish sooner. The user approves the cost before #510 runs.

## Eval run (#510)

Result: [fix memory eval](../evals/fix-memory.md). Changes to the design above:
- **The seed has 7 fixes, not 5.** After #505 and #511 the paper run reaches the goal, so it adds three; the seed replays paper 23, no cover on A 25 and X near B 18 requests.
- **Only the variant's own `map_id` is left out.** The originals are the seed, so leaving them out would show nothing by construction. The eval is the easy case.
- **Spend is capped across invocations:** what earlier invocations paid (from their recordings and an `unsaved_costs.jsonl` for billed answers that were not saved) counts against the $0.25.

## Re-record (#794)

After #556 the recordings no longer matched, so the eval was recorded again live ($0.1358, 195 requests, cap $0.25). Choices:
- **The old recordings were deleted first.** Their cost counts against the cap across invocations, and the old requests no longer match anyway (the seed has 6 fixes now, and rule 3 has a new sentence). One fresh set from one invocation keeps the cap meaning "what this record costs".
- **Every `run` logs to `docs/evals/results.jsonl`** (eval `fix-memory`, the old case names, one line each for rounds to goal, requests and refusals per run; `--no-log` for a check replay). A run is `live` if it sent any request, else `replay`; its `cost_usd` is what was billed, on its `rounds_to_goal` line or, for a run that stopped, on its one `stopped` line. The 2026-12-02 lines stay, marked `stale`.
- **Seed:** 6 fixes (paper rounds 1 to 3, no cover on A round 3, X near B rounds 1 and 2); the bots' start numbers moved a little with the new rules.
- **The overview row is a comparison, not a bar:** a gap in requests or rounds is "clear" only if it is over twice its standard error (Welch, per-run values); the verdict is "no clear effect", "clear effect" or "stale", never pass or fail. The row is the newest set of runs (one run id), not the newest day; if that set has no finished run, the row falls back to the one before it and says so.

## Decisions

Confirmed by the user, 2026-12-02:
1. **bge-m3 stays, as the last tie-break.** Code filters and ranks first. Without the fetched model, memory is off rather than falling back to Chroma's own embedding.
2. **Eval scope:** the two planted variants, about $0.18 (cap $0.25). The paper map is out.

Defaults taken without a separate question (the user can change them):
3. **The same drawing in another run:** its earlier approved fixes are shown in the app, never in the eval.
4. **Memory is on by default** once the model is fetched. Tests and recorded runs run with it off or with an empty store.
