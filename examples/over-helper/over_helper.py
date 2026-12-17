#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["sounddevice", "webrtcvad-wheels", "numpy"]
# ///
""""Over" end-of-turn helper for VoiceMode.

Purpose: End a VoiceMode listening turn when the last word the user says is "over".

How it works:
  - VoiceMode runs with a very long silence threshold (5 minutes), so the mic
    stays open through long thinking pauses.
  - This daemon follows the VoiceMode event log. On RECORDING_START it opens
    the microphone too (16 kHz mono; macOS lets two processes read the mic).
  - It runs webrtcvad plus a volume gate. After each pause of PAUSE_MS or more
    it sends the last speech segment (at most MAX_SEGMENT_S seconds) to the
    local whisper.cpp server.
  - If the normalized last word is exactly "over", and the turn is still
    active, and the control socket exists, it sends {"command":"skip_forward"}
    once for that turn. VoiceMode then stops recording and transcribes.
  - If no speech at all is heard for NO_SPEECH_TIMEOUT_S after the turn
    starts, it also sends skip_forward (VoiceMode itself has no pre-speech
    timeout other than the listen cap).
  - It closes the mic on RECORDING_END, STT_START, TOOL_REQUEST_END,
    CONCH_RELEASE, SESSION_END, or after MAX_TURN_S.

Modes:
  over_helper.py                 daemon (single instance via lock file)
  over_helper.py --dry-run       daemon, logs instead of sending skip_forward
  over_helper.py --wav FILE      offline test: run the detector on a WAV file
  over_helper.py --simulate FILE daemon, but a WAV file (played in real time)
                                 stands in for the mic. For end-to-end tests.

Config (env vars, all optional):
  OVER_STT_URL           default http://127.0.0.1:2022/v1/audio/transcriptions
  OVER_PAUSE_MS          default 400   pause that triggers a check
  OVER_MAX_SEGMENT_S     default 3.0   audio sent to STT per check
  OVER_GATE_DB           default -50   min frame level (dBFS) to count as speech
  OVER_VAD_AGGRESSIVENESS default 2    webrtcvad 0..3
  OVER_MIN_SPEECH_MS     default 150   ignore segments shorter than this
  OVER_NO_SPEECH_TIMEOUT_S default 300 end turn if nothing said at all; 0 = off
  OVER_MAX_TURN_S        default 3700  close mic after this long regardless
  OVER_TRIGGER_WORD      default over
  OVER_CONTROL_SOCKET    default ~/.voicemode/control.sock
  OVER_EVENTS_DIR        default ~/.voicemode/logs/events
  OVER_LOG_FILE          default ~/.voicemode/over-helper/over_helper.log
"""

import argparse
import array
import fcntl
import glob
import io
import json
import logging
import logging.handlers
import math
import os
import queue
import re
import signal
import socket
import sys
import threading
import time
import urllib.request
import uuid
import wave
from datetime import datetime, timezone
from typing import Optional

HOME = os.path.expanduser("~")
HERE = os.path.join(HOME, ".voicemode", "over-helper")


def env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


SAMPLE_RATE = 16000
FRAME_MS = 30
FRAME_SAMPLES = SAMPLE_RATE * FRAME_MS // 1000
FRAME_BYTES = FRAME_SAMPLES * 2

STT_URL = os.environ.get("OVER_STT_URL", "http://127.0.0.1:2022/v1/audio/transcriptions")
PAUSE_MS = int(env_float("OVER_PAUSE_MS", 400))
MAX_SEGMENT_S = env_float("OVER_MAX_SEGMENT_S", 3.0)
GATE_DB = env_float("OVER_GATE_DB", -50.0)
VAD_AGGR = int(env_float("OVER_VAD_AGGRESSIVENESS", 2))
MIN_SPEECH_MS = int(env_float("OVER_MIN_SPEECH_MS", 150))
NO_SPEECH_TIMEOUT_S = env_float("OVER_NO_SPEECH_TIMEOUT_S", 300.0)
MAX_TURN_S = env_float("OVER_MAX_TURN_S", 3700.0)
TRIGGER = os.environ.get("OVER_TRIGGER_WORD", "over").strip().lower()
# Interrupt (barge-in) keyword, active only while VoiceMode is speaking. "" = off.
INTERRUPT_PHRASE = os.environ.get("OVER_INTERRUPT_PHRASE", "hold on").strip().lower()
INTERRUPT_WINDOW_S = env_float("OVER_INTERRUPT_WINDOW_S", 1.6)   # audio sent to STT per check
INTERRUPT_HOP_S = env_float("OVER_INTERRUPT_HOP_S", 0.4)         # how often to check
INTERRUPT_MARGIN_DB = env_float("OVER_INTERRUPT_MARGIN_DB", -99.0) # off: echo calibrated on TTS peaks blocked real speech (2026-12-10)
INTERRUPT_CALIB_S = env_float("OVER_INTERRUPT_CALIB_S", 1.5)     # echo calibration at TTS start
SOCKET_PATH = os.path.expanduser(
    os.environ.get("OVER_CONTROL_SOCKET", os.path.join(HOME, ".voicemode", "control.sock")))
