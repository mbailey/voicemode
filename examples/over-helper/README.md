# "Over" end-of-turn helper for VoiceMode

In a VoiceMode conversation, the mic stays open while you talk, through long
thinking pauses. Your turn ends when **"over" is the last word you say**. If you
say nothing at all for 5 minutes, the turn ends anyway.

## How it works

1. `voicemode.env` gives VoiceMode a 5-minute silence threshold
   (`VOICEMODE_SILENCE_THRESHOLD_MS=300000`) and a 1-hour listen cap, and turns on
   the control socket (`~/.voicemode/control.sock`).
2. `over_helper.py` runs in the background. It follows the VoiceMode event log
   (`~/.voicemode/logs/events/`). When VoiceMode starts recording you
   (`RECORDING_START`), the helper opens the mic too.
3. After each pause of 400 ms or more, it sends the last speech (3 s at most) to
   the local whisper server at `localhost:2022`. If the last word is exactly
   "over", it sends `{"command":"skip_forward"}` to the control socket, once per
   turn. VoiceMode stops recording and transcribes what you said.
4. If it hears no speech for 5 minutes after the turn starts, it sends
   `skip_forward` too. After you have spoken, VoiceMode's own 5-minute silence
   threshold ends the turn.
5. It closes the mic on `RECORDING_END`, `STT_START`, `TOOL_REQUEST_END`,
   `CONCH_RELEASE` or `SESSION_END`.

