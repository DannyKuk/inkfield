"""bge-m3 through onnxruntime + tokenizers (both come with chromadb), no torch; agrees with ST?"""
import os
import sys
import time

import numpy as np

os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
from huggingface_hub import snapshot_download  # noqa: E402

t = time.perf_counter()
root = snapshot_download("BAAI/bge-m3", allow_patterns=["onnx/*"])
print(f"snapshot (download if missing) {time.perf_counter() - t:.1f} s -> {root}")
size = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(os.path.join(root, "onnx")) for f in fs)
print(f"onnx folder {size / 1e9:.2f} GB")

import onnxruntime as ort  # noqa: E402
from tokenizers import Tokenizer  # noqa: E402

t = time.perf_counter()
sess = ort.InferenceSession(os.path.join(root, "onnx", "model.onnx"), providers=["CPUExecutionProvider"])
tok = Tokenizer.from_file(os.path.join(root, "onnx", "tokenizer.json"))
print(f"onnx load {time.perf_counter() - t:.1f} s; inputs {[i.name for i in sess.get_inputs()]}; outputs {[o.name for o in sess.get_outputs()]}")


def embed(texts):
    enc = tok.encode_batch(texts)
    n = max(len(e.ids) for e in enc)
    ids = np.array([e.ids + [1] * (n - len(e.ids)) for e in enc], dtype=np.int64)
    mask = np.array([[1] * len(e.ids) + [0] * (n - len(e.ids)) for e in enc], dtype=np.int64)
    out = sess.run(None, {"input_ids": ids, "attention_mask": mask})
    cls = out[0][:, 0] if out[0].ndim == 3 else out[0]  # dense: CLS token, normalised
    return cls / np.linalg.norm(cls, axis=1, keepdims=True)


sys.path.insert(0, os.path.dirname(__file__))
import items as data  # noqa: E402

texts = [data.problem_text(r[2], r[3], r[4], r[1]) for r in data.RAW]
t = time.perf_counter()
V = embed(texts)
print(f"embed {len(texts)} in one batch {time.perf_counter() - t:.2f} s")
ts = []
for q in texts[:11]:
    a = time.perf_counter()
    embed([q])
    ts.append(time.perf_counter() - a)
print(f"one text median {sorted(ts[1:])[5] * 1000:.0f} ms")

os.environ["HF_HUB_OFFLINE"] = "1"
from sentence_transformers import SentenceTransformer  # noqa: E402

st = SentenceTransformer("BAAI/bge-m3", device="cpu").encode(texts, normalize_embeddings=True)
print(f"cosine ONNX vs sentence-transformers: min {min((V * st).sum(1)):.4f}")
