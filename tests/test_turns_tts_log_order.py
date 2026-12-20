"""#546: a turn's tts log entry is written when its audio starts, not when synthesised."""

from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np

from voice_mode.control_channel import get_control_state
from voice_mode.tools.converse import (
    _ask_turns_pipeline,
    _normalize_turns,
    _speak_turns_pipeline,
    _turn_tts_log_kwargs,
)


def _norm(items):
    return _normalize_turns(
        items, default_voice="default", default_pause_after_ms=0,
        default_tts_instructions=None, default_speed=None,
    )


def _logger(events):
    fake = MagicMock()
    fake.log_tts.side_effect = lambda **kw: events.append(("tts", kw["text"]))
    fake.log_stt.side_effect = lambda text=None, **kw: events.append(("stt", text))
    return fake


async def _ok_synth(*, message, voice, **_kw):
    return (True, np.zeros(16, dtype=np.float32), 24000, {"generation": 0.0}, {})


async def test_ask_survey_logs_tts_then_stt_per_turn():
    get_control_state().reset()
    events = []
    turns = _norm([{"ask": "What colour?"}, {"ask": "Which animal?"}])
    answers = iter(["blue", "a swallow"])

    async def fake_play(samples, sr, cs):
        return "played"

    async def fake_stt(*_a, **_k):
        return {"text": next(answers), "provider": "whisper-local"}

    async def feedback(*_a, **_k):
        return None

    with patch("voice_mode.tools.converse.get_conversation_logger", return_value=_logger(events)), \
         patch("voice_mode.tools.converse.synthesize_turn_with_failover", side_effect=_ok_synth), \
         patch("voice_mode.tools.converse._play_samples_controllable", new=fake_play), \
         patch("voice_mode.tools.converse.play_audio_feedback", new=feedback), \
         patch("voice_mode.tools.converse.record_audio_with_silence_detection",
               new=lambda *a, **k: (np.zeros(2400, dtype=np.int16), True)), \
         patch("voice_mode.tools.converse.speech_to_text", new=fake_stt):
        results, stopped_at = await _ask_turns_pipeline(
            turns, tts_model=None, tts_provider=None, audio_format=None,
            resolved_ref_text=None, should_skip_tts=False,
            control_state=get_control_state(), disable_silence_detection=False,
            chime_enabled=False, chime_leading_silence=None,
            chime_trailing_silence=None, transport="local", event_logger=None,
        )
    get_control_state().reset()

    assert stopped_at is None
    assert events == [
        ("tts", "What colour?"), ("stt", "blue"),
        ("tts", "Which animal?"), ("stt", "a swallow"),
    ]


async def test_speak_pipeline_logs_turn_after_previous_playback_finished():
    events = []
    turns = _norm([{"say": "first line"}, {"say": "second line"}])
    played = []

    def fake_play(samples, sr, stop_event=None):
        played.append(1)
        events.append(("play-start", len(played)))
        events.append(("play-end", len(played)))

    with patch("voice_mode.tools.converse.get_conversation_logger", return_value=_logger(events)), \
         patch("voice_mode.tools.converse.synthesize_turn_with_failover", side_effect=_ok_synth), \
         patch("voice_mode.tools.converse._play_samples_blocking", side_effect=fake_play), \
         patch("voice_mode.tools.converse.asyncio.sleep", new=AsyncMock()):
        await _speak_turns_pipeline(
            turns, tts_model=None, tts_provider=None, audio_format=None,
            resolved_ref_text=None, should_skip_tts=False,
        )

    assert events == [
        ("tts", "first line"), ("play-start", 1), ("play-end", 1),
        ("tts", "second line"), ("play-start", 2), ("play-end", 2),
    ]


async def test_failed_synthesis_turn_is_not_logged():
    events = []
    turns = _norm([{"say": "good one"}, {"say": "bad one"}, {"say": "last one"}])

    async def synth(*, message, voice, **kw):
        if message == "bad one":
            return (False, None, None, {}, None)
        return await _ok_synth(message=message, voice=voice)

    with patch("voice_mode.tools.converse.get_conversation_logger", return_value=_logger(events)), \
         patch("voice_mode.tools.converse.synthesize_turn_with_failover", side_effect=synth), \
         patch("voice_mode.tools.converse._play_samples_blocking",
               side_effect=lambda *a, **k: events.append(("play", None))), \
         patch("voice_mode.tools.converse.asyncio.sleep", new=AsyncMock()):
        await _speak_turns_pipeline(
            turns, tts_model=None, tts_provider=None, audio_format=None,
            resolved_ref_text=None, should_skip_tts=False,
        )

    assert events == [("tts", "good one"), ("play", None), ("tts", "last one"), ("play", None)]


def test_log_kwargs_without_config_fall_back_to_turn_and_args():
    turn = {"say": "hello there", "voice": "nova"}
    kw = _turn_tts_log_kwargs(
        turn, None, tts_model="tts-x", tts_provider="kokoro",
        audio_format="pcm", metrics={"generation": 1.5},
    )
    assert kw["text"] == "hello there"
    assert kw["voice"] == "nova"
    assert kw["voice_requested"] == "nova"
    assert kw["model"] == "tts-x"
    assert kw["provider"] == "kokoro"
    assert kw["audio_format"] == "pcm"
    assert kw["generation_time"] == 1.5
    assert kw["is_fallback"] is False
    assert kw["voice_resolved"] is None
