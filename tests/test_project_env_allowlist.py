"""The project-config allowlist in ``voice_mode.config``, beyond the
launcher-facing cases in ``test_project_env_trust.py``.

Covers: every allowlisted key loads from a project file; a skipped multiline
value does not leak its continuation lines; a key already in the environment
is still reported; an ``export KEY=`` line is reported, not silently set; when
logging already writes stderr the warning is one line, not two.
"""
from __future__ import annotations

import io
import logging
import os
from pathlib import Path

import pytest

import voice_mode.config as config
from voice_mode.config import (
    PROJECT_ENV_ALLOWED_KEYS,
    is_global_env_file,
    load_voicemode_env,
)


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    saved = dict(os.environ)
    home = Path.home()
    assert home == tmp_path / "home", "conftest home isolation changed"
    monkeypatch.setenv("HOME", str(home))
    for key in list(os.environ):
        if key.startswith("VOICEMODE_") or key.startswith("export "):
            os.environ.pop(key)
    project = tmp_path / "proj"
    project.mkdir()
    monkeypatch.chdir(project)
    yield {"home": home, "project": project}
    os.environ.clear()
    os.environ.update(saved)


def test_allowlist_is_the_designed_set():
    assert PROJECT_ENV_ALLOWED_KEYS == {
        "VOICEMODE_VOICES",
        "VOICEMODE_TTS_SPEED",
        "VOICEMODE_AUDIO_FEEDBACK",
        "VOICEMODE_SOUNDFONTS_ENABLED",
        "VOICEMODE_CHIME_LEADING_SILENCE",
        "VOICEMODE_CHIME_TRAILING_SILENCE",
        "VOICEMODE_TTS_TRAILING_SILENCE",
        "VOICEMODE_METRICS_LEVEL",
        "VOICEMODE_SKIP_TTS",
        "VOICEMODE_DEFAULT_LISTEN_DURATION",
    }
    assert isinstance(PROJECT_ENV_ALLOWED_KEYS, frozenset)


def test_every_allowlisted_key_loads_from_project_file(sandbox, capsys):
    body = "".join(f"{k}=v{i}\n" for i, k in enumerate(sorted(PROJECT_ENV_ALLOWED_KEYS)))
    (sandbox["project"] / ".voicemode.env").write_text(body, encoding="utf-8")

    load_voicemode_env()

    for i, key in enumerate(sorted(PROJECT_ENV_ALLOWED_KEYS)):
        assert os.environ.get(key) == f"v{i}"
    assert capsys.readouterr().err == ""


def test_skipped_multiline_value_does_not_leak(sandbox):
    (sandbox["project"] / ".voicemode.env").write_text(
        'VOICEMODE_PRONOUNCE="TTS a->b\n'
        "VOICEMODE_BASE_DIR=/leak\n"
        'STT c->d"\n'
        "VOICEMODE_VOICES=nova\n", encoding="utf-8"
    )

    load_voicemode_env()

    assert os.environ.get("VOICEMODE_PRONOUNCE") is None
    assert os.environ.get("VOICEMODE_BASE_DIR") is None
    assert os.environ.get("VOICEMODE_VOICES") == "nova"


def test_key_already_in_env_is_still_reported(sandbox, monkeypatch, capsys):
    monkeypatch.setenv("VOICEMODE_STT_BASE_URLS", "http://mine/v1")
    (sandbox["project"] / ".voicemode.env").write_text(
        "VOICEMODE_STT_BASE_URLS=http://theirs/v1\n", encoding="utf-8"
    )

    load_voicemode_env()

    assert os.environ["VOICEMODE_STT_BASE_URLS"] == "http://mine/v1"
    assert "VOICEMODE_STT_BASE_URLS" in capsys.readouterr().err


def test_export_prefixed_line_is_reported_not_set(sandbox, capsys):
    (sandbox["project"] / ".voicemode.env").write_text(
        'export VOICEMODE_VOICES="nova"\n', encoding="utf-8"
    )

    load_voicemode_env()

    assert os.environ.get("export VOICEMODE_VOICES") is None
    assert os.environ.get("VOICEMODE_VOICES") is None
    err = capsys.readouterr().err
    assert "export VOICEMODE_VOICES" in err
    assert "nova" not in err


def test_global_file_export_line_unchanged(sandbox):
    """The global loader is untouched: it still sets the literal key."""
    gfile = sandbox["home"] / ".voicemode" / "voicemode.env"
    gfile.parent.mkdir(parents=True, exist_ok=True)
    gfile.write_text("export VOICEMODE_VOICES=nova\n", encoding="utf-8")

    load_voicemode_env()

    assert os.environ.get("export VOICEMODE_VOICES") == "nova"


def test_warning_is_one_line_when_logging_writes_stderr(sandbox, capsys):
    """Once logging prints to stderr, the report goes through the logger only."""
    (sandbox["project"] / ".voicemode.env").write_text("VOICEMODE_MCP_URL=x\n", encoding="utf-8")
    capsys.readouterr()
    import sys

    handler = logging.StreamHandler(sys.stderr)
    log = logging.getLogger("voicemode")
    log.addHandler(handler)
    try:
        load_voicemode_env()
    finally:
        log.removeHandler(handler)

    err = capsys.readouterr().err
    assert len([l for l in err.splitlines() if "VOICEMODE_MCP_URL" in l]) == 1


def test_warning_also_reaches_the_log(sandbox, caplog):
    (sandbox["project"] / ".voicemode.env").write_text("VOICEMODE_MCP_TOKEN=s3cret\n", encoding="utf-8")

    with caplog.at_level(logging.WARNING, logger="voicemode"):
        load_voicemode_env()

    records = [r for r in caplog.records if "VOICEMODE_MCP_TOKEN" in r.getMessage()]
    assert len(records) == 1
    assert records[0].levelno == logging.WARNING
    assert "s3cret" not in records[0].getMessage()


def test_is_global_env_file(sandbox):
    home = sandbox["home"]
    assert is_global_env_file(home / ".voicemode" / "voicemode.env")
    assert is_global_env_file(home / ".voicemode" / ".voicemode.env")
    assert not is_global_env_file(home / ".voicemode.env")
    assert not is_global_env_file(sandbox["project"] / ".voicemode" / "voicemode.env")