While VoiceMode is speaking, the helper sends `skip_forward` only for the
interrupt phrase "hold on" (next section). It never does so for "over" or for the
no-speech timeout, because a stray `skip_forward` during speech can carry into
the next recording (upstream issue #585). The interrupt checks that the same
utterance is still playing right before it sends.

### Mic-close watchdog

Closing the mic could deadlock inside PortAudio (`stream.stop()`), which froze
the whole helper (incident 2026-12-10). Now `MicSource.close()` calls `abort()`
in a thread. If that has not returned after 2 s (`OVER_CLOSE_TIMEOUT_S`), the
helper logs an error and exits with code 3. `run.sh` runs before every
`converse`, so it starts a fresh helper.

## Interrupt while Claude speaks (hold on)

Say "hold on" while Claude is talking and Claude stops. VoiceMode then starts
recording you, so you can say what you want.

### How it works

1. On `TTS_PLAYBACK_START` the helper opens the mic and keeps the last 1.6 s of
   audio (`OVER_INTERRUPT_WINDOW_S`).
2. Every 0.4 s (`OVER_INTERRUPT_HOP_S`) it sends that window to the local
   whisper server. The first 1.5 s of each utterance only calibrate the echo
   level (`OVER_INTERRUPT_CALIB_S`), so no check runs then.
3. It is a hit when "hold on" is the last thing in the window (the last word
   may follow it) and the echo guard below allows it.
4. On a hit it re-reads the event log. If the same utterance is still playing,
   it sends `skip_forward`. VoiceMode cuts the speech and starts recording you.
5. The listener closes when playback ends, and the helper waits for the next
   utterance before it listens again.

### Echo guard

The mic also hears Claude's own voice from the speakers. whisper may transcribe
that as "hold on" when Claude says those words. So the phrase is ignored when
the text being spoken contains it. This rule is in `interrupt_hit()`. In the
2026-12-10 01:00 test, whisper heard "Hold on." 7 times in Claude's own
message and every one was correctly rejected.

### Why the loudness gate is off

The first design only sent windows to whisper when they were clearly louder
than the echo (the level learned during calibration). The echo was measured on
its peak frames. That gate blocked real speech: the first live test had 0
checks. So `OVER_INTERRUPT_MARGIN_DB` defaults to -99, which turns it off, and
every window with sound above `OVER_GATE_DB` goes to whisper. The cost is more
whisper calls (about 2.5 per second of speech). The code is still there. Set a
margin such as 6 to try it again.

### Settings

| Variable | Default | Meaning |
|---|---|---|
| `OVER_INTERRUPT_PHRASE` | hold on | The interrupt phrase. Empty turns the interrupt off |
| `OVER_INTERRUPT_WINDOW_S` | 1.6 | Audio sent to whisper per check |
| `OVER_INTERRUPT_HOP_S` | 0.4 | How often a check runs |
| `OVER_INTERRUPT_MARGIN_DB` | -99 | Window must be this many dB above the echo level. -99 = gate off |
| `OVER_INTERRUPT_CALIB_S` | 1.5 | Echo calibration time at the start of each utterance. No checks run during it |
| `OVER_CLOSE_TIMEOUT_S` | 2 | Mic close watchdog. After this, the helper exits with code 3 |

### Known limits

- The phrase is ignored if Claude's message contains it. If Claude says "hold
  on" in a message, you cannot interrupt that message with "hold on".
- Loud TTS masks you. whisper must hear you over Claude's voice. Headphones
  fix this. In the offline test (below), "hold on" at the same level as the echo
  almost never fires.
- Cutting takes about 1 s: up to 0.4 s until the next check, plus whisper, plus
  the skip.
- "hold on" is not in the transcript. Claude is not told that it was cut off.
  Say what you want right after, for example "hold on, I meant the other file".
  Claude sees only the new recording.
- Saying "hold on" and then a pause can fire before you finish the sentence.
  "Hold on to that idea" fires if the window ends just after "hold on".
- The phrase is matched in the last window only. Clearly say it, then stop.

### Offline audio test

An offline test (not included here) built clips with `say`.
Claude's speech (Samantha) is mixed with "hold on" (Daniel) at three offsets
and four levels. It ran the same `InterruptWindow` and `check_interrupt` code
as the live listener, with the local whisper. Result on 2026-12-10, user level
relative to the echo (active speech RMS):

| User vs echo | Fired |
|---|---|
| -6 dB | 0/6 |
| 0 dB | 0/6 |
| +6 dB | 2/6 |
| +12 dB | 5/6 |

Echo-only clips never fire, including the one whose text contains "hold on".
The user alone fires. "hold on to that idea" alone fires, because the window
ends right after "hold on". Over the echo it fired 1 of 12 times.
Rule of thumb: speak clearly louder than Claude, or wear headphones.

## Start and stop

```bash
~/.voicemode/over-helper/run.sh            # start in the background
~/.voicemode/over-helper/run.sh --dry-run  # start, but only log what it would do
~/.voicemode/over-helper/stop.sh           # stop
tail -f ~/.voicemode/over-helper/over_helper.log
```

Only one copy runs (lock file `over_helper.lock`). The helper does not start on
login. Run `run.sh` again after a reboot.

After any change to `~/.voicemode/voicemode.env`, reconnect VoiceMode in Claude
Code (`/mcp`, then reconnect `voicemode`), or restart Claude Code.

## Test

```bash
python over_helper.py --wav some.wav                   # one 16-bit WAV, offline
python over_helper.py --simulate some.wav --dry-run    # daemon, WAV stands in for the mic
```

`--wav` never opens the mic or the socket.

## Auto-start from Claude Code

`claude-hooks.json` has two hooks (SessionStart, and PreToolUse on `converse`)
that run the idempotent `run.sh`, so the helper is always up when voice is used.
Merge them into `~/.claude/settings.json`.

## Settings (env vars, optional)

| Variable | Default | Meaning |
|---|---|---|
| `OVER_PAUSE_MS` | 400 | Pause that triggers a check |
| `OVER_MAX_SEGMENT_S` | 3.0 | Audio sent to STT per check |
| `OVER_GATE_DB` | -50 | Min level (dBFS) for a frame to count as speech |
| `OVER_VAD_AGGRESSIVENESS` | 2 | webrtcvad 0-3 |
| `OVER_NO_SPEECH_TIMEOUT_S` | 300 | End the turn if nothing is said; 0 = off |
| `OVER_MAX_TURN_S` | 3700 | Close the mic after this long, whatever happens |
| `OVER_TRIGGER_WORD` | over | The end word |
| `OVER_INTERRUPT_*`, `OVER_CLOSE_TIMEOUT_S` | | See the interrupt section |
| `OVER_STT_URL` | `http://127.0.0.1:2022/v1/audio/transcriptions` | Whisper server |

## Disable

1. `~/.voicemode/over-helper/stop.sh`
2. Restore the env backup, for example
   `cp ~/.voicemode/voicemode.env.bak-20261206-002840 ~/.voicemode/voicemode.env`.
   Or delete the "over" block at the end of the file and set
   `VOICEMODE_SILENCE_THRESHOLD_MS` back to `2500`.
3. Reconnect VoiceMode (`/mcp`).

If you only stop the helper and keep the env, a turn ends only after 5 minutes
of silence.

## Known limits

- Any sentence that truly ends in "over" ends the turn, for example "...hand it
  over." with a pause after it. Words like "overall", "moreover", "takeover",
  "cover" and "go over the plan" do not.
- The word "over" stays in the transcript that Claude receives.
- The decision comes about 0.5 s after you stop: 400 ms of pause plus about
  100 ms of STT.
- If whisper mishears "over" as something else, the turn does not end. Say
  "over" again after a short pause.
- The agent must not pass a small `listen_duration_max` to `converse`. That
  overrides the 1-hour default (`VOICEMODE_DEFAULT_LISTEN_DURATION=3600`).
- VoiceMode's STT request timeout is fixed at 60 s in 8.12 (no env setting).
  A very long turn (many minutes of speech) could time out in transcription.
- Background noise that VoiceMode's VAD hears as speech resets its silence
  timer. Then the 5-minute fallback may not fire, and the 1-hour cap applies.
- The helper needs macOS mic permission. Start it from a terminal that has it
  (the same one Claude Code runs in).
- After a VoiceMode upgrade, re-check: the event names, `skip_forward` during
  recording, and the env setting names.

## Open issue: investigate later (2026-12-10)

Two voice turns failed after "over" was heard correctly, both after the
"hold on" listener was switched on:
- 01:27:42: VoiceMode transcribed a 219 s recording as garbage
  ("1/2 tbc sdmdc" repeated) in 0.8 s. The helper's own checks of the same
  speech were clean, so VoiceMode's recording may have been near-silent.
- 01:27:54: VoiceMode logged STT_START, but whisper never received the
  request. The call hung until Escape.
Suspect: the interrupt listener opens and aborts the mic just before each
RECORDING_START. Test: set `OVER_INTERRUPT_PHRASE=""` and see if the
failures stop.
