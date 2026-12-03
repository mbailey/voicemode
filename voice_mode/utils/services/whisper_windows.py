"""Whisper on native Windows: install a prebuilt binary, start, stop, autostart.

whisper.cpp is built from source on macOS/Linux. That needs cmake and a C++
compiler, which a typical Windows machine does not have, so on Windows we
download the prebuilt binaries the whisper.cpp project publishes on GitHub.

Everything here runs without admin rights and without a compiler:

- The server is launched detached with no console window.
- "Start at login" is a per-user ``HKCU\\...\\Run`` value, not a scheduled task
  (``schtasks /SC ONLOGON`` needs admin).

Run as ``python -m voice_mode.utils.services.whisper_windows`` to start the
server; that is what the Run value executes, so login and ``service start`` share
one code path.
"""

import hashlib
import logging
import os
import platform
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("voicemode")

RELEASES_URL = "https://api.github.com/repos/ggml-org/whisper.cpp/releases"
SERVER_EXE = "whisper-server.exe"
RUN_VALUE_NAME = "VoiceMode Whisper"
RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RELEASE_INFO_FILE = "windows-release.json"

# Assets in preference order, per CPU architecture. The OpenBLAS build is first
# on x64 because it is the one verified to work; the plain CPU build is the
# fallback if a release only ships that. GPU/CUDA builds are out of scope.
_ASSETS_BY_MACHINE = {
    "AMD64": ["whisper-blas-bin-x64.zip", "whisper-bin-x64.zip"],
    "x86_64": ["whisper-blas-bin-x64.zip", "whisper-bin-x64.zip"],
    "ARM64": ["whisper-bin-win-cpu-arm64.zip"],
    "arm64": ["whisper-bin-win-cpu-arm64.zip"],
}

# Flags for CreateProcess: no console window, and not tied to the parent's
# console or Ctrl+C. Spelled out numerically because the subprocess constants
# only exist on Windows, and the command line is built (and tested) elsewhere.
CREATE_NEW_PROCESS_GROUP = 0x00000200
DETACHED_PROCESS = 0x00000008
CREATE_NO_WINDOW = 0x08000000
DETACH_FLAGS = CREATE_NO_WINDOW | DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP


def whisper_dir() -> Path:
    base = os.environ.get("VOICEMODE_BASE_DIR") or "~/.voicemode"
    return Path(os.path.expanduser(base)) / "services" / "whisper"


def server_exe_path() -> Path:
    """Where the installer puts the server. ``find_whisper_server`` also checks
    ``bin/Release`` so a hand-extracted release zip keeps working."""
    return whisper_dir() / "bin" / SERVER_EXE


def log_dir() -> Path:
    # Same place `service logs` reads on every platform.
    return Path.home() / ".voicemode" / "logs" / "whisper"


def asset_candidates(machine: Optional[str] = None) -> List[str]:
    return _ASSETS_BY_MACHINE.get(machine or platform.machine(), [])


# ---------------------------------------------------------------- release lookup

def fetch_releases() -> List[Dict[str, Any]]:
    """List recent GitHub releases (newest first). Patched in tests."""
    import httpx

    response = httpx.get(
        RELEASES_URL,
        params={"per_page": 50},
        headers={"Accept": "application/vnd.github+json"},
        timeout=30,
        follow_redirects=True,
    )
    response.raise_for_status()
    return response.json()


def select_release(
    releases: List[Dict[str, Any]],
    candidates: List[str],
    tag: Optional[str] = None,
) -> Optional[Tuple[str, Dict[str, Any]]]:
    """Pick ``(tag, asset)`` for the newest release that ships a usable zip.

    The latest *tagged* release of whisper.cpp has no binary assets; they are
    attached to the ``bNNNN`` build pre-releases, so the newest release is
    often unusable and must be skipped rather than treated as an error.
    ``tag`` pins an exact release. Asset preference follows ``candidates``.
    """
    ordered = sorted(
        (r for r in releases if not r.get("draft")),
        key=lambda r: r.get("published_at") or r.get("created_at") or "",
        reverse=True,
    )
    for release in ordered:
        if tag and release.get("tag_name") != tag:
            continue
        by_name = {a.get("name"): a for a in release.get("assets") or []}
        for name in candidates:
            if name in by_name:
                return release["tag_name"], by_name[name]
    return None


# --------------------------------------------------------------------- download

