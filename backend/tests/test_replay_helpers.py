"""Test helpers stay in replay mode when used outside pytest."""

import pytest

from tests.replay import replay_settings, require_record_mode
from tests.test_read_stage import replayed_layout


def _fail(*args, **kw):
    pytest.fail("a helper reached the network")


def test_replay_settings_ignore_a_live_environment(monkeypatch):
    monkeypatch.setenv("MODEL_MODE", "live")
    assert replay_settings().model_mode == "replay"


def test_replay_settings_refuse_another_mode():
    with pytest.raises(RuntimeError):
        replay_settings(model_mode="live")


def test_replayed_layout_replays_with_a_live_environment(monkeypatch):
    monkeypatch.setenv("MODEL_MODE", "live")
    monkeypatch.setattr("httpx.Client.send", _fail)
    assert replayed_layout()["outside"]


def test_recording_scripts_refuse_without_record_mode(monkeypatch):
    monkeypatch.setenv("MODEL_MODE", "live")
    with pytest.raises(SystemExit):
        require_record_mode()
