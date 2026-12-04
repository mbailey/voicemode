"""Installer for whisper.cpp (used by the CLI)."""

import os
import re
import sys
import platform
import subprocess
import shutil
import json
import logging
from pathlib import Path
from typing import Dict, Any, Optional, Tuple, Union
import asyncio
try:
    from importlib.resources import files
except ImportError:
    # Python < 3.9 fallback
    from importlib_resources import files

from voice_mode.config import SERVICE_AUTO_ENABLE, DEFAULT_WHISPER_MODEL
from voice_mode.utils.services.whisper_helpers import download_whisper_model
from voice_mode.utils.version_helpers import (
    get_git_tags, get_latest_stable_tag, get_current_version,
    checkout_version, is_version_installed
)
from voice_mode.utils.migration_helpers import auto_migrate_if_needed
from voice_mode.utils.gpu_detection import detect_gpu
from voice_mode.utils.coerce import coerce_bool
from voice_mode.utils.services.checkout_guard import (
    WHISPER_UPSTREAMS, check_own_checkout, git_env, rmtree_checkout
)

logger = logging.getLogger("voicemode")


# NVIDIA's own installers (the runfile, and the distro repos NVIDIA publishes)
# put the toolkit here and leave PATH alone, so `which nvcc` alone misses the
# most common install.
CUDA_DEFAULT_NVCC = "/usr/local/cuda/bin/nvcc"


def find_nvcc() -> Optional[str]:
    """Path to nvcc: on PATH, else NVIDIA's default /usr/local/cuda/bin."""
    found = shutil.which("nvcc")
    if found:
        return found
    if os.path.isfile(CUDA_DEFAULT_NVCC) and os.access(CUDA_DEFAULT_NVCC, os.X_OK):
        return CUDA_DEFAULT_NVCC
    return None


def _nvcc_max_gcc_major() -> Optional[int]:
    """Highest GCC major version the installed nvcc will accept, if knowable.

    CUDA records its ceiling in crt/host_config.h rather than exposing it via a
    flag, so read that instead of hardcoding a table that goes stale with every
    CUDA release.
    """
    nvcc = find_nvcc()
    if not nvcc:
        return None
    header = Path(nvcc).resolve().parent.parent / "include" / "crt" / "host_config.h"
    try:
        text = header.read_text(errors="ignore", encoding="utf-8")
    except OSError:
        return None
    match = re.search(r"gcc versions later than (\d+)", text)
    return int(match.group(1)) if match else None


def _gxx_major(compiler: str) -> Optional[int]:
    """Major version of a g++ binary, or None if it cannot be determined."""
    try:
        result = subprocess.run(
            [compiler, "-dumpversion"], capture_output=True, text=True, timeout=10
        )
    except (subprocess.SubprocessError, OSError):
        return None
    if result.returncode != 0:
        return None
    try:
        return int(result.stdout.strip().split(".")[0])
    except (ValueError, IndexError):
        return None


def cuda_host_compiler_override() -> Tuple[Optional[str], Optional[str]]:
    """Pick a C++ compiler that nvcc will accept for the CUDA build.

    Distributions routinely ship a GCC newer than the current CUDA release
    supports -- Fedora 44 defaults to GCC 16 while CUDA 13.3 stops at 15 -- and
    nvcc then aborts with "unsupported GNU version", so ``-DGGML_CUDA=ON`` fails
    at configure time on an otherwise correct setup.

    Returns ``(compiler, problem)``. ``compiler`` is a path to hand to CMake, or
    None when the default is already supported. ``problem`` is a warning for the
    case where the default is too new and nothing compatible is installed.
    """
    ceiling = _nvcc_max_gcc_major()
    if ceiling is None:
        return None, None

    default = shutil.which("g++") or shutil.which("c++")
    default_major = _gxx_major(default) if default else None
    if default_major is not None and default_major <= ceiling:
        return None, None

    # Fedora's compat packages install as g++-14, Homebrew's gcc@15 as g++-15,
    # Debian's as g++-13. Walk down from the ceiling so the newest usable
    # compiler wins.
    for major in range(ceiling, 7, -1):
        for name in (f"g++-{major}", f"g++{major}"):
            found = shutil.which(name)
            if found and _gxx_major(found) == major:
                return found, None

    return None, (
        f"The default C++ compiler is GCC {default_major}, but nvcc supports at "
        f"most GCC {ceiling}. Install a compatible compiler (e.g. "
        f"`brew install gcc@{ceiling}` or `sudo dnf install gcc{ceiling}-c++`) "
        f"and reinstall, or use --no-gpu to build CPU-only."
    )


