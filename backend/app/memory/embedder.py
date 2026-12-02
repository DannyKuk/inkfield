"""bge-m3 dense vectors through ONNX Runtime (no torch), loaded from the local model cache."""

from pathlib import Path
from typing import Protocol

REPO = "BAAI/bge-m3"
PATTERNS = ["onnx/*"]  # the only files fetched: the ONNX model, its weights and the tokenizer
MAX_TOKENS = 512
PAD_ID = 1


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...


class ModelMissing(Exception):
    """The bge-m3 files are not in the local cache."""


def cached_folder() -> Path:
    """The `onnx/` folder of the cached model; ModelMissing when it was never fetched."""
    from huggingface_hub import snapshot_download

    try:
        root = Path(snapshot_download(REPO, allow_patterns=PATTERNS, local_files_only=True))
    except Exception as error:  # the hub library raises its own error types for a missing cache
        raise ModelMissing(f"{REPO} is not fetched ({type(error).__name__})") from error
    folder = root / "onnx"
    if not (folder / "model.onnx").is_file() or not (folder / "tokenizer.json").is_file():
        raise ModelMissing(f"{REPO} is only partly fetched")
    return folder


class OnnxBgeM3:
    """CLS-pooled, normalised 1024-dim vectors."""

    def __init__(self, folder: Path | None = None) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        folder = folder or cached_folder()
        self._session = ort.InferenceSession(
            str(folder / "model.onnx"), providers=["CPUExecutionProvider"]
        )
        self._tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self._tokenizer.enable_truncation(max_length=MAX_TOKENS)

    def embed(self, texts: list[str]) -> list[list[float]]:
        import numpy as np

        encoded = self._tokenizer.encode_batch(texts)
        width = max(len(e.ids) for e in encoded)
        ids = np.array([e.ids + [PAD_ID] * (width - len(e.ids)) for e in encoded], dtype=np.int64)
        mask = np.array(
            [[1] * len(e.ids) + [0] * (width - len(e.ids)) for e in encoded], dtype=np.int64
        )
        out = self._session.run(None, {"input_ids": ids, "attention_mask": mask})[0]
        cls = out[:, 0] if out.ndim == 3 else out
        return (cls / np.linalg.norm(cls, axis=1, keepdims=True)).tolist()
