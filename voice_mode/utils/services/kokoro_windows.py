"""Kokoro on native Windows: CPU install without a compiler, start, stop, autostart.

Kokoro-FastAPI's own Windows script (``start-cpu.ps1``) re-runs ``uv pip
install`` on every start and binds 0.0.0.0, so it is not used. Instead the
installer builds the venv once and the server is launched straight from it,
detached, bound to 127.0.0.1 (see ``windows_service`` for the shared parts).

Why the install differs from the upstream docs: the project depends on
``misaki[en,ja,ko,zh]``, and the ``ja`` extra pulls ``pyopenjtalk``, which has
no Windows wheel and needs cmake plus a C++ compiler to build. An override
pins ``misaki[en]`` (same version) so that dependency never resolves.
Non-English voices still work: misaki phonemizes them through espeak-ng, which
is the one external prerequisite (``winget install --id eSpeak-NG.eSpeak-NG -e``).

Run as ``python -m voice_mode.utils.services.kokoro_windows`` to start the
server; that is what the Run value executes.
"""

import logging
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from voice_mode.utils.services import windows_service as ws

logger = logging.getLogger("voicemode")

MODULE = "voice_mode.utils.services.kokoro_windows"
RUN_VALUE_NAME = "VoiceMode Kokoro"
PYTHON_VERSION = "3.12"  # what the upstream pins work with; uv fetches it if absent
MODEL_FILE = Path("api") / "src" / "models" / "v1_0" / "kokoro-v1_0.pth"
ESPEAK_INSTALL_HINT = "winget install --id eSpeak-NG.eSpeak-NG -e"

# Generous: the server loads every voice pack before it listens (~20-50 s on a
# modest CPU, much more the first time Windows scans the files).
START_TIMEOUT = 120.0


def kokoro_dir() -> Path:
    base = os.environ.get("VOICEMODE_BASE_DIR") or "~/.voicemode"
    return Path(os.path.expanduser(base)) / "services" / "kokoro"


def log_dir() -> Path:
    return ws.service_log_dir("kokoro")


def venv_python(install_dir: Path) -> Path:
    return Path(install_dir) / ".venv" / "Scripts" / "python.exe"


def is_installed(install_dir: Path) -> bool:
    """A usable install: our venv exists and the model is on disk.

    Deliberately not "main.py exists" (the generic check): the app lives in
    ``api/src`` and an install made by hand has the same layout.
    """
    install_dir = Path(install_dir)
    return venv_python(install_dir).is_file() and (install_dir / MODEL_FILE).is_file()


def find_espeak_library() -> Optional[str]:
    """Path of ``libespeak-ng.dll``, which phonemizer loads for non-English text."""
    candidates = []
    configured = os.environ.get("PHONEMIZER_ESPEAK_LIBRARY")
    if configured:
        candidates.append(configured)
    for var in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
        root = os.environ.get(var)
        if root:
            candidates.append(os.path.join(root, "eSpeak NG", "libespeak-ng.dll"))
    candidates.append(r"C:\Program Files\eSpeak NG\libespeak-ng.dll")
    for path in candidates:
        if os.path.isfile(path):
            return path
    return None


# ---------------------------------------------------------------------- install

def misaki_override(pyproject_text: str) -> str:
    """The ``overrides.txt`` line: the project's misaki pin with only ``en``.

    Reads the version spec from the cloned pyproject so the override follows
    upstream bumps; falls back to unpinned ``misaki[en]``.
    """
    match = re.search(r"""["']misaki(?:\[[^\]]*\])?\s*([^"']*)["']""", pyproject_text)
    spec = match.group(1).strip() if match else ""
    return f"misaki[en]{spec}"


def _run(cmd: List[str], cwd: Path, env: Optional[Dict[str, str]] = None) -> Optional[str]:
    """Run ``cmd`` streaming its output; return an error message or None."""
    try:
        subprocess.run(cmd, cwd=str(cwd), env=env, check=True)
    except FileNotFoundError:
        return f"Command not found: {cmd[0]}"
    except subprocess.CalledProcessError as e:
        return f"Command failed (exit {e.returncode}): {' '.join(cmd)}"
    return None


def server_env(install_dir: Path) -> Dict[str, str]:
    """Environment the upstream ``start-cpu.ps1`` sets, plus the espeak path."""
    root = str(install_dir)
    env = os.environ.copy()
    env.pop("VIRTUAL_ENV", None)  # a leaked one would point tools at another env
    espeak = find_espeak_library()
    if espeak:
        env["PHONEMIZER_ESPEAK_LIBRARY"] = espeak
    env.update({
        "PYTHONUTF8": "1",
        "PROJECT_ROOT": root,
        "USE_GPU": "false",
        "USE_ONNX": "false",
        "PYTHONPATH": os.pathsep.join([root, str(install_dir / "api")]),
        "MODEL_DIR": "src/models",
        "VOICES_DIR": "src/voices/v1_0",
        "WEB_PLAYER_PATH": str(install_dir / "web"),
        # torch's CPU build loads the Intel Fortran runtime, which installs its
        # own console control handler: when the console of the shell that ran
        # `voicemode service start` closes, the server dies with
        # "forrtl: error (200): program aborting due to window-CLOSE event",
        # even though it was launched detached. This turns that handler off.
        "FOR_DISABLE_CONSOLE_CTRL_HANDLER": "1",
    })
    return env


