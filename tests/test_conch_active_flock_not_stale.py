"""An active conch whose stamp is old is not stale: the flock is the truth (#597).

``_check_and_clear_stale_lock`` used to unlink any active lock whose ``acquired``
stamp was older than ``CONCH_LOCK_EXPIRY``, without asking whether the kernel
lock was still held. A long answer can legitimately run past that window, so the
next caller unlinked a live holder's file, created a fresh one and locked it:
both callers then held "the" conch and one talked over the other.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest

from voice_mode.conch import Conch


@pytest.fixture
def clean_conch():
    """No conch file before or after the test."""
    lock_file = Conch.LOCK_FILE
    if lock_file.exists():
        lock_file.unlink()
    yield
    if lock_file.exists():
        lock_file.unlink()


def test_a_held_flock_is_not_cleared_however_old_its_stamp(clean_conch):
    holder = Conch(agent_name="holder")
    assert holder.try_acquire() is True
    try:
        # Age the stamp past every expiry window; the flock stays held.
        data = json.loads(Conch.LOCK_FILE.read_text())
        data["acquired"] = (datetime.now() - timedelta(seconds=3600)).isoformat()
        Conch.LOCK_FILE.write_text(json.dumps(data))

        contender = Conch(agent_name="contender")
        assert contender.try_acquire() is False, "a live call keeps the conch"
        assert Conch.LOCK_FILE.exists(), "the holder's file was not unlinked"
        assert json.loads(Conch.LOCK_FILE.read_text())["agent"] == "holder"
    finally:
        holder.release()


def test_an_unheld_stamp_is_still_cleared(clean_conch):
    """The stale-clearance path still works when nobody holds the flock."""
    Conch.LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    Conch.LOCK_FILE.write_text(json.dumps({
        "pid": 999999,
        "agent": "crashed",
        "acquired": "2000-01-01T00:00:00",
        "expires": None,
    }))
    fresh = Conch(agent_name="fresh")
    assert fresh.try_acquire() is True
    try:
        assert json.loads(Conch.LOCK_FILE.read_text())["agent"] == "fresh"
    finally:
        fresh.release()
