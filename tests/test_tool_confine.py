"""Tool selection registers exactly the tools configured (VM-2725).

The earlier loader tests check ``tools_to_load`` or ``sys.modules``. Both
passed while extra tools were being registered, because registration happens
as a side effect of importing a module that holds ``@mcp.tool()``. These tests
measure what the server actually registers: ``mcp.list_tools()``.

Each environment runs in its own fresh interpreter, because the loader runs at
import of ``voice_mode.tools`` and decorators register on the process-wide
``mcp`` instance at first import.
"""

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "voice_mode" / "tools"

TOOL_ENV_KEYS = ("VOICEMODE_TOOLS", "VOICEMODE_TOOLS_ENABLED", "VOICEMODE_TOOLS_DISABLED")

LIST_TOOLS_SCRIPT = """
import asyncio, json
import voice_mode.server
import voice_mode.tools
from voice_mode.server import mcp
names = sorted(t.name for t in asyncio.run(mcp.list_tools()))
print("REGISTERED=" + json.dumps(names))
"""

# Opt-in tools: these load only when named in VOICEMODE_TOOLS_ENABLED.
OPT_IN_TOOLS = {
    "whisper_uninstall",
    "kokoro_uninstall",
    "whisper_model_install",
    "update_config",
    "config_reload",
    "list_config_keys",
    "show_config_files",
}

CONVERSE = {"converse", "pause_conversation"}

BLACKLIST_BASE = {
    "check_audio_dependencies",
    "check_audio_devices",
    "conch",
    "converse",
    "get_provider_details",
    "list_tts_voices",
    "pause_conversation",
    "refresh_provider_registry",
    "service",
    "voice_mode_info",
    "voice_registry",
    "voice_status",
}

STATISTICS = {
    "voice_statistics",
    "voice_statistics_export",
    "voice_statistics_recent",
    "voice_statistics_reset",
    "voice_statistics_summary",
}


def registered_tools(**env_vars: str) -> set[str]:
    """Return the tool names a fresh server registers under ``env_vars``."""
    env = {k: v for k, v in os.environ.items() if k not in TOOL_ENV_KEYS}
    env.update(env_vars)
    result = subprocess.run(
        [sys.executable, "-c", LIST_TOOLS_SCRIPT],
        capture_output=True,
        text=True,
        env=env,
        cwd=REPO_ROOT,
        timeout=120,
    )
    assert result.returncode == 0, f"subprocess failed:\n{result.stderr}"
    for line in result.stdout.splitlines():
        if line.startswith("REGISTERED="):
            return set(json.loads(line[len("REGISTERED="):]))
    raise AssertionError(f"no REGISTERED line in output:\n{result.stdout}\n{result.stderr}")


CASES = [
    pytest.param({}, {"converse", "pause_conversation", "service"}, id="default"),
    pytest.param(
        {"VOICEMODE_TOOLS_ENABLED": "whisper_install,kokoro_install,converse"},
        CONVERSE,
        id="enabled-installers-converse",
    ),
    pytest.param(
        {"VOICEMODE_TOOLS_ENABLED": "whisper_models,converse"},
        CONVERSE,
        id="enabled-whisper_models-converse",
    ),
    pytest.param(
        {"VOICEMODE_TOOLS_ENABLED": "whisper_list_models"},
        set(),
        id="enabled-whisper_list_models",
    ),
    pytest.param(
        {"VOICEMODE_TOOLS_ENABLED": "whisper_uninstall"},
        {"whisper_uninstall"},
        id="enabled-whisper_uninstall",
    ),
    pytest.param(
        {"VOICEMODE_TOOLS_ENABLED": "whisper_model_install"},
        {"whisper_model_install"},
        id="enabled-whisper_model_install",
    ),
    pytest.param(
        {"VOICEMODE_TOOLS_ENABLED": "configuration_management"},
        {"config_reload", "list_config_keys", "show_config_files", "update_config"},
        id="enabled-configuration_management",
    ),
    pytest.param(
        {"VOICEMODE_TOOLS": "whisper_models,converse"},
        CONVERSE,
        id="legacy-whisper_models-converse",
    ),
    pytest.param(
        {"VOICEMODE_TOOLS_DISABLED": "statistics"},
        BLACKLIST_BASE,
        id="disabled-statistics",
    ),
    pytest.param(
        {"VOICEMODE_TOOLS_DISABLED": "nonexistent_xyz"},
        BLACKLIST_BASE | STATISTICS,
        id="disabled-nonexistent",
    ),
    pytest.param(
        {"VOICEMODE_TOOLS_ENABLED": "converse", "VOICEMODE_TOOLS_DISABLED": "service"},
        CONVERSE,
        id="enabled-wins-over-disabled",
    ),
]


@pytest.mark.parametrize("env_vars,expected", CASES)
def test_registered_tools_match_configuration(env_vars, expected):
    """The server registers exactly the expected tools, no more, no fewer."""
    assert registered_tools(**env_vars) == expected


