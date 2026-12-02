"""Fetch the ONNX files of bge-m3 (2.3 GB) once, for the fix memory.

cd backend && uv run python -m scripts.fetch_bge_m3
"""

from huggingface_hub import snapshot_download

from app.memory.embedder import PATTERNS, REPO


def main() -> None:
    print(f"fetched to {snapshot_download(REPO, allow_patterns=PATTERNS)}")


if __name__ == "__main__":
    main()
