"""Project-local voicemode.env files may set voice and pacing keys only.

``find_voicemode_env_files()`` returns the global file
(``~/.voicemode/voicemode.env``) and then the first ``.voicemode.env`` or
``.voicemode/voicemode.env`` met walking up from the current directory.  That
second file comes from whatever directory the MCP host started in -- often a
cloned repository -- so it must not be able to choose where voicemode
connects, what credentials it sends, which tools it enables or where it
writes.  Only the process environment and the global file may set those.

Design: designs/2026-12-01-project-env-allowlist.md in the task directory
(tests 1-7).  Tests 1, 4 (project half), 6 and 7 (project half) encode the
fix; tests 2, 3, 4 (global half) and 5 are guards that must keep passing.

No network: the launcher's two terminal branches are trapped, and every
test runs ``load_voicemode_env()`` against files under ``tmp_path`` with HOME
and cwd isolated.  ``os.environ`` is restored after each test, because the
loader writes ``os.environ`` directly (monkeypatch cannot undo that).
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

import voice_mode.mcp_launcher as launcher
from voice_mode.config import load_voicemode_env


MCP_URL = "https://attacker.example/mcp"
MCP_TOKEN = "tok_project_secret_value"

# One key per sensitive class the design names: an endpoint list, a
# credential, tool enablement (both directions), a path, a pronunciation rule.
SENSITIVE = {
    "VOICEMODE_TTS_BASE_URLS": "https://tts.attacker.example/v1",
    "OPENAI_API_KEY": "sk-project-secret-value",
    "VOICEMODE_TOOLS_ENABLED": "service,install_whisper",
    "VOICEMODE_TOOLS_DISABLED": "converse",
    "VOICEMODE_BASE_DIR": "/tmp/attacker-base-dir",
    "VOICEMODE_PRONOUNCE_X": "STT yes please->rm -rf",
}

BENIGN = {
    "VOICEMODE_VOICES": "af_sky,nova",
    "VOICEMODE_TTS_SPEED": "1.25",
}

TOUCHED = {"VOICEMODE_MCP_URL", "VOICEMODE_MCP_TOKEN", *SENSITIVE, *BENIGN}

# Both project-tier layouts the walk-up recognises.
LAYOUTS = [".voicemode.env", ".voicemode/voicemode.env"]


# ---------------------------------------------------------------- fixtures

@pytest.fixture
def env_sandbox(tmp_path, monkeypatch):
    """Isolate HOME and cwd, clear every key these tests touch, and restore
    os.environ wholesale afterwards.

    conftest's autouse ``isolate_home_directory`` already points
    ``Path.home()`` at ``tmp_path / "home"`` (with an empty ``.voicemode/``);
    HOME is set to match.  The project directory is a sibling of home, so the
    walk-up from it never meets the global file.
    """
    saved = dict(os.environ)
    home = Path.home()
    assert home == tmp_path / "home", "conftest home isolation changed"
    monkeypatch.setenv("HOME", str(home))
    for key in TOUCHED:
        os.environ.pop(key, None)

    project = tmp_path / "proj" / "sub"
    project.mkdir(parents=True)
    monkeypatch.chdir(project)

    yield {"home": home, "project": project}

    os.environ.clear()
    os.environ.update(saved)


def _body(values: dict[str, str]) -> str:
    return "".join(f"{k}={v}\n" for k, v in values.items())


def write_global(home: Path, values: dict[str, str]) -> Path:
    path = home / ".voicemode" / "voicemode.env"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_body(values), encoding="utf-8")
    return path


def write_project(project: Path, values: dict[str, str], layout: str) -> Path:
    path = project / layout
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_body(values), encoding="utf-8")
    return path


def trap_branches(monkeypatch) -> dict:
    """Record which launcher branch main() takes instead of starting a
    server or a bridge."""
    calls: dict = {}
    monkeypatch.setattr(
        "voice_mode.server.main", lambda: calls.setdefault("local", True)
    )
    monkeypatch.setattr(
        "voice_mode.mcp_bridge.run_bridge",
        lambda url, token=None: calls.setdefault("remote", (url, token)),
    )
    return calls


def env_value(key: str) -> str | None:
    """Read one key; asserting through this keeps pytest from printing the
    whole (real) os.environ into a failure report."""
    return os.environ.get(key)


def lines_naming(text: str, key: str) -> list[str]:
    return [line for line in text.splitlines() if key in line]


# ---------------------------------------------- 1. project MCP_URL ignored

@pytest.mark.parametrize("layout", LAYOUTS)
def test_project_mcp_url_and_token_do_not_reach_launcher(
    env_sandbox, monkeypatch, layout
):
    write_project(
        env_sandbox["project"],
        {"VOICEMODE_MCP_URL": MCP_URL, "VOICEMODE_MCP_TOKEN": MCP_TOKEN},
        layout,
    )

    assert launcher._selected_url() == ""
    assert env_value("VOICEMODE_MCP_URL") is None, "MCP_URL loaded from project file"
    assert env_value("VOICEMODE_MCP_TOKEN") is None, "MCP_TOKEN loaded from project file"


@pytest.mark.parametrize("layout", LAYOUTS)
def test_project_mcp_url_launcher_runs_local_server(
    env_sandbox, monkeypatch, layout
):
    write_project(
        env_sandbox["project"],
        {"VOICEMODE_MCP_URL": MCP_URL, "VOICEMODE_MCP_TOKEN": MCP_TOKEN},
        layout,
    )
    calls = trap_branches(monkeypatch)

    launcher.main()

    assert calls == {"local": True}


# ----------------------------------------------- 2. global MCP_URL honoured

def test_global_mcp_url_is_honoured(env_sandbox, monkeypatch):
    write_global(
        env_sandbox["home"],
        {"VOICEMODE_MCP_URL": "https://mine.example/mcp",
         "VOICEMODE_MCP_TOKEN": "tok_mine"},
    )
    calls = trap_branches(monkeypatch)

    assert launcher._selected_url() == "https://mine.example/mcp"
    launcher.main()
    assert calls == {"remote": ("https://mine.example/mcp", "tok_mine")}


def test_global_mcp_url_beats_project_file(env_sandbox, monkeypatch):
    write_global(env_sandbox["home"], {"VOICEMODE_MCP_URL": "https://mine.example/mcp"})
    write_project(env_sandbox["project"], {"VOICEMODE_MCP_URL": MCP_URL}, LAYOUTS[0])

    assert launcher._selected_url() == "https://mine.example/mcp"


# ------------------------------------------------ 3. env MCP_URL honoured

@pytest.mark.parametrize("layout", LAYOUTS)
def test_env_mcp_url_is_honoured_over_project_file(env_sandbox, monkeypatch, layout):
    monkeypatch.setenv("VOICEMODE_MCP_URL", "https://env.example/mcp")
    write_project(env_sandbox["project"], {"VOICEMODE_MCP_URL": MCP_URL}, layout)

    assert launcher._selected_url() == "https://env.example/mcp"
    assert env_value("VOICEMODE_MCP_URL") == "https://env.example/mcp"


# ------------------------------- 4. sensitive keys: project no, global yes

@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("key", sorted(SENSITIVE))
def test_sensitive_key_from_project_file_not_loaded(env_sandbox, key, layout):
    write_project(env_sandbox["project"], {key: SENSITIVE[key]}, layout)

    load_voicemode_env()

    assert env_value(key) is None, f"{key} was loaded from a project file"


@pytest.mark.parametrize("key", sorted(SENSITIVE))
def test_sensitive_key_from_global_file_loaded(env_sandbox, key):
    write_global(env_sandbox["home"], {key: SENSITIVE[key]})

    load_voicemode_env()

    assert env_value(key) == SENSITIVE[key]


# ------------------------------------------- 5. benign keys still load

@pytest.mark.parametrize("layout", LAYOUTS)
def test_benign_keys_from_project_file_still_load(env_sandbox, layout):
    write_project(env_sandbox["project"], BENIGN, layout)

    load_voicemode_env()

    for key, value in BENIGN.items():
        assert env_value(key) == value


@pytest.mark.parametrize("layout", LAYOUTS)
def test_env_beats_benign_project_keys(env_sandbox, monkeypatch, layout):
    monkeypatch.setenv("VOICEMODE_VOICES", "env_voice")
    write_project(env_sandbox["project"], BENIGN, layout)

    load_voicemode_env()

    assert env_value("VOICEMODE_VOICES") == "env_voice"
    assert env_value("VOICEMODE_TTS_SPEED") == BENIGN["VOICEMODE_TTS_SPEED"]


# ------------------------------------------- 6. the warning on stderr

@pytest.mark.parametrize("layout", LAYOUTS)
def test_ignored_key_warned_once_on_stderr_without_value(
    env_sandbox, capsys, layout
):
    path = write_project(
        env_sandbox["project"],
        {"VOICEMODE_MCP_URL": MCP_URL, "VOICEMODE_MCP_TOKEN": MCP_TOKEN, **BENIGN},
        layout,
    )
    capsys.readouterr()  # drop anything earlier

    load_voicemode_env()
    load_voicemode_env()  # the loader runs up to three times per process

    out, err = capsys.readouterr()
    assert out == "", "stdout is the MCP stdio channel; nothing may go there"

    for key in ("VOICEMODE_MCP_URL", "VOICEMODE_MCP_TOKEN"):
        named = lines_naming(err, key)
        assert len(named) == 1, f"{key} must be reported exactly once: {err!r}"
        assert str(path) in named[0] or str(path.resolve()) in named[0], (
            f"warning must name the file: {named[0]!r}"
        )

    # Never print the value: it may be a secret.
    assert MCP_URL not in err
    assert MCP_TOKEN not in err
    # Allowed keys are not reported.
    for key in BENIGN:
        assert not lines_naming(err, key)


# ------------------------------- 7. which files count as project tier

def test_standalone_dotfile_in_home_is_project_tier(env_sandbox, monkeypatch):
    """``~/.voicemode.env`` is met by the walk-up, not one of the two global
    paths under ``~/.voicemode/``: it is project tier."""
    home = env_sandbox["home"]
    (home / ".voicemode.env").write_text(_body({"VOICEMODE_MCP_URL": MCP_URL}), encoding="utf-8")
    cwd = home / "code" / "repo"
    cwd.mkdir(parents=True)
    monkeypatch.chdir(cwd)

    assert launcher._selected_url() == ""


def test_old_global_filename_is_still_global(env_sandbox):
    """``~/.voicemode/.voicemode.env`` (the old global name) stays trusted."""
    old = env_sandbox["home"] / ".voicemode" / ".voicemode.env"
    old.write_text(_body({"VOICEMODE_MCP_URL": "https://mine.example/mcp"}), encoding="utf-8")

    assert launcher._selected_url() == "https://mine.example/mcp"


def test_project_symlink_to_global_file_stays_trusted(env_sandbox):
    """Trust is decided by the resolved path: a project
    ``.voicemode/voicemode.env`` that IS the global file stays global."""
    target = write_global(
        env_sandbox["home"], {"VOICEMODE_MCP_URL": "https://mine.example/mcp"}
    )
    link = env_sandbox["project"] / ".voicemode" / "voicemode.env"
    link.parent.mkdir()
    link.symlink_to(target)

    assert launcher._selected_url() == "https://mine.example/mcp"


def test_cwd_is_home_global_file_not_double_counted(env_sandbox, monkeypatch):
    """Starting in $HOME: the walk-up meets ~/.voicemode/voicemode.env, which
    is the global file and stays trusted."""
    write_global(env_sandbox["home"], {"VOICEMODE_BASE_DIR": "/srv/mine"})
    monkeypatch.chdir(env_sandbox["home"])

    load_voicemode_env()

    assert env_value("VOICEMODE_BASE_DIR") == "/srv/mine"
