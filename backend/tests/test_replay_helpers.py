"""Test helpers stay in replay mode when used outside pytest."""

import socket

import pytest

from tests.replay import replay_settings, require_record_mode
from tests.test_read_stage import replayed_layout


def _fail(*args, **kw):
    pytest.fail("a helper reached the network")


@pytest.fixture
def no_network(monkeypatch):
    monkeypatch.setattr(socket.socket, "connect", _fail)
    monkeypatch.setattr(socket, "create_connection", _fail)


def test_replay_settings_ignore_a_live_environment(monkeypatch):
    monkeypatch.setenv("MODEL_MODE", "live")
    assert replay_settings().model_mode == "replay"


def test_replay_settings_refuse_another_mode():
    with pytest.raises(RuntimeError):
        replay_settings(model_mode="live")


def test_replayed_layout_replays_with_a_live_environment(monkeypatch, no_network):
    monkeypatch.setenv("MODEL_MODE", "live")
    markers = replayed_layout()["markers"]
    assert markers == {
        "spawn_a": pytest.approx([18.107, 25.947]),
        "spawn_b": pytest.approx([46.8, 18.8]),
        "objective": pytest.approx([44.267, 29.627]),
    }


def test_recording_scripts_refuse_without_record_mode(monkeypatch):
    monkeypatch.setenv("MODEL_MODE", "live")
    with pytest.raises(SystemExit):
        require_record_mode()
