"""Kokoro on native Windows: install recipe, start/stop, autostart.

Platform-independent: git/uv (subprocess.run), Popen, psutil lookups and the
registry accessors are all patched, so nothing here runs a real tool, touches
~/.voicemode, the registry, the network or audio.
"""

import asyncio
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from voice_mode.utils.services import kokoro_windows as kw
from voice_mode.utils.services import windows_service as ws

PYPROJECT = '''
dependencies = [
    "fastapi==0.115.6",
    "misaki[en,ja,ko,zh]==0.9.4",
]
'''


def make_install(root: Path, venv=True, model=True) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    if venv:
        (root / ".venv" / "Scripts").mkdir(parents=True)
        (root / ".venv" / "Scripts" / "python.exe").write_bytes(b"")
    if model:
        (root / kw.MODEL_FILE).parent.mkdir(parents=True)
        (root / kw.MODEL_FILE).write_bytes(b"x")
    return root


class TestOverrides:
    def test_keeps_version_drops_extras(self):
        assert kw.misaki_override(PYPROJECT) == "misaki[en]==0.9.4"

    def test_follows_upstream_bump(self):
        assert kw.misaki_override('"misaki[en,ja]>=0.10,<0.11"') == "misaki[en]>=0.10,<0.11"

    def test_unpinned_or_missing(self):
        assert kw.misaki_override('"misaki[en,ja]"') == "misaki[en]"
        assert kw.misaki_override("nothing here") == "misaki[en]"


class TestSetupRuntime:
    def _patch(self, espeak="C:/e/libespeak-ng.dll", uv="uv"):
        return (patch.object(kw, "find_espeak_library", return_value=espeak),
                patch.object(kw.shutil, "which", return_value=uv))

    def test_command_sequence_and_overrides_file(self, tmp_path):
        root = make_install(tmp_path / "k", venv=False, model=False)
        calls = []

        def fake_run(cmd, cwd=None, env=None, check=None):
            calls.append((cmd, cwd, env))
            if "download_model.py" in " ".join(cmd):
                (root / kw.MODEL_FILE).parent.mkdir(parents=True)
                (root / kw.MODEL_FILE).write_bytes(b"x")

        p1, p2 = self._patch()
        with p1, p2, patch.object(kw.subprocess, "run", side_effect=fake_run):
            result = kw.setup_runtime(root)
        assert result["success"]
        cmds = [c[0] for c in calls]
        assert cmds[0] == ["uv", "venv", "--python", "3.12"]
        py = str(root / ".venv" / "Scripts" / "python.exe")
        assert cmds[1] == ["uv", "pip", "install", "--python", py,
                           "-e", ".[cpu]", "--override", "overrides.txt"]
        assert cmds[2][:2] == [py, "docker/scripts/download_model.py"]
        assert all(c[1] == str(root) for c in calls)
        assert (root / "overrides.txt").read_text(encoding="utf-8").strip() == "misaki[en]==0.9.4"
        env = calls[2][2]
        assert env["PYTHONPATH"] == f"{root};{root / 'api'}".replace(";", __import__("os").pathsep)

    def test_missing_espeak_fails_with_winget_hint(self, tmp_path):
        p1, p2 = self._patch(espeak=None)
        with p1, p2, patch.object(kw.subprocess, "run") as run:
            result = kw.setup_runtime(make_install(tmp_path / "k", venv=False, model=False))
        assert not result["success"]
        assert "winget install --id eSpeak-NG.eSpeak-NG -e" in result["error"]
        run.assert_not_called()

    def test_missing_uv_fails(self, tmp_path):
        p1, p2 = self._patch(uv=None)
        with p1, p2, patch.object(kw.subprocess, "run") as run:
            result = kw.setup_runtime(make_install(tmp_path / "k"))
        assert not result["success"] and "uv" in result["error"]
        run.assert_not_called()

    def test_existing_venv_and_model_are_reused(self, tmp_path):
        root = make_install(tmp_path / "k")
        p1, p2 = self._patch()
        with p1, p2, patch.object(kw.subprocess, "run") as run:
            assert kw.setup_runtime(root)["success"]
        cmds = [c.args[0] for c in run.call_args_list]
        assert len(cmds) == 1 and cmds[0][:3] == ["uv", "pip", "install"]

    def test_failed_step_is_reported(self, tmp_path):
        import subprocess
        p1, p2 = self._patch()
        with p1, p2, patch.object(kw.subprocess, "run",
                                  side_effect=subprocess.CalledProcessError(2, ["uv"])):
            result = kw.setup_runtime(make_install(tmp_path / "k"))
        assert not result["success"] and "exit 2" in result["error"]


