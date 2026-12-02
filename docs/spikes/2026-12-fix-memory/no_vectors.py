"""Code-only store: a constant 1-dim vector per record, so Chroma never embeds on its own."""
import os
import tempfile

os.environ["ANONYMIZED_TELEMETRY"] = "False"
import chromadb  # noqa: E402
from chromadb.config import Settings  # noqa: E402

client = chromadb.PersistentClient(path=tempfile.mkdtemp(), settings=Settings(anonymized_telemetry=False))
col = client.get_or_create_collection("fixes", embedding_function=None)
col.add(ids=["a", "b"], embeddings=[[1.0], [1.0]], documents=["p1", "p2"],
        metadatas=[{"round": 3, "helped": True}, {"round": 4, "helped": False}])
print("get with a filter:", col.get(where={"$and": [{"round": 3}, {"helped": True}]})["ids"])
