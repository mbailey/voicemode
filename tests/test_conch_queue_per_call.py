"""Two blocking calls from ONE session each keep their place in line (#594).

Claude Code backgrounds an MCP tool call that runs past 120 s, so an agent
whose ``converse`` is waiting for the conch can call ``converse`` again from
the same session. Before #594 the queue held one entry per session: the
second call's register was a no-op, and whichever call acquired first
deregistered the session, so the other call fell out of line and timed out
without ever being spoken.

Now each waiting converse call registers under its own ``waiter_id``. The
first half tests the queue and the holder lock directly; the second half runs
two real ``converse`` calls, as in the issue's trace, with a third session
queued behind them.

Home isolation: the autouse ``isolate_home_directory`` fixture (conftest.py)
re-pins ``Conch.LOCK_FILE``, and the queue derives its paths from it.
"""

import asyncio
import os

import pytest
from unittest.mock import patch

from voice_mode.conch import Conch
from voice_mode.conch_queue import ConchQueue


@pytest.fixture
def clean_conch():
    if Conch.LOCK_FILE.exists():
        Conch.LOCK_FILE.unlink()
    for e in ConchQueue.list():
        ConchQueue.deregister(e.session_id)
    ConchQueue.clear_grant()
    yield
    if Conch.LOCK_FILE.exists():
        Conch.LOCK_FILE.unlink()


def _waiters(session_id):
    """(waiter_id, seq) of each live entry for ``session_id``, in order."""
    return [(e.waiter_id, e.seq) for e in ConchQueue.list() if e.session_id == session_id]


# --------------------------------------------------------------------------- #
# The queue: an entry per call
# --------------------------------------------------------------------------- #

class TestQueueEntryPerCall:
    def test_two_calls_of_one_session_get_two_entries_in_order(self, clean_conch):
        ConchQueue.register("sess-s", waiter_id="call-a")
        ConchQueue.register("sess-s", waiter_id="call-b")
        got = _waiters("sess-s")
        assert [w for w, _ in got] == ["call-a", "call-b"], got
        assert got[0][1] < got[1][1], "the earlier call must keep the earlier seq"

    def test_reregistering_one_call_keeps_its_seq_and_refreshes(self, clean_conch):
        ConchQueue.register("sess-s", waiter_id="call-a", agent="one")
        first = _waiters("sess-s")
        ConchQueue.register("sess-s", waiter_id="call-a", agent="two")
        assert _waiters("sess-s") == first
        assert [e.agent for e in ConchQueue.list()] == ["two"], "the refresh must land"

    def test_position_counts_the_call_not_the_session(self, clean_conch):
        ConchQueue.register("sess-s", waiter_id="call-a")
        ConchQueue.register("sess-other")
        assert ConchQueue.register("sess-s", waiter_id="call-b") == 3

    def test_deregistering_one_call_keeps_the_other(self, clean_conch):
        ConchQueue.register("sess-s", waiter_id="call-a")
        ConchQueue.register("sess-s", waiter_id="call-b")
        ConchQueue.deregister("sess-s", waiter_id="call-b")
        assert [w for w, _ in _waiters("sess-s")] == ["call-a"]

    def test_deregister_without_waiter_id_still_removes_every_entry(self, clean_conch):
        ConchQueue.register("sess-s", waiter_id="call-a")
        ConchQueue.register("sess-s")
        ConchQueue.deregister("sess-s")
        assert _waiters("sess-s") == []

    def test_session_level_register_is_still_one_entry(self, clean_conch):
        ConchQueue.register("sess-s")
        ConchQueue.register("sess-s")
        assert len(_waiters("sess-s")) == 1


# --------------------------------------------------------------------------- #
# The holder lock: acquiring takes only the acquirer's own entry
# --------------------------------------------------------------------------- #