class TestInstallEntryPoint:
    def _install(self, root, **kw_):
        from voice_mode.tools.kokoro import install as ki
        return asyncio.run(ki.install_kokoro(
            install_dir=str(root), skip_deps=True, auto_enable=False, **kw_))

    def test_existing_install_is_noop_without_force(self, tmp_path):
        root = make_install(tmp_path / "k")
        from voice_mode.tools.kokoro import install as ki
        with patch.object(ki.platform, "system", return_value="Windows"), \
             patch.object(ki.subprocess, "run") as run, \
             patch.object(ki, "get_git_tags") as tags, \
             patch.object(kw, "setup_runtime") as setup:
            result = self._install(root)
        assert result["success"] and result["already_installed"] is True
        run.assert_not_called()
        tags.assert_not_called()
        setup.assert_not_called()

    def test_cli_says_already_installed_not_success(self, tmp_path):
        from click.testing import CliRunner
        from voice_mode.cli import voice_mode_main_cli
        result = {"success": True, "already_installed": True, "install_path": "X",
                  "message": "Kokoro is already installed (use --force to reinstall)."}

        async def fake(**_):
            return result

        with patch("voice_mode.tools.kokoro.install.install_kokoro", fake):
            out = CliRunner().invoke(voice_mode_main_cli, ["service", "install", "kokoro"])
        assert "already installed" in out.output
        assert "installed successfully" not in out.output

    def test_force_goes_through_clone_and_setup(self, tmp_path):
        root = make_install(tmp_path / "k")
        from voice_mode.tools.kokoro import install as ki
        with patch.object(ki.platform, "system", return_value="Windows"), \
             patch.object(ki, "check_own_checkout", return_value=None), \
             patch.object(ki.shutil, "rmtree") as rmtree, \
             patch.object(ki.shutil, "which", return_value="x"), \
             patch.object(ki.subprocess, "run") as run, \
             patch.object(ki, "checkout_version", return_value=True), \
             patch.object(kw, "setup_runtime", return_value={"success": True}) as setup:
            # rmtree is patched, so the dir "survives"; the clone step is skipped
            result = self._install(root, force_reinstall=True, version="v1.0.0")
        assert result["success"] and not result.get("already_installed")
        rmtree.assert_called_once()
        setup.assert_called_once()

    def test_setup_error_is_returned(self, tmp_path):
        from voice_mode.tools.kokoro import install as ki
        root = tmp_path / "k"
        with patch.object(ki.platform, "system", return_value="Windows"), \
             patch.object(ki.shutil, "which", return_value="x"), \
             patch.object(ki.subprocess, "run") as run, \
             patch.object(ki, "checkout_version", return_value=True), \
             patch.object(kw, "setup_runtime", return_value={"success": False, "error": "no espeak"}):
            result = self._install(root, version="v1.0.0")
        assert result == {"success": False, "error": "no espeak"}
        assert run.call_args_list[0].args[0][:2] == ["git", "clone"]


class TestStart:
    def _start(self, tmp_path, monkeypatch, running=(None, object()), proc=None):
        root = make_install(tmp_path / "k")
        monkeypatch.setattr(kw, "kokoro_dir", lambda: root)
        monkeypatch.setattr(kw, "log_dir", lambda: tmp_path / "logs")
        monkeypatch.setattr(kw, "find_espeak_library", lambda: "C:/e/libespeak-ng.dll")
        proc = proc or MagicMock(pid=4242, **{"poll.return_value": None})
        calls = iter(running)
        with patch("voice_mode.utils.services.common.find_process_by_port",
                   side_effect=lambda p: next(calls)), \
             patch.object(ws.time, "sleep"), \
             patch.object(ws.subprocess, "Popen", return_value=proc) as popen:
            out = kw.start_server(timeout=5)
        return root, out, popen

    def test_popen_command_env_and_flags(self, tmp_path, monkeypatch):
        root, (ok, msg), popen = self._start(tmp_path, monkeypatch)
        assert ok and "4242" in msg
        args, kwargs = popen.call_args
        cmd = args[0]
        assert cmd[0] == str(root / ".venv" / "Scripts" / "python.exe")
        assert cmd[1:4] == ["-m", "uvicorn", "api.src.main:app"]
        assert cmd[cmd.index("--host") + 1] == "127.0.0.1"
        from voice_mode.config import KOKORO_PORT
        assert cmd[cmd.index("--port") + 1] == str(KOKORO_PORT)
        flags = kwargs["creationflags"]
        assert flags & ws.CREATE_NO_WINDOW and flags & ws.CREATE_NEW_PROCESS_GROUP
        # DETACHED_PROCESS makes console grandchildren (venv launcher) open a visible window
        assert not flags & ws.DETACHED_PROCESS
        assert kwargs["cwd"] == str(root)
        env = kwargs["env"]
        assert env["PHONEMIZER_ESPEAK_LIBRARY"] == "C:/e/libespeak-ng.dll"
        assert env["PYTHONUTF8"] == "1" and env["USE_GPU"] == "false" and env["USE_ONNX"] == "false"
        assert env["PROJECT_ROOT"] == str(root)
        assert env["MODEL_DIR"] == "src/models" and env["VOICES_DIR"] == "src/voices/v1_0"
        assert env["WEB_PLAYER_PATH"] == str(root / "web")
        assert str(root / "api") in env["PYTHONPATH"]
        # Without it the Fortran runtime kills the server when the launching
        # console closes (forrtl error 200), seen live on Windows 11.
        assert env["FOR_DISABLE_CONSOLE_CTRL_HANDLER"] == "1"
        assert (tmp_path / "logs" / "kokoro.err.log").exists()

    def test_noop_when_already_running(self, tmp_path, monkeypatch):
        _, (ok, msg), popen = self._start(tmp_path, monkeypatch, running=(object(),))
        assert ok and "already running" in msg
        popen.assert_not_called()

    def test_early_exit_reported(self, tmp_path, monkeypatch):
        proc = MagicMock(pid=1, returncode=3, **{"poll.return_value": 3})
        _, (ok, msg), _ = self._start(tmp_path, monkeypatch, running=(None, None), proc=proc)
        assert not ok and "code 3" in msg

    def test_not_installed(self, tmp_path, monkeypatch):
        monkeypatch.setattr(kw, "kokoro_dir", lambda: tmp_path / "nope")
        with patch("voice_mode.utils.services.common.find_process_by_port", return_value=None), \
             patch.object(ws.subprocess, "Popen") as popen:
            ok, msg = kw.start_server()
        assert not ok and "service install kokoro" in msg
        popen.assert_not_called()

    def test_long_default_timeout(self):
        assert kw.START_TIMEOUT >= 120


