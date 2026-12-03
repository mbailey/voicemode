"""Whisper on native Windows: prebuilt install, start/stop, autostart.

Platform-independent: Popen, HTTP, psutil lookups and the registry accessors
are all patched, so nothing here touches the network, the registry, or audio.
"""

import hashlib
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from voice_mode.utils.services import whisper_windows as ww
from voice_mode.utils.services import windows_service as ws

BLAS = "whisper-blas-bin-x64.zip"


def rel(tag, published, assets=(), draft=False):
    return {
        "tag_name": tag, "published_at": published, "draft": draft,
        "assets": [{"name": n, "browser_download_url": f"https://x/{tag}/{n}",
                    "digest": "sha256:" + "0" * 64} for n in assets],
    }


def make_zip(path: Path, files=None):
    files = files or {"Release/whisper-server.exe": b"MZ", "Release/whisper.dll": b"dll"}
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return path


class TestSelectRelease:
    def test_newest_with_zip_skips_empty_releases(self):
        releases = [
            rel("v1.9.6", "2026-11-25T00:00:00Z"),  # tagged release, no assets
            rel("b5907", "2026-11-20T00:00:00Z", [BLAS, "whisper-bin-x64.zip"]),
            rel("b5800", "2026-10-01T00:00:00Z", [BLAS]),
        ]
        tag, asset = ww.select_release(releases, [BLAS, "whisper-bin-x64.zip"])
        assert tag == "b5907" and asset["name"] == BLAS

    def test_order_independent_and_skips_drafts(self):
        releases = [
            rel("b1", "2026-01-01T00:00:00Z", [BLAS]),
            rel("b9", "2026-12-01T00:00:00Z", [BLAS], draft=True),
            rel("b5", "2026-06-01T00:00:00Z", [BLAS]),
        ]
        assert ww.select_release(releases, [BLAS])[0] == "b5"

    def test_falls_back_to_second_candidate(self):
        releases = [rel("b2", "2026-02-01T00:00:00Z", ["whisper-bin-x64.zip"])]
        assert ww.select_release(releases, [BLAS, "whisper-bin-x64.zip"])[1]["name"] == "whisper-bin-x64.zip"

    def test_pinned_tag(self):
        releases = [rel("b9", "2026-12-01T00:00:00Z", [BLAS]), rel("b5", "2026-06-01T00:00:00Z", [BLAS])]
        assert ww.select_release(releases, [BLAS], tag="b5")[0] == "b5"
        assert ww.select_release(releases, [BLAS], tag="nope") is None

    def test_none_when_nothing_matches(self):
        assert ww.select_release([rel("v1", "2026-01-01T00:00:00Z")], [BLAS]) is None


class TestDigest:
    def test_match_and_mismatch(self, tmp_path):
        f = tmp_path / "a.zip"
        f.write_bytes(b"hello")
        good = "sha256:" + hashlib.sha256(b"hello").hexdigest()
        assert ww.verify_sha256(f, good)
        assert ww.verify_sha256(f, good.upper().replace("SHA256", "sha256"))
        assert not ww.verify_sha256(f, "sha256:" + "0" * 64)
        assert not ww.verify_sha256(f, "md5:abc")  # unknown format fails closed

    def test_absent_digest_is_accepted(self, tmp_path):
        f = tmp_path / "a.zip"
        f.write_bytes(b"x")
        assert ww.verify_sha256(f, None)

    def _install(self, tmp_path, digest):
        releases = [rel("b5907", "2026-11-20T00:00:00Z", [BLAS])]
        releases[0]["assets"][0]["digest"] = digest

        def fake_download(url, dest):
            make_zip(dest)
            return True

        with patch.object(ww, "fetch_releases", return_value=releases), \
             patch.object(ww, "_download", side_effect=fake_download), \
             patch.object(ww, "asset_candidates", return_value=[BLAS]):
            return ww.install_prebuilt(tmp_path / "bin")

    def test_install_fails_closed_on_mismatch(self, tmp_path):
        result = self._install(tmp_path, "sha256:" + "0" * 64)
        assert not result["success"] and "Checksum mismatch" in result["error"]
        assert not (tmp_path / "bin" / ww.SERVER_EXE).exists()

    def test_install_ok_on_match(self, tmp_path):
        make_zip(tmp_path / "ref.zip")
        digest = "sha256:" + hashlib.sha256((tmp_path / "ref.zip").read_bytes()).hexdigest()
        # zip bytes differ per build (timestamps), so hash what _download writes
        releases = [rel("b5907", "2026-11-20T00:00:00Z", [BLAS])]
        releases[0]["assets"][0]["digest"] = digest

        def fake_download(url, dest):
            dest.write_bytes((tmp_path / "ref.zip").read_bytes())
            return True

        with patch.object(ww, "fetch_releases", return_value=releases), \
             patch.object(ww, "_download", side_effect=fake_download), \
             patch.object(ww, "asset_candidates", return_value=[BLAS]):
            result = ww.install_prebuilt(tmp_path / "bin")
        assert result["success"] and result["tag"] == "b5907" and result["verified"]
        assert ww.installed_release(tmp_path / "bin") == "b5907"