def setup_runtime(install_dir: Path) -> Dict[str, Any]:
    """Create the venv, install the CPU dependencies and fetch the model.

    Runs on an already cloned checkout. Returns ``{"success": ...}``.
    """
    install_dir = Path(install_dir)
    if not find_espeak_library():
        return {"success": False,
                "error": "eSpeak NG is not installed (Kokoro needs it for phonemes). "
                         f"Run `{ESPEAK_INSTALL_HINT}` and try again."}
    if not shutil.which("uv"):
        return {"success": False,
                "error": "uv is required. Install it with `winget install --id astral-sh.uv -e`."}

    python = venv_python(install_dir)
    if not python.is_file():
        error = _run(["uv", "venv", "--python", PYTHON_VERSION], install_dir)
        if error:
            return {"success": False, "error": error}

    try:
        pyproject = (install_dir / "pyproject.toml").read_text(encoding="utf-8")
    except OSError as e:
        return {"success": False, "error": f"Cannot read pyproject.toml: {e}"}
    overrides = install_dir / "overrides.txt"
    overrides.write_text(misaki_override(pyproject) + "\n", encoding="utf-8")

    error = _run(["uv", "pip", "install", "--python", str(python),
                  "-e", ".[cpu]", "--override", "overrides.txt"], install_dir)
    if error:
        return {"success": False, "error": error}

    if not (install_dir / MODEL_FILE).is_file():
        error = _run([str(python), "docker/scripts/download_model.py",
                      "--output", "api/src/models/v1_0"], install_dir, server_env(install_dir))
        if error:
            return {"success": False, "error": error}
        if not (install_dir / MODEL_FILE).is_file():
            return {"success": False, "error": f"Model download finished but {MODEL_FILE} is missing"}
    return {"success": True}


# ------------------------------------------------------------------ start / stop

def build_server_command(install_dir: Path, port: int) -> List[str]:
    """uvicorn through the venv's python, so the detached process *is* the
    server (a ``uvicorn.exe`` launcher would sit in front of it). Binds
    127.0.0.1: nothing on a Windows desktop should expose an unauthenticated
    TTS endpoint to the LAN (and a loopback bind avoids the firewall prompt)."""
    return [str(venv_python(install_dir)), "-m", "uvicorn", "api.src.main:app",
            "--host", "127.0.0.1", "--port", str(port)]


def start_server(timeout: float = START_TIMEOUT) -> Tuple[bool, str]:
    """Start Kokoro detached and wait until it listens.

    Returns ``(ok, message)``. Safe to call when already running.
    """
    from voice_mode.config import KOKORO_PORT
    from voice_mode.utils.services.common import find_process_by_port

    if find_process_by_port(KOKORO_PORT):
        return True, f"Kokoro is already running on port {KOKORO_PORT}"
    install_dir = kokoro_dir()
    if not is_installed(install_dir):
        return False, "Kokoro is not installed. Run `voicemode service install kokoro` first."

    return ws.start_detached_and_wait(
        build_server_command(install_dir, KOKORO_PORT),
        label="Kokoro", port=KOKORO_PORT, cwd=str(install_dir),
        env=server_env(install_dir), logs=log_dir(), log_name="kokoro", timeout=timeout,
    )


def stop_server() -> str:
    """Terminate whichever process listens on the Kokoro port."""
    from voice_mode.config import KOKORO_PORT

    return ws.stop_listener(KOKORO_PORT, "Kokoro")


# ---------------------------------------------------------------------- autostart

_set_run_value = ws.set_run_value
_delete_run_value = ws.delete_run_value
_get_run_value = ws.get_run_value


def missing_install_message() -> Optional[str]:
    if not is_installed(kokoro_dir()):
        return "Kokoro is not installed. Run `voicemode service install kokoro` first."
    return None


def autostart_command() -> str:
    return ws.autostart_command(MODULE)


def enable_autostart() -> str:
    command = autostart_command()
    _set_run_value(RUN_VALUE_NAME, command)
    return command


def disable_autostart() -> bool:
    """Remove the Run value. False if there was none."""
    return _delete_run_value(RUN_VALUE_NAME)


def autostart_enabled() -> bool:
    return _get_run_value(RUN_VALUE_NAME) is not None


if __name__ == "__main__":
    ok, message = start_server()
    logger.info(message)
    sys.exit(0 if ok else 1)