def verify_sha256(path: Path, digest: Optional[str]) -> bool:
    """Check ``path`` against a GitHub asset ``digest`` (``sha256:<hex>``).

    Fails closed on a mismatch or a digest in an unknown format. A missing
    digest (older releases) is not an error; the caller decides what to say.
    """
    if not digest:
        return True
    algo, _, expected = digest.partition(":")
    if algo.lower() != "sha256" or not expected:
        return False
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest().lower() == expected.strip().lower()


def extract_release_zip(zip_path: Path, bin_dir: Path) -> Path:
    """Extract the release zip flat into ``bin_dir`` and return the exe path.

    The zip nests everything under ``Release\\``; that level is dropped so the
    exe lands at a predictable ``bin/whisper-server.exe`` with its DLLs beside
    it. Entries that would escape ``bin_dir`` are refused.
    """
    bin_dir.mkdir(parents=True, exist_ok=True)
    root = bin_dir.resolve()
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            parts = [p for p in info.filename.replace("\\", "/").split("/") if p]
            if parts and parts[0].lower() == "release":
                parts = parts[1:]
            if not parts:
                continue
            target = (root.joinpath(*parts)).resolve()
            if root != target and root not in target.parents:
                raise ValueError(f"Unsafe path in zip: {info.filename}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
    exe = root / SERVER_EXE
    if not exe.is_file():
        raise FileNotFoundError(f"{SERVER_EXE} not found in {zip_path.name}")
    return exe


def _download(url: str, destination: Path) -> bool:
    """Download ``url`` to ``destination``. Patched in tests."""
    from voice_mode.utils.download import download_with_progress

    return download_with_progress(
        url, destination, description="Downloading whisper-server (prebuilt)"
    )


def install_prebuilt(bin_dir: Path, tag: Optional[str] = None) -> Dict[str, Any]:
    """Download, verify and extract the prebuilt server into ``bin_dir``."""
    import json
    import tempfile

    candidates = asset_candidates()
    if not candidates:
        return {"success": False,
                "error": f"No prebuilt whisper-server for architecture {platform.machine()}"}
    try:
        releases = fetch_releases()
    except Exception as e:
        return {"success": False, "error": f"Could not list whisper.cpp releases: {e}"}

    picked = select_release(releases, candidates, tag)
    if not picked:
        what = f"release {tag}" if tag else "a release"
        return {"success": False,
                "error": f"Could not find {what} with {' or '.join(candidates)}"}
    release_tag, asset = picked

    with tempfile.TemporaryDirectory(prefix="voicemode-whisper-") as tmp:
        zip_path = Path(tmp) / asset["name"]
        if not _download(asset["browser_download_url"], zip_path) or not zip_path.exists():
            return {"success": False, "error": f"Download failed: {asset['browser_download_url']}"}
        digest = asset.get("digest")
        if not verify_sha256(zip_path, digest):
            return {"success": False,
                    "error": f"Checksum mismatch for {asset['name']} (expected {digest}); not installing"}
        if not digest:
            logger.warning("Release publishes no digest for %s; skipping checksum", asset["name"])
        try:
            exe = extract_release_zip(zip_path, bin_dir)
        except PermissionError as e:
            return {"success": False,
                    "error": f"Cannot overwrite {e.filename or bin_dir}: is whisper-server running? "
                             "Run `voicemode service stop whisper` and retry."}
        except Exception as e:
            return {"success": False, "error": f"Extraction failed: {e}"}

    (bin_dir / RELEASE_INFO_FILE).write_text(json.dumps(
        {"tag": release_tag, "asset": asset["name"], "digest": digest}, indent=2))
    return {"success": True, "exe": str(exe), "tag": release_tag, "asset": asset["name"],
            "verified": bool(digest)}


def installed_release(bin_dir: Path) -> Optional[str]:
    import json
    try:
        return json.loads((bin_dir / RELEASE_INFO_FILE).read_text()).get("tag")
    except (OSError, ValueError):
        return None


# ------------------------------------------------------------------ start / stop

def find_ffmpeg_dir() -> Optional[str]:
    """Directory holding ffmpeg, which ``--convert`` shells out to.

    A process started at login may not see PATH entries that winget added to
    an interactive shell, and winget's ``Links`` dir is where it puts shims.
    """
    found = shutil.which("ffmpeg")
    if found:
        return str(Path(found).parent)
    local = os.environ.get("LOCALAPPDATA")
    if local:
        links = Path(local) / "Microsoft" / "WinGet" / "Links"
        if (links / "ffmpeg.exe").exists():
            return str(links)
    return None


def build_server_command(
    exe: str,
    model: str,
    port: int,
    threads: Optional[int] = None,
    language: Optional[str] = None,
) -> List[str]:
    """whisper-server command line. Binds 127.0.0.1: nothing on a Windows
    desktop should expose an unauthenticated transcription endpoint to the LAN
    (and a loopback bind avoids the firewall prompt)."""
    if threads is None:
        env_threads = os.environ.get("VOICEMODE_WHISPER_THREADS", "").strip()
        threads = int(env_threads) if env_threads.isdigit() and int(env_threads) > 0 \
            else (os.cpu_count() or 4)
    if language is None:
        from voice_mode.config import WHISPER_LANGUAGE
        language = WHISPER_LANGUAGE
    return [
        exe,
        "--host", "127.0.0.1",
        "--port", str(port),
        "--model", model,
        "--inference-path", "/v1/audio/transcriptions",
        "--threads", str(threads),
        "--language", language or "auto",
        "--convert",
    ]


def start_server(timeout: float = 60.0) -> Tuple[bool, str]:
    """Start whisper-server detached and wait until it listens.

    Returns ``(ok, message)``. Safe to call when already running.
    """
    from voice_mode.config import WHISPER_PORT
    from voice_mode.utils.services.common import find_process_by_port
    from voice_mode.utils.services.whisper_helpers import find_whisper_model, find_whisper_server

    if find_process_by_port(WHISPER_PORT):
        return True, f"Whisper is already running on port {WHISPER_PORT}"
    exe = find_whisper_server()
    if not exe:
        return False, "whisper-server not found. Run `voicemode service install whisper` first."
    model = find_whisper_model()
    if not model:
        return False, "No Whisper model found. Run `voicemode whisper model <name>` first."

    cmd = build_server_command(exe, model, WHISPER_PORT)
    env = os.environ.copy()
    ffmpeg_dir = find_ffmpeg_dir()
    if ffmpeg_dir:
        env["PATH"] = ffmpeg_dir + os.pathsep + env.get("PATH", "")

    logs = log_dir()
    logs.mkdir(parents=True, exist_ok=True)
    # A detached process has no console, so without redirection its output is
    # lost. `service logs` reads these two files.
    with open(logs / "whisper.out.log", "ab") as out, open(logs / "whisper.err.log", "ab") as err:
        process = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=err,
            cwd=str(Path(exe).parent),
            env=env,
            creationflags=DETACH_FLAGS,
            close_fds=True,
        )

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            return False, (f"Whisper exited with code {process.returncode}. "
                           f"See {logs / 'whisper.err.log'}")
        if find_process_by_port(WHISPER_PORT):
            return True, f"Whisper started (PID: {process.pid})"
        time.sleep(0.5)
    return False, f"Whisper process started but is not listening on port {WHISPER_PORT} yet"