def cuda_build_settings(build_env: Dict[str, str], nvcc: Optional[str]) -> list:
    """CMake flags for a CUDA build, adjusting ``build_env`` in place.

    - nvcc found only in /usr/local/cuda/bin goes on the build's PATH, so CMake
      and ggml use the nvcc that was probed.
    - A host compiler the user exported (CUDAHOSTCXX or NVCC_CCBIN) is kept as
      is. Otherwise one nvcc accepts is picked when the default GCC is too new.
    """
    flags = ["-DGGML_CUDA=ON"]
    if nvcc and not shutil.which("nvcc"):
        cuda_bin = os.path.dirname(nvcc)
        build_env["PATH"] = cuda_bin + os.pathsep + build_env.get("PATH", "")
        logger.info(f"Using nvcc from {cuda_bin} (not on PATH)")

    user_host_cxx = {
        k: build_env[k] for k in ("CUDAHOSTCXX", "NVCC_CCBIN") if build_env.get(k)
    }
    if user_host_cxx:
        logger.info(
            "Keeping the CUDA host compiler you exported: "
            + ", ".join(f"{k}={v}" for k, v in user_host_cxx.items())
        )
        return flags

    host_cxx, host_cxx_problem = cuda_host_compiler_override()
    if host_cxx:
        # CMake uses CMAKE_CUDA_HOST_COMPILER for its own compile tests;
        # NVCC_CCBIN covers nvcc invocations ggml makes outside CMake's
        # CUDA language support. Set both so they cannot disagree.
        logger.info(f"Using {host_cxx} as the CUDA host compiler")
        flags.append(f"-DCMAKE_CUDA_HOST_COMPILER={host_cxx}")
        build_env["CUDAHOSTCXX"] = host_cxx
        build_env["NVCC_CCBIN"] = host_cxx
    elif host_cxx_problem:
        logger.warning(host_cxx_problem)
        print(f"⚠️  {host_cxx_problem}")
    return flags