class TestExtract:
    def test_flattens_release_dir(self, tmp_path):
        z = make_zip(tmp_path / "r.zip")
        exe = ww.extract_release_zip(z, tmp_path / "bin")
        assert exe == (tmp_path / "bin" / "whisper-server.exe").resolve()
        assert (tmp_path / "bin" / "whisper.dll").read_bytes() == b"dll"
        assert not (tmp_path / "bin" / "Release").exists()

    def test_rejects_path_traversal(self, tmp_path):
        z = make_zip(tmp_path / "r.zip", {"Release/../../evil.txt": b"x", "Release/whisper-server.exe": b"MZ"})
        with pytest.raises(ValueError):
            ww.extract_release_zip(z, tmp_path / "bin")
        assert not (tmp_path / "evil.txt").exists()

    def test_missing_exe_is_an_error(self, tmp_path):
        z = make_zip(tmp_path / "r.zip", {"Release/readme.txt": b"x"})
        with pytest.raises(FileNotFoundError):
            ww.extract_release_zip(z, tmp_path / "bin")


class TestCommand:
    def test_build_server_command(self):
        cmd = ww.build_server_command("C:/w/whisper-server.exe", "C:/m/ggml-base.bin", 2022, threads=4, language="pt")
        assert cmd[:1] == ["C:/w/whisper-server.exe"]
        assert cmd[cmd.index("--host") + 1] == "127.0.0.1"
        assert cmd[cmd.index("--port") + 1] == "2022"
        assert cmd[cmd.index("--model") + 1] == "C:/m/ggml-base.bin"
        assert cmd[cmd.index("--inference-path") + 1] == "/v1/audio/transcriptions"
        assert cmd[cmd.index("--threads") + 1] == "4"
        assert cmd[cmd.index("--language") + 1] == "pt"
        assert "--convert" in cmd and "0.0.0.0" not in cmd

    def test_threads_from_env(self, monkeypatch):
        monkeypatch.setenv("VOICEMODE_WHISPER_THREADS", "6")
        cmd = ww.build_server_command("e", "m", 1, language="auto")
        assert cmd[cmd.index("--threads") + 1] == "6"

    def test_start_server_popen_detached(self, tmp_path, monkeypatch):
        monkeypatch.setattr(ww, "log_dir", lambda: tmp_path / "logs")
        proc = MagicMock(pid=4242)
        proc.poll.return_value = None
        calls = iter([None, object()])  # not listening, then listening
        with patch("voice_mode.utils.services.common.find_process_by_port", side_effect=lambda p: next(calls)), \
             patch("voice_mode.utils.services.whisper_helpers.find_whisper_server", return_value="C:/w/whisper-server.exe"), \
             patch("voice_mode.utils.services.whisper_helpers.find_whisper_model", return_value="C:/m/ggml-base.bin"), \
             patch.object(ww, "find_ffmpeg_dir", return_value="C:/ff"), \
             patch.object(ws.time, "sleep"), \
             patch.object(ws.subprocess, "Popen", return_value=proc) as popen:
            ok, msg = ww.start_server(timeout=5)
        assert ok and "4242" in msg
        args, kwargs = popen.call_args
        assert "--host" in args[0] and args[0][args[0].index("--host") + 1] == "127.0.0.1"
        flags = kwargs["creationflags"]
        assert flags & ww.CREATE_NO_WINDOW and flags & ww.CREATE_NEW_PROCESS_GROUP
        # DETACHED_PROCESS makes console grandchildren (venv launcher) open a visible window
        assert not flags & ww.DETACHED_PROCESS
        assert kwargs["env"]["PATH"].startswith("C:/ff")
        assert (tmp_path / "logs" / "whisper.err.log").exists()

    def test_start_is_noop_when_already_running(self):
        with patch("voice_mode.utils.services.common.find_process_by_port", return_value=object()), \
             patch.object(ws.subprocess, "Popen") as popen:
            ok, msg = ww.start_server()
        assert ok and "already running" in msg
        popen.assert_not_called()

    def test_start_reports_early_exit(self, tmp_path, monkeypatch):
        monkeypatch.setattr(ww, "log_dir", lambda: tmp_path)
        proc = MagicMock(pid=1, returncode=3)
        proc.poll.return_value = 3
        with patch("voice_mode.utils.services.common.find_process_by_port", return_value=None), \
             patch("voice_mode.utils.services.whisper_helpers.find_whisper_server", return_value="e"), \
             patch("voice_mode.utils.services.whisper_helpers.find_whisper_model", return_value="m"), \
             patch.object(ws.subprocess, "Popen", return_value=proc):
            ok, msg = ww.start_server()
        assert not ok and "code 3" in msg


