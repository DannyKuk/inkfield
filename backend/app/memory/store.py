"""The fix store: ChromaDB on disk, one record per approved fix, every vector made here."""

import json
import threading
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from app.memory.embedder import Embedder

COLLECTION = "approved_fixes"
Scalar = str | int | float | bool


def metadata_of(record: Mapping[str, Any]) -> dict[str, Scalar]:
    """The fields a lookup filters on, flat (Chroma keeps scalars only), and the whole record."""
    problem, fix, outcome = record["problem"], record["fix"], record["outcome"]
    meta: dict[str, Scalar] = {
        "run_id": record["run_id"],
        "map_id": record["map_id"],
        "pass": record["pass"],
        "round": record["round"],
        "stored_at": record["stored_at"],
        "map_w_m": record["map_size_m"][0],
        "map_d_m": record["map_size_m"][1],
        "action_kinds": "+".join(fix["kinds"]),
        "fix_text": fix["text"],
        "change_cost": fix["cost"],
        "band_before": problem["band"],
        "gap_before": problem["gap"],
        "misses_before": outcome["misses_before"],
        "misses_after": outcome["misses_after"],
        "gap_after": outcome["gap"],
        "helped": outcome["helped"],
        "goal_met": outcome["goal_met"],
        "record": json.dumps(record, sort_keys=True),
    }
    meta |= {f"cause_{tag}": True for tag in problem["tags"]}
    meta |= {f"fixed_{tag}": True for tag in outcome["fixed_tags"]}
    return meta


class FixStore:
    """`embedder` makes every vector: Chroma would embed a record that has none by itself."""

    def __init__(self, path: Path, embedder: Embedder) -> None:
        self.path, self.embedder = path, embedder
        self._collection: Any = None
        self._lock = threading.Lock()

    def _open(self) -> Any:
        with self._lock:
            if self._collection is None:
                import chromadb
                from chromadb.config import Settings

                self.path.mkdir(parents=True, exist_ok=True)
                client = chromadb.PersistentClient(
                    path=str(self.path), settings=Settings(anonymized_telemetry=False)
                )
                self._collection = client.get_or_create_collection(
                    COLLECTION, metadata={"hnsw:space": "cosine"}, embedding_function=None
                )
            return self._collection

    def upsert(self, record: Mapping[str, Any]) -> None:
        """Adds the record, or replaces the one with its id (a resumed run stores nothing twice)."""
        text = record["problem"]["text"]
        vector = self.embedder.embed([text])[0]
        self._open().upsert(
            ids=[record["id"]],
            embeddings=[vector],
            documents=[text],
            metadatas=[metadata_of(record)],
        )

    def get(self, record_id: str) -> dict[str, Any] | None:
        found = self._open().get(ids=[record_id], include=["metadatas"])
        return json.loads(found["metadatas"][0]["record"]) if found["ids"] else None

    def count(self) -> int:
        return self._open().count()
