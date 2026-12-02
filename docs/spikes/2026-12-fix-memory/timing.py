"""Fix-memory experiment: ChromaDB + bge-m3 on Python 3.14; timings and a similarity check."""

import os
import shutil
import tempfile
import sys
import time

os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
os.environ.setdefault("HF_HUB_OFFLINE", "1")  # load from the cache only, no network at run time
sys.path.insert(0, os.path.dirname(__file__))

t0 = time.perf_counter()
import chromadb  # noqa: E402
from chromadb.config import Settings  # noqa: E402
from sentence_transformers import SentenceTransformer  # noqa: E402

t_import = time.perf_counter() - t0
import items as data  # noqa: E402

t1 = time.perf_counter()
model = SentenceTransformer("BAAI/bge-m3", device=sys.argv[1] if len(sys.argv) > 1 else "cpu")
t_load = time.perf_counter() - t1
print(f"python {sys.version.split()[0]}, chromadb {chromadb.__version__}")
print(f"import {t_import:.1f} s, model load {t_load:.1f} s, device {model.device}")

items = data.items()
# Pad to 50 with copies at other shares, so the store has ~50 entries.
extra = []
for i, it in enumerate(items[:12]):
    raw = next(r for r in data.RAW if r[0] == it["id"])
    share = raw[4] + (3 if raw[4] < 50 else -3)
    extra.append({**it, "id": it["id"] + "-pad", "text": data.problem_text(raw[2], raw[3], share, raw[1])})
store = items + extra
texts = [it["text"] for it in store]

def embed(batch):
    return model.encode(batch, normalize_embeddings=True).tolist()

t2 = time.perf_counter()
vecs = embed(texts)
t_embed_all = time.perf_counter() - t2
print(f"embed {len(texts)} texts in one batch: {t_embed_all:.2f} s, dim {len(vecs[0])}")

path = os.path.join(tempfile.gettempdir(), "fix-memory-spike-store")
shutil.rmtree(path, ignore_errors=True)
client = chromadb.PersistentClient(path=path, settings=Settings(anonymized_telemetry=False))
col = client.get_or_create_collection("fixes", metadata={"hnsw:space": "cosine"}, embedding_function=None)

def meta(it):
    m = {"round": it["round"], "map": it["map"], "helped": it["helped"]}
    for r in it["miss_ids"]:
        m[f"miss_{r}"] = True
    return m

t3 = time.perf_counter()
col.add(ids=[it["id"] for it in store], embeddings=vecs, documents=texts, metadatas=[meta(it) for it in store])
print(f"chroma add {len(store)}: {time.perf_counter() - t3:.3f} s")

# Per-lookup timing: embed one problem text + query, 20 times.
qtexts = [data.problem_text(r, m, s, mp) for _, mp, r, m, s, _ in data.CASES]
times_e, times_q = [], []
for k in range(21):
    q = qtexts[k % len(qtexts)]
    a = time.perf_counter(); v = embed([q])[0]; b = time.perf_counter()
    col.query(query_embeddings=[v], n_results=3, where={"round": 3})
    c = time.perf_counter()
    if k:
        times_e.append(b - a); times_q.append(c - b)
med = lambda xs: sorted(xs)[len(xs) // 2]
print(f"lookup: embed median {med(times_e) * 1000:.0f} ms (max {max(times_e) * 1000:.0f}), chroma query median {med(times_q) * 1000:.1f} ms")
print(f"store on disk: {sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(path) for f in fs) / 1e6:.1f} MB")

base = {it["id"]: it for it in store}

def show(res):
    out = []
    for i, d in zip(res["ids"][0], res["distances"][0]):
        it = base[i]
        out.append(f"{i} r{it['round']} sim {1 - d:.3f}{'' if it['helped'] else ' NOT-HELPED'}")
    return "; ".join(out) or "(none)"

print("\n=== cases ===")
for (name, mp, rnd, must, share, note), q in zip(data.CASES, qtexts):
    v = embed([q])[0]
    print(f"\n{name}\n  text: {q}")
    alone = col.query(query_embeddings=[v], n_results=3, where={"map": {"$ne": "__"}})
    print(f"  embedding only:      {show(alone)}")
    miss = sorted(set(must) | ({12} if abs(share - 50) > 5 else set()))
    ors = [{f"miss_{r}": True} for r in miss]
    where = {"$and": [{"round": rnd}, {"helped": True}, {"map": {"$ne": mp.removesuffix('_m')}},
                      ors[0] if len(ors) == 1 else {"$or": ors}]}
    try:
        filt = col.query(query_embeddings=[v], n_results=3, where=where)
        print(f"  filter + embedding:  {show(filt)}")
    except Exception as err:  # no match at all can raise on some versions
        print(f"  filter + embedding:  error {err}")
    allsim = col.query(query_embeddings=[v], n_results=len(store))
    sims = [1 - d for d in allsim["distances"][0]]
    print(f"  score spread over all {len(sims)}: max {max(sims):.3f}, median {sorted(sims)[len(sims)//2]:.3f}, min {min(sims):.3f}")