class TestStop:
    def test_terminates_process_on_port(self):
        proc = MagicMock(pid=99)
        with patch("voice_mode.utils.services.common.find_process_by_port", return_value=proc) as find:
            msg = kw.stop_server()
        from voice_mode.config import KOKORO_PORT
        find.assert_called_once_with(KOKORO_PORT)
        proc.terminate.assert_called_once()
        assert "99" in msg and msg.startswith("Kokoro")

    def test_not_running(self):
        with patch("voice_mode.utils.services.common.find_process_by_port", return_value=None):
            assert kw.stop_server() == "Kokoro is not running"


class TestAutostart:
    def test_enable_writes_run_value(self):
        with patch.object(kw, "_set_run_value") as setv:
            command = kw.enable_autostart()
        name, value = setv.call_args[0]
        assert name == "VoiceMode Kokoro" and value == command
        assert command.endswith("-m voice_mode.utils.services.kokoro_windows")

    def test_disable_removes_run_value(self):
        with patch.object(kw, "_delete_run_value", return_value=True) as dele:
            assert kw.disable_autostart() is True
        dele.assert_called_once_with("VoiceMode Kokoro")

    def test_enabled_reads_value(self):
        with patch.object(kw, "_get_run_value", return_value="cmd"):
            assert kw.autostart_enabled()
        with patch.object(kw, "_get_run_value", return_value=None):
            assert not kw.autostart_enabled()


class TestServiceWiring:
    @pytest.mark.asyncio
    async def test_start_stop_enable_disable_on_windows(self):
        from voice_mode.tools import service as svc
        with patch.object(svc.platform, "system", return_value="Windows"):
            with patch.object(svc, "find_process_by_port", return_value=None), \
                 patch.object(kw, "start_server", return_value=(True, "Kokoro started (PID: 1)")):
                assert "started" in await svc.start_service("kokoro")

            with patch.object(kw, "missing_install_message", return_value=None), \
                 patch.object(kw, "enable_autostart", return_value="CMD") as en, \
                 patch.object(svc, "start_service", return_value="started"):
                out = await svc.enable_service("kokoro")
            en.assert_called_once()
            assert "start at login" in out and "CMD" in out

            with patch.object(kw, "missing_install_message", return_value="Kokoro is not installed."), \
                 patch.object(kw, "enable_autostart") as en:
                assert "not installed" in await svc.enable_service("kokoro")
            en.assert_not_called()

            with patch.object(kw, "disable_autostart", return_value=True) as dis, \
                 patch.object(svc, "stop_service", return_value="stopped"):
                out = await svc.disable_service("kokoro")
            dis.assert_called_once()
            assert "removed" in out

    @pytest.mark.asyncio
    async def test_stop_by_port_on_windows(self):
        from voice_mode.tools import service as svc
        proc = MagicMock(pid=7)
        with patch.object(svc.platform, "system", return_value="Windows"), \
             patch.object(svc, "find_process_by_port", return_value=proc):
            out = await svc.stop_service("kokoro")
        proc.terminate.assert_called_once()
        assert "stopped" in out
