"""#564: a cancelled converse stops its playback at once.

Fakes only: no audio device is opened.
"""

import asyncio
import threading
from unittest.mock import MagicMock

import numpy as np
import pytest

from voice_mode import core, streaming
from voice_mode.streaming import _write_without_blocking


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path, monkeypatch):
    home = tmp_path / "cancel_home"
    tmp = tmp_path / "cancel_tmp"
    home.mkdir()
    tmp.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("TMPDIR", str(tmp))


class _ScriptedStream:
    """A fake output stream whose ``write_available`` follows a script."""

    def __init__(self, available, on_read=None):
        self._available = list(available)
        self._on_read = on_read or (lambda: None)
        self.reads = []
        self.writes = []

    @property
    def write_available(self):
        self._on_read()
        n = self._available.pop(0) if self._available else 0
        self.reads.append(n)
        return n

    def write(self, samples):
        # The most recent read is what the helper was told was available.
        assert len(samples) <= self.reads[-1]
        self.writes.append(np.array(samples))


def test_writes_only_what_is_available_and_waits_when_full():
    ticks = {"n": 0}
    ticks_at_read = []
    stream = _ScriptedStream(
        [4, 0, 4, 4], on_read=lambda: ticks_at_read.append(ticks["n"])
    )
    samples = np.arange(10, dtype=np.int16)

    async def ticker():
        while True:
            ticks["n"] += 1
            await asyncio.sleep(0.001)

    async def main():
        tick = asyncio.create_task(ticker())
        await asyncio.sleep(0)
        await _write_without_blocking(stream, samples)
        tick.cancel()

    asyncio.run(asyncio.wait_for(main(), timeout=5.0))

    assert [len(w) for w in stream.writes] == [4, 4, 2]
    assert all(isinstance(w, np.ndarray) for w in stream.writes)
    np.testing.assert_array_equal(stream.writes[0], np.array([0, 1, 2, 3], dtype=np.int16))
    np.testing.assert_array_equal(stream.writes[1], np.array([4, 5, 6, 7], dtype=np.int16))
    np.testing.assert_array_equal(stream.writes[2], np.array([8, 9], dtype=np.int16))
    # The read after the 0 came after the helper awaited: the ticker ran.
    assert stream.reads == [4, 0, 4, 4]
    assert ticks_at_read[2] > ticks_at_read[1]


def test_full_stream_does_not_hold_the_loop_and_cancels_promptly():
    stream = _ScriptedStream([])  # write_available is always 0
    stream.write = MagicMock()
    counter = {"n": 0}

    async def ticker():
        while True:
            counter["n"] += 1
            await asyncio.sleep(0)

    async def main():
        tick = asyncio.create_task(ticker())
        task = asyncio.create_task(
            _write_without_blocking(stream, np.zeros(10, dtype=np.int16))
        )
        await asyncio.sleep(0.05)
        before = counter["n"]
        await asyncio.sleep(0.05)
        assert counter["n"] > before > 0
        assert not task.done()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, timeout=1.0)
        tick.cancel()

    asyncio.run(asyncio.wait_for(main(), timeout=5.0))
    stream.write.assert_not_called()


def test_stream_without_int_write_available_gets_one_whole_write():
    stream = MagicMock()
    samples = np.arange(10, dtype=np.int16)

    asyncio.run(_write_without_blocking(stream, samples))

    assert stream.write.call_count == 1
    (arg,), _ = stream.write.call_args
    np.testing.assert_array_equal(arg, samples)


def test_cancelled_wait_stops_the_player(monkeypatch):
    control = MagicMock()
    snap = MagicMock(is_stopped=False, is_skip_forward=False)
    control.snapshot.return_value = snap
    monkeypatch.setattr(
        "voice_mode.control_channel.get_control_state", lambda: control
    )
    player = MagicMock()
    player.playback_complete = threading.Event()  # never set

    async def main():
        task = asyncio.create_task(core._wait_for_player_with_control(player))
        await asyncio.sleep(0.1)
        assert not task.done()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, timeout=1.0)

    asyncio.run(asyncio.wait_for(main(), timeout=5.0))
    assert player.stop.call_count == 1