class TestAcquireLeavesTheOtherCall:
    def test_acquire_with_a_token_leaves_the_sessions_other_call(self, clean_conch):
        ConchQueue.register("sess-s", waiter_id="call-a")
        ConchQueue.register("sess-s", waiter_id="call-b")
        holder = Conch(agent_name="holder")
        assert holder.try_acquire()
        holder.release()  # grants sess-s (the head)
        assert ConchQueue.granted_to() == "sess-s"

        b = Conch(agent_name="b", session_id="sess-s")
        b.queue_waiter_id = "call-b"
        assert b.try_acquire()
        try:
            assert [w for w, _ in _waiters("sess-s")] == ["call-a"]
            assert ConchQueue.granted_to() is None, "the acquire consumes the grant"
        finally:
            b.release()
        assert ConchQueue.granted_to() == "sess-s", "the session's other call is next"

    def test_acquire_without_a_token_leaves_the_calls_entries(self, clean_conch):
        """A call that acquires on its first try never registered; it must
        not take a waiting call of its session out of line."""
        ConchQueue.register("sess-s", waiter_id="call-a")
        c = Conch(agent_name="c", session_id="sess-s")
        assert c.try_acquire()
        try:
            assert [w for w, _ in _waiters("sess-s")] == ["call-a"]
        finally:
            c.release()


# --------------------------------------------------------------------------- #
# converse: the issue's trace
# --------------------------------------------------------------------------- #

def _converse():
    from voice_mode.tools.converse import converse
    return getattr(converse, "fn", converse)


def _count(session_id):
    """Live entries for ``session_id``. Reads no field #594 added, so the
    converse tests below fail at master on behaviour, not on an attribute."""
    return sum(1 for e in ConchQueue.list() if e.session_id == session_id)


def _start(message, wait, session_id="sess-s"):
    return asyncio.create_task(_converse()(
        message=message,
        wait_for_response=False,
        wait_for_conch=wait,
        session_id=session_id,
    ))


class TestConverseTwoCallsOneSession:
    @pytest.mark.asyncio
    async def test_both_calls_speak_before_a_later_session(self, clean_conch, monkeypatch):
        """Calls A and B of session S wait behind a holder; session C queues
        after them. Both A and B must get the floor; neither times out."""
        monkeypatch.setattr("voice_mode.tools.converse.CONCH_CHECK_INTERVAL", 0.01)
        holder = Conch(agent_name="holder")
        assert holder.try_acquire()

        with patch(
            "voice_mode.tools.converse.text_to_speech_with_failover",
            return_value=(False, {}, {"provider": "test"}),
        ):
            a = _start("call A", 3)
            await asyncio.sleep(0.1)
            b = _start("call B", 3)
            await asyncio.sleep(0.1)
            places = _count("sess-s")
            ConchQueue.register("sess-c", agent="later", pid=os.getpid())

            holder.release()
            results = await asyncio.wait_for(asyncio.gather(a, b), timeout=10)

        for r in results:
            assert "Timed out" not in r, results
        assert places == 2, "each call must have had its own place"
        assert [e.session_id for e in ConchQueue.list()] == ["sess-c"]

    @pytest.mark.asyncio
    async def test_one_call_timing_out_leaves_the_other_in_line(self, clean_conch, monkeypatch):
        """Call A gives up; call B of the same session keeps its place ahead
        of session C and gets the floor when it frees."""
        monkeypatch.setattr("voice_mode.tools.converse.CONCH_CHECK_INTERVAL", 0.01)
        holder = Conch(agent_name="holder")
        assert holder.try_acquire()

        with patch(
            "voice_mode.tools.converse.text_to_speech_with_failover",
            return_value=(False, {}, {"provider": "test"}),
        ):
            a = _start("call A", 0.2)
            await asyncio.sleep(0.05)
            b = _start("call B", 3)
            await asyncio.sleep(0.05)
            ConchQueue.register("sess-c", agent="later", pid=os.getpid())

            result_a = await asyncio.wait_for(a, timeout=5)
            places_after_a = _count("sess-s")

            holder.release()
            result_b = await asyncio.wait_for(b, timeout=10)

        assert "Timed out" in result_a
        assert "Timed out" not in result_b, result_b
        assert places_after_a == 1, "B must still have been in line"
        assert [e.session_id for e in ConchQueue.list()] == ["sess-c"]
