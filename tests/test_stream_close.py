"""Tests for the bounded stream close (#622, PortAudio #1174)."""

import sys
import threading
import time
from unittest.mock import MagicMock, patch

import numpy as np

sys.modules.setdefault('webrtcvad', MagicMock())

from voice_mode.stream_close import close_stream_bounded
from voice_mode.tools.converse import record_audio_with_silence_detection


class FakeStream:
    def __init__(self, abort=None, close=None):
        self.calls = []
        self._abort = abort
        self._close = close
        self.start = MagicMock()

    def abort(self):
        self.calls.append("abort")
        if self._abort:
            self._abort()

    def close(self):
        self.calls.append("close")
        if self._close:
            self._close()


def test_fast_close_returns_true_in_order():
    s = FakeStream()
    assert close_stream_bounded(s) is True
    assert s.calls == ["abort", "close"]


def test_blocked_abort_times_out():
    ev = threading.Event()
    s = FakeStream(abort=ev.wait)
    t0 = time.monotonic()
    try:
        assert close_stream_bounded(s, timeout=0.2) is False
        assert time.monotonic() - t0 < 1.0
    finally:
        ev.set()


def test_close_raising_is_swallowed():
    def boom():
        raise RuntimeError("x")
    s = FakeStream(close=boom)
    assert close_stream_bounded(s) is True
    assert s.calls == ["abort", "close"]


@patch('voice_mode.tools.converse.VAD_AVAILABLE', True)
def test_record_closes_stream_bounded():
    s = FakeStream()
    with patch('voice_mode.tools.converse.webrtcvad'), \
         patch('voice_mode.tools.converse.sd') as mock_sd, \
         patch('voice_mode.tools.converse.close_stream_bounded') as closer:
        mock_sd.InputStream.return_value = s
        stop = threading.Event()
        s.start.side_effect = stop.set  # end the loop right after start
        record_audio_with_silence_detection(1.0, stop_event=stop)
    s.start.assert_called_once()
    closer.assert_called_once_with(s)