EVENTS_DIR = os.path.expanduser(
    os.environ.get("OVER_EVENTS_DIR", os.path.join(HOME, ".voicemode", "logs", "events")))
LOG_FILE = os.path.expanduser(os.environ.get("OVER_LOG_FILE", os.path.join(HERE, "over_helper.log")))
LOCK_FILE = os.path.join(HERE, "over_helper.lock")

START_EVENTS = {"RECORDING_START"}
END_EVENTS = {"RECORDING_END", "STT_START", "TOOL_REQUEST_END", "CONCH_RELEASE", "SESSION_END"}
TTS_END_EVENTS = {"TTS_PLAYBACK_END", "RECORDING_START", "STT_START", "TOOL_REQUEST_END",
                  "CONCH_RELEASE", "SESSION_END"}
PRE_ROLL_MS = 150     # audio kept before the first speech frame of a segment
PAD_MS = 300          # silence added on both sides before STT
MIN_CLIP_S = 1.2      # pad very short clips to at least this length
WARMUP_MS = 200       # ignore mic start-up noise

log = logging.getLogger("over_helper")


def words_of(text: str) -> list:
    text = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", text.lower())
    return [w.strip("'") for w in re.findall(r"[a-z0-9']+", text) if w.strip("'")]


def has_ngram(words: list, phrase: list, tail_only: int = 0) -> bool:
    """True if phrase occurs in words (only within the last tail_only words if set)."""
    n = len(phrase)
    if n == 0 or len(words) < n:
        return False
    start = max(0, len(words) - n - tail_only) if tail_only else 0
    return any(words[i:i + n] == phrase for i in range(start, len(words) - n + 1))


def interrupt_hit(heard: str, spoken: str, phrase: str = None) -> bool:
    """Echo-safe keyword test for audio heard while VoiceMode is speaking.

    The phrase must be at the END of the heard window (the user stops talking
    after saying it), and must NOT occur in the text VoiceMode is speaking
    (otherwise it is probably Claude's own voice coming back through the mic).
    """
    phrase_words = words_of(phrase if phrase is not None else INTERRUPT_PHRASE)
    if not phrase_words:
        return False
    if not has_ngram(words_of(heard), phrase_words, tail_only=1):
        return False
    return not has_ngram(words_of(spoken), phrase_words)


# ---------------------------------------------------------------- audio utils

def rms_dbfs(frame: bytes) -> float:
    samples = array.array("h")
    samples.frombytes(frame)
    if not samples:
        return -120.0
    rms = math.sqrt(sum(s * s for s in samples) / len(samples))
    return -120.0 if rms < 1.0 else 20.0 * math.log10(rms / 32768.0)


