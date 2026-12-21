"""#521: a hold by another session in this same process blocks."""

import json
from datetime import datetime, timedelta

import pytest

from voice_mode.conch import Conch


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(Conch, "LOCK_FILE", tmp_path / "conch")
    yield


def _hold(session):
    a = Conch(agent_name="a")
    assert a.try_acquire(session_id=session) is True
    a.release(hold=True)


def test_other_session_blocked_by_same_pid_hold():
    _hold("sess-a")
    assert Conch(agent_name="b").try_acquire(session_id="sess-b") is False


def test_same_session_reclaims_its_hold():
    _hold("sess-a")
    c = Conch(agent_name="a")
    assert c.try_acquire(session_id="sess-a") is True
    c.release()


def test_unknown_session_stays_ours():
    _hold("sess-a")
    c = Conch(agent_name="x")
    assert c.session_id is None
    assert c.try_acquire() is True
    c.release()


def test_expired_same_pid_hold_does_not_block():
    _hold("sess-a")
    data = json.loads(Conch.LOCK_FILE.read_text())
    data["expires"] = (datetime.now() - timedelta(seconds=60)).isoformat()
    Conch.LOCK_FILE.write_text(json.dumps(data))
    c = Conch(agent_name="b")
    assert c.try_acquire(session_id="sess-b") is True
    c.release()


def test_no_argument_keeps_same_pid_hold_ours():
    _hold("sess-a")
    assert Conch._held_by_other() is False
    assert Conch._held_by_other("sess-b") is True