def test_blacklist_counts():
    """Blacklist sizes pin today's inventory: a new tool must be classified."""
    assert len(BLACKLIST_BASE) == 12
    assert len(BLACKLIST_BASE | STATISTICS) == 17
    assert not (BLACKLIST_BASE | STATISTICS) & OPT_IN_TOOLS


class TestNeverByDefaultSelection:
    """In-process checks of the pure selection step."""

    def setup_method(self):
        self._saved = {k: os.environ.pop(k) for k in TOOL_ENV_KEYS if k in os.environ}

    def teardown_method(self):
        for k in TOOL_ENV_KEYS:
            os.environ.pop(k, None)
        os.environ.update(self._saved)

    def test_never_by_default_names_exist(self):
        from voice_mode.tools import NEVER_BY_DEFAULT, get_all_available_tools

        assert NEVER_BY_DEFAULT == {
            "whisper_uninstall",
            "kokoro_uninstall",
            "whisper_model_install",
            "configuration_management",
            "whisper_model_remove",
            "mlx_audio_uninstall",
        }
        assert NEVER_BY_DEFAULT <= get_all_available_tools()

    @pytest.mark.parametrize("disabled", ["statistics", "nonexistent_xyz", "service,converse"])
    def test_blacklist_selection_is_disjoint_from_never_by_default(self, disabled):
        from voice_mode.tools import NEVER_BY_DEFAULT, determine_tools_to_load

        os.environ["VOICEMODE_TOOLS_DISABLED"] = disabled
        tools, mode = determine_tools_to_load()

        assert "blacklist mode" in mode
        assert tools.isdisjoint(NEVER_BY_DEFAULT)

    def test_whitelist_may_name_never_by_default(self):
        from voice_mode.tools import NEVER_BY_DEFAULT, determine_tools_to_load

        os.environ["VOICEMODE_TOOLS_ENABLED"] = ",".join(sorted(NEVER_BY_DEFAULT))
        tools, mode = determine_tools_to_load()

        assert "whitelist mode" in mode
        assert tools == NEVER_BY_DEFAULT

    def test_default_mode_unchanged(self):
        from voice_mode.tools import determine_tools_to_load

        tools, mode = determine_tools_to_load()

        assert "default mode" in mode
        assert tools == {"converse", "service"}


def _registers_tools(path: Path) -> bool:
    """True if the module at ``path`` holds an ``@mcp.tool`` decorator."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for dec in node.decorator_list:
                target = dec.func if isinstance(dec, ast.Call) else dec
                if (
                    isinstance(target, ast.Attribute)
                    and target.attr == "tool"
                    and isinstance(target.value, ast.Name)
                    and target.value.id == "mcp"
                ):
                    return True
    return False


def _imported_siblings(init_path: Path) -> set[str]:
    """Module stems in the same package that ``init_path`` imports."""
    package = init_path.parent.name
    full = f"voice_mode.tools.{package}"
    tree = ast.parse(init_path.read_text(encoding="utf-8"), filename=str(init_path))
    siblings = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if node.level == 1:
                # from .x import y  /  from . import x
                if mod:
                    siblings.add(mod.split(".")[0])
                else:
                    siblings.update(alias.name for alias in node.names)
            elif node.level == 0 and mod.startswith(full + "."):
                siblings.add(mod[len(full) + 1:].split(".")[0])
            elif node.level == 0 and mod == full:
                siblings.update(alias.name for alias in node.names)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith(full + "."):
                    siblings.add(alias.name[len(full) + 1:].split(".")[0])
    return siblings


def test_ast_helpers_detect_the_pattern(tmp_path):
    """The static guard below would catch a re-export of a decorated module."""
    pkg = tmp_path / "whisper"
    pkg.mkdir()
    (pkg / "uninstall.py").write_text("@mcp.tool()\nasync def whisper_uninstall():\n    pass\n", encoding="utf-8")
    (pkg / "__init__.py").write_text(
        "from voice_mode.tools.whisper.uninstall import whisper_uninstall\n"
        "from .other import thing\n", encoding="utf-8"
    )
    assert _registers_tools(pkg / "uninstall.py")
    assert _imported_siblings(pkg / "__init__.py") == {"uninstall", "other"}


@pytest.mark.parametrize(
    "init_path",
    sorted(TOOLS_DIR.glob("*/__init__.py")),
    ids=lambda p: p.parent.name,
)
def test_package_init_imports_no_tool_module(init_path):
    """A tools subpackage __init__ must not import a sibling that registers tools.

    Importing any submodule runs the package __init__ first, so a re-export
    there registers the sibling's tools whenever any one file is selected.
    """
    offenders = sorted(
        stem
        for stem in _imported_siblings(init_path)
        if (init_path.parent / f"{stem}.py").exists()
        and _registers_tools(init_path.parent / f"{stem}.py")
    )
    assert not offenders, f"{init_path.relative_to(REPO_ROOT)} imports tool modules: {offenders}"
