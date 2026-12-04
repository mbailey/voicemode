"""scipy.signal preload in the MCP server entry point (Windows first-listen hang).

On Windows the first import of scipy.signal loads native extensions
(scipy.linalg._fblas, OpenBLAS), and that load blocks while the stdio
transport's reader thread has a read pending on the stdin pipe. When the
recorder did that import on the first listen, the listen hung until the MCP
client wrote to stdin. main() now imports it on Windows before the transport
starts; other platforms keep the lazy import.
"""

import builtins
from unittest.mock import MagicMock, patch

import pytest

SERVER_MODULE = "voice_mode.server"
IMPORT_EVENT = "import scipy.signal"
RUN_EVENT = "mcp.run"


def _run_main(monkeypatch, platform: str) -> list[str]:
    """Run server.main() with every side effect stubbed; return the event log."""
    import voice_mode.server as server

    events: list[str] = []
    real_import = builtins.__import__

    def recording_import(name, globals=None, locals=None, fromlist=(), level=0):
        in_server = globals is not None and globals.get("__name__") == SERVER_MODULE
        if in_server and (name == "scipy.signal" or (name == "scipy" and "signal" in (fromlist or ()))):
            events.append(IMPORT_EVENT)
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", recording_import)
    monkeypatch.setattr("sys.platform", platform)
    with patch("voice_mode.utils.ffmpeg_check.check_ffmpeg", return_value=(True, None)), \
         patch("voice_mode.utils.ffmpeg_check.check_ffprobe", return_value=(True, None)), \
         patch("voice_mode.config.setup_logging", return_value=MagicMock()), \
         patch("voice_mode.config.EVENT_LOG_ENABLED", False), \
         patch.object(server.mcp, "run", side_effect=lambda **_kw: events.append(RUN_EVENT)):
        server.main()
    return events


class TestServerScipyPreload:
    def test_windows_imports_scipy_signal_before_transport_starts(self, monkeypatch):
        events = _run_main(monkeypatch, "win32")

        assert events == [IMPORT_EVENT, RUN_EVENT], events

    @pytest.mark.parametrize("platform", ["linux", "darwin"])
    def test_other_platforms_keep_the_lazy_import(self, monkeypatch, platform):
        events = _run_main(monkeypatch, platform)

        assert events == [RUN_EVENT], events
