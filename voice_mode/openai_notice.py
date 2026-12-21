"""Once-a-day spoken notice that OpenAI is shutting down its TTS models (#631)."""

from pathlib import Path

import voice_mode.config
from voice_mode.url_match import is_openai_url

SUNSET_TTS_MODELS = frozenset({"tts-1", "tts-1-hd", "gpt-4o-mini-tts"})

NOTICE_TEXT = (
    "Heads up from VoiceMode: OpenAI is shutting down this voice on January 6th. "
    "To keep talking, switch to Kokoro, which runs free on your own machine. "
    "Run: voicemode service install kokoro."
)


def notice_state_path() -> Path:
    return Path(voice_mode.config.BASE_DIR) / "openai-notice-date"


def notice_due(tts_config, today, state_path) -> bool:
    """True when TTS went to a sunset OpenAI model and today's notice is unspoken."""
    try:
        if not isinstance(tts_config, dict):
            return False
        if not is_openai_url(tts_config.get("base_url")):
            return False
        if tts_config.get("model") not in SUNSET_TTS_MODELS:
            return False
        try:
            announced = Path(state_path).read_text().strip()
        except OSError:
            return True
        return announced != today.isoformat()
    except Exception:
        return False


def mark_noticed(today, state_path) -> None:
    try:
        p = Path(state_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(today.isoformat())
    except OSError:
        pass
