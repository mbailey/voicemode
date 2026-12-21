"""#491: record at a rate the microphone supports, not a fixed 24 kHz.

``SAMPLE_RATE`` (24000) is the TTS playback rate, and it was also the
capture rate. A mic with no 24 kHz mode (a Blue Yeti offers 44.1 or
48 kHz) gave digital silence there: the VAD never heard speech and Whisper
returned ``[BLANK_AUDIO]``. ``VOICEMODE_RECORDING_SAMPLE_RATE`` sets the
capture rate apart from playback; it defaults to ``SAMPLE_RATE``.

The device here is a fake: ``_FakeMic`` gives a tone at the rates it
supports and zeros at any other, as the reporters measured. It stands at the
seams converse holds (``converse.sd.rec``, ``converse.sd.InputStream``), so
no test reaches PortAudio. Not measured on a real mic.
"""

import io
import threading
import types
import wave
from unittest.mock import AsyncMock, patch

import numpy as np
import pytest

import voice_mode.config as config
from voice_mode.control_channel import get_control_state
from voice_mode.tools import converse

TONE_HZ = 440
TONE_AMPLITUDE = 8000


def _tone(rate, n, start=0):
    t = (np.arange(n) + start) / rate
    return (TONE_AMPLITUDE * np.sin(2 * np.pi * TONE_HZ * t)).astype(np.int16)


class _FakeMic:
    """A mic with no 24 kHz mode: it speaks for ``speech_s``, then is quiet.

    At a rate it does not support it opens without error and gives zeros,
    the reported failure (no exception, only blank audio).
    """

    def __init__(self, supported=(22050, 44100, 48000), speech_s=0.5, total_s=3.5):
        self.supported = supported
        self.speech_s = speech_s
        self.total_s = total_s
        self.opened_at = []

    def _signal(self, rate, n, start):
        if rate not in self.supported:
            return np.zeros(n, dtype=np.int16)
        out = _tone(rate, n, start)
        speech_end = int(self.speech_s * rate)
        out[max(0, speech_end - start):] = 0
        return out

    # sd.rec / sd.wait: the fixed-length path
    def rec(self, frames, samplerate=None, channels=1, dtype=None, **kwargs):
        self.opened_at.append(samplerate)
        rate = samplerate
        return _tone(rate, frames).reshape(-1, 1) if rate in self.supported \
            else np.zeros((frames, 1), dtype=np.int16)

    def wait(self, *args, **kwargs):
        return None

    # sd.InputStream: the silence-detection path
    def InputStream(self, samplerate=None, channels=1, dtype=None,
                    callback=None, blocksize=0, **kwargs):
        mic = self

        # Both ways converse may hold a stream: as a context manager, or by
        # start() and a close (abort, then close, as stream_close does, #622).
        class _Stream:
            def start(self):
                mic.opened_at.append(samplerate)
                self._stop = threading.Event()
                self._thread = threading.Thread(target=self._run, daemon=True)
                self._thread.start()

            def __enter__(self):
                self.start()
                return self

            def _run(self):
                total = int(mic.total_s * samplerate)
                start = 0
                while start < total and not self._stop.is_set():
                    block = mic._signal(samplerate, blocksize, start)
                    callback(block.reshape(-1, 1), blocksize, None, None)
                    start += blocksize

            def close(self):
                self._stop.set()
                self._thread.join(timeout=5)

            stop = abort = close

            def __exit__(self, *exc):
                self.close()
                return False

        return _Stream()


