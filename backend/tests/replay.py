"""Settings for test helpers used outside pytest: replay only, so none reaches a paid model."""

import os

from app.settings import Settings


def replay_settings(**kw) -> Settings:
    if kw.get("model_mode", "replay") != "replay":
        raise RuntimeError("test helpers read in replay mode only")
    keys = {"openrouter_api_key": "sk-test-FAKE-or", **kw}
    return Settings(_env_file=None, **{**keys, "model_mode": "replay"})


def require_record_mode() -> Settings:
    """For the recording scripts: paid calls need MODEL_MODE=record set on purpose."""
    if os.environ.get("MODEL_MODE") != "record":
        raise SystemExit("this script makes paid calls: run it with MODEL_MODE=record")
    return Settings()