def to_wav_bytes(pcm: bytes) -> bytes:
    pad = b"\x00\x00" * (SAMPLE_RATE * PAD_MS // 1000)
    body = pad + pcm + pad
    min_bytes = int(MIN_CLIP_S * SAMPLE_RATE) * 2
    if len(body) < min_bytes:
        body += b"\x00" * (min_bytes - len(body))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(body)
    return buf.getvalue()


def transcribe(pcm: bytes) -> str:
    """Send 16 kHz mono PCM to the whisper.cpp server. Return the text."""
    boundary = uuid.uuid4().hex
    parts = []
    for name, value in (("model", "whisper-1"), ("response_format", "json"),
                        ("temperature", "0"), ("language", "en")):
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode())
    parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"seg.wav\"\r\n"
                 f"Content-Type: audio/wav\r\n\r\n".encode() + to_wav_bytes(pcm) + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    req = urllib.request.Request(STT_URL, data=b"".join(parts), method="POST",
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8", "replace")).get("text", "")


def last_word(text: str) -> str:
    """Normalize a transcript and return its last word ('' if none)."""
    text = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", text.lower())  # [BLANK_AUDIO], (music)
    words = re.findall(r"[a-z0-9']+", text)
    return words[-1].strip("'") if words else ""


class InterruptWindow:
    """Sliding-window logic of the TTS interrupt listener, fed one 30 ms frame at a time.

    feed(frame, elapsed_s) returns (window_pcm, loud_db) when the window should go to STT,
    else None. elapsed_s is time since the listener opened (wall clock live, frame count
    offline), so the daemon and the offline audio test share this code.
    """

    def __init__(self):
        self.ring, self.echo_db, self.calib = b"", [], []
        self.n, self.gated = 0, 0
        self.win_bytes = int(INTERRUPT_WINDOW_S * SAMPLE_RATE) * 2
        self.hop_frames = max(1, int(INTERRUPT_HOP_S * 1000 / FRAME_MS))

    def feed(self, frame: bytes, elapsed: float):
        if elapsed * 1000 < WARMUP_MS:
            return None
        self.ring = (self.ring + frame)[-self.win_bytes:]
        level = rms_dbfs(frame)
        if elapsed < INTERRUPT_CALIB_S:      # learn how loud Claude's echo is
            self.calib.append(level)
            return None
        if not self.echo_db:
            self.echo_db = [max(self.calib) if self.calib else -60.0]
        self.n += 1
        if self.n % self.hop_frames or len(self.ring) < self.win_bytes:
            return None
        # Cheap gate: the window must contain something clearly above the echo.
        loud = max(rms_dbfs(self.ring[i:i + FRAME_BYTES])
                   for i in range(0, len(self.ring) - FRAME_BYTES + 1, FRAME_BYTES))
        if loud < max(GATE_DB, self.echo_db[0] + INTERRUPT_MARGIN_DB):
            self.gated += 1
            return None
        return self.ring, loud


def check_interrupt(window_pcm: bytes, spoken: str):
    """STT the window. Return (hit, heard_text). Raises if whisper is unreachable."""
    heard = transcribe(window_pcm)
    return interrupt_hit(heard, spoken), heard


# ---------------------------------------------------------------- detector

class OverDetector:
    """Feed 30 ms frames. Calls on_check(pcm, end_t) after each pause >= PAUSE_MS.

    A frame is speech when its level >= GATE_DB and webrtcvad says speech.
    """

    def __init__(self, vad):
        self.vad = vad
        self.pause_frames = max(1, -(-PAUSE_MS // FRAME_MS))  # ceil
        self.max_seg_bytes = int(MAX_SEGMENT_S * SAMPLE_RATE) * 2
        self.pre_roll = max(0, PRE_ROLL_MS // FRAME_MS)
        self.min_speech_frames = max(1, MIN_SPEECH_MS // FRAME_MS)
        self.reset()

    def reset(self):
        self.t = 0.0                # audio time (s) of frames fed so far
        self.history = []           # recent frames (for pre-roll)
        self.segment = []           # frames of the current segment
        self.in_segment = False
        self.silence_run = 0
        self.speech_count = 0
        self.last_speech_t = None   # audio time of end of last speech frame
        self.any_speech = False

    def is_speech(self, frame: bytes) -> bool:
        if rms_dbfs(frame) < GATE_DB:
            return False
        try:
            return bool(self.vad.is_speech(frame, SAMPLE_RATE))
        except Exception:
            return False

    def feed(self, frame: bytes):
        """Return (pcm, speech_end_t) when a segment just closed, else None."""
        self.t += FRAME_MS / 1000.0
        speech = self.is_speech(frame)
        result = None
        if speech:
            if not self.in_segment:
                self.in_segment = True
                self.segment = self.history[-self.pre_roll:] if self.pre_roll else []
                self.speech_count = 0
            self.segment.append(frame)
            self.speech_count += 1
            self.silence_run = 0
            self.last_speech_t = self.t
            self.any_speech = True
        elif self.in_segment:
            self.segment.append(frame)
            self.silence_run += 1
            if self.silence_run >= self.pause_frames:
                # keep ~120 ms of trailing silence, drop the rest of the pause
                keep_tail = min(self.silence_run, 4)
                frames = self.segment[: len(self.segment) - self.silence_run + keep_tail]
                pcm = b"".join(frames)[-self.max_seg_bytes:]
                if self.speech_count >= self.min_speech_frames:
                    result = (pcm, self.last_speech_t)
                self.in_segment = False
                self.segment = []
                self.silence_run = 0
        self.history.append(frame)
        if len(self.history) > 50:
            del self.history[:-20]
        return result


def check_segment(pcm: bytes):
    """Transcribe a segment. Return (is_over, text, stt_seconds)."""
    t0 = time.monotonic()
    try:
        text = transcribe(pcm)
    except Exception as error:
        log.warning("STT failed: %s", error)
        return False, "", time.monotonic() - t0
    return last_word(text) == TRIGGER, text.strip(), time.monotonic() - t0


# ---------------------------------------------------------------- event log

def parse_ts(value: str) -> float:
    try:
        return datetime.fromisoformat(value).timestamp()
    except (TypeError, ValueError):
        return 0.0


class TurnTracker:
    """Track whether a user recording turn is active, from event-log lines.

    Several MCP server processes write the same file; the latest START/END wins.
    """

    def __init__(self):
        self.active = False
        self.turn_id = None      # timestamp string of the RECORDING_START
        self.started_wall = 0.0
        self.tts_active = False  # between TTS_PLAYBACK_START and TTS_PLAYBACK_END
        self.tts_id = None       # timestamp of the TTS_PLAYBACK_START
        self.tts_text = ""       # message from the latest TTS_START
        self.tts_started_wall = 0.0

    def feed_line(self, line: str):
        try:
            event = json.loads(line)
            kind = event.get("event_type")
        except (ValueError, AttributeError):
            return
        if kind == "TTS_START":
            self.tts_text = str((event.get("data") or {}).get("message") or "")
        elif kind == "TTS_PLAYBACK_START":
            self.tts_active = True
            self.tts_id = event.get("timestamp") or str(time.time())
            self.tts_started_wall = parse_ts(event.get("timestamp")) or time.time()
        elif kind in TTS_END_EVENTS:
            self.tts_active = False
        if kind in START_EVENTS:
            self.active = True
            self.turn_id = event.get("timestamp") or str(time.time())
            self.started_wall = parse_ts(event.get("timestamp")) or time.time()
        elif kind in END_EVENTS and self.active:
            self.active = False

    def is_tts_active(self) -> bool:
        return self.tts_active and (time.time() - self.tts_started_wall) < 600

    def is_active(self) -> bool:
        return self.active and (time.time() - self.started_wall) < MAX_TURN_S


class EventTail:
    def __init__(self, tracker: TurnTracker, events_dir: str = EVENTS_DIR):
        self.tracker = tracker
        self.pattern = os.path.join(events_dir, "voicemode_events_*.jsonl")
        self.path = None
        self.offset = 0
        self.partial = b""

    def _newest(self):
        files = glob.glob(self.pattern)
        return max(files, key=os.path.getmtime) if files else None

    def prime(self):
        """Skip to the end of the newest file, learning the current state."""
        path = self._newest()
        if not path:
            return
        self.path = path
        size = os.path.getsize(path)
        start = max(0, size - 65536)
        with open(path, "rb") as handle:
            handle.seek(start)
            data = handle.read()
        self.offset = size
        lines = data.split(b"\n")
        if start:
            lines = lines[1:]
        for raw in lines:
            self.tracker.feed_line(raw.decode("utf-8", "replace"))
        # A START from before we ran is trusted only if the socket exists now.
        if self.tracker.active and not os.path.exists(SOCKET_PATH):
            self.tracker.active = False
        if self.tracker.tts_active and not os.path.exists(SOCKET_PATH):
            self.tracker.tts_active = False

    def poll(self):
        path = self._newest()
        if not path:
            return
        if path != self.path:
            self.path, self.offset, self.partial = path, 0, b""
        try:
            size = os.path.getsize(path)
            if size < self.offset:
                self.offset, self.partial = 0, b""
            if size == self.offset:
                return
            with open(path, "rb") as handle:
                handle.seek(self.offset)
                data = handle.read(size - self.offset)
        except OSError:
            return
        self.offset += len(data)
        *lines, self.partial = (self.partial + data).split(b"\n")
        for raw in lines:
            self.tracker.feed_line(raw.decode("utf-8", "replace"))


def send_skip_forward() -> bool:
    line = (json.dumps({"command": "skip_forward"}) + "\n").encode()
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(1.0)
            client.connect(SOCKET_PATH)
            client.sendall(line)
            try:
                reply = client.recv(512)
                if reply:
                    log.debug("socket reply: %r", reply)
            except OSError:
                pass
        return True
    except OSError as error:
        log.warning("skip_forward send failed: %s", error)
        return False


# ---------------------------------------------------------------- mic sources

CLOSE_TIMEOUT_S = float(os.environ.get("OVER_CLOSE_TIMEOUT_S", "2.0"))


class MicSource:
    def __init__(self):
        import sounddevice as sd
        self.q = queue.SimpleQueue()
        self.stream = sd.RawInputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=FRAME_SAMPLES,
            callback=lambda indata, frames, ti, status: self.q.put(bytes(indata)))
        self.stream.start()

    def read(self, timeout=0.1) -> Optional[bytes]:
        try:
            return self.q.get(timeout=timeout)
        except queue.Empty:
            return None

    def close(self):
        # abort() drops buffered audio instead of draining it. stop() deadlocked in
        # PortAudio's FinishStoppingStream on 2026-12-10 and froze the helper. If
        # closing still hangs, exit so run.sh (called before each converse) starts
        # a fresh helper. test_close_watchdog.py covers this.
        done = threading.Event()

        def _close():
            try:
                self.stream.abort()
                self.stream.close()
            except Exception:
                pass
            done.set()

        threading.Thread(target=_close, daemon=True).start()
        if not done.wait(CLOSE_TIMEOUT_S):
            log.error("mic close stuck for %.0fs; exiting so run.sh restarts the helper", CLOSE_TIMEOUT_S)
            logging.shutdown()
            os._exit(3)


def load_wav_frames(path: str):
    """Load a WAV as 16 kHz mono 16-bit frames (simple resample if needed)."""
    import numpy as np
    with wave.open(path, "rb") as w:
        rate, ch, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if width != 2:
        raise SystemExit(f"{path}: need 16-bit PCM WAV")
    data = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    if ch > 1:
        data = data.reshape(-1, ch).mean(axis=1)
    if rate != SAMPLE_RATE:
        n = int(len(data) * SAMPLE_RATE / rate)
        data = np.interp(np.linspace(0, len(data) - 1, n), np.arange(len(data)), data)
    data = np.concatenate([data, np.zeros(SAMPLE_RATE, dtype=np.float32)])  # 1 s tail
    pcm = data.clip(-32768, 32767).astype(np.int16).tobytes()
    return [pcm[i:i + FRAME_BYTES] for i in range(0, len(pcm) - FRAME_BYTES + 1, FRAME_BYTES)]


class WavSource:
    """Plays a WAV file in real time as if it were the microphone."""

    def __init__(self, path: str):
        self.frames = load_wav_frames(path)
        self.i = 0
        self.t0 = time.monotonic()

    def read(self, timeout=0.1) -> Optional[bytes]:
        due = self.t0 + self.i * FRAME_MS / 1000.0
        wait = due - time.monotonic()
        if wait > timeout:
            time.sleep(timeout)
            return None
        if wait > 0:
            time.sleep(wait)
        if self.i >= len(self.frames):
            time.sleep(timeout)
            return None
        self.i += 1
        return self.frames[self.i - 1]

    def close(self):
        pass


# ---------------------------------------------------------------- daemon

class Daemon:
    def __init__(self, args):
        import webrtcvad
        self.args = args
        self.stop = False
        self.tracker = TurnTracker()
        self.tail = EventTail(self.tracker)
        self.detector = OverDetector(webrtcvad.Vad(VAD_AGGR))
        self.fired_turns = set()

    def request_stop(self, *_):
        self.stop = True

    def still_ok(self, turn_id) -> bool:
        self.tail.poll()
        return (self.tracker.is_active() and self.tracker.turn_id == turn_id
                and os.path.exists(SOCKET_PATH))

    def fire(self, turn_id, reason: str):
        if turn_id in self.fired_turns:
            return
        if not self.still_ok(turn_id):
            log.info("%s, but turn no longer active or no socket: not sent", reason)
            return
        self.fired_turns.add(turn_id)
        if self.args.dry_run:
            log.info("%s -> DRY RUN: would send skip_forward", reason)
        else:
            ok = send_skip_forward()
            log.info("%s -> skip_forward sent=%s", reason, ok)

    def handle_turn(self):
        turn_id = self.tracker.turn_id
        try:
            source = WavSource(self.args.simulate) if self.args.simulate else MicSource()
        except Exception as error:
            log.error("cannot open microphone: %s", error)
            time.sleep(2.0)
            return
        log.info("turn %s: mic open", turn_id)
        opened = time.monotonic()
        self.detector.reset()
        checks = 0
        try:
            while not self.stop:
                self.tail.poll()
                if not self.tracker.is_active() or self.tracker.turn_id != turn_id:
                    break
                if turn_id in self.fired_turns:
                    time.sleep(0.05)
                    continue
                elapsed = time.monotonic() - opened
                if (NO_SPEECH_TIMEOUT_S > 0 and not self.detector.any_speech
                        and elapsed >= NO_SPEECH_TIMEOUT_S):
                    self.fire(turn_id, f"no speech for {elapsed:.0f}s")
                    continue
                frame = source.read(0.05)
                if frame is None or len(frame) != FRAME_BYTES:
                    continue
                if elapsed * 1000 < WARMUP_MS:
                    continue
                closed = self.detector.feed(frame)
                if closed is None:
                    continue
                pcm, _ = closed
                checks += 1
                is_over, text, stt_s = check_segment(pcm)
                log.info("check %d: %.1fs audio, stt %.0f ms, text=%r, over=%s",
                         checks, len(pcm) / 2 / SAMPLE_RATE, stt_s * 1000, text, is_over)
                if is_over:
                    self.fire(turn_id, f"heard '{TRIGGER}' (stt {stt_s * 1000:.0f} ms)")
        finally:
            source.close()
            log.info("turn %s: mic closed after %.1fs, %d checks", turn_id,
                     time.monotonic() - opened, checks)

    def handle_tts(self):
        """Mic open while VoiceMode speaks. Send skip_forward on the interrupt phrase."""
        tts_id = self.tracker.tts_id
        try:
            source = MicSource()
        except Exception as error:
            log.error("cannot open microphone for interrupt: %s", error)
            time.sleep(2.0)
            return
        log.info("tts %s: interrupt listener open (phrase=%r)", tts_id, INTERRUPT_PHRASE)
        spoken = self.tracker.tts_text
        win = InterruptWindow()
        checks = 0
        t0 = time.monotonic()
        try:
            while not self.stop:
                self.tail.poll()
                if not self.tracker.is_tts_active() or self.tracker.tts_id != tts_id:
                    break
                frame = source.read(0.05)
                if frame is None or len(frame) != FRAME_BYTES:
                    continue
                ready = win.feed(frame, time.monotonic() - t0)
                if ready is None:
                    continue
                ring, loud = ready
                checks += 1
                try:
                    hit, heard = check_interrupt(ring, spoken)
                except Exception as error:
                    log.warning("interrupt STT failed: %s", error)
                    continue
                log.info("interrupt check %d: loud=%.0f echo=%.0f text=%r hit=%s",
                         checks, loud, win.echo_db[0], heard.strip(), hit)
                if hit:
                    self.fire_interrupt(tts_id)
                    break
        finally:
            source.close()
            log.info("tts %s: interrupt listener closed, %d checks, %d gated (echo=%s)", tts_id, checks, win.gated, win.echo_db)
        # Wait for VoiceMode to leave this utterance so we do not re-arm on it.
        while not self.stop and self.tracker.is_tts_active() and self.tracker.tts_id == tts_id:
            time.sleep(0.05)
            self.tail.poll()

    def fire_interrupt(self, tts_id):
        """skip_forward, but only if this exact utterance is still playing (issue #585 guard)."""
        self.tail.poll()                      # re-read the log immediately before sending
        if not (self.tracker.is_tts_active() and self.tracker.tts_id == tts_id
                and os.path.exists(SOCKET_PATH)):
            log.info("interrupt heard, but TTS already ended: not sent")
            return
        if self.args.dry_run:
            log.info("interrupt -> DRY RUN: would send skip_forward")
        else:
            log.info("interrupt -> skip_forward sent=%s", send_skip_forward())

    def run(self) -> int:
        signal.signal(signal.SIGTERM, self.request_stop)
        signal.signal(signal.SIGINT, self.request_stop)
        self.tail.prime()
        log.info("started pid=%d dry_run=%s simulate=%s pause=%dms gate=%.0fdBFS socket=%s events=%s",
                 os.getpid(), self.args.dry_run, self.args.simulate, PAUSE_MS, GATE_DB,
                 SOCKET_PATH, EVENTS_DIR)
        while not self.stop:
            self.tail.poll()
            if self.tracker.is_active() and self.tracker.turn_id not in self.fired_turns:
                self.handle_turn()
            elif INTERRUPT_PHRASE and self.tracker.is_tts_active() and not self.args.simulate:
                self.handle_tts()
            else:
                time.sleep(0.05)
            if len(self.fired_turns) > 1000:
                self.fired_turns.clear()
        log.info("stopped")
        return 0


# ---------------------------------------------------------------- offline test

def run_wav_test(path: str) -> int:
    """Run the detector over a WAV file as fast as possible and report."""
    import webrtcvad
    detector = OverDetector(webrtcvad.Vad(VAD_AGGR))
    frames = load_wav_frames(path)
    decision = None
    for frame in frames:
        closed = detector.feed(frame)
        if closed is None:
            continue
        pcm, speech_end_t = closed
        is_over, text, stt_s = check_segment(pcm)
        wait_s = detector.t - speech_end_t
        line = (f"check at {detector.t:5.2f}s: {len(pcm) / 2 / SAMPLE_RATE:.2f}s audio, "
                f"text={text!r}, last_word={last_word(text)!r}, over={is_over}, "
                f"pause_wait={wait_s * 1000:.0f}ms stt={stt_s * 1000:.0f}ms "
                f"latency={(wait_s + stt_s) * 1000:.0f}ms")
        print(line)
        log.info("[wav %s] %s", os.path.basename(path), line)
        if is_over and decision is None:
            decision = (wait_s + stt_s)
            print(f"DRY RUN: would send skip_forward (latency from end of speech "
                  f"{decision * 1000:.0f} ms)")
    print(f"RESULT {os.path.basename(path)}: {'OVER' if decision is not None else 'no-trigger'}")
    return 0 if decision is not None else 1


# ---------------------------------------------------------------- main

def setup_logging(to_stderr: bool):
    os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(LOG_FILE, maxBytes=500_000, backupCount=2)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)
    if to_stderr:
        log.addHandler(logging.StreamHandler(sys.stderr))
    log.setLevel(logging.DEBUG if os.environ.get("OVER_DEBUG") else logging.INFO)


def take_lock():
    os.makedirs(os.path.dirname(LOCK_FILE), exist_ok=True)
    handle = open(LOCK_FILE, "a+")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    handle.seek(0)
    handle.truncate()
    handle.write(str(os.getpid()))
    handle.flush()
    return handle


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="'over' end-of-turn helper for VoiceMode")
    parser.add_argument("--wav", help="offline test: run the detector on this WAV and exit")
    parser.add_argument("--simulate", help="daemon mode, but use this WAV (real time) as the mic")
    parser.add_argument("--dry-run", action="store_true", help="log instead of sending skip_forward")
    parser.add_argument("--no-lock", action="store_true", help="skip the single-instance lock (tests)")
    args = parser.parse_args(argv)

    if args.wav:
        setup_logging(to_stderr=False)
        return run_wav_test(args.wav)

    setup_logging(to_stderr=sys.stderr.isatty())
    lock = None if args.no_lock else take_lock()
    if not args.no_lock and lock is None:
        log.error("another over_helper is already running (lock %s)", LOCK_FILE)
        return 1
    return Daemon(args).run()


if __name__ == "__main__":
    sys.exit(main())
