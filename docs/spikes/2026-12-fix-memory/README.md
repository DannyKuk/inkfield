# Fix memory spike (2026-12-02, #507)

Evidence for [the fix memory decision](../../decisions/fix-memory.md). Not part of the app; run in a scratch venv outside the backend's lockfile:

```sh
uv venv --python 3.14 /tmp/fm && uv pip install --python /tmp/fm/bin/python chromadb sentence-transformers
/tmp/fm/bin/python -I timing.py cpu   # install, load and lookup times; embedding alone vs a rule filter
/tmp/fm/bin/python -I onnx_check.py   # bge-m3 through onnxruntime, no torch; same vectors?
/tmp/fm/bin/python -I cases.py app    # the example cases (other runs of the same map allowed)
/tmp/fm/bin/python -I cases.py loo    # the same, with the query's own map kept out
```

- `items.py`: the 38 approved fixes of every recorded version in [`fix-runs.md`](../../evals/fix-runs.md), typed in by hand (problem before, action in role words, rules and share after), and the query cases. Map numbers (cover by side, walk to X) are approximate.
- The first run downloads bge-m3 from the Hugging Face Hub into `~/.cache/huggingface/hub`; later runs set `HF_HUB_OFFLINE=1`. Chroma telemetry is off.
- `no_vectors.py`: a store with a constant 1-dim vector per record works with no model. A record added without a vector made Chroma download all-MiniLM-L6-v2 (79 MB, `~/.cache/chroma`), even with `embedding_function=None`; that check is not kept, as it downloads.
- `cases.py loo` counts case C1's mirrored map as the no-cover map itself; in the eval a mirrored variant is a new map, so it finds the no-cover fixes as in `app`.
- Output of all four: [`results.txt`](results.txt).
