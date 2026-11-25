"""Tests never call a model: every Settings() here replays recordings."""

import os

os.environ["MODEL_MODE"] = "replay"