def stop_server() -> str:
    """Terminate whichever process listens on the whisper port."""
    from voice_mode.config import WHISPER_PORT
    from voice_mode.utils.services.common import find_process_by_port
    import psutil

    proc = find_process_by_port(WHISPER_PORT)
    if not proc:
        return "Whisper is not running"
    pid = proc.pid
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except psutil.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)
    return f"Whisper stopped (was PID: {pid})"


# ---------------------------------------------------------------------- autostart

def _set_run_value(name: str, value: str) -> None:
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH) as key:
        winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)


def _delete_run_value(name: str) -> bool:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, name)
        return True
    except FileNotFoundError:
        return False


def _get_run_value(name: str) -> Optional[str]:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH) as key:
            return winreg.QueryValueEx(key, name)[0]
    except FileNotFoundError:
        return None


def autostart_command() -> str:
    """Command the Run key executes at login.

    ``pythonw.exe`` is the GUI-subsystem Python, so it never opens a console;
    whisper-server itself is then started with CREATE_NO_WINDOW. VBScript via
    wscript would also work but is deprecated in Windows 11 and may be absent,
    and a ``.cmd``/``.exe`` target flashes a console. Reusing this module means
    login and ``service start`` pick the same binary, model, language and ffmpeg.
    """
    python = Path(sys.executable)
    pythonw = python.with_name("pythonw.exe")
    interpreter = pythonw if pythonw.exists() else python
    return f'"{interpreter}" -m voice_mode.utils.services.whisper_windows'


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
