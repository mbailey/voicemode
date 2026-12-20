"""Tests for the once-a-day OpenAI TTS shutdown notice (#631)."""

from datetime import date, timedelta
from unittest.mock import AsyncMock, patch

import pytest

from voice_mode.openai_notice import (
    NOTICE_TEXT,
    SUNSET_TTS_MODELS,
    mark_noticed,
    notice_due,
)

OPENAI = "https://api.openai.com/v1"
TODAY = date(2026, 12, 21)


@pytest.mark.parametrize("model", ["tts-1", "tts-1-hd", "gpt-4o-mini-tts"])
def test_due_for_each_sunset_model(model, tmp_path):
    assert notice_due({"base_url": OPENAI, "model": model}, TODAY, tmp_path / "s")


def test_not_due_for_kokoro(tmp_path):
    cfg = {"base_url": "http://127.0.0.1:8880/v1", "model": "kokoro"}
    assert not notice_due(cfg, TODAY, tmp_path / "s")


def test_not_due_for_localhost_with_sunset_model(tmp_path):
    cfg = {"base_url": "http://localhost:8880/v1", "model": "gpt-4o-mini-tts"}
    assert not notice_due(cfg, TODAY, tmp_path / "s")


def test_not_due_for_other_openai_model(tmp_path):
    assert not notice_due({"base_url": OPENAI, "model": "tts-2"}, TODAY, tmp_path / "s")


def test_not_due_when_config_none(tmp_path):
    assert not notice_due(None, TODAY, tmp_path / "s")


def test_once_a_day(tmp_path):
    p = tmp_path / "sub" / "s"
    cfg = {"base_url": OPENAI, "model": "tts-1"}
    mark_noticed(TODAY, p)
    assert not notice_due(cfg, TODAY, p)
    assert notice_due(cfg, TODAY + timedelta(days=1), p)


def test_unreadable_state_counts_as_not_announced(tmp_path):
    cfg = {"base_url": OPENAI, "model": "tts-1"}
    assert notice_due(cfg, TODAY, tmp_path) is True
    mark_noticed(TODAY, tmp_path)  # a directory: must not raise


def _converse_fn():
    from voice_mode.tools.converse import converse
    return getattr(converse, "fn", converse)


async def _run(tmp_path, enabled=True, times=1):
    mock = AsyncMock(return_value=(True, {}, {"base_url": OPENAI, "model": "tts-1"}))
    with patch("voice_mode.tools.converse.text_to_speech_with_failover", new=mock), \
         patch("voice_mode.openai_notice.notice_state_path", return_value=tmp_path / "state"), \
         patch("voice_mode.config.OPENAI_NOTICE_ENABLED", enabled), \
         patch("voice_mode.config.TTS_BASE_URLS", [OPENAI]), \
         patch("voice_mode.config.OPENAI_API_KEY", "test-api-key"):
        counts = []
        for _ in range(times):
            await _converse_fn()(message="Hello", wait_for_response=False)
            counts.append(mock.call_count)
    return mock, counts


async def test_converse_speaks_notice_once_a_day(tmp_path):
    mock, counts = await _run(tmp_path, times=2)
    assert counts == [2, 3]  # second converse adds only the message, no notice
    assert mock.call_args_list[1].kwargs["message"] == NOTICE_TEXT
    assert mock.call_args_list[2].kwargs["message"] == "Hello"


async def test_converse_disabled_no_notice(tmp_path):
    mock, _ = await _run(tmp_path, enabled=False)
    assert mock.call_count == 1