async def update_whisper_service_files(
    install_dir: str,
    voicemode_dir: str,
    auto_enable: Optional[bool] = None
) -> Dict[str, Any]:
    """Update the start script and service file (plist/systemd) for whisper.

    Updates them without reinstalling whisper itself: the start script goes to
    ``<install_dir>/bin``, and the service file comes from
    ``create_service_file("whisper")``, the same single source of truth kokoro
    and ``enable_service`` use.

    Returns:
        Dict with success status and details about what was updated
    """
    system = platform.system()
    result = {"success": False, "updated": False}
    
    # Create bin directory if it doesn't exist
    bin_dir = os.path.join(install_dir, "bin")
    os.makedirs(bin_dir, exist_ok=True)
    
    # Create/update start script
    logger.info("Updating whisper-server start script...")
    
    # Load template script
    template_content = None
    source_template = Path(__file__).parent.parent.parent.parent / "templates" / "scripts" / "start-whisper-server.sh"
    if source_template.exists():
        logger.info(f"Loading template from source: {source_template}")
        template_content = source_template.read_text(encoding="utf-8")
    else:
        try:
            template_resource = files("voice_mode.templates.scripts").joinpath("start-whisper-server.sh")
            template_content = template_resource.read_text(encoding="utf-8")
            logger.info("Loaded template from package resources")
        except Exception as e:
            logger.warning(f"Failed to load template script: {e}. Using fallback inline script.")
    
    # Use fallback inline script if template not found
    if template_content is None:
        template_content = f"""#!/bin/bash

# Whisper Service Startup Script
# This script is used by both macOS (launchd) and Linux (systemd) to start the whisper service
# It sources the voicemode.env file to get configuration, especially VOICEMODE_WHISPER_MODEL

# Determine whisper directory (script is in bin/, whisper root is parent)
SCRIPT_DIR="$(cd "$(dirname "${{BASH_SOURCE[0]}}")" && pwd)"
WHISPER_DIR="$(dirname "$SCRIPT_DIR")"

# Voicemode configuration directory
VOICEMODE_DIR="$HOME/.voicemode"
LOG_DIR="$VOICEMODE_DIR/logs/whisper"

# Create log directory if it doesn't exist
mkdir -p "$LOG_DIR"

# Log file for this script (separate from whisper server logs)
STARTUP_LOG="$LOG_DIR/startup.log"

# Source voicemode configuration if it exists
if [ -f "$VOICEMODE_DIR/voicemode.env" ]; then
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] Sourcing voicemode.env" >> "$STARTUP_LOG"
    source "$VOICEMODE_DIR/voicemode.env"
else
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] Warning: voicemode.env not found" >> "$STARTUP_LOG"
fi

# Model selection with environment variable support
MODEL_NAME="${{VOICEMODE_WHISPER_MODEL:-base}}"
MODEL_PATH="$WHISPER_DIR/models/ggml-$MODEL_NAME.bin"

echo "[$(date '+%Y-%m-%d %H:%M:%S')] Starting whisper-server with model: $MODEL_NAME" >> "$STARTUP_LOG"

# Check if model exists
if [ ! -f "$MODEL_PATH" ]; then
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] Error: Model $MODEL_NAME not found at $MODEL_PATH" >> "$STARTUP_LOG"
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] Available models:" >> "$STARTUP_LOG"
    ls -1 "$WHISPER_DIR/models/" 2>/dev/null | grep "^ggml-.*\\.bin$" >> "$STARTUP_LOG"
    
    # Try to find any available model as fallback
    FALLBACK_MODEL=$(ls -1 "$WHISPER_DIR/models/" 2>/dev/null | grep "^ggml-.*\\.bin$" | head -1)
    if [ -n "$FALLBACK_MODEL" ]; then
        MODEL_PATH="$WHISPER_DIR/models/$FALLBACK_MODEL"
        echo "[$(date '+%Y-%m-%d %H:%M:%S')] Using fallback model: $FALLBACK_MODEL" >> "$STARTUP_LOG"
    else
        echo "[$(date '+%Y-%m-%d %H:%M:%S')] Fatal: No whisper models found" >> "$STARTUP_LOG"
        exit 1
    fi
fi

# Port configuration (with environment variable support)
WHISPER_PORT="${{VOICEMODE_WHISPER_PORT:-2022}}"

# Determine server binary location
# Check new CMake build location first, then legacy location
if [ -f "$WHISPER_DIR/build/bin/whisper-server" ]; then
    SERVER_BIN="$WHISPER_DIR/build/bin/whisper-server"
elif [ -f "$WHISPER_DIR/server" ]; then
    SERVER_BIN="$WHISPER_DIR/server"
else
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] Error: whisper-server binary not found" >> "$STARTUP_LOG"
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] Checked: $WHISPER_DIR/build/bin/whisper-server" >> "$STARTUP_LOG"
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] Checked: $WHISPER_DIR/server" >> "$STARTUP_LOG"
    exit 1
fi

echo "[$(date '+%Y-%m-%d %H:%M:%S')] Using binary: $SERVER_BIN" >> "$STARTUP_LOG"
echo "[$(date '+%Y-%m-%d %H:%M:%S')] Model path: $MODEL_PATH" >> "$STARTUP_LOG"
echo "[$(date '+%Y-%m-%d %H:%M:%S')] Port: $WHISPER_PORT" >> "$STARTUP_LOG"

# Start whisper-server
# Using exec to replace this script process with whisper-server
cd "$WHISPER_DIR"
exec "$SERVER_BIN" \\
    --host 0.0.0.0 \\
    --port "$WHISPER_PORT" \\
    --model "$MODEL_PATH" \\
    --inference-path /v1/audio/transcriptions \\
    --threads 8
"""
    
    start_script_path = os.path.join(bin_dir, "start-whisper-server.sh")
    with open(start_script_path, 'w', encoding="utf-8") as f:
        f.write(template_content)
    os.chmod(start_script_path, 0o755)
    
    if system not in ("Darwin", "Linux"):
        result["error"] = f"Unsupported platform: {system}"
        return result

    # Service file: create_service_file() is the single source of truth, as for
    # kokoro. It points at ~/.voicemode/services/whisper/bin/start-whisper-server.sh.
    from voice_mode.tools.service import create_service_file, enable_service

    try:
        service_path, content = create_service_file("whisper")

        # Unload if already loaded (macOS only, ignore errors)
        if system == "Darwin":
            try:
                subprocess.run(["launchctl", "unload", str(service_path)], capture_output=True)
            except Exception:
                pass

        service_path.parent.mkdir(parents=True, exist_ok=True)
        service_path.write_text(content, encoding="utf-8")

        result["success"] = True
        result["updated"] = True
        result["start_script"] = start_script_path
        if system == "Darwin":
            result["plist_path"] = str(service_path)
        else:
            result["service_path"] = str(service_path)
            try:
                subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
            except subprocess.CalledProcessError as e:
                # Still a success: the file was written.
                logger.warning(f"Failed to reload systemd: {e}")

        if auto_enable is None:
            auto_enable = SERVICE_AUTO_ENABLE

        if auto_enable:
            logger.info("Auto-enabling whisper service...")
            enable_result = await enable_service("whisper")
            if "✅" in enable_result:
                result["enabled"] = True
            else:
                logger.warning(f"Auto-enable failed: {enable_result}")
                result["enabled"] = False

    except Exception as e:
        result["success"] = False
        result["error"] = str(e)

    return result