class _FakeVad:
    """webrtcvad.Vad's contract: 10, 20 or 30 ms frames at 8, 16, 32 or
    48 kHz, else it raises. Speech is any frame louder than a whisper."""

    def __init__(self, mode=3):
        self.frame_lengths = []

    def is_speech(self, buf, sample_rate):
        n = len(buf) // 2
        self.frame_lengths.append(n)
        if sample_rate not in (8000, 16000, 32000, 48000) or \
                n not in {sample_rate * ms // 1000 for ms in (10, 20, 30)}:
            raise ValueError("Error while processing frame")
        frame = np.frombuffer(buf, dtype=np.int16).astype(float)
        return float(np.sqrt(np.mean(frame ** 2))) > 1000


@pytest.fixture
def fake_vad():
    vads = []

    def make(mode=3):
        vads.append(_FakeVad(mode))
        return vads[-1]

    with patch.object(converse, "webrtcvad", types.SimpleNamespace(Vad=make)), \
         patch.object(converse, "VAD_AVAILABLE", True), \
         patch.object(converse, "DISABLE_SILENCE_DETECTION", False), \
         patch.object(converse, "SILENCE_THRESHOLD_MS", 300), \
         patch.object(converse, "MIN_RECORDING_DURATION", 0.1):
        yield vads


def _set_rate(monkeypatch, rate):
    # raising=False: before #491 the name did not exist, so the test fails
    # on what was recorded, not on the patch.
    monkeypatch.setattr(converse, "RECORDING_SAMPLE_RATE", rate, raising=False)


class TestTheSettingReachesTheMic:
    @pytest.mark.parametrize("rate", [44100, 48000])
    def test_fixed_length_recording_hears_the_mic(self, monkeypatch, rate):
        _set_rate(monkeypatch, rate)
        mic = _FakeMic()
        with patch.object(converse.sd, "rec", mic.rec), \
             patch.object(converse.sd, "wait", mic.wait):
            audio = converse.record_audio(1.0)

        assert mic.opened_at == [rate]
        assert len(audio) == rate
        assert np.abs(audio).max() > TONE_AMPLITUDE // 2, "the mic gave silence"

    @pytest.mark.parametrize("rate", [44100, 48000, 22050])
    def test_silence_detection_hears_speech_then_stops(self, monkeypatch, fake_vad, rate):
        """22050: its 30 ms block is 661.5 samples, so the VAD frame must be
        resampled to exactly 480, not computed from the block, or every frame
        is refused, counted as speech, and the turn never ends on silence."""
        _set_rate(monkeypatch, rate)
        mic = _FakeMic(speech_s=0.5, total_s=3.5)
        with patch.object(converse.sd, "InputStream", mic.InputStream):
            audio, speech_detected = converse.record_audio_with_silence_detection(
                max_duration=3.0)

        assert mic.opened_at == [rate]
        assert speech_detected, "the VAD never heard the speech"
        assert np.abs(audio).max() > TONE_AMPLITUDE // 2
        assert set(fake_vad[0].frame_lengths) == {480}
        # 0.5 s of speech, then 0.3 s of silence ends it: well before 3 s.
        assert len(audio) < 1.5 * rate, "it did not stop on silence"


class TestTheAudioKeepsItsLength:
    @pytest.mark.parametrize("rate", [16000, 44100, 48000])
    def test_stt_audio_is_one_second_at_16k(self, monkeypatch, rate):
        """prepare_audio_for_stt must read the samples at the rate they were
        recorded at; read at 24 kHz, a 48 kHz second becomes two, an octave
        down."""
        _set_rate(monkeypatch, rate)
        wav_bytes = converse.prepare_audio_for_stt(_tone(rate, rate), output_format="wav")

        with wave.open(io.BytesIO(wav_bytes), "rb") as wav_file:
            assert wav_file.getframerate() == 16000
            seconds = wav_file.getnframes() / wav_file.getframerate()
        assert seconds == pytest.approx(1.0, abs=0.01)

    async def test_the_saved_stt_wav_carries_the_recording_rate(self, monkeypatch, tmp_path):
        _set_rate(monkeypatch, 48000)
        monkeypatch.setattr(converse, "STT_SAVE_FORMAT", "wav")
        monkeypatch.setattr(converse, "update_latest_symlinks", lambda *a, **k: None)
        stt = AsyncMock(return_value={"text": "hello", "provider": "fake"})
        with patch("voice_mode.simple_failover.simple_stt_failover", stt):
            await converse.speech_to_text(_tone(48000, 48000), True, tmp_path)

        (saved,) = list(tmp_path.rglob("*.wav"))
        with wave.open(str(saved), "rb") as wav_file:
            assert wav_file.getframerate() == 48000
            assert wav_file.getnframes() == 48000

    async def test_the_saved_no_speech_wav_carries_the_recording_rate(self, monkeypatch, tmp_path):
        _set_rate(monkeypatch, 48000)
        monkeypatch.setattr(converse, "SAVE_AUDIO", True)
        monkeypatch.setattr(converse, "AUDIO_DIR", str(tmp_path))

        def record(*args, **kwargs):
            return (np.zeros(48000, dtype=np.int16), False)

        async def no_feedback(*args, **kwargs):
            return None

        get_control_state().reset()
        with patch.object(converse, "play_audio_feedback", no_feedback), \
             patch.object(converse, "record_audio_with_silence_detection", record):
            result = await converse.listen_and_transcribe(
                control_state=get_control_state(), listen_duration_max=10.0,
                listen_duration_min=0.5, disable_silence_detection=False,
                vad_aggressiveness=None, chime_enabled=False,
                chime_leading_silence=None, chime_trailing_silence=None,
                transport="local", event_logger=None)
        get_control_state().reset()

        assert result.outcome == "no_speech"
        (saved,) = list(tmp_path.glob("no_speech_*.wav"))
        with wave.open(str(saved), "rb") as wav_file:
            assert wav_file.getframerate() == 48000


class TestTheSetting:
    def test_default_is_the_playback_rate(self, monkeypatch):
        monkeypatch.delenv("VOICEMODE_RECORDING_SAMPLE_RATE", raising=False)
        assert config.recording_sample_rate() == config.SAMPLE_RATE == 24000

    def test_empty_is_the_default_without_a_warning(self, monkeypatch, caplog):
        monkeypatch.setenv("VOICEMODE_RECORDING_SAMPLE_RATE", "  ")
        with caplog.at_level("WARNING"):
            assert config.recording_sample_rate() == config.SAMPLE_RATE
        assert "VOICEMODE_RECORDING_SAMPLE_RATE" not in caplog.text

    @pytest.mark.parametrize("value", ["48000", " 44100 "])
    def test_the_variable_sets_it(self, monkeypatch, value):
        monkeypatch.setenv("VOICEMODE_RECORDING_SAMPLE_RATE", value)
        assert config.recording_sample_rate() == int(value)
        assert config.SAMPLE_RATE == 24000, "playback must not move"

    @pytest.mark.parametrize("value", ["48k", "48000.0", "0", "-48000", "4000", "400000"])
    def test_a_bad_value_falls_back_with_a_warning(self, monkeypatch, caplog, value):
        monkeypatch.setenv("VOICEMODE_RECORDING_SAMPLE_RATE", value)
        with caplog.at_level("WARNING"):
            assert config.recording_sample_rate() == config.SAMPLE_RATE
        assert "VOICEMODE_RECORDING_SAMPLE_RATE" in caplog.text
