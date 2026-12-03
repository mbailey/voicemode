"""Helpers shared by the native-Windows service managers (Whisper, Kokoro).

Both services follow the same recipe, and none of it needs admin rights:

- launched detached with no console window, output redirected to log files;
- stopped by looking up whichever process listens on the service port;
- "start at login" is a per-user ``HKCU\\...\\Run`` value that runs
  ``pythonw -m <module>`` (``schtasks /SC ONLOGON`` needs admin).

Lookups such as ``find_process_by_port`` are imported inside the functions on
purpose: tests patch them at their home module.
"""

import logging
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger("voicemode")

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"

# Flags for CreateProcess: no console window, and not tied to the parent's
# console or Ctrl+C. Spelled out numerically because the subprocess constants
# only exist on Windows, and the command line is built (and tested) elsewhere.
CREATE_NEW_PROCESS_GROUP = 0x00000200
DETACHED_PROCESS = 0x00000008
CREATE_NO_WINDOW = 0x08000000
# No DETACHED_PROCESS: with it the child has no console at all, so a console
# program it starts allocates a fresh, VISIBLE console window -- a venv's
# python.exe is such a launcher (it re-executes the base interpreter), and the
# user closing that stray window killed Kokoro. CREATE_NO_WINDOW instead gives
# the child its own hidden console, which grandchildren inherit; the new process
# group keeps Ctrl+C in the launching shell from reaching the server.
DETACH_FLAGS = CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP


def service_log_dir(name: str) -> Path:
    # Same place `service logs` reads on every platform.
    return Path.home() / ".voicemode" / "logs" / name


def start_detached_and_wait(
    cmd: List[str],
    *,
    label: str,
    port: int,
    cwd: str,
    env: Dict[str, str],
    logs: Path,
    log_name: str,
    timeout: float,
) -> Tuple[bool, str]:
    """Launch ``cmd`` detached and wait until something listens on ``port``.

    stdout/stderr go to ``<logs>/<log_name>.out.log`` / ``.err.log``: a detached
    process has no console, so without redirection its output is lost, and
    ``service logs`` reads these two files.
    """
    from voice_mode.utils.services.common import find_process_by_port

    logs.mkdir(parents=True, exist_ok=True)
    err_path = logs / f"{log_name}.err.log"
    with open(logs / f"{log_name}.out.log", "ab") as out, open(err_path, "ab") as err:
        process = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=err,
            cwd=cwd,
            env=env,
            creationflags=DETACH_FLAGS,
            close_fds=True,
        )

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            return False, f"{label} exited with code {process.returncode}. See {err_path}"
        if find_process_by_port(port):
            return True, f"{label} started (PID: {process.pid})"
        time.sleep(0.5)
    return False, f"{label} process started but is not listening on port {port} yet"


def stop_listener(port: int, label: str) -> str:
    """Terminate whichever process listens on ``port``."""
    from voice_mode.utils.services.common import find_process_by_port
    import psutil

    proc = find_process_by_port(port)
    if not proc:
        return f"{label} is not running"
    pid = proc.pid
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except psutil.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)
    return f"{label} stopped (was PID: {pid})"


# ---------------------------------------------------------------------- autostart

def set_run_value(name: str, value: str) -> None:
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH) as key:
        winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)


def delete_run_value(name: str) -> bool:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, name)
        return True
    except FileNotFoundError:
        return False


def get_run_value(name: str) -> Optional[str]:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH) as key:
            return winreg.QueryValueEx(key, name)[0]
    except FileNotFoundError:
        return None


def autostart_command(module: str) -> str:
    """Command the Run key executes at login: ``pythonw -m <module>``.

    ``pythonw.exe`` is the GUI-subsystem Python, so it never opens a console;
    the server itself is then started with CREATE_NO_WINDOW. VBScript via
    wscript would also work but is deprecated in Windows 11 and may be absent,
    and a ``.cmd``/``.exe`` target flashes a console. Reusing the module means
    login and ``service start`` share one code path.
    """
    python = Path(sys.executable)
    pythonw = python.with_name("pythonw.exe")
    interpreter = pythonw if pythonw.exists() else python
    return f'"{interpreter}" -m {module}'