async def _install_whisper_windows(
    install_dir: Optional[str],
    model: str,
    no_model: bool,
    force_reinstall: bool,
    version: str,
    skip_core_ml: bool,
) -> Dict[str, Any]:
    """Windows install: prebuilt whisper-server.exe plus the model. No admin, no compiler.

    ``version`` pins a whisper.cpp release tag (e.g. ``b5907``); ``latest``
    picks the newest release that ships the Windows zip.
    """
    from voice_mode.utils.services import whisper_windows as ww

    base = Path(os.path.expanduser(install_dir)) if install_dir else ww.whisper_dir()
    bin_dir = base / "bin"
    exe = bin_dir / ww.SERVER_EXE

    result: Dict[str, Any] = {"success": True, "install_path": str(base)}
    # Only our own layout counts as installed. A zip unpacked by hand into
    # bin/Release is still found at start time (find_whisper_server), but it is
    # not a record of what this command installed, so it must not turn the
    # install into a silent no-op.
    if exe.exists() and not force_reinstall:
        result["already_installed"] = True
        result["version"] = ww.installed_release(bin_dir)
        result["message"] = "whisper-server already installed (use --force to reinstall)."
    else:
        pin = None if version in ("latest", "", None) else version
        installed = await asyncio.to_thread(ww.install_prebuilt, bin_dir, pin)
        if not installed["success"]:
            return installed
        result.update(version=installed["tag"], message=f"Installed whisper.cpp {installed['tag']} ({installed['asset']}).")

    if not no_model:
        download = await download_whisper_model(
            model=model, models_dir=base / "models", force_download=False,
            skip_core_ml=skip_core_ml,
        )
        if not download.get("success"):
            return {"success": False, "error": download.get("error", "Model download failed")}
        result["model_path"] = download["path"]

    if not ww.find_ffmpeg_dir():
        result["warnings"] = ["ffmpeg not found; whisper-server --convert needs it. "
                              "Install with: winget install Gyan.FFmpeg"]
    return result