class TestStop:
    def test_stop_terminates_process_on_port(self):
        proc = MagicMock(pid=99)
        with patch("voice_mode.utils.services.common.find_process_by_port", return_value=proc):
            msg = ww.stop_server()
        proc.terminate.assert_called_once()
        assert "99" in msg

    def test_stop_when_not_running(self):
        with patch("voice_mode.utils.services.common.find_process_by_port", return_value=None):
            assert "not running" in ww.stop_server()


class TestAutostart:
    def test_enable_writes_run_value(self):
        with patch.object(ww, "_set_run_value") as setv:
            command = ww.enable_autostart()
        name, value = setv.call_args[0]
        assert name == "VoiceMode Whisper" and value == command
        assert command.endswith("-m voice_mode.utils.services.whisper_windows")
        assert command.startswith('"')

    def test_prefers_pythonw(self, tmp_path, monkeypatch):
        (tmp_path / "python.exe").write_bytes(b"")
        (tmp_path / "pythonw.exe").write_bytes(b"")
        monkeypatch.setattr(ws.sys, "executable", str(tmp_path / "python.exe"))
        assert "pythonw.exe" in ww.autostart_command()

    def test_falls_back_to_python(self, tmp_path, monkeypatch):
        (tmp_path / "python.exe").write_bytes(b"")
        monkeypatch.setattr(ws.sys, "executable", str(tmp_path / "python.exe"))
        assert "pythonw.exe" not in ww.autostart_command()

    def test_disable_removes_run_value(self):
        with patch.object(ww, "_delete_run_value", return_value=True) as dele:
            assert ww.disable_autostart() is True
        dele.assert_called_once_with("VoiceMode Whisper")


class TestServiceWiring:
    @pytest.mark.asyncio
    async def test_enable_and_disable_on_windows(self):
        from voice_mode.tools import service as svc
        with patch.object(svc.platform, "system", return_value="Windows"), \
             patch("voice_mode.utils.services.whisper_helpers.find_whisper_server", return_value="e"), \
             patch.object(ww, "enable_autostart", return_value="CMD") as en, \
             patch.object(svc, "start_service", return_value="started"):
            out = await svc.enable_service("whisper")
        en.assert_called_once()
        assert "start at login" in out and "CMD" in out

        with patch.object(svc.platform, "system", return_value="Windows"), \
             patch.object(ww, "disable_autostart", return_value=True) as dis, \
             patch.object(svc, "stop_service", return_value="stopped"):
            out = await svc.disable_service("whisper")
        dis.assert_called_once()
        assert "removed" in out

    @pytest.mark.asyncio
    async def test_start_on_windows_uses_windows_starter(self):
        from voice_mode.tools import service as svc
        with patch.object(svc.platform, "system", return_value="Windows"), \
             patch.object(svc, "find_process_by_port", return_value=None), \
             patch.object(ww, "start_server", return_value=(True, "Whisper started (PID: 1)")):
            assert "started" in await svc.start_service("whisper")


class TestInstallNoOp:
    """A hand-unpacked bin/Release must not turn install into a silent no-op."""

    def _run(self, tmp_path, monkeypatch, force=False):
        import asyncio
        from voice_mode.tools.whisper import install as wi

        calls = []

        def fake_install_prebuilt(bin_dir, tag):
            calls.append(tag)
            return {"success": True, "tag": "b1", "asset": BLAS}

        monkeypatch.setattr(ww, "install_prebuilt", fake_install_prebuilt)
        result = asyncio.run(wi._install_whisper_windows(
            str(tmp_path), "base", True, force, "latest", True,
        ))
        return result, calls

    def test_manual_release_dir_still_installs(self, tmp_path, monkeypatch):
        (tmp_path / "bin" / "Release").mkdir(parents=True)
        (tmp_path / "bin" / "Release" / ww.SERVER_EXE).write_bytes(b"MZ")
        result, calls = self._run(tmp_path, monkeypatch)
        assert calls == [None]
        assert not result.get("already_installed")

    def test_own_layout_is_a_noop_without_force(self, tmp_path, monkeypatch):
        (tmp_path / "bin").mkdir()
        (tmp_path / "bin" / ww.SERVER_EXE).write_bytes(b"MZ")
        result, calls = self._run(tmp_path, monkeypatch)
        assert calls == []
        assert result["already_installed"] is True

    def test_force_reinstalls(self, tmp_path, monkeypatch):
        (tmp_path / "bin").mkdir()
        (tmp_path / "bin" / ww.SERVER_EXE).write_bytes(b"MZ")
        _, calls = self._run(tmp_path, monkeypatch, force=True)
        assert calls == [None]
