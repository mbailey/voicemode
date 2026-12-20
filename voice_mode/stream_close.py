"""Bounded close for PortAudio streams.

PortAudio 19.7 (bundled in the sounddevice 0.5.6 wheel) can deadlock in
``stream.stop()`` / ``FinishStoppingStream`` on macOS (PortAudio #1174, fixed
in 19.8).  Closing on a daemon thread with a timeout keeps the caller alive.
"""

import logging
import threading

logger = logging.getLogger("voicemode")


def close_stream_bounded(stream, timeout: float = 2.0) -> bool:
    """abort() then close() *stream* on a daemon thread, waiting up to *timeout*.

    Returns True if the thread finished (even if abort/close raised), False
    if it timed out.
    """

    def _close():
        try:
            stream.abort()
            stream.close()
        except Exception as e:
            logger.warning(f"Error closing audio stream: {e}")

    thread = threading.Thread(target=_close, name="stream-close", daemon=True)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        logger.warning(
            f"Audio stream close did not finish within {timeout}s "
            "(likely PortAudio #1174 deadlock); abandoning it"
        )
        return False
    return True