async def install_whisper(
    install_dir: Optional[str] = None,
    model: str = DEFAULT_WHISPER_MODEL,
    no_model: Union[bool, str] = False,
    use_gpu: Optional[Union[bool, str]] = None,
    force_reinstall: Union[bool, str] = False,
    auto_enable: Optional[Union[bool, str]] = None,
    version: str = "latest",
    skip_core_ml: Union[bool, str] = False,
    skip_deps: Union[bool, str] = False
) -> Dict[str, Any]:
    """Install whisper.cpp (``voicemode service install whisper``).

    ``install_dir`` (default ~/.voicemode/services/whisper) is for the CLI's
    ``--install-dir``. Whatever it is, it is only deleted or git-reset when it
    is the top level of a whisper.cpp checkout (``check_own_checkout``).
    """
    # Callers may pass bools as strings, and "false" is truthy.
    no_model = bool(coerce_bool(no_model, default=False))
    use_gpu = coerce_bool(use_gpu)  # None (or unrecognised): auto-detect
    force_reinstall = bool(coerce_bool(force_reinstall, default=False))
    auto_enable = coerce_bool(auto_enable)
    skip_core_ml = bool(coerce_bool(skip_core_ml, default=False))
    skip_deps = bool(coerce_bool(skip_deps, default=False))

    try:
        # Check for and migrate old installations
        migration_msg = auto_migrate_if_needed("whisper")

        # NixOS cannot build whisper.cpp through the standard FHS path —
        # cmake/gcc/CUDA expect paths like /usr/local/cuda/ and /usr/include/
        # that don't exist on NixOS.  The VoiceMode flake.nix provides Nix-
        # native packages instead.
        if os.path.isfile("/etc/NIXOS"):
            return {
                "success": False,
                "error": "NixOS detected — the standard whisper installer cannot "
                         "build on NixOS because it expects FHS paths that don't exist.",
                "nixos_guidance": {
                    "cpu": "nix build github:mbailey/voicemode#whisper-cpp",
                    "cuda": "nix build github:mbailey/voicemode#whisper-cpp-cuda",
                    "wrapper": "nix build github:mbailey/voicemode#voice-mode-cuda",
                    "note": "The voice-mode-cuda wrapper puts whisper-server on PATH "
                            "so VoiceMode discovers it automatically. See flake.nix "
                            "for GPU architecture options (cudaArch)."
                }
            }

        # Windows has no compiler by default: use the prebuilt release binary.
        if platform.system() == "Windows":
            return await _install_whisper_windows(
                install_dir=install_dir, model=model, no_model=no_model,
                force_reinstall=force_reinstall, version=version,
                skip_core_ml=skip_core_ml,
            )

        # Check whisper build dependencies (unless skipped)
        if not skip_deps:
            from voice_mode.utils.dependencies.checker import (
                check_component_dependencies,
                install_missing_dependencies
            )

            results = check_component_dependencies('whisper')
            missing = [pkg for pkg, installed in results.items() if not installed]

            if missing:
                logger.info(f"Missing whisper build dependencies: {', '.join(missing)}")
                # Check if we're in an interactive terminal (not MCP context)
                is_interactive = sys.stdin.isatty() if hasattr(sys.stdin, 'isatty') else False
                success, output = install_missing_dependencies(missing, interactive=is_interactive)
                if not success:
                    return {
                        "success": False,
                        "error": "Required build dependencies not installed",
                        "missing_dependencies": missing
                    }
        else:
            logger.info("Skipping dependency checks (--skip-deps specified)")

        # Set default install directory under ~/.voicemode
        voicemode_dir = os.path.expanduser("~/.voicemode")
        os.makedirs(voicemode_dir, exist_ok=True)
        
        if install_dir is None:
            install_dir = os.path.join(voicemode_dir, "services", "whisper")
        else:
            install_dir = os.path.expanduser(install_dir)
        
        # Resolve version if "latest" is specified
        if version == "latest":
            tags = get_git_tags("https://github.com/ggerganov/whisper.cpp")
            if not tags:
                return {
                    "success": False,
                    "error": "Failed to fetch available versions"
                }
            version = get_latest_stable_tag(tags)
            if not version:
                return {
                    "success": False,
                    "error": "No stable versions found"
                }
            logger.info(f"Using latest stable version: {version}")
        
        # Check if already installed
        if os.path.exists(install_dir) and not force_reinstall:
            if os.path.exists(os.path.join(install_dir, "main")) or os.path.exists(os.path.join(install_dir, "build", "bin", "whisper-cli")):
                # Check if the requested version is already installed
                if is_version_installed(Path(install_dir), version):
                    current_version = get_current_version(Path(install_dir))
                    
                    # Always update service files even if whisper is already installed
                    logger.info("Whisper is already installed, updating service files...")
                    service_update_result = await update_whisper_service_files(
                        install_dir=install_dir,
                        voicemode_dir=voicemode_dir,
                        auto_enable=auto_enable
                    )
                    
                    # Check for model if not skipping
                    if not no_model:
                        model_path = os.path.join(install_dir, "models", f"ggml-{model}.bin")
                        if not os.path.exists(model_path):
                            logger.info(f"Downloading model {model}...")
                            download_result = await download_whisper_model(
                                model=model,
                                models_dir=os.path.join(install_dir, "models"),
                                force_download=False,
                                skip_core_ml=skip_core_ml
                            )
                            if download_result["success"]:
                                model_path = download_result["path"]
                                if download_result.get("core_ml_status", {}).get("success"):
                                    logger.info(f"✅ Core ML model downloaded for 2-3x faster performance!")
                    else:
                        model_path = None

                    # Build response message
                    message = f"whisper.cpp version {current_version} already installed."
                    if service_update_result.get("updated"):
                        message += " Service files updated."
                    if service_update_result.get("enabled"):
                        message += " Service auto-enabled."
                    
                    return {
                        "success": True,
                        "install_path": install_dir,
                        "model_path": model_path,
                        "already_installed": True,
                        "service_files_updated": service_update_result.get("updated", False),
                        "version": current_version,
                        "plist_path": service_update_result.get("plist_path"),
                        "service_path": service_update_result.get("service_path"),
                        "start_script": service_update_result.get("start_script"),
                        "message": message
                    }
        
        # Detect system
        system = platform.system()
        is_macos = system == "Darwin"
        is_linux = system == "Linux"
        
        if not is_macos and not is_linux:
            return {
                "success": False,
                "error": f"Unsupported operating system: {system}"
            }
        
        # Auto-detect GPU if not specified. Track whether this was a choice the
        # user made explicitly: an auto-detected GPU should degrade to a CPU
        # build when the CUDA toolkit is missing, but an explicit --use-gpu
        # should still be an error rather than silently ignored.
        gpu_auto_detected = use_gpu is None
        cpu_only_note = None  # set when an auto-detected GPU falls back to CPU
        nvcc = None
        if use_gpu is None:
            use_gpu, gpu_type = detect_gpu()
            logger.info(f"Auto-detected GPU: {gpu_type} (enabled: {use_gpu})")
        else:
            # User specified whether to use GPU
            if use_gpu:
                # Get the detected GPU type
                _, detected_type = detect_gpu()
                gpu_type = detected_type if detected_type != "cpu" else ("metal" if is_macos else "cuda")
            else:
                gpu_type = "cpu"
        
        logger.info(f"Installing whisper.cpp on {system} with {gpu_type} support")
        
        # Check prerequisites
        missing_deps = []
        
        if is_macos:
            # Check for Xcode Command Line Tools
            try:
                subprocess.run(["xcode-select", "-p"], capture_output=True, check=True)
            except:
                missing_deps.append("Xcode Command Line Tools (run: xcode-select --install)")
            
            # Check for Homebrew
            if not shutil.which("brew"):
                missing_deps.append("Homebrew (install from https://brew.sh)")
            
            # Check for cmake
            if not shutil.which("cmake"):
                # If homebrew is available, offer to install cmake automatically
                if shutil.which("brew"):
                    logger.info("cmake not found, attempting to install via homebrew...")
                    try:
                        subprocess.run(["brew", "install", "cmake"], check=True)
                        logger.info("Successfully installed cmake")
                    except subprocess.CalledProcessError:
                        missing_deps.append("cmake (failed to install, please run: brew install cmake)")
                else:
                    missing_deps.append("cmake (run: brew install cmake)")
        
        elif is_linux:
            from voice_mode.utils.dependencies.package_managers import is_ostree_system

            # Fedora Atomic (Silverblue, Bazzite, Bluefin) reports ID=fedora and
            # ships dnf, but `dnf install` cannot work there -- suggesting it
            # sends the user down a path that always fails.
            on_ostree = is_ostree_system()

            # Check for build essentials
            if not shutil.which("gcc") or not shutil.which("make"):
                if on_ostree:
                    missing_deps.append(
                        "gcc/make (run: brew install gcc make, "
                        "or sudo rpm-ostree install gcc make && systemctl reboot)"
                    )
                elif shutil.which("apt-get"):
                    missing_deps.append("build-essential (run: sudo apt-get install build-essential)")
                else:
                    missing_deps.append("gcc/make (install your distribution's build tools)")

            nvcc = find_nvcc() if use_gpu else None
            if use_gpu and not nvcc and gpu_auto_detected:
                # The GPU was auto-detected, not asked for. A missing CUDA
                # toolkit is not a reason to refuse to install -- whisper.cpp
                # builds and runs fine on CPU. Failing here strands anyone with
                # an NVIDIA card and no toolkit, and on Fedora Atomic the
                # toolkit cannot be installed at all.
                logger.warning(
                    "GPU detected but the CUDA toolkit (nvcc) is not installed -- "
                    "building CPU-only. Install the CUDA toolkit and reinstall with "
                    "--use-gpu for GPU acceleration."
                )
                print(
                    "⚠️  GPU detected but CUDA toolkit (nvcc) not found - building CPU-only.\n"
                    "   Reinstall with --use-gpu after installing the CUDA toolkit to enable it."
                )
                use_gpu = False
                gpu_type = "cpu"
                cpu_only_note = (
                    "Built CPU-only: a GPU was detected but the CUDA toolkit "
                    "(nvcc) was not found on PATH or in /usr/local/cuda/bin. "
                    "Install it and reinstall with --use-gpu for GPU acceleration."
                )

            if use_gpu and not nvcc:
                # Suggest distro-appropriate install command, or --no-gpu as alternative
                if on_ostree:
                    # Layering the toolkit is unreliable (rpm-ostree struggles
                    # with packages this large) and a container would leave the
                    # binary linked against libraries the host does not have.
                    # NVIDIA's runfile is the way in: /usr/local is a symlink to
                    # /var/usrlocal, so it is writable and survives image
                    # updates without layering anything.
                    cuda_install = (
                        "download NVIDIA's runfile from "
                        "https://developer.nvidia.com/cuda-downloads and install "
                        "the toolkit only -- /usr/local is a symlink to "
                        "/var/usrlocal, so it is writable and persists across "
                        "image updates: "
                        "sudo sh cuda_<version>_linux.run --silent --toolkit --override. "
                        "Then add /usr/local/cuda/bin to PATH. "
                        "Or use --no-gpu for CPU-only"
                    )
                    missing_deps.append(f"CUDA toolkit ({cuda_install})")
                else:
                    if shutil.which("apt-get"):
                        cuda_install = "sudo apt-get install nvidia-cuda-toolkit"
                    elif shutil.which("dnf"):
                        cuda_install = "sudo dnf install cuda-toolkit"
                    else:
                        cuda_install = "your distribution's CUDA toolkit package"
                    missing_deps.append(
                        f"CUDA toolkit (run: {cuda_install}, or use --no-gpu for CPU-only)"
                    )
        
        if missing_deps:
            return {
                "success": False,
                "error": "Missing dependencies",
                "missing": missing_deps,
                "message": "Please install missing dependencies and try again"
            }
        
        # Remove existing installation if force_reinstall -- only ever our own
        # whisper.cpp checkout, never just any directory we were handed.
        if force_reinstall and os.path.exists(install_dir):
            refusal = check_own_checkout(install_dir, WHISPER_UPSTREAMS)
            if refusal:
                return {"success": False, "error": refusal}
            logger.info(f"Removing existing installation at {install_dir}")
            rmtree_checkout(install_dir)
        
        # Clone whisper.cpp if not exists
        if not os.path.exists(install_dir):
            logger.info(f"Cloning whisper.cpp repository (version {version})...")
            subprocess.run([
                "git", "clone", "https://github.com/ggerganov/whisper.cpp.git", install_dir
            ], check=True)
            # Checkout the specific version
            if not checkout_version(Path(install_dir), version):
                if check_own_checkout(install_dir, WHISPER_UPSTREAMS) is None:
                    rmtree_checkout(install_dir)
                return {
                    "success": False,
                    "error": f"Failed to checkout version {version}"
                }
        else:
            logger.info(f"Using existing whisper.cpp directory, switching to version {version}...")
            # git walks up from cwd: in a subdirectory of another repo, reset
            # and clean would discard that repo's work. Only our own checkout.
            refusal = check_own_checkout(install_dir, WHISPER_UPSTREAMS)
            if refusal:
                return {"success": False, "error": refusal}
            # Clean any local changes and checkout the version
            subprocess.run(["git", "reset", "--hard"], cwd=install_dir, check=True, env=git_env())
            subprocess.run(["git", "clean", "-fd"], cwd=install_dir, check=True, env=git_env())
            if not checkout_version(Path(install_dir), version):
                return {
                    "success": False,
                    "error": f"Failed to checkout version {version}"
                }
        
        # Build whisper.cpp
        logger.info(f"Building whisper.cpp with {gpu_type} support...")
        original_dir = os.getcwd()
        os.chdir(install_dir)
        
        # Clean any previous build (only if Makefile exists)
        if os.path.exists("Makefile"):
            try:
                subprocess.run(["make", "clean"], check=True, 
                             capture_output=True, text=True)
            except subprocess.CalledProcessError:
                logger.warning("Make clean skipped (no previous build), continuing...")
        
        # Build with CMake for better control and Core ML support
        build_env = os.environ.copy()
        cmake_flags = []

        # Enable SDL2 for whisper-stream binary (real-time transcription)
        cmake_flags.append("-DWHISPER_SDL2=ON")

        # Enable GPU support based on platform
        if is_macos:
            # On macOS, always enable Metal
            cmake_flags.append("-DGGML_METAL=ON")
            # On Apple Silicon, also enable Core ML for better performance
            if platform.machine() == "arm64":
                cmake_flags.append("-DWHISPER_COREML=ON")
                cmake_flags.append("-DWHISPER_COREML_ALLOW_FALLBACK=ON")
                logger.info("Enabling Core ML support with fallback for Apple Silicon")
        elif is_linux and use_gpu:
            cmake_flags.extend(cuda_build_settings(build_env, nvcc))

        # Get number of CPU cores for parallel build
        cpu_count = os.cpu_count() or 4
        
        # Determine if we should show build output
        debug_mode = os.environ.get("VOICEMODE_DEBUG", "").lower() in ("true", "1", "yes")
        
        # Configure with CMake
        logger.info("Configuring whisper.cpp build...")
        logger.info(f"CMake flags: {cmake_flags}")
        cmake_cmd = ["cmake", "-B", "build"] + cmake_flags
        logger.info(f"CMake command: {' '.join(cmake_cmd)}")
        
        if debug_mode:
            subprocess.run(cmake_cmd, env=build_env, check=True)
        else:
            try:
                result = subprocess.run(cmake_cmd, env=build_env, 
                                      capture_output=True, text=True, check=True)
            except subprocess.CalledProcessError as e:
                logger.error(f"Configuration failed: {e}")
                if e.stderr:
                    logger.error(f"Configuration errors:\n{e.stderr}")
                raise
        
        # Build with CMake
        logger.info("Building whisper.cpp (this may take a few minutes)...")
        build_cmd = ["cmake", "--build", "build", "-j", str(cpu_count), "--config", "Release"]
        
        if debug_mode:
            subprocess.run(build_cmd, env=build_env, check=True)
        else:
            try:
                result = subprocess.run(build_cmd, env=build_env, 
                                      capture_output=True, text=True, check=True)
                logger.info("Build completed successfully")
            except subprocess.CalledProcessError as e:
                logger.error(f"Build failed: {e}")
                if e.stdout:
                    logger.error(f"Build output:\n{e.stdout}")
                if e.stderr:
                    logger.error(f"Build errors:\n{e.stderr}")
                raise
        
        # Note: whisper-server is now built as part of the main build target
        
        # Download model unless --no-model specified
        if not no_model:
            logger.info(f"Downloading default model: {model}")
            models_dir = os.path.join(install_dir, "models")

            download_result = await download_whisper_model(
                model=model,
                models_dir=models_dir,
                force_download=False,
                skip_core_ml=skip_core_ml
            )

            if not download_result["success"]:
                logger.warning(f"Failed to download model: {download_result.get('error', 'Unknown error')}")
                logger.info("You can download models later using 'voicemode whisper model install'")
                model_path = None
                model_error = download_result.get('error', 'Unknown error')
            else:
                model_path = download_result["path"]
                model_error = None
                if download_result.get("core_ml_status", {}).get("success"):
                    logger.info(f"✅ Core ML model downloaded for 2-3x faster performance!")
        else:
            logger.info("Skipping model download (--no-model specified)")
            model_path = None
            model_error = None
        
        # Test whisper with sample if available (only if we have a model)
        # With CMake build, binaries are in build/bin/
        main_path = os.path.join(install_dir, "build", "bin", "whisper-cli")
        sample_path = os.path.join(install_dir, "samples", "jfk.wav")
        if model_path and os.path.exists(sample_path) and os.path.exists(main_path):
            try:
                result = subprocess.run([
                    main_path, "-m", model_path, "-f", sample_path, "-np"
                ], capture_output=True, text=True, timeout=30)
                
                if result.returncode != 0:
                    logger.warning(f"Test run failed: {result.stderr}")
            except subprocess.TimeoutExpired:
                logger.warning("Test run timed out")
        
        # Restore original directory
        if 'original_dir' in locals():
            os.chdir(original_dir)
        
        # Update service files (includes creating start script)
        logger.info("Installing/updating service files...")
        service_update_result = await update_whisper_service_files(
            install_dir=install_dir,
            voicemode_dir=voicemode_dir,
            auto_enable=auto_enable
        )
        
        if not service_update_result.get("success"):
            logger.error(f"Failed to update service files: {service_update_result.get('error', 'Unknown error')}")
            return {
                "success": False,
                "error": f"Service file update failed: {service_update_result.get('error', 'Unknown error')}"
            }
        
        # Get the start script path from the result
        start_script_path = service_update_result.get("start_script")
        
        # Build return message based on results
        if system == "Darwin":
            current_version = get_current_version(Path(install_dir))
            enable_message = " Service auto-enabled." if service_update_result.get("enabled") else ""
            
            return {
                "success": True,
                "install_path": install_dir,
                "model_path": model_path,
                "model_error": model_error,
                "gpu_enabled": use_gpu,
                "gpu_type": gpu_type,
                "version": current_version,
                "performance_info": {
                    "system": system,
                    "gpu_acceleration": gpu_type,
                    "model": model,
                    "binary_path": main_path if 'main_path' in locals() else os.path.join(install_dir, "main"),
                    "server_port": 2022,
                    "server_url": "http://localhost:2022"
                },
                "launchagent": service_update_result.get("plist_path"),
                "start_script": start_script_path,
                "message": f"Successfully installed whisper.cpp {current_version} with {gpu_type} support and whisper-server on port 2022{enable_message}{' (' + migration_msg + ')' if migration_msg else ''}"
            }
        
        elif system == "Linux":
            current_version = get_current_version(Path(install_dir))
            enable_message = " Service auto-enabled." if service_update_result.get("enabled") else ""
            systemd_message = "Systemd service installed"
            
            return {
                "success": True,
                "install_path": install_dir,
                "model_path": model_path,
                "model_error": model_error,
                "gpu_enabled": use_gpu,
                "gpu_type": gpu_type,
                "version": current_version,
                "performance_info": {
                    "system": system,
                    "gpu_acceleration": gpu_type,
                    "model": model,
                    "binary_path": main_path if 'main_path' in locals() else os.path.join(install_dir, "main"),
                    "server_port": 2022,
                    "server_url": "http://localhost:2022"
                },
                "systemd_service": service_update_result.get("service_path"),
                "systemd_enabled": service_update_result.get("enabled", False),
                "start_script": start_script_path,
                "cpu_only_note": cpu_only_note,
                "message": f"Successfully installed whisper.cpp {current_version} with {gpu_type} support. {systemd_message}{enable_message}{' (' + migration_msg + ')' if migration_msg else ''}{' ' + cpu_only_note if cpu_only_note else ''}"
            }
        
        else:
            current_version = get_current_version(Path(install_dir))
            return {
                "success": True,
                "install_path": install_dir,
                "model_path": model_path,
                "model_error": model_error,
                "gpu_enabled": use_gpu,
                "gpu_type": gpu_type,
                "version": current_version,
                "performance_info": {
                    "system": system,
                    "gpu_acceleration": gpu_type,
                    "model": model,
                    "binary_path": main_path if 'main_path' in locals() else os.path.join(install_dir, "main")
                },
                "message": f"Successfully installed whisper.cpp {current_version} with {gpu_type} support{enable_message}{' (' + migration_msg + ')' if migration_msg else ''}"
            }
        
    except subprocess.CalledProcessError as e:
        if 'original_dir' in locals():
            os.chdir(original_dir)
        return {
            "success": False,
            "error": f"Command failed: {e.cmd}",
            # The build and configure steps run with text=True, so e.stderr is
            # already str -- .decode() raised AttributeError *inside* this
            # handler, which the sibling `except Exception` cannot catch, so the
            # real cmake failure was destroyed at the moment it mattered most.
            "stderr": (
                e.stderr.decode(errors="replace")
                if isinstance(e.stderr, bytes)
                else e.stderr
            ),
        }
    except Exception as e:
        if 'original_dir' in locals():
            os.chdir(original_dir)
        return {
            "success": False,
            "error": str(e)
        }