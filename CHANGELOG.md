# Changelog

All notable changes to VoiceMode (formerly voice-mcp) will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [9.3.0] - 2026-12-21

### Added

- A spoken notice when your speech goes through OpenAI: OpenAI shuts down `tts-1`,
  `tts-1-hd` and `gpt-4o-mini-tts` on 6 January 2027 (#631). Once a day, after a reply
  spoken by one of them, VoiceMode says so and points to local Kokoro
  (`voicemode service install kokoro`). Never heard on Kokoro or any local voice.
  `VOICEMODE_OPENAI_NOTICE=false` turns it off.
- `VOICEMODE_CONFIG_WALK_STOP` names a directory where the search for a project
  `voicemode.env` stops: VoiceMode looks there last and never climbs above it. The
  test suite sets it to the checkout and gives itself a HOME of its own, so running
  the tests no longer reads your own `~/.voicemode/voicemode.env`.
- `voicemode uninstall` removes VoiceMode from your home directory on macOS and Linux.
  It prints the full plan before it changes anything: `--dry-run` shows it and stops,
  and a real run asks first (or takes `--yes`). It stops and removes VoiceMode's
  services, removes its Claude Code hooks and MCP registration, and removes the
  `voice-mode` package last. It backs up your config and keeps your models and data
  unless you add `--remove-models` or `--remove-all-data`. Voice clones are never
  removed. Anything it can't safely remove, like the Claude Code plugin or shared
  caches, it lists with the command to run. The new
  [uninstall page](docs/reference/uninstall.md) lists everything VoiceMode installs.
  Thanks @joshmedeski for asking (#497, VM-2625).
- Numbered sound variants now work at the event level too: numbered files directly in
  `PreToolUse/` or `PostToolUse/` give every tool random variants, with no folder per
  tool. Thanks @oleprota (#627).

### Changed

- Tools that remove services or write the global config are opt-in by name: `whisper_uninstall`, `kokoro_uninstall`, `whisper_model_install`, and `update_config` and `config_reload` (with `list_config_keys` and `show_config_files`) via `configuration_management`. `VOICEMODE_TOOLS_DISABLED` no longer loads them; to use one, name it in `VOICEMODE_TOOLS_ENABLED`, e.g. `VOICEMODE_TOOLS_ENABLED=converse,service,configuration_management`. (VM-2725)
- Dependency updates: openai 2.44.0 to 3.66.0, twine 6.2.0 to 7.0.0, webrtcvad-wheels 2.0.14 to 2.0.14.post1, pymdown-extensions 11.0.1 to 12.3, pyyaml 6.0.3 to 6.0.4 (also in the installer), uv 0.13.8 to 0.13.14, certifi 2026.10.23 to 2026.11.20, httpx 0.28.1 to 0.29.0, mkdocs-git-revision-date-localized-plugin 1.7.0 to 1.8.0, opentelemetry-api 1.45.2 to 1.46.1, pytest-xdist 3.8.0 to 3.9.0, and pytest-github-actions-annotate-failures 0.4.2 to 0.4.3 (#604, #605, #606, #607, #613, #614, #626, VM-2765)

### Removed

- Removed the unused `whisper_install` and `kokoro_install` MCP tools; install with the CLI (`voicemode service install whisper`, `voicemode service install kokoro`). (VM-2689)
- The Session Kit parts that VoiceMode carried but never used: the mouth (`voice_mode.mouth`), the ears' capture (`voice_mode.listen`) and waiter (`voice_mode.heard_wait`), with their tests and `VOICEMODE_MOUTH_*`, `VOICEMODE_LISTEN_*` and `VOICEMODE_SILERO_MODEL` settings. Nothing in VoiceMode imported them; they live in Session Kit. Also removed: `heard.saying()`/`heard.said()`, which only the mouth called. The heard log stays: `converse` still writes its turns there, and `voicemode exchanges tail --heard` and `voicemode claude hooks add heard` still read it, including the `saying`/`said` lines Session Kit writes. (VM-2705)

### Fixed

- A recording can no longer hang converse forever on macOS (#622). PortAudio 19.7,
  which the sounddevice wheel bundles, can deadlock while stopping an input stream
  (PortAudio #1174, fixed in 19.8). The recording stream now closes with `abort()` on
  its own thread, and converse waits at most 2 s for it.
- Turn `tts` entries in the conversation log are now written when each turn starts speaking, not when it is synthesised, so `turns` and ask surveys log in question-answer order (#546).
- A conversation hold now blocks other sessions under `voicemode serve`, when each client passes its `session_id` (#521). All clients
  share one server process, and a hold by one session was treated as the next client's own,
  so a second client could take the floor between turns. Holds by a different session in the
  same process now block; the same session, or an unknown one, still reclaims its hold.
- `/voicemode:converse` with no message now opens with a few words instead of a three- or four-sentence greeting (#628).
- The recommended `claude mcp add` line no longer passes `--refresh` to `uvx` (#584).
  A user-scope MCP server starts with every Claude Code session, and the reporter
  measured each `--refresh` start unpacking a fresh ~260 MB copy into uv's cache, never
  removed, until it reached 65 GB (we could not reproduce the growth on uv 0.13.4). The
  README and the configuration guide now give a separate command to update. If you added
  the server with `--refresh`, remove it and add it again to drop the flag.
- Cancelling a converse (Esc) now stops its audio at once instead of playing to the
  end (#564). Playback no longer holds the server while it writes to the device, and
  a cancelled wait on the buffered player stops the player.
- A microphone with no 24 kHz mode, such as a Blue Yeti (44.1 or 48 kHz), can be heard
  once you set `VOICEMODE_RECORDING_SAMPLE_RATE` to a rate it supports, such as `48000`
  (#491). VoiceMode records at 24 kHz, its playback rate, and on such a mic that gave
  silence: the listen ran to its limit and the transcript came back blank. Playback
  stays at 24 kHz, and with the variable unset, so does recording. Built on
  @GrowDev1's PR #503.
- Soundfont players can no longer pile up and stall audio on macOS (#632). In a busy
  agent session every tool call plays a sound; when audio was slow, `afplay` hung and
  each call added another, until ~150 orphans livelocked `coreaudiod`. Each player is
  now killed after `VOICEMODE_SOUNDFONT_TIMEOUT` seconds (default 5), and a sound is
  skipped while `VOICEMODE_SOUNDFONT_MAX_PLAYERS` (default 3) are playing.
- Two `converse` calls from one session that wait for the conch now each keep their
  place in line (#594). Claude Code backgrounds a call that waits past 120 s, so an
  agent can call again while the first still waits. The queue held one entry per
  session, and the first call to get the floor took the other's place with it, so
  that call timed out unspoken. Each waiting call now has its own entry.
- `voice_statistics_export` no longer hangs the server. Exporting the session statistics waited on a lock it already held, so the call never returned. Thanks @Mohith-Kumar28 (#617).
- Tool selection now loads exactly the tools configured: naming one `whisper_*` tool in `VOICEMODE_TOOLS_ENABLED` no longer loads the other whisper tools as well. (VM-2725)
- The pronunciation guide taught `$1` for capture groups, which is spoken literally ("16GB" became "$1 gigabytes"); it now teaches `\1` / `\g<1>`, and says that a `#` cannot appear inside a rule's pattern or replacement. (VM-2717)
- The `voicemode://docs/parameters` reference no longer lists the `transport`, `room_name` and `timeout` parameters, which `converse` has not taken since LiveKit was removed. (VM-2717)
- The `whisper://models` resource, with no models installed, now points at `voicemode service install whisper` instead of the removed `install_whisper_cpp` tool. (VM-2717)
- The conversation log now records the VAD level a `converse` call used, not the
  configured default (#591). Thanks @Lng999 (#608).
- A skip-back pressed during a speak-only `converse` now replays the line; it used to
  cut the line off and drop the press (#570). Thanks @Lng999 (#609).
- A pronunciation rule whose replacement is several words without quotes now keeps
  every word; it kept only the first. Thanks @imeerkhurram (#615).
- The conch is no longer cleared while its holder still holds the lock (#597). An
  answer that ran past the stale window let a second agent take the floor as well.
  Thanks @devsoniclk (#630).

## [9.2.2] - 2026-12-20

### Fixed

- A fresh install of the mlx-audio service no longer gives silent Kokoro
  speech. torch 2.16.0 (17 Dec 2026) dropped `torch.jit.script`, which
  Kokoro's text processing (misaki, through spaCy's curated-transformers)
  needs, so every Kokoro request came back empty. The install now caps
  `torch<2.16`. Installs made before 17 Dec were not affected; if yours is
  newer and Kokoro is silent, run `voicemode service install mlx-audio --force`.

## [9.2.1] - 2026-12-01

### Fixed

- A project-local .voicemode.env may now set only voice and pacing keys (VOICEMODE_VOICES, VOICEMODE_TTS_SPEED and 8 more); any other key in it is ignored with one stderr line naming the file and key. Set connection, credential, tool and path keys in ~/.voicemode/voicemode.env or the environment. (VM-2676)
- This includes pronunciation rules: `VOICEMODE_PRONOUNCE*` in a project-local .voicemode.env worked before and is now ignored; move them to ~/.voicemode/voicemode.env or the environment, where they work as before. (VM-2676)
- Thanks @pzr21 for reporting it (#612).

## [9.2.0] - 2026-11-28

### Security

- **The Whisper and Kokoro installers only delete or reset their own checkout.** The
  `whisper_install` and `kokoro_install` MCP tools took a caller-supplied `install_dir`.
  With `force_reinstall` they ran `shutil.rmtree` on it, and even without it they ran
  `git reset --hard` and `git clean -fd` there. A caller that could reach these tools (for
  example an agent steered by prompt injection) could delete any directory the user can
  write to. The tools are off by default: only `converse` and `service` load, unless
  `VOICEMODE_TOOLS_ENABLED` names them or `VOICEMODE_TOOLS_DISABLED` is set to anything.
  Now:
  - the MCP tools no longer take `install_dir`; the CLI keeps `--install-dir`;
  - before any delete or reset, the directory must be the top of a git checkout whose
    origin is the expected upstream, or nothing is touched and the install fails;
  - the Whisper service file is written from the shared template, not by string
    replacement into the path.

  Severity Moderate (CVSS 3.1 6.8). Thanks @Jeffy123-zhu (GHSA-p44f-9cm9-57r8, VM-2673).
- String booleans passed to these tools are read as booleans: `force_reinstall="false"` is
  false. An empty `auto_enable` for mlx-audio now means off.

### Added

- Fedora Atomic (Silverblue, Kinoite, Bazzite, Bluefin) is supported. These systems are
  detected by `/run/ostree-booted`, where `dnf install` cannot work. Dependencies install
  through Homebrew (no root, no reboot), with Fedora package names translated to Homebrew
  formulae. Anything Homebrew lacks prints the `rpm-ostree install` command and the
  `distrobox` alternative. `python3-devel` is skipped there: `uv tool install` builds
  against uv's own Python, which ships its headers. For CUDA, the advice is NVIDIA's
  runfile, which installs into the writable `/usr/local`. Thanks @Sallvainian (#517).
- `voicemode service install whisper` accepts `--model` and `--use-gpu/--no-gpu`. The CUDA
  error already told you to use `--no-gpu`, and the standalone installer already passed
  `--model`; neither existed. Thanks @Sallvainian (#517).
- `VOICEMODE_STT_TRANSLATE=true` sends speech to each STT endpoint's
  `/v1/audio/translations` instead of `/v1/audio/transcriptions`, so a reply spoken
  in any language comes back as English text (Whisper's translate-to-English
  task). The source language is auto-detected — `VOICEMODE_WHISPER_LANGUAGE` is
  not sent while it is on (#240).

### Changed

- **`voicemode service install` exits 1 when the install fails.** It printed the error
  and exited 0, so scripts (and the standalone installer) reported success. On Apple
  Silicon this switches on `install.sh`'s fallback from mlx-audio to Kokoro when the
  mlx-audio install fails, which has never run before. Thanks @Sallvainian (#517).
- `voice-mode-install` exits 1 when a service fails to install, and its summary names each
  failed component with the command to retry it. It said "Installation Complete!" and
  exited 0. Thanks @Sallvainian (#517).
- On every Linux, not only WSL (#320), the distribution's package manager (dnf, apt) is now
  asked before Homebrew: the dependency list gives distribution package names, which
  Homebrew cannot resolve. If you have Homebrew beside dnf or apt, dependencies now install
  with the native manager (and sudo). macOS always uses Homebrew. Thanks @Sallvainian
  (#517, VM-2649).
- Whisper on Linux: when a GPU is auto-detected but no CUDA toolkit is found (on `PATH` or
  in `/usr/local/cuda/bin`), Whisper builds CPU-only instead of refusing to install, and
  the final message says so. An explicit `--use-gpu` still stops with an error. Thanks
  @Sallvainian (#517, VM-2649).
- Homebrew installs time out after 10 minutes, as apt and dnf do (was 5); on Fedora Atomic,
  where large formulae such as `rust` come through Homebrew, after 30. Thanks @Sallvainian
  (#517, VM-2649).

### Fixed

- Dependency checks test for what is actually used, not for an RPM: `Python.h` for the
  interpreter that builds the extensions, a loadable `libportaudio`, `pkg-config` for
  headers (with Homebrew's pkgconfig directories on the search path), and `pactl`, which
  PipeWire provides, for PulseAudio. On Bazzite the old checks reported every core
  dependency missing on a working install. This applies to `voicemode deps` and to the
  standalone installer. Thanks @Sallvainian (#517, VM-2649).
- CUDA builds of Whisper pick a host compiler that nvcc accepts when the distribution's
  default GCC is too new (Fedora 44's GCC 16 against CUDA 13.3). The limit is read from
  CUDA's own headers. A `CUDAHOSTCXX` or `NVCC_CCBIN` you exported is left alone. Thanks
  @Sallvainian (#517, VM-2649).
- A failed Whisper build shows the cmake error instead of `'str' object has no attribute
  'decode'`. Three other error handlers (the Kokoro installer, the sounddevice stderr
  redirect and exchange tailing) no longer raise over the error they report. Thanks
  @Sallvainian (#517).
- `voicemode service health voicemode` and `voicemode service health mlx-audio` check the
  service instead of answering "Unknown service" (VM-2649).
- The standalone installer no longer installs the ALSA headers (`libasound2-dev`,
  `alsa-lib-devel`) that only simpleaudio needed. Its copy of the dependency list was
  missed when simpleaudio was dropped (VM-2438, VM-2649).

### Documentation

- How to run speech-to-text on Parakeet, served by mlx-audio on Apple Silicon. It is
  faster than Whisper there and covers 25 European languages, English among them. The
  `voicemode.env` written on first run now carries a commented-out example: mlx-audio
  first, whisper.cpp and OpenAI behind it. The configuration guide shows the same
  example and explains that failover happens when an endpoint errors, not by language
  (VM-2629).

## [9.1.0] - 2026-11-22

### Added

- STT request timeout is configurable: VOICEMODE_STT_TIMEOUT, and
  VOICEMODE_STT_TIMEOUT_LOCAL for local endpoints only (default 60s, unchanged). Thanks
  @rwunsch (#552).

### Changed

- A Kokoro voice is no longer swapped for an OpenAI one when TTS fails over to OpenAI.
  Before, `af_sky` quietly became `nova` (a different voice, and a billed call), and the
  Kokoro outage that caused it went unreported. Now the OpenAI endpoint is skipped with a
  clear reason, so the error you see is the real one. To keep the old mapping, set
  `VOICEMODE_TTS_VOICE_SUBSTITUTION=true`; it logs a warning each time it maps a voice.
  OpenAI voices you ask for by name (alloy, nova, ...) are unaffected.
  **If you use OpenAI as a fallback for Kokoro** (the hybrid setup), a Kokoro outage
  now means no speech and a clear error rather than OpenAI's voice, unless you set the
  flag above.
  Thanks @rwunsch (#533, #538).
- `voicemode conch status` names each session (VOICEMODE_SESSION_NAME, else the project
  directory) instead of listing every one as "converse", and `voicemode conch give <name>`
  can target it. Thanks @rwunsch (#536, #556).
- Dependency updates from Dependabot, in the lock files and CI only (a `pip` or `uvx`
  install resolves its own versions): the python-all group (#583: uv 0.13.8, certifi
  2026.10.23, opentelemetry-api 1.45.2, sounddevice 0.5.6, click 8.5.1, and dev and docs
  tools), joserfc 1.7.6 (#595), the installer's click 8.5.1 (#527), and
  `actions/setup-go` and `actions/setup-python` v7 in CI (#574, #575). (VM-2596)

### Removed

- The `simpleaudio` dependency is gone, so installing VoiceMode on a Mac or on native Windows
  no longer compiles it. Nothing imported it, and 1.0.4 has no wheel for Apple Silicon or for
  any Python VoiceMode supports on Windows, so those installs needed a C compiler (on Windows,
  Visual Studio Build Tools) just to build it. pydub's last-resort playback now uses `ffplay` from
  FFmpeg. ALSA development headers (`libasound2-dev`, `alsa-lib-devel`) are now optional on
  Linux. Thanks @rwunsch (#541, VM-2438).

### Fixed

- The mouth no longer speaks a held opener that a better one replaced in the same moment his
  turn ended: it looks at the queue again before releasing a held line (VM-2605).
- With the control channel enabled on native Windows (no Unix domain sockets), `converse`
  speaks again instead of failing every call. The server logs once that the control channel
  is not available on this platform and carries on without it; `voicemode control` says the
  same and exits non-zero, no traceback. Thanks @rwunsch for the report (#588, VM-2544).
- Local STT servers that reject language=auto (speaches, faster-whisper based) now work with
  default settings: VoiceMode retries once without it and remembers the endpoint;
  whisper.cpp is unchanged. Thanks @rwunsch (#553).
- Cancelling a multi-turn (turns[]) converse now stops playback at once, and a restarting
  MCP server no longer waits for the current turn to finish before it can exit. Thanks
  @rwunsch (#554, #555).
- Native Windows: buffered TTS no longer fails every turn with WinError 32 (the temp file is
  closed before it is deleted). Thanks @rwunsch (#586, #587).
- make audit ignores CVE-2026-128089 on the Python 3.10 pass only (dnspython 2.9.2 needs 3.11+; voicemode never loads dnspython)
- VoiceMode now starts on a host with no working audio (a headless server, a container, a CI
  runner with no sound server). Before, it crashed at import time because PortAudio could not
  be reached; now the error comes only when audio is actually used, and names the cause. On
  a machine with working audio nothing changes. This also turns the GitHub test matrix green
  again (VM-2597).

### Security

- Dependency floor so `make audit` passes again: `dnspython>=2.9.2` on Python 3.11 and
  newer fixes CVE-2026-128089 (GHSA-vvf4-9x63-8xvv, a denial of service). Like VM-2246's
  floors it is a uv constraint, so it sets the lock, not a `pip` or `uvx` install. Python
  3.10 cannot take the fix (2.9.2 needs 3.11) and keeps dnspython 2.8.0. VoiceMode's own
  code never imports dnspython. (VM-2596)

## [9.0.2] - 2026-10-29

### Security

- The VoiceMode Connect login's callback page escapes the OAuth error text, so a crafted
  redirect can't inject script; `voicemode serve` compares Bearer tokens in constant time.
  Thanks @mcteamster (#558).
- Dependency floors so `make audit` passes again: `authlib>=1.9.1` fixes seven advisories
  (CVE-2026-96760, CVE-2026-114614 to CVE-2026-114618, CVE-2026-114620). `dnspython>=2.9.0`
  fixes CVE-2026-114605 on Python 3.11 and newer. One known issue remains on Python 3.10:
  dnspython's only fixed release (2.9.0) needs Python 3.11, so 3.10 installs keep dnspython
  2.8.0. The audit's Python 3.10 pass ignores that one advisory and fails on anything else.
  VoiceMode's own code never imports dnspython; it comes in through fastmcp's pydantic email
  validation. (VM-2246)

### Fixed

- VoiceMode loads again on macOS 27: scipy 1.15.x is excluded (`scipy!=1.15.*`), because
  macOS 27 refuses to load its compiled wheels and the `converse` tool failed to import
  ("Connection closed" in the plugin). Python 3.10 now gets scipy 1.14.1; 3.11+ keeps 1.16.2.
  Thanks @jonschull for the report (#577, VM-2246).

## [9.0.1] - 2026-10-26

### Security

- New runtime floors so `pip` and `uvx` installs get the 9.0.0 security fixes too:
  `certifi>=2026.10.19` (critical CA fix), `uv>=0.13.4` and `pyjwt>=2.15.0`. (VM-2492)
- `fastmcp>=3.4.10` fixes GHSA-7xgj-8392-5q4r (component authorization skipped on direct calls),
  and `opentelemetry-api>=1.45.1` fixes GHSA-xcq7-p3pf-p88h (unbounded tracestate parsing).

## [9.0.0] - 2026-10-25

### Added

- `conch(action="heartbeat")` now reports `granted` and `claim_window_remaining`, so a
  queued remote agent sees its grant without an extra `status` call. (VM-2078)
- `voicemode service install mlx-audio` warns when the espeak-ng data path is 160+
  characters, which crashes the server on the first Kokoro request. (VM-2338)

### Changed

- Voice names resolve completely or fail: a `voice=` (or a `VOICEMODE_VOICES` default)
  the resolver cannot place is now an error naming the cause, not silent Alloy. See
  Migration. (VM-1901)
- The `converse` tool description is cut from ~2,400 to ~190 tokens; the MCP connect
  cost of the default tool set falls from ~4,400 to ~2,170 tokens. (VM-2442)
- `listen_duration_max` is unset in the `converse` schema by default, so your
  `VOICEMODE_DEFAULT_LISTEN_DURATION` sets the listening ceiling. (VM-2442)
- The transcript echo (`ASSISTANT/USER (voicemode)` blockquotes) is gone from the tool
  description and the skill; the Talk app already shows the conversation. (VM-2442)
- One VoiceMode skill: `converse`, `impressions` and `voicemode-dj` are folded into
  `voicemode`, with the detail in its references. (VM-2442)
- STT on mlx-audio needs no model setting: with `VOICEMODE_STT_MODEL` unset it is sent
  `mlx-community/whisper-large-v3-turbo-asr-4bit` instead of `whisper-1`. (VM-2342)
- With `VOICEMODE_WHISPER_LANGUAGE=auto`, mlx-audio is sent no `language` and detects
  it; whisper.cpp still gets `auto`. (VM-2342)
- STT 4xx get their own `listen_and_transcribe` `error_kind` and `ask_turns` stop reason:
  `stt_model_not_found` (HTTP 404) and `stt_request_rejected` (other 4xx). (VM-2342)
- mlx-audio STT no longer drops whisper's `""` / `"."` / `"..."` silence segments (the
  old patch did); default whisper.cpp installs are unaffected. (VM-2338)
- mlx-audio answers clients that omit `response_format` with ndjson, not json;
  `converse` and `impressions` always send it. (VM-2338, VM-2346)
- The mlx-audio install result has a `warnings` list in place of its `patch` key.
  (VM-2338)

### Removed

- `converse(conch_mode=...)` and `VOICEMODE_CONCH_MODE`: callback mode never delivered
  its turn and could wedge the conch queue. See Migration. (VM-2078)
- `timeout` from the `converse` MCP schema (no effect since LiveKit left); passing it
  is now a validation error. The CLI keeps it. See Migration. (VM-2442)
- VoiceMode Connect docs and the `voicemode-connect` skill: the product was abandoned.
  `voicemode connect auth` stays for now; its removal is VM-2314. (VM-2290)
- The bundled mlx-audio `server.py` patch: upstream serves `response_format` natively
  since 0.4.4. (VM-2338)

### Fixed

- All 67 Kokoro voices work in `converse` again, not just a 7-name whitelist; a voice
  no configured endpoint serves still fails loudly. (VM-2190)
- `voicemode service install mlx-audio` installs current mlx-audio again: the pin is
  now `mlx-audio>=0.5.7,<0.6` (was `>=0.4.3,<0.4.4`). (VM-2338)
- STT: an HTTP 4xx is no longer reported as "STT service connection failed"; a 404
  names the model and endpoint and points at `VOICEMODE_STT_MODELS`. (VM-2342)
- Impressions voice-profile transcription asks the STT server for JSON, so it works on
  mlx-audio 0.4.4 and later. (VM-2346)
- The docs no longer tell assistants to pass their own listening limit, which silently
  overrode your `VOICEMODE_DEFAULT_LISTEN_DURATION` and cut you off. (VM-2099)
- The parameter reference is one document for assistants and the docs site, and
  `listen_duration_max` / `listen_duration_min` have real descriptions. (VM-2099)
- A silent `converse(hold_conch=true)` no longer holds the channel indefinitely: the
  hold is kept only when the turn spoke. (VM-2045)
- Every conch grant is covered by the `VOICEMODE_CONCH_GRANT_TTL` self-heal, so an
  unclaimed grant can no longer wedge the queue. (VM-2078)
- `conch give` / `summon` to a session not in the queue grants only on a confirmed
  nudge; otherwise it returns `granted: false` and the operator relays. (VM-2078)
- A grant issued mid-turn is no longer evicted as wedged before the floor frees;
  remote grantees get a heartbeat-scaled claim window. (VM-2078)
- The provider registry no longer advertises `tts-1` for mlx-audio, and selection
  never sends a model id the provider cannot load. (VM-2156)
- Three dead voicemode.dev links in the `voicemode://docs/parameters` resource now
  point at the docs on GitHub. (VM-2290)
- Contributors: `pytest` can no longer reach the real microphone or speakers;
  `pytest -m audio` runs muted. See `docs/reference/audio-test-isolation.md`. (VM-2072)
- `VOICEMODE_TEST_AUDIO_GUARD=off` lifts the test audio guard. Tool-call soundfonts
  (`VOICEMODE_SOUNDFONTS_ENABLED`, on by default) are separate and unchanged. (VM-2072)

### Security

- Cleared 67/67 Dependabot and 17/17 CodeQL alerts. The `uv.lock` refresh pins dev and
  CI only; a `pip` or `uvx` install resolves its own dependency versions. (VM-2484)
- Provider URLs are matched by parsed hostname, not substring, and the whisper.cpp
  temp WAV is created with `mkstemp`. (VM-2484)
- `scripts/conversation_browser.py` serves `/audio/` only from inside AUDIO_DIR, and
  Flask debug is off unless `VOICEMODE_BROWSER_DEBUG=1`. (VM-2484)

### Migration

- Stop passing `conch_mode` to `converse`. To avoid blocking your turn, run a
  `wait_for_conch=true` `converse` call in the background. (VM-2078)
- Delete `VOICEMODE_CONCH_MODE` from `~/.voicemode/voicemode.env`; it has no effect.
  (VM-2078)
- Replace `conch(action="callback")` with `action="queue"`; `"callback"` now returns
  an error naming `"queue"`. (VM-2078)
- To queue past the 25 s `conch(action="wait")` cap, use `action="queue"` plus a
  periodic `action="heartbeat"`. (VM-2078)
- MCP callers: stop passing `timeout` to `converse`; it is now a validation error.
  (VM-2442)
- If `converse` now fails with a voice-resolution error, fix the name it points at:
  qualify `group/member`, declare `default:` in the group's `voice.md`, or add
  `default.wav`. For undeclared groups only, `VOICEMODE_CAST_UNDECLARED_SEVERITY=warn`
  makes it a warning (the group's first member speaks) for one release. (VM-1901)

## [8.12.0] - 2026-07-21

### Fixed

#### Cancelling voice no longer kills your session (VM-2015)

Pressing ESC during a voice call used to leave everything broken behind you.
This one has been with us for months and survived an earlier attempt at a fix
(VM-1026) — it's properly fixed now.

- **ESC wedged the connection, then killed the server** — the cancel looked
  clean, but the *next* `converse()` call got no response at all and the MCP
  server then exited on its own, taking voice down until you restarted it.
  `CancelledError` is now handled at the boundary the MCP SDK expects, so a
  cancel unwinds one request instead of the whole server.
- **The microphone kept recording after a cancel** — recording ran on a thread
  that couldn't be interrupted, so it ran on to `listen_duration_max` and
  transcribed audio nobody asked for. It's now cooperatively cancellable and
  releases the mic in under a second (measured 0.4s vs 17.5s on a 20s limit),
  including when the client goes away without cancelling at all — agent
  killed, terminal closed, broken pipe.

#### Other fixes

- **A stuck conch grant could block every waiter forever (VM-1967)** — a
  WAIT-mode call cancelled mid-wait left its queue entry registered, and once
  granted it deadlocked everyone behind it while `voicemode conch status`
  still reported the conch free. Queue entries are now deregistered on every
  exit path, an unclaimed grant self-heals after
  `VOICEMODE_CONCH_GRANT_TTL` (default 30s), and `conch status` distinguishes
  "free" from "granted but unclaimed".

### Added

- **Wall-clock time widget for `converse()` results (VM-1961)** — the opt-in
  `time_in_response` param / `VOICEMODE_TIME_IN_RESPONSE` env var (default
  off) appends the local time to every `converse()` return as a trailing
  ` | Widgets: time HH:MM:SS`, so the agent has a clock instead of guessing.
  Text-only, never spoken. See
  [converse-parameters.md](docs/reference/converse-parameters.md#time_in_response).

- **Saved STT recordings are now linked from the conversation log (VM-4)** —
  with `VOICEMODE_SAVE_AUDIO` on, `stt` log entries recorded `audio_file:
  null`, so a transcript couldn't be tied back to its recording. The filename
  is now logged for both single listens and survey turns, matching what TTS
  entries already did. No schema change.

### Removed

- **~2,300 lines of confirmed-dead code removed (VM-1811)** — code with zero
  live callers, verified by AST import-map and caller-grep across the package.
  No behaviour change. Includes 7 orphan modules (all of `tools/sound_fonts/`
  among them), the legacy `cli` click group, the expired `_env_deprecation.py`
  machinery, `SecretPathMiddleware`, assorted dead helpers and shims, and the
  direct `websockets` dependency (still available transitively via fastmcp).

## [8.11.0] - 2026-07-10

### Added

#### Native Windows support — no WSL required (#232)

- The MCP server, `converse`, and the CLI now run natively on Windows 11: portable file
  locking (`voice_mode/file_lock.py`), safe PID liveness probes via psutil, a dead-stream
  stall backstop in the recording loop, and a Windows-safe `VOICEMODE_DEBUG`. No behavior
  change on Linux/macOS; works with local or remote OpenAI-compatible STT/TTS endpoints.

#### Multi-voice sequences and voice surveys — `converse` grows `turns[]`

- **Multi-voice `turns[]` (VM-1772)** — one `converse` call speaks an ordered multi-voice
  script with no synthesis dead-air (turn N+1 synthesizes while N plays). Per-turn `voice`,
  `pause_after_ms` (default 150 ms), `tts_instructions`, `speed`. CLI: repeatable
  `--say 'VOICE:TEXT'` or `--script FILE|-`. The scalar `message`/`voice` path is unchanged.
- **Surveys — the `ask` verb (VM-1775)** — a turn can speak a question and collect the
  spoken reply, so a multi-question survey runs in one call. Returns an index-aligned JSON
  survey result, so a partial run still shows exactly which questions were answered; each
  reply is logged the instant it's captured. Full per-turn control-channel support plus
  spoken "repeat" / "wait" / "break". CLI `--ask` exits 0 on completion, 3 on a partial.
- **"Heard you" cue (VM-1859)** — opt-in `ack` plays a short content-free cue the moment an
  `ask` turn captures a reply, and stays silent on a timeout — audible contrast between
  captured and missed. Default off; enable per turn, call-wide, or with `--ack`.
- **Survey conventions (VM-1859)** — agents are now instructed to announce the question
  count up front and acknowledge collected answers at the top of the next call.

#### Control channel — transport buttons for in-flight speech

- **pause / resume / stop (VM-1676)** — a local-only socket into the running server lets a
  Stream Deck key, media key, or `voicemode control {pause|resume|stop}` act on the
  utterance being spoken without going through the agent; a stop returns a clean
  `[control: stop]` marker so the assistant continues in text. Off by default
  (`VOICEMODE_CONTROL_CHANNEL_ENABLED=true`). See
  [docs/reference/control-channel.md](docs/reference/control-channel.md).
- **skip-back (VM-1685)** — CD-style replay: first press restarts the current utterance,
  further presses step back through a bounded history buffer
  (`VOICEMODE_HISTORY_BUFFER_SIZE`, default 8). Replays cached audio only — no new agent
  turn, no STT, no model call. Pause now frees the provider connection (resume plays the
  buffered remainder), and a `status` query reports now-playing + buffer position.
- **skip-forward (VM-1739, VM-1754)** — the universal "move on" button: pressed while the
  assistant speaks, it cuts the utterance and hands you the mic; pressed while *you*
  speak, it ends the recording immediately and transcribes what was captured — a manual
  end-of-turn and a reliable VAD fallback. Lands in ~200 ms.

#### Other

- **`voicemode reconnect` (VM-1727)** — heal a dropped voicemode MCP server from a single
  CLI call: drives Claude Code's `/mcp` reconnect flow on the agent's own tmux pane,
  fails loud rather than sending blind keystrokes, distinct exit codes per outcome.

### Changed

- **Media-key Next now barges instead of stopping (VM-1742)** — the Hammerspoon binding
  sends `skip-forward`: cut the assistant *and* take the mic. Point
  `~/.hammerspoon/init.lua` at `scripts/hammerspoon/voicemode-media-keys.lua`.
- **Previous media key now replays (VM-1919)** — the Hammerspoon binding's Previous
  handler is wired to `voicemode control skip-back` (it was a notice-only stub pending
  VM-1685): first press restarts the current utterance, further presses step back.
- **Held `pause` self-heals after 5 minutes, not 30 seconds (VM-1853)** —
  pause-and-walk-away now survives; tune with `VOICEMODE_CONTROL_PAUSE_TIMEOUT`.

### Security

- **Control channel hardened following adversarial review (VM-1688)** — named intents
  replace free-form agent-facing text; peer-credential authentication with a `0700`
  socket directory; bounded input; never-resumed pause self-heals; stale-socket cleanup
  refuses files it doesn't own; handler threads and connection lifetime capped. Docs
  Security section rewritten to the real threat model.

### Fixed

- **STT exchange-log records now carry `audio_file`, matching TTS (VM-4)** — the saved
  recording's filename was computed but dropped before logging, so no STT record named
  its audio (0 of ~11k on a long-lived install). The log→audio join is now an exact
  match for both directions; no schema change.
- **Mixed-provider TTS failover resolves the model per endpoint (VM-1390)** —
  kokoro-fastapi/OpenAI get `tts-1`, mlx-audio gets `mlx-community/Kokoro-82M-bf16`, so
  failover in a mixed chain speaks instead of hanging. Per-provider override:
  `VOICEMODE_TTS_MODELS_<PROVIDER>`.
- **Local Whisper STT retries transient failures (VM-926)** — timeouts / connection errors
  / 5xx retry with short backoff instead of losing the turn
  (`VOICEMODE_STT_RETRY_ATTEMPTS`, default 2); permanent errors still fail fast.
- **`voicemode service install` names the missing dependencies (VM-1718, #303)** — prints
  each missing package with its install command instead of a generic failure.
- **Sony WH/WF-series headphones get full Bluetooth chime amplitude (VM-1883, #496)** —
  bare `WH-`/`WF-` model names are now detected as Bluetooth. Thanks @blakechasteen.

## [8.10.2] - 2026-06-26

### Security

- **Closed an OS command-injection sink in `voicemode config set` / `update_config` (GHSA-h97v-r3jw-cf6f, VM-1679)** — A configuration value written via the config tools was stored in `~/.voicemode/voicemode.env` without shell-escaping, and the Whisper and `serve` start scripts read that file with `source`. Because bash runs command substitution even inside double quotes, a value like `VOICEMODE_VOICES='af_sky$(…)'` would execute on the next service start or reboot, as the service user (CWE-78). This is **opt-in to reach** — the config tools are not in the default MCP tool set, so a stock install is not attacker-reachable — but it is fixed at two layers regardless: (1) the writer now emits **single-quoted, fully escaped** values (single quotes suppress all shell expansion) and rejects control characters, so any value is inert even when sourced; (2) the start scripts no longer `source` the env file — they parse `KEY=VALUE` pairs as inert data and never evaluate them. Existing env files are migrated to the safe quoting on the next `config set`. Reported responsibly via a private advisory; thank you to the reporter.

## [8.10.1] - 2026-06-25

### Fixed

- **MCP Registry publishing repaired and made non-blocking; namespace rebranded to `dev.voicemode/voicemode` (VM-1661)** — The release pipeline had silently failed to publish to the official MCP registry for several releases (the upstream `mcp-publisher` build moved its binary output path), so VoiceMode was not listed in the registry at all. The publish step now locates the publisher binary robustly, pins it to a known-good upstream release (`v1.7.9`), and runs as a best-effort **non-blocking** tail — a publisher-tooling regression can no longer fail a PyPI release. The registry namespace is rebranded from `com.failmode/voicemode` to **`dev.voicemode/voicemode`** to match the project's primary domain (verified via a DNS record on `voicemode.dev`). The PyPI/TestPyPI publish steps also now skip already-published versions, so manual re-runs and registry backfills don't fail on a version that's already live. No effect on installs — PyPI is unchanged; this only affects the registry listing consumed by downstream MCP aggregators.

## [8.10.0] - 2026-06-25

### Fixed

- **Shell completions now actually produce suggestions in zsh and fish ([#483](https://github.com/mbailey/voicemode/pull/483))** — `voicemode completions zsh` and `fish` shipped hand-rolled scripts that parsed Click's completion backend as comma-separated `type,value` pairs, but the backend emits newline-separated `type` / `value` / `help` triples — so pressing <kbd>Tab</kbd> after `voicemode ` offered nothing. The scripts are now generated by Click's own machinery (`comp.source()`), so they always match the installed Click protocol and can't drift again; `completions bash` was already correct and is unchanged. Net −43 lines of embedded shell. Contributed by [@JimGaylard](https://github.com/JimGaylard).

### Security

- **Cleared the remaining 19 Dependabot alerts, all in dev/docs tooling (VM-1667)** — None of these reached an installed `voice-mode`; they lived only in the `docs` and `scripts` extras and in non-shipped transitives. The `docs` extra no longer pulls `mkdocs-material[imaging]` (Pillow + CairoSVG): that imaging stack existed solely to render mkdocs-material *social cards*, which are pointless for a docs site we preview locally rather than deploy — removing it drops both packages from the tree entirely (7 alerts) and makes `pip install "voice-mode[docs]"` noticeably lighter. The rest are pinned to patched versions via uv constraints: `GitPython>=3.1.50` (5 alerts), and `idna>=3.15`, `python-dotenv>=1.2.2`, `requests>=2.33.0`, `Pygments>=2.20.0`, `Werkzeug>=3.1.6` (one each). No runtime behavior changes; the docs site still builds.

## [8.9.0] - 2026-06-24

### Added

- **A minimal voice-only example agent (VM-1658)** — The voicemode plugin now ships a `voice-only` subagent whose *only* tool is `converse` — no file access, shell, or editing, by design. It's the smallest thing that can hold a spoken conversation, so it starts with a tiny context footprint, and works whether voicemode is provided by the plugin or by a project `.mcp.json` (both `converse` tool names are whitelisted). Launch it for a quick voice-only chat, or copy it as a template for your own lean voice agents.

## [8.8.0] - 2026-06-23

### Added

#### Conch — coordinate the voice channel across multiple agents (epic VM-1610)

The conch is VoiceMode's single-speaker lock. This release turns it into a full multi-agent coordination layer — hold the floor, queue for it, hand it off, and watch it from the CLI or MCP.

- **Hold the floor across turns** — `hold_conch=true` on `converse` keeps the channel between turns so a second agent can't cut in mid-thought; `pause_conversation` holds it across a deliberate pause. Opt-in, and released on your next turn, on process exit, or after a short idle timeout. (VM-1433)
- **Ordered waiter queue** — when the conch is busy, `converse` joins a fair FIFO queue instead of racing for it: choose `wait` (block until it's yours) or `callback` (return now, get pinged when granted). (VM-1619)
- **Notify-on-give** — an agent handed the floor while it's idle gets a "your turn" nudge in its pane instead of missing its turn. (VM-1625)
- **`voicemode conch` CLI** — `status`, `give`, `bump`, `release`, and `wait` to observe and drive the queue from the command line. (VM-1616)
- **MCP parity for remote agents** — a new `conch` MCP tool gives streamable-HTTP agents the same queue control as the CLI, over the same shared state. (VM-1622)
- **`conch give` can summon any running session** — hand the floor to an agent that isn't in line yet, not just one already waiting. (VM-1637)
- **Idle holds expire fast** — a held conch now lapses on a short, refreshed timeout (default 10s) so a quiet agent can't wedge the channel for everyone. (VM-1649)
- **Fair promotion** — the queue skips idle callback-waiters to promote the next agent actually blocking on the floor, so nobody starves behind an idle one. (VM-1625)

#### Other

- **Cartesia as a first-class cloud TTS provider with sub-second streaming ([#368](https://github.com/mbailey/voicemode/pull/368))** — Adds Cartesia alongside OpenAI and Kokoro, with low-latency SSE PCM streaming (audio starts playing within a few hundred milliseconds) and a buffered WAV fallback, plus automatic primary→fallback model retry. It's auto-detected: add an `api.cartesia.ai` entry to `VOICEMODE_TTS_BASE_URLS` and set `CARTESIA_API_KEY` (with optional `VOICEMODE_CARTESIA_VOICE_ID` / `VOICEMODE_CARTESIA_MODEL` / `VOICEMODE_CARTESIA_FALLBACK_MODEL`). When Cartesia isn't configured the TTS path is unchanged. Contributed by [@Sallvainian](https://github.com/Sallvainian).
- **NixOS: build whisper.cpp (with CUDA) via a Nix flake, and clearer NixOS install guidance ([#319](https://github.com/mbailey/voicemode/pull/319))** — Nix flake outputs build whisper.cpp from source (CPU + CUDA) with a `voice-mode-cuda` wrapper, and the whisper/kokoro install tools now detect NixOS and give actionable setup guidance instead of a cryptic FHS build failure. Contributed by [@KaiStarkk](https://github.com/KaiStarkk).
- **`converse --voice` now accepts relative and `~` paths to a reference clip (VM-1607)** — `--voice ./clip.wav`, `../clip.wav`, and `~/clip.wav` now work, not just absolute paths, and pick up a sidecar `<basename>.txt` transcript the same way.
- **Voice personas are now discoverable by agents (VM-1580)** — The `converse` tool and the `converse` / `voicemode` skills now point agents at a voice's persona file (`~/.voicemode/voices/<name>/README.md`), so an agent picking a voice can read *who it is and how it should behave*, not just its name.

### Fixed

- **Clearer guidance when the CUDA toolkit is missing during a GPU whisper install ([#250](https://github.com/mbailey/voicemode/pull/250), fixes #249)** — A GPU-enabled whisper.cpp install on Linux without `nvcc` now detects the distro (apt vs dnf) and suggests the correct package-install command plus a `--no-gpu` CPU-only alternative, instead of a confusing build error. Contributed by [@htrex](https://github.com/htrex).
- **Pin the mlx-audio install spec to `>=0.4.3,<0.4.4` to block the broken 0.4.4 release (VM-1550, VM-1547)** — mlx-audio 0.4.4 regressed the Kokoro TTS decoder: `istftnet.py` SineGen crashes with a `[broadcast_shapes]` `ValueError` on longer utterances and returns HTTP 500. With mlx-audio as the primary TTS endpoint, voicemode's failover then masks this as a spurious "OpenAI API key is not set" error, producing intermittent, confusing converse failures. `voicemode service install mlx-audio` now caps below 0.4.4 (resolving to the crash-free 0.4.3) until a fixed upstream release ships. Existing installs on 0.4.4 should reinstall: `uv tool uninstall mlx-audio` then `voicemode service install mlx-audio` (or `uv tool install "mlx-audio==0.4.3" --force` with the server extras).
- **Freshly cloned voices no longer fail to synthesize with empty reference text (VM-1439)** — `clone add` saved the reference transcript where the loader didn't look, so a just-cloned voice synthesized with no reference text and failed. The loader now also reads it from `voice.md`, repairing existing cloned voices automatically.
- **`config set` no longer reports "updated" when nothing changed (VM-1628)** — Setting a key to the value it already had still rewrote `voicemode.env` and said `✅ updated successfully`. It now detects the no-op and reports `✓ already set to this value — no change`. Fixes the CLI, the MCP tool, and the installer.
- **The default `voicemode.env` no longer silently falls back to OpenAI (VM-1556)** — The generated default left the voice list commented out, so a hidden default (`af_sky,alloy`) put the OpenAI voice `alloy` in play — failing for users with local voices but no OpenAI key. It now ships local-only (`VOICEMODE_VOICES=af_sky`), with an opt-in line for adding OpenAI voices.

### Security

- **Pin `urllib3` and `jaraco-context` to safe versions, clearing 5 runtime High CVEs (VM-1640)** — Dependency constraints now force patched `urllib3` and `jaraco-context` (plus an `openai>=2` floor), clearing four urllib3 and one jaraco-context high-severity advisories. osv-scanner now reports 0 Critical.

## [8.7.1] - 2026-06-09

## [8.7.0] - 2026-06-09

### Security

- **Fixed X-Forwarded-For IP allowlist bypass in `voicemode serve` ([GHSA-2qvv-vjq9-g5r4](https://github.com/mbailey/voicemode/security/advisories/GHSA-2qvv-vjq9-g5r4), VM-1466)** — `IPAllowlistMiddleware` previously trusted the client-supplied `X-Forwarded-For` header unconditionally, so a remote unauthenticated attacker could send `X-Forwarded-For: 127.0.0.1` (or any allowed IP) to bypass the IP allowlist entirely and reach all HTTP MCP endpoints, including microphone recording and transcription (CVSS 8.6, High). The allowlist now decides on the **direct TCP peer**, and `X-Forwarded-For` is only honored when the peer is a configured trusted proxy. Affected `voice-mode <= 8.6.2`.

  **Migration (only if you run `voicemode serve` behind a reverse proxy):** if you rely on forwarded client IPs — e.g. Tailscale Funnel or another reverse proxy in front of `voicemode serve` — you must now declare the proxy's address so its `X-Forwarded-For` is trusted, via `--trust-proxy <CIDR>` (repeatable) or `VOICEMODE_SERVE_TRUSTED_PROXIES=<comma-separated CIDRs>`. When trusted, the forwarded chain is parsed right-to-left (skipping trusted hops) instead of blindly taking the leftmost, spoofable entry. Direct (non-proxied) deployments need no changes.

### Added

- **`install.sh` now detects system capability and offers mlx-audio on Apple Silicon (VM-1330)** — The `curl | bash` installer (`https://getvoicemode.com/install.sh`) assesses the host (Apple Silicon → excellent, other → good/limited) and, on Apple Silicon, offers to install and configure **mlx-audio** as the local voice engine — *even when whisper.cpp + Kokoro are already present*. The flow is **status-first**: it reports what's already installed and skips the prompt entirely when voice services are already satisfied. mlx-audio stays **opt-in** (whisper.cpp + Kokoro remain the cross-platform fallback; Intel Macs / Linux / Windows are unaffected). Reworded prompts and a de-emojified banner round out the pass. The large orange VoiceMode ASCII banner is restored (24-bit truecolor) after a regression to a compact 3-line version (VM-1324). Part of the installer overhaul for the mlx-audio release (epic VM-1322).

- **The voicemode plugin can connect to a streamable-HTTP server instead of the default local stdio (VM-1292, VM-1314)** — Set `VOICEMODE_MCP_URL` to point the plugin's bundled MCP at a remote (or same-machine) `voicemode serve`. The plugin ships **one** `.mcp.json` entry (`type: stdio`) whose command is a first-party smart launcher (`voicemode-mcp-launcher`): with `VOICEMODE_MCP_URL` unset it runs the local stdio server, byte-for-byte the previous behaviour; set, it acts as a **native** stdio↔Streamable-HTTP bridge (built on the bundled `fastmcp` — no `npx`/Node, no launch-time fetch). One server, one `mcp__voicemode__*` namespace either way — **remote mode no longer also spawns the local stdio server, and there is no manual `disabledMcpjsonServers` step**. Enables a plugin-only install (skills + commands + hooks, no local `voicemode`/Whisper/Kokoro) pointed at an audio host. Auth via secret-in-path (`/mcp/<secret>`) with optional `VOICEMODE_MCP_TOKEN` Bearer header — reuses the existing serve auth, no serve-side changes. `VOICEMODE_MCP_URL`/`_TOKEN` now also take effect from `~/.voicemode/voicemode.env` (the launcher reads it; an exported env var still wins). See the [Claude Code Plugin guide](https://github.com/mbailey/voicemode/blob/master/docs/guides/claude-code-plugin.md#transport-modes-local-stdio-vs-remote-http).

- **`voicemode converse --skip-stt`** -- Replaces `--no-wait` with a name that parallels the existing `--skip-tts` flag. Same behaviour: speak the message and exit without listening for a spoken response. The legacy `--no-wait` continues to work for now (see Deprecated).

- **`voice://voices` and `voice://voices/{provider}` MCP resources for structured TTS voice discovery (VM-1208)** — Streamable HTTP MCP clients (iOS app, web client, other agents) can now enumerate available TTS voices as JSON instead of scraping prose from the `voice_registry` tool. Both resources advertise `mime_type=application/json`, share an enumerator with the `voice_registry` tool (so the JSON resource and the LLM-facing prose can never disagree), and include impressions only for local callers (toggleable via `VOICEMODE_EXPOSE_LOCAL_VOICES_REMOTE`). 60-second in-process TTL on `/audio/voices` probes; OpenAI voices come from a hand-maintained constant. As a side-effect the `voice_registry` tool now reports `Voices: none detected` for offline endpoints instead of the legacy 67-voice phantom fallback. See [`voice://voices` reference](docs/reference/voices-resource.md).

#### Impressions (preview / experimental) (VM-1174)

VoiceMode can now do **impressions** -- speak in any voice from a short reference clip via local Qwen3-TTS on top of mlx-audio. Drop a 5-9 second WAV at `~/.voicemode/voices/<name>/default.wav`, then call `voicemode:converse(..., voice="<name>")` or `voicemode converse --voice <name>`. The model imitates the timbre and cadence of the clip; same technical path the unreleased "voice cloning" framing pointed at, with active "do an impression" framing instead.

**Apple Silicon only, opt-in, not enabled by default.** Nothing happens until you run `voicemode service install mlx-audio` and add at least one voice directory. Intel Macs / Linux / Windows are unaffected -- Kokoro and OpenAI TTS continue to work as normal.

- New env vars (replacing the unreleased `VOICEMODE_CLONE_*` candidates -- see Migration below):
  - `VOICEMODE_VOICES_DIR` (default `~/.voicemode/voices`) -- directory of voice profiles, one subdirectory per voice.
  - `VOICEMODE_REMOTE_VOICES_DIR` -- path translation for remote mlx-audio servers (e.g. ms2).
  - `VOICEMODE_MLX_AUDIO_BASE_URL` (default `http://127.0.0.1:8890/v1`) -- OpenAI-compatible mlx-audio endpoint.
  - `VOICEMODE_IMPRESSIONS_MODEL` (default `mlx-community/Qwen3-TTS-12Hz-1.7B-Base-bf16`) -- Hugging Face model ID; pick `-4bit` / `-5bit` / `-6bit` quants to trade quality for speed/RAM.
- Code dir: `voice_mode/tools/clone/` renamed to `voice_mode/tools/impressions/` (mechanical `git mv`; function names `clone_add` / `clone_list` / `clone_remove` preserved as internal symbols).
- Template generator (`voice_mode/resources/configuration.py`) gains three sections: STT Models, MLX Audio Service, Impressions, per the env-grouping proposal in VM-1172.
- Docs: new [Impressions guide](docs/guides/impressions.md) (replaces `docs/guides/voice-cloning.md`), with footguns covering Kokoro voice-name collisions, Apple Silicon constraint, and first-synthesis model download.
- Skill: new `.claude/skills/impressions/` skill with progressive-disclosure deep-dives for setup (model quants, remote mlx-audio, troubleshooting) and finding samples (clip ranking heuristic, ffmpeg loudnorm recipes, voice-lab integration).

#### Transcript Visibility (echo user/assistant around converse) (VM-1166, [#371](https://github.com/mbailey/voicemode/pull/371))

Newer Claude Code releases collapse MCP tool calls in the visible transcript, which hid the spoken side of `voicemode:converse` exchanges. VoiceMode now keeps the conversation reconstructible from the transcript alone.

- **Echo both sides as Markdown blockquotes** -- `> **ASSISTANT (voicemode):** ...` before each converse call, `> **USER (voicemode):** ...` after.
- **Companion-mode assistant echo, verbatim user echo** -- Assistant echo reformats prose into Markdown (lists, code, etc.) without paraphrasing; user echo is verbatim, no truncation by default.
- **Asymmetric gating** -- Assistant echo always plays (including speak-only narration); user echo only when a captured utterance exists.
- **Mid-session opt-out** -- Strict-stop semantics: when the user asks to stop echoing, the opt-out turn itself is not echoed back.
- **Progressive disclosure** -- Heavy detail lives in `docs/transcript-visibility.md` so the always-loaded skill stays thin (~1,070 tokens saved per fresh load).

#### Other

- **Whisper start uses wrapper script** ([#283](https://github.com/mbailey/voicemode/pull/283) by @codesmax) -- Whisper service start now goes through a wrapper script that handles fallback paths cleanly.

- **`voicemode autofocus on|off|status` — toggle tmux auto-focus mid-session (VM-1024)** — A new CLI command (modelled on `voicemode soundfonts`) to flip the "focus the agent's tmux pane when it speaks" behaviour on or off without editing `voicemode.env` or restarting agents. `off` drops a sentinel at `~/.voicemode/autofocus-disabled` that wins over transient visual-conch holds; `--config` persists the matching env var. Ships the `off` mode (today's behaviour is the implicit `gentle`; an `aggressive` mode is deferred).

### Migration

- **`VOICEMODE_CLONE_BASE_URL` and `VOICEMODE_CLONE_MODEL` are renamed.** Replace them in your `~/.voicemode/voicemode.env`:
  - `VOICEMODE_CLONE_BASE_URL` -> `VOICEMODE_MLX_AUDIO_BASE_URL`
  - `VOICEMODE_CLONE_MODEL` -> `VOICEMODE_IMPRESSIONS_MODEL`
  - `VOICEMODE_CLONE_PORT` -> use `VOICEMODE_MLX_AUDIO_PORT` (the old name was a duplicate; same default `8890`).

  The old names are honoured for one release with a one-shot per-process deprecation warning routed through `voice_mode/_env_deprecation.py`. **Removal scheduled for 8.8.0.**
- **The `sayas` CLI is removed.** Use `voicemode converse --voice <name>` instead -- it routes cloned voices through the same mlx-audio backend `sayas` did, with the rest of the converse pipeline (silence detection, audio formats, providers) for free. `sayas` was an alternate door to the same room; the unified converse surface is the canonical path now.

### Fixed

- **Long utterances ending in a trigger word are no longer discarded** (VM-291) -- The local repeat/wait detection (`should_repeat` / `should_wait`) fired whenever a transcript merely *ended* with a trigger phrase (`what`, `repeat`, `pardon`, `wait`, ...), so a 30-word sentence ending in "what" was thrown away and replaced with a "Repeating" replay -- losing the whole utterance. Detection now only fires when at most a few words precede the trigger, configurable **per trigger class**: `VOICEMODE_REPEAT_MAX_LEADING_WORDS` and `VOICEMODE_WAIT_MAX_LEADING_WORDS` (both default `4`). A bare "what?" still replays, but substantive messages are delivered to the LLM intact. Also fixes a substring bug where "somewhat" matched the trigger "what" -- matching is now word-boundary aware.
- **Service install error messages now reference real CLI commands** (VM-1409) -- Errors like "Whisper start script not found. Please run whisper_install first." pointed at MCP tool names (`whisper_install`, `kokoro_install`, `download_model`) that don't exist as CLI commands, so users hitting the error from the CLI had no way to act on it. Updated to match the existing mlx-audio branch's style -- now reference `voicemode service install whisper`, `voicemode service install kokoro`, and `voicemode whisper model <name>`.
- **mlx-audio install no longer fails at the patch step** (VM-1126) -- `voicemode service install mlx-audio` would fail with "Patch step failed: ... 2 out of 5 hunks failed" against mlx-audio 0.4.3. The MLX Metal serialisation lock the bundled patch carried ([ml-explore/mlx#2133](https://github.com/ml-explore/mlx/issues/2133)) is upstream from 0.4.3 on, so the patch now adds lines that already exist and rejects.
- **mlx-audio STT `response_format` patch restored** (VM-1128) -- VM-1126 over-removed: while the Metal lock was upstreamed, the OpenAI-style STT `response_format` handling on `/v1/audio/transcriptions` is *not* yet in mlx-audio 0.4.3. Restored as a separate patch.

### Changed

- **Voice names must be lowercase in the skill** -- Skill guidance updated to require lowercase voice names (e.g. `af_sky`, not `AF_Sky`) to match the provider voice catalog.
- **Parallel tool calls section simplified** -- Trimmed the "speak + act in parallel" section in the voicemode skill while preserving the key teaching content.
- **mlx-audio pin floored at `>=0.4.3`** (VM-1126) -- `MLX_AUDIO_PIP_PACKAGE` now embeds the version specifier, so `uv tool install` refuses earlier releases that needed the deleted patch.
- **`install.sh` now picks STT and TTS engines separately (VM-1421)** -- The `curl | bash` installer's Apple Silicon prompt is now a **TTS-engine** choice — `[1]` Whisper + mlx-audio (recommended), `[2]` Whisper + Kokoro, `[3]` skip — and **STT is always whisper.cpp** (mlx-whisper still ships the VM-94 seed/repetition bug in 0.4.3). STT and TTS endpoint preferences are written separately, and if mlx-audio install fails the installer falls back to Kokoro and re-points TTS rather than leaving you with no voice. Off-Apple-Silicon prompts gain `(STT)`/`(TTS)` labels. The `VM-1318` gate is preserved: non-interactive installs without `--voice` still skip local voice services.
- **Transcript-visibility echo guidance now lives in the `converse` tool description (VM-1499)** -- The echo convention (printing `> **ASSISTANT (voicemode):** …` / `> **USER (voicemode):** …` blockquotes around each voice exchange, from VM-1166) was previously only in the voicemode skill, so it silently didn't happen when the skill wasn't loaded. A short instruction now ships in the `converse` tool's own description, so the echo is prompted regardless of skill state. (Robust hook-based enforcement is tracked as follow-up.)

### Deprecated

- **`voicemode converse --no-wait`** -- Renamed to `--skip-stt` to make the intent ("speak only; skip listening for a spoken response") obvious and parallel with `--skip-tts`. `--no-wait` still works for now: it continues to function, is still completed by shell completion, but its help text is marked `[DEPRECATED]` and using it prints a deprecation notice to stderr. It will be removed in a future release. Migrate to `voicemode converse --skip-stt`.

### Removed

- **Bundled `voice_mode/data/patches/mlx_audio_server.patch`** (VM-1126) -- The Metal-lock half of the patch was upstreamed in mlx-audio 0.4.3. The patch-apply step in `voice_mode/tools/mlx_audio/install.py` (and its `_apply_server_patch` / `_find_installed_server_py` / `_query_installed_version` helpers) is gone, along with the `voice_mode/data/**/*.patch` packaging glob and the corresponding tests. (The STT `response_format` patch is restored separately under VM-1128.)
- **`sayas` CLI** (VM-1174) -- the standalone `sayas <voice> "text"` command is gone, along with its bash completion (`voice_mode/data/completions/sayas.bash`), test module (`tests/test_sayas_cli.py`), and `[project.scripts]` entry. Migration: `voicemode converse --voice <name> -m "text" --skip-stt` (or pass `voice="<name>"` to the `voicemode:converse` MCP tool).

## [8.6.2] - 2026-05-28

### Fixed

- **Kokoro service no longer silently dies after `UVICORN_LIMIT_MAX_REQUESTS` requests on Linux** (VM-1398, [#448](https://github.com/mbailey/voicemode/issues/448) — reported by @JulesGosnell) — The systemd unit `voicemode-kokoro.service` combined `Restart=on-failure` with `Environment="UVICORN_LIMIT_MAX_REQUESTS=25"` (the memory-leak workaround from VM-358). Hitting the request limit makes uvicorn exit cleanly (status 0), which `on-failure` treats as a successful shutdown — so the service stayed dead and the 26th TTS request failed with connection refused. The leak workaround was silently disabling the very service it was meant to protect. **Switched to `Restart=always`** in the kokoro template (and defensively in the whisper and serve templates for the same shape of bug). `RestartPreventExitStatus=127` still guards against fight-looping on a missing executable. **macOS / launchd was unaffected** — its plist uses `KeepAlive=true`, which restarts on clean exits too. To recover an existing v1.3.0 deployment without reinstalling: `sed -i 's/^Restart=on-failure/Restart=always/' ~/.config/systemd/user/voicemode-kokoro.service && systemctl --user daemon-reload && systemctl --user restart voicemode-kokoro.service`.

- **Fresh plugin installs no longer fail with "voicemode-mcp-launcher not found"** (VM-1364, [#441](https://github.com/mbailey/voicemode/issues/441)) — `.mcp.json` on `master` was switched to invoke the new `voicemode-mcp-launcher` binary (VM-1314), but the binary only exists in `master` — it isn't shipped in the latest PyPI release (8.6.1). Because Claude Code plugins install `.mcp.json` from the default branch, every fresh `claude plugin install voicemode@voicemode` produced `voicemode: voicemode-mcp-launcher - ✗ Failed to connect`. Reverted `.mcp.json` to the v8.6.1 form (`command: uv`, `args: [run, voicemode]`) so plugin installs work against the released package. The launcher invocation will be restored at the next release, alongside the published binary.
- **Provider tests no longer fail when user voicemode.env overrides TTS/STT base URLs** (VM-1138, [#370](https://github.com/mbailey/voicemode/pull/370)) -- `tests/test_providers.py` (and friends) now isolate themselves from the user's `~/.voicemode/voicemode.env`, so `VOICEMODE_TTS_BASE_URLS` / `VOICEMODE_STT_BASE_URLS` overrides on the dev machine no longer break the suite.
- **Opus playback no longer truncates the tail** -- Pad trailing silence on opus output to prevent the last frame being clipped.
- **Kokoro install pinned to fork with opus tail fix** -- `voicemode service install kokoro` now installs from `ai-cora/Kokoro-FastAPI` until the fix lands upstream.

## [8.6.1] - 2026-04-21

### Fixed

- **Tmux auto-focus no longer steals pane focus** -- When `VOICEMODE_AUTO_FOCUS_PANE` is enabled, converse now only raises the agent's tmux window without changing which pane has focus. Previously, `select-pane` was called alongside `select-window`, which would yank the cursor away from whatever pane the user was working in — especially disruptive in multi-pane layouts.

## [8.6.0] - 2026-04-16

### Added

- **Auto-focus tmux pane on converse** (VM-922) -- Set `VOICEMODE_AUTO_FOCUS_PANE=true` to automatically focus the agent's tmux pane when converse acquires the conch. Supports multi-session setups via `switch-client`, and respects a `focus-hold` sentinel so other tools (e.g. show-me) can temporarily suppress focus changes. New `VOICEMODE_FOCUS_HOLD_SECONDS` setting. See the Multi-Agent Voice section in the configuration guide.
- **Restored `voicemode connect auth` CLI commands** (VM-992) -- `voicemode connect auth login`, `logout`, and `status` are back after the VM-958 legacy cleanup. `login` opens an Auth0 browser flow (or prints the URL with `--no-browser`); `status` shows account, token expiry, and refresh state.

### Fixed

- **ESC during converse no longer kills the MCP server** (VM-1026, [#337](https://github.com/mbailey/voicemode/issues/337), [#339](https://github.com/mbailey/voicemode/pull/339)) -- Pressing ESC while a `converse` call was in flight used to take the entire voicemode MCP server offline, requiring `/mcp` reconnect. The tool now catches `CancelledError`, cleans up audio state, and returns control to Claude without bringing the server down.
- **Circular import in changelog/release_notes under pytest 9** -- Deferred `voice_mode.resources.changelog` import inside `release_notes_prompt` so `tests/test_changelog_resource.py` collects cleanly under pytest 9's stricter import rules. No behavioural change; the resource is still registered at import time.
- **Star notification failures on multiline bios** -- GitHub user bios containing newlines no longer break the star notification script.

### Changed

- **Channel server extracted to its own plugin** -- The bundled `channel/` TypeScript server has been removed from this repo and now lives at [mbailey/voicemode-channel](https://github.com/mbailey/voicemode-channel). Install with `claude plugin install voicemode-channel@mbailey` to receive inbound voice calls from phone or web app clients.

### Removed

- **Legacy VoiceMode Connect Python integration** (VM-958) -- Removed the Python-based WebSocket client, agent registry, inbox symlinks, and filesystem message delivery that pre-dated the Claude Code channel system. Superseded by the `voicemode-channel` plugin.
  - Deleted: `voice_mode/connect/`, `voice_mode/connect_registry.py`, `voice_mode/tools/connect_status.py`, 10 Connect hook scripts + JSON configs, 11 Connect test files, `docs/connect/`, Connect service templates.
  - Cleaned: `config.py` (`CONNECT_ENABLED`, `CONNECT_WS_URL`, `CONNECT_USERS`, etc.), `cli.py` (`voicemode connect` command group — `connect auth` subcommands restored separately by VM-992), `server.py` (Connect WebSocket lifespan handler), `service.py` (`connect` service entry).
- **Stale Connect hook references from `plugin.json`** (VM-958) -- Cleaned up dangling hook entries left behind by the legacy Connect removal.

## [8.5.1] - 2026-03-14

### Added

- **Show-me plugin in marketplace** - Added show-me as an external plugin (source: mbailey/show-me) to the VoiceMode plugin marketplace

### Fixed

- **Pass WHISPER_LANGUAGE config to STT API** ([#253](https://github.com/mbailey/voicemode/pull/253) by @htrex) - The `VOICEMODE_WHISPER_LANGUAGE` config existed but was never passed to the transcription API. Local whisper.cpp defaults to English when no language parameter is given, producing incorrect transcriptions for non-English audio. Now passes `language="auto"` explicitly to whisper.cpp and handles the OpenAI API difference (omit parameter for auto-detect)

### Changed

- **Parallel tool calls guidance** - VoiceMode skill now documents the "speak + act in parallel" pattern for zero dead air during voice conversations, with examples of when to use parallel vs sequential tool calls

## [8.5.0] - 2026-03-08

### Added

#### PermissionRequest Notification Sound (VM-892)

- **PermissionRequest hook event** - Plays an audio notification when Claude Code needs user approval for a tool, so you don't miss permission prompts while away from the screen
- **Bypasses conch lock** - PermissionRequest sounds play even during active voice conversations, ensuring you always hear when approval is needed

#### Mute Converse Sounds (VM-898)

- **Auto-mute voicemode converse tool sounds** - PreToolUse/PostToolUse sounds are automatically suppressed for the voicemode converse tool (both local and Connect variants), since voice conversations provide their own audio feedback. Other tool use sounds still play during voice conversations, making them more meaningful — they indicate something is happening that you wouldn't otherwise hear

## [8.4.0] - 2026-03-04

### Added

#### Soundfont Toggle (VM-312)

- **`voicemode soundfonts on/off/status` CLI commands** - Session-scoped soundfont toggle using a sentinel file for zero-overhead checking. Disable tool-use sounds without editing config files
- **`--config` flag for persistent toggle** - `soundfonts on/off --config` also updates `voicemode.env` so the setting persists across restarts
- **Environment variable awareness** - Status shows the effective state from both sentinel file and `VOICEMODE_SOUNDFONTS_ENABLED` env var, warning when they conflict
- **Hooks installation status** - `soundfonts status` now shows whether hooks are installed, replacing a static tip message

#### Connect Lifecycle Hooks (VM-816, VM-820)

- **SessionEnd cleanup hook** (VM-820) - Automatically removes inbox-live symlink and session identity file when a Claude Code session ends; subagent-safe (only team leads clean up)
- **Inbox-live symlink validation** (VM-816) - `connect_status` validates that inbox-live belongs to the current session's team before setting "available" presence, preventing cross-session message routing

#### Shell Completions (VM-832)

- **Context-aware hook completions** - `hooks add` only suggests hooks not yet installed; `hooks remove` only suggests installed hooks

#### Documentation (VM-242)

- **Soundfonts guide** - New `docs/guides/soundfonts.md` covering usage, directory structure, sound lookup order, customization, and troubleshooting
- **CLI reference updates** - Added soundfonts and claude hooks commands to `docs/reference/cli.md`
- **Environment reference updates** - Added `VOICEMODE_SOUNDFONTS_ENABLED` and `VOICEMODE_HOOK_DEBUG` to `docs/reference/environment.md`

### Changed

- **Connect status queries gateway** (VM-826) - `voicemode connect status` now opens a short-lived WebSocket to the gateway for real-time presence state instead of reading stale local files. Falls back to local state when gateway is unreachable
- **Agent-only presence model** (VM-822, VM-824) - Presence is now entirely agent-driven via the `connect_status` MCP tool. Removed standalone daemon model (`connect up/down`), filesystem user scanning, and fallback to scanning `~/.voicemode/connect/users/`
- **Idempotent soundfont config updates** - `soundfonts on/off --config` skips writes when the value is already correct
- **Config env sync** - `voicemode.env` updates now also sync `os.environ`, eliminating stale environment warnings

### Fixed

- **Hibernation-friendly keepalive** - Send literal `"ping"` text instead of JSON `{ type: "heartbeat" }` for WebSocket keepalive. The Durable Object's auto-response handles `"ping"→"pong"` during hibernation without waking the DO, eliminating ~2 storage reads per 25-second heartbeat cycle
- **Ghost contacts on dashboard** (VM-822) - Stopped the Connect client from announcing all users found in `~/.voicemode/connect/users/` on WebSocket connect. Each agent now only announces its own registered identity
- **Stale inbox-live symlink routing** (VM-816) - Concurrent sessions no longer risk routing messages to the wrong agent's team inbox

### Removed

- **`voicemode agent` CLI command group** (VM-828) - Legacy tmux-based agent management (~900 lines) that predated the plugin-based agent system. Noted as removed in 8.3.0 but code remained
- **`voicemode history` commands** (VM-830) - Broken load/search/play commands that overlapped with exchanges
- **`voicemode version` command** (VM-830) - Redundant with `--version` flag
- **`voicemode update` command** (VM-830) - Over-complex; users should use `uv`/`pip` directly
- **`voicemode diag dependencies`** (VM-830) - Redundant with `voicemode deps`
- **`voicemode connect up/down` commands** (VM-824) - Replaced by agent-driven presence via `connect_status` MCP tool

## [8.3.0] - 2026-02-24 - Happy 1st Birthday, Claude Code!

_February 24, 2026 — One year since Claude Code launched. This release celebrates with
VoiceMode Connect: make inbound voice calls to your Claude Code agents from anywhere._

### Added

#### VoiceMode Connect — Inbound Voice Calls

- **connect_status MCP tool** (VM-770) - Manage agent presence directly from Claude Code conversations; always-on visibility on the voicemode.dev dashboard
- **Auto-connect on startup** (VM-766) - WebSocket connection established automatically when the MCP server starts, so agents appear online without manual steps
- **Deterministic device ID and scoped capabilities** (VM-768) - Stable device identity across restarts with fine-grained capability declarations
- **User-based mailbox system** (VM-724) - Modular Connect architecture with per-user message routing, replacing the previous monolithic approach
- **OS keychain credential storage** (VM-720) - Credentials stored securely via the `keyring` library with automatic fallback for headless/SSH environments
- **Wakeable agent registration** (VMD-104) - Agents register as wakeable on the Connect gateway, enabling inbound calls to start conversations
- **Configurable wake command** (VM-712) - Set a custom command to run when your agent receives an inbound wake-up call
- **`connect up/down` commands** (VM-734) - Simple commands to announce availability and watch for incoming calls, replacing the old standby workflow
- **Idempotent connect_status with auto-registration** - Calling connect_status multiple times is safe and automatically registers the agent if needed
- **Username parameter for explicit identity** - Override auto-detected username when needed for multi-account setups
- **OAuth callback page styled with Ink & Seal theme** - Polished dark-themed authentication flow

#### Hook-based Connect Architecture (VM-802)

- **Mid-conversation message delivery** (Phase 1) - PostToolUse hook delivers incoming messages while the agent is actively working, not just between turns
- **Agent wake-up on pending messages** (Phase 2) - Stop hook checks for pending messages when the agent goes idle, triggering wake-up if calls are waiting
- **Session identity with fallback chain** (Phase 3) - SessionStart hook establishes agent identity using session files, environment variables, or user prompts
- **Wake-from-idle** (Phase 5) - TeamCreate hook and session store enable agents to wake from idle state when receiving inbound calls
- **Automatic away presence** - Agents downgrade to "away" status when wake-from-idle is not available, giving callers accurate availability info
- **Lazy WebSocket connections** - WebSocket only connects when needed, removing the Teams feature dependency
- **Connect hooks as VoiceMode plugin** - All Connect hooks ship as part of the VoiceMode plugin, no manual settings.json editing required

### Changed

- **Default VAD aggressiveness raised to 3** (GH-248) - Level 2 caused ~93% false positive speech detection on MacBook Pro mics, preventing silence detection from triggering. Level 3 eliminates false positives while maintaining good speech detection
- **Default Kokoro voice changed to af_river** - Replaced af_nicole with af_river in recommended voice lists for a more natural sound
- **Auth commands moved to `connect auth` subgroup** (VM-744) - `voicemode connect auth login/logout` for clearer command organization
- **Kokoro memory leak mitigation** (VM-358) - Default `KOKORO_MAX_REQUEST=25` and `UVICORN_LIMIT_MAX_REQUESTS` in service templates to auto-restart workers before memory grows unbounded
- **Auth token moved to Authorization header** (VM-784) - WebSocket authentication uses standard Authorization header instead of URL parameter for improved security
- **Connect wire protocol aligned with gateway spec** (VMD-124) - Python client updated to match the VMD-124 gateway wire protocol for reliable cross-platform messaging
- **Credential store defaults to plaintext with singleton cache** - More reliable across platforms than keychain-first approach, with automatic fallback for headless environments
- **FastMCP pinned to <3** (VM-742) - Avoids breaking changes in FastMCP 3.0 until migration is complete
- **Project name separated from user identity** - Configuration now cleanly distinguishes between project context and user identity

### Fixed

- **Delivery confirmation sent to wrong user** (VM-762) - Delivery receipts were going to the message recipient instead of the sender
- **User lookup by display_name** - Match users by display_name when username lookup fails, fixing cases where names differ between systems
- **Simultaneous agent speech** - Conch now properly prevents multiple agents from speaking at the same time in multi-agent setups
- **Listen duration timing overrides** (VM-746) - Agents can no longer accidentally override silence detection timing defaults
- **Register race condition on startup** - Resolved a race condition where agents could fail to register as available during rapid startup sequences
- **Claude Code inbox format** - Fixed message format for live delivery to match Claude Code's expected inbox structure
- **WebSocket connection state in connect_status** - Properly await WebSocket connection before checking state, preventing false "disconnected" reports
- **Session ID discovery** - Falls back to session file scanning when CLAUDE_SESSION_ID is not available in the MCP environment
- **Username auto-discovery** - Automatically discovers username from session files instead of prompting users in hooks
- **Consistent auth login guidance** - All Connect error messages now include clear instructions for running `voicemode connect auth login`
- **Input sanitization and lifespan error handling** - Improved robustness of the MCP server startup and shutdown lifecycle
- **VOICEMODE_CONNECT_ENABLED guard** - Hook scripts now check the feature flag before executing, preventing unexpected Connect behavior when disabled

### Removed

- **Claude Code agent templates** - Removed built-in agent templates in favor of the plugin-based agent system
- **Standby command** (VM-734) - Replaced by the simpler `connect up/down` workflow
- **MCP connect tools module** (VM-724, VM-734) - Connect functionality moved to hook-based architecture; the old MCP tools module has been removed
- **Wakeable terminology** (VM-724) - Renamed to "available" throughout the codebase for clarity

## [8.2.0] - 2026-02-14

### Added

- **STT Prompt for Vocabulary Biasing** - Set `VOICEMODE_STT_PROMPT` to hint Whisper on frequently misrecognized words (e.g., proper nouns, technical terms)
- **Claude Code Hooks CLI** (VM-618) - `voicemode claude hooks add/remove/status` to manage soundfont hooks without manual JSON editing
- **VoiceMode Connect Device Visibility** (VM-633) - WebSocket connection shows your device on the voicemode.dev dashboard with online/offline status
- **Latest Audio Symlinks** (VM-614) - `~/.voicemode/audio/latest-tts.*` and `latest-stt.*` symlinks for quick access to most recent recordings
- **VoiceMode Marketplace** - `claude install voicemode@voicemode` plugin distribution via marketplace
- **VoiceMode Connect Skill** (VM-595) - Bundled skill and documentation for remote voice via mobile/web clients

### Fixed

- **Soundfonts silently disabled for all users** - Hook receiver returned false when `VOICEMODE_SOUNDFONTS_ENABLED` was commented out (the default) instead of falling through to enabled
- **Whisper CoreML hang on M1 Max** (VM-640) - Startup timeout (120s) with auto-fallback to Metal-only when CoreML compilation hangs on incompatible hardware
- **webrtcvad broken with setuptools>=81** - Switched to `webrtcvad-wheels` fork which uses `importlib.metadata` instead of removed `pkg_resources`
- **Hook receiver not installed** (VM-621) - `voicemode claude hooks add` now installs the bash hook receiver and symlinks it correctly
- **Connect auto-enabled by default** (VM-633) - Changed `CONNECT_AUTO_ENABLED` to default false so devices don't appear on dashboard without opt-in

## [8.1.0] - 2026-02-02

### Added

- **VoiceMode Connect** (VM-549, VM-561)
  - Remote voice control via voicemode.dev mobile and web apps
  - `voicemode connect login` - OAuth authentication with PKCE flow
  - `voicemode connect logout` - Clear stored credentials
  - `voicemode connect status` - Check connection and auth status
  - `voicemode connect standby` - Wait for remote wake commands
  - Connect service for launchd - run at startup with `voicemode service connect enable`
  - Heartbeat thread keeps connection alive during standby

- **Agent Management** (VM-559, VM-589)
  - Multi-agent support with dedicated config directories per agent
  - `voicemode agent start <name>` - Start a named agent in tmux
  - `voicemode agent stop <name>` - Gracefully stop an agent
  - `voicemode agent status <name>` - Check agent state
  - `voicemode agent send <name> <message>` - Send message with auto-start
  - `--agent` option for standby to target specific agent on wake
  - `--wake-message` option for custom initial messages

### Fixed

- **Agent Reliability**
  - Send multiple Ctrl-C signals to reliably stop Claude Code
  - Poll for readiness before sending messages
  - Pass initial message directly to claude command

## [8.0.8] - 2026-01-29

### Changed

- **System Audio Converted to MP3**
  - Converted system message audio files from WAV to MP3
  - Reduced package size (~200KB to ~36KB for system audio)

## [8.0.7] - 2026-01-29

### Fixed

- **Soundfonts Not in PyPI Package** (GH-223)
  - Added `artifacts` setting to sdist build target in pyproject.toml
  - MP3/WAV files were being excluded from sdist due to .gitignore
  - PyPI wheels built from sdist now include all soundfont audio files

## [8.0.6] - 2026-01-29

_Note: Fix not committed - use 8.0.7_

## [8.0.5] - 2026-01-29

### Fixed

- **Soundfonts Package Structure** (GH-223)
  - Added `__init__.py` files to data directories for `importlib.resources` discovery

_Note: Audio files missing from PyPI due to sdist build issue - use 8.0.6_

## [8.0.4] - 2026-01-29

_Note: Fix files not committed - use 8.0.6_

## [8.0.3] - 2026-01-29

### Changed

- **Soundfonts Directory Renamed** (GH-223, GH-224)
  - Package-managed soundfonts directory renamed from `default` to `voicemode`
  - Soundfonts now sync from package on every init (auto-updates with new releases)
  - Migration from old `default` directory handled automatically
  - User customizations via `current` symlink are preserved

### Fixed

- **Plugin Hook Path**
  - Fixed path to hook receiver for PreCompact in claude-plugin

## [8.0.2] - 2026-01-25

### Added

- **DJ Status Line Output** (VM-219)
  - `voicemode dj status --line` (or `-l`) for compact tmux status bar format
  - Shows track/chapter, position, and remaining time with color warnings
  - Replaces need for external tmux-mpv-status script
  - [Documentation](docs/reference/dj/tmux-status.md)

### Fixed

- **DJ Chapter Titles Not Displaying**
  - Fixed uppercase metadata key handling (mpv returns `TITLE` not `title`)
  - Chapter titles from FFmetadata files now display correctly in status output

## [8.0.1] - 2026-01-25

### Fixed

- **CLI Import Error** (GH-217)
  - Fixed broken import in status.py that prevented CLI commands from running
  - Removed unused LIVEKIT_PORT reference that was leftover from LiveKit removal

## [8.0.0] - 2026-01-25

### Added

- **VoiceMode DJ** (VM-406, VM-457, VM-377)
  - Background music playback for voice sessions with track-level control
  - `voicemode dj play/stop/pause/resume/status` for core playback
  - `voicemode dj next/prev/volume` for navigation and volume control
  - `voicemode dj find` and `voicemode dj library scan/stats` for music library
  - Automatic audio ducking during TTS - lowers music volume when speaking
  - Configurable default volume via `VOICEMODE_DJ_VOLUME` environment variable
  - Configurable duck amount via `VOICEMODE_DJ_DUCK_AMOUNT` (default: 20%)

- **Music For Programming Playback** (VM-369, VM-386, VM-400, VM-480, VM-481)
  - [Music For Programming](https://musicforprogramming.net) is a curated series of mixes for coding
  - `voicemode dj mfp list` shows available episodes with local chapter status
  - `voicemode dj mfp play <episode>` plays an episode with chapter navigation
  - `voicemode dj next/prev` skips between tracks within an episode
  - Chapter files bundled in package with automatic distribution on first play
  - Three-tier chapter lookup: local cache → bundled package → GitHub repository
  - `voicemode dj mfp sync` for checksum-based sync (preserves user modifications)

- **Support for All Claude Products** (VM-434, VM-458, VM-462)
  - VoiceMode now works with Claude.ai, Claude Desktop, Claude Cowork, and Claude Mobile
  - New `voicemode serve` command exposes VoiceMode as HTTP MCP server
  - **Transport options:**
    - `--transport` / `-t` to select protocol: `streamable-http` (default) or `sse`
    - `streamable-http` uses `/mcp` endpoint (recommended)
    - `sse` uses `/sse` endpoint (deprecated, shows warning)
  - **Security options:**
    - `--allow-anthropic` to allow Anthropic's outbound IP ranges (160.79.104.0/21)
    - `--allow-tailscale` to allow Tailscale network ranges (100.64.0.0/10)
    - `--allow-ip` to add custom CIDR ranges to allowlist (repeatable)
    - `--allow-local/--no-allow-local` to control localhost access (default: true)
    - `--secret` for URL path authentication (endpoint becomes `/{base}/{secret}`)
    - `--token` for Bearer token authentication
    - Defense in depth: IP allowlist and token auth can be combined
  - **Operational features:**
    - Access logging with X-Forwarded-For header support for proxy deployments
    - Environment variable configuration via `voicemode.env`
    - `VOICEMODE_SERVE_TRANSPORT`, `VOICEMODE_ALLOW_TAILSCALE` env vars

- **Multi-Agent Voice Coordination** (VM-399, VM-404, VM-405)
  - Conch lock file at `~/.voicemode/conch` signals when voice conversation is active
  - `wait_for_conch` parameter allows agents to wait for their turn to speak
  - Sound effect hooks automatically mute during voice exchanges
  - Atomic try_acquire with stale lock detection for crash recovery
  - Prevents notification sounds from disrupting voice recordings

- **Auto-Install Voice Services**
  - Whisper and Kokoro services automatically installed during `voice-mode-install`
  - New `install.sh` curl|bash script for quick setup
  - Streamlined first-time setup experience

### Fixed

- **MFP Episode References** (VM-376)
  - Removed invalid episode 76 reference from documentation
  - Updated all docs to use episode 49 as the default example

### Removed

- **LiveKit Support** (VM-353)
  - Removed LiveKit room-based real-time communication feature
  - Removed web frontend (Next.js app for LiveKit UI)
  - Removed `livekit` CLI command group and all subcommands
  - Removed `transport` and `room_name` parameters from converse tool
  - Removed service templates for LiveKit and frontend services
  - Local microphone transport remains the default and only transport option
  - **Impact**: Users who set up LiveKit integration will need to use local microphone instead

## [7.4.1] - 2026-01-17

### Fixed

- **Kokoro Install on Fresh Systems** (VM-411, GH-145, GH-188)
  - Fixed installation failing on fresh systems (Linux and macOS) due to missing venv
  - Installer now creates virtual environment automatically before running uv install
  - Resolves "No virtual environment found" error on PopOS/Ubuntu 24, Arch Linux, and macOS

## [7.4.0] - 2026-01-06

### Changed

- **Soundfonts enabled by default** (VM-329)
  - Audio feedback during tool calls now works out of the box
  - Disable with `VOICEMODE_SOUNDFONTS_ENABLED=false` in `~/.voicemode/voicemode.env`

- **Plugin directory structure** (VM-329)
  - Hook receiver moved to `scripts/` per Claude Code plugin conventions
  - `hooks/` now contains only configuration files

- **Release automation**
  - `make release` now updates plugin version to `{version}p0` automatically
  - Plugin-only changes can bump to p1, p2, etc. without package release

## [7.3.0] - 2026-01-06

### Added

- **Unified Status Command** (VM-304)
  - New `voicemode status` command shows status of all VoiceMode services at once
  - Displays Whisper, Kokoro, and LiveKit service states in a single view

- **Kokoro Model Download Progress**
  - Show startup status when Kokoro is downloading models
  - Better visibility during first-time service initialization

### Changed

- **Streamlined SKILL.md** (VM-303)
  - Reduced skill file from 646 lines to under 150 lines
  - Added First-Time Setup section for new users
  - Added MCP vs CLI guidance and best practices
  - More focused and actionable content

- **Plugin Distribution**
  - Removed marketplace - now use `mbailey/claude-plugins` repository
  - Updated claude-plugin version
  - Added script to prepare for reinstall

### Removed

- **Deprecated Install Script** (VM-329)
  - Use `uvx voice-mode-install` instead

### Documentation

- **MacBook Portable Mode Guide**
  - Added guide for running VoiceMode with MacBook lid closed
  - Covers clamshell mode configuration and external display setup

- **Improved Troubleshooting**
  - Better slash command failure recovery guidance

## [7.2.0] - 2026-01-06

### Fixed

- **STT Timeout Increased to 60s** (VM-325)
  - Whisper sometimes takes longer than 30s for complex or longer audio
  - Increased default STT timeout from 30s to 60s to prevent transcription failures
  - A future release will make this configurable via `voicemode.env`

- **Test Isolation for LaunchAgents** (VM-310)
  - Tests no longer write plist files to real `~/Library/LaunchAgents` directory
  - Prevents test pollution of user's system configuration

### Changed

- **CLI Simplification** (VM-305, VM-306)
  - Removed deprecated `voicemode claude` command group (use Claude Code hooks instead)
  - Removed deprecated `voicemode audio` command group
  - Moved `transcribe` command to top-level: `voicemode transcribe` (was `voicemode audio transcribe`)

- **Plugin Structure**
  - Moved skill file to `skills/voicemode/SKILL.md` for better organization
  - Updated plugin packaging and configuration

### Added

- **Conversation History Search** (VM-279)
  - New SQLite FTS5-based search for conversation history
  - Enables fast full-text search across past voice conversations

- **Installer Testing Improvements** (VM-279)
  - Added `--gui` flag to test-installer.sh for GUI mode testing
  - Added `--test-mode` flag for automated testing scenarios

### Documentation

- **Plugin Skill Improvements** (VM-266)
  - Enhanced VoiceMode plugin skill with installation guidance
  - Better onboarding experience for new users

## [7.1.2] - 2025-12-27

### Added

- **Claude Code Skill Loading in Voice Conversations** (VM-286)
  - Added voice_skills_instructions to converse tool to ensure skills are checked during voice interactions
  - Voice requests arrive as tool results rather than user messages, causing skill triggers to be missed
  - New BLOCKING REQUIREMENT instructs Claude to check for relevant skills before acting on voice requests
  - Example: Saying "search for tasks" now properly triggers the taskmaster skill

## [7.1.1] - 2025-12-25

### Fixed

- **Whisper Thread Configuration**
  - Fixed Whisper decode failures on VMs with fewer than 8 CPU cores
  - Replace hardcoded 8 threads with dynamic CPU detection (sysctl on macOS, nproc on Linux)
  - Added `VOICEMODE_WHISPER_THREADS` environment variable for manual override
  - Added missing `--convert` flag to whisper-server startup for automatic audio format conversion

### Changed

- **Plugin Architecture** (VM-227)
  - Simplified plugin slash commands structure
  - Improved hooks.json format

### Documentation

- **Installer Testing Guide** (VM-276)
  - Added comprehensive guide for testing VoiceMode installer on Tart VMs
  - Fixed installer test script for local VM testing

## [7.1.0] - 2025-12-25

### Added

- **VoiceMode Plugin for Claude Code** (VM-227)
  - Install via: `/plugin marketplace add mbailey/voicemode` then `/plugin install voicemode`
  - Includes MCP server integration, slash commands, skill, and hooks
  - Commands: `/voicemode:install`, `/voicemode:converse`, `/voicemode:status`, `/voicemode:start`, `/voicemode:stop`
  - Self-contained hook receiver for soundfont support out of the box
  - No manual configuration needed - hooks work automatically

- **Non-Interactive Installer Mode** (VM-265)
  - Added `--yes` / `-y` flag for unattended installation
  - Added `--no-local-services` flag to skip Whisper/Kokoro installation
  - Added `--model` flag to specify Whisper model
  - Auto-detects non-interactive environment and warns if --yes not specified
  - Auto-installs Homebrew in non-interactive mode if needed
  - Enables Claude Code automation and CI/CD pipeline installation

- **Fast Hook Receiver with Enhanced Soundfont Support** (VM-258)
  - New voicemode-hook-receiver script for improved performance
  - Enhanced soundfont structure support
  - Optimized hook handling for faster responses

- **Audio Compression Improvements** (VM-240, VM-245)
  - Compress STT audio uploads to reduce bandwidth usage
  - Skip audio compression for local STT endpoints (no need for compression on localhost)
  - Configurable STT save format via `VOICEMODE_STT_SAVE_FORMAT` environment variable
  - Save full-quality WAV files while using compressed upload for remote endpoints

- **Detailed Timing Metrics** (VM-244)
  - Added detailed timing metrics for STT/TTS transcode operations
  - Configurable metrics output levels (minimal, summary, verbose)
  - Better visibility into performance characteristics

### Fixed

- **Multiline Environment Variable Corruption** (VM-268)
  - Fixed `voicemode whisper model` command corrupting multiline values in voicemode.env
  - Preserves VOICEMODE_PRONOUNCE and other multiline quoted variables correctly
  - Prevents whisper server from falling back to wrong model after config update

- **Benchmark Script** (VM-258)
  - Use stdin for `claude -p` in benchmark script
  - Improved benchmark reliability

- **Audio Quality Preservation** (VM-240)
  - Ensure full-quality WAV files are saved even when using compressed upload
  - Prevents quality loss in local audio archives

- **Homebrew Tools PATH**
  - Extended PATH in MCP server startup to include Homebrew bin directories
  - Fixes FFmpeg not found when running as MCP server

### Removed

- **Benchmark Script** - Removed claude-hooks/benchmark-hooks.sh (development testing only)

### Changed

- **Documentation** (VM-232)
  - Improved configuration guide clarity
  - Added Claude Code permissions section to configuration guide
  - Removed duplicate command reference (clarified /permissions is alias for /allowed-tools)

- **Code Quality**
  - Normalized indentation in hook receiver
  - Fixed log file path in hook receiver
  - Updated skill for batching announcements and Bash commands

- **CI/CD**
  - Added ffmpeg to test dependencies for better test coverage

## [7.0.1] - 2025-12-03

## [7.0.0] - 2025-11-27

### ⚠️ BREAKING CHANGE

- **Pronunciation System Replaced** (VM-183)
  - Old YAML-based pronunciation files are no longer loaded
  - Rules now defined via environment variables (VOICEMODE_PRONOUNCE)
  - New compact one-line format: `DIRECTION pattern replacement # description`
  - Default rules included for JSON, YAML, and API
  - **Migration**: Convert YAML rules to env var format in voicemode.env (or other files)

### Fixed

- **Kokoro Service PATH for uv Curl Installer** (VM-221)
  - Added `~/.local/bin` to Kokoro launchd plist PATH
  - Fixes Kokoro service startup when uv is installed via curl instead of Homebrew

- **TTS Speed Configuration**
  - Standardized TTS speed config to match codebase patterns
  - Added helpful error message when TTS speed from env var is invalid

### Refactored

- **Removed Unused Opuslib Code** (VM-185)
  - Removed opuslib code that logged confusing warnings on every run
  - Cleaner startup experience

## [6.2.0] - 2025-11-25

### Added

- **Python 3.14 Support** (VM-217)
  - VoiceMode now supports Python 3.14
  - LiveKit dependencies made optional to avoid compatibility issues
  - LiveKit functionality requires manual installation of livekit package

### ChangedS

- **Documentation Updates**
  - Getting started guide now uses `uvx voice-mode-install` for installation
  - Simplified installation instructions with uvx approach

### Fixed

- **ReadTheDocs Build System**
  - Restored `docs/gen_pages.py` to fix ReadTheDocs builds
  - Documentation builds now working correctly

- **Dependency Management**
  - Added aiohttp as core dependency for async HTTP operations
  - Prevents missing dependency errors during normal operation

- **LiveKit Optional Support**
  - `--help` flag now works on LiveKit commands without LiveKit installed
  - LiveKit tests automatically skipped when package not installed
  - Uses `pytest.importorskip` for proper test dependency handling

- **Test Reliability**
  - Skipped flaky TTS test to improve CI reliability

- **Linux systemd Service Template** (VM-212, fixes #113)
  - Refactored Linux installation to use template-based approach matching macOS
  - Updated systemd template from v1.0.0 to v1.1.0
  - Template now uses `{START_SCRIPT_PATH}` placeholder instead of direct binary invocation
  - Eliminates template drift by making template the source of truth
  - Linux installer now loads and processes template like macOS does
  - Consistent cross-platform service management architecture
  - Resolves issue where template file was outdated and unused

## [6.1.1] - 2025-11-11

### Fixed

- **TTS Fallback for System Messages** - Fixed play_system_audio TTS fallback behavior
  - Changed incorrect `initial_provider=None` parameter to `model="tts-1"`
  - Ensures TTS model is properly specified when falling back from audio files
  - Fixes issue where system messages could fail if audio files were missing
  - Affects wait/repeat commands and other system audio playback

### Added

- **Comprehensive Wait/Repeat Test Suite**
  - Added 291 lines of test coverage for wait and repeat functionality
  - Tests for play_system_audio with audio files and TTS fallback
  - Command detection tests for wait and repeat phrases
  - Integration tests for complete wait/repeat flows
  - Edge case coverage for error conditions

## [6.1.0] - 2025-11-10

### 🎉 Major Features

#### **Voice Control Commands - "Repeat" and "Wait"** (VM-199)

VoiceMode now understands natural voice commands during conversations:

- **"Repeat" Command**: Say phrases like "could you repeat that?" or "say that again" to replay the last message
- **"Wait" Command**: Say "wait a minute" or "hold on" to pause the conversation for 60 seconds
- **Instant Feedback**: Pre-recorded audio responses provide immediate confirmation (no TTS delay)
- **Natural Phrases**: Recognizes multiple variations: "repeat please", "one more time", "wait a sec", "give me a moment"
- **Smart Detection**: Strips punctuation and normalizes text for reliable phrase matching
- **Privacy-First**: System messages use local audio files - no cloud processing for these commands

### Added

- **Pre-Recorded System Audio Messages**
  - Bundled audio files for instant system feedback (no TTS latency)
  - "Repeating" - confirms replay request
  - "Waiting one minute" - acknowledges pause request
  - "Ready to listen" - signals end of wait period
  - Fallback to TTS if audio files unavailable
  - Audio stored in `voice_mode/data/soundfonts/default/system-messages/`

- **Claude Code Skill for VoiceMode** (VM-210)
  - New SKILL.md with comprehensive voice interaction instructions
  - Triggers on "voice mode" or "voicemode" mentions
  - Includes parallel operation guidelines for natural conversations
  - Documents all CLI commands and MCP tool usage

### Fixed

- **Concurrent Audio Playback** (VM-208)
  - Replaced blocking audio calls with queue-based NonBlockingAudioPlayer
  - Multiple VoiceMode instances can now play audio simultaneously
  - System audio mixer properly handles concurrent streams
  - Fixed chime audio normalization (int16 to float32 conversion)
  - Works seamlessly with Core Audio (macOS) and PulseAudio (Linux)

- **CI/CD Improvements**
  - Test installer workflow now restricted to master branch and version tags
  - Prevents confusing "failure" status on feature branches

### Changed

- **Unified Audio System**
  - All audio playback now uses NonBlockingAudioPlayer
  - Consistent audio handling for chimes, system messages, and replays
  - Better integration with system audio mixers

- **Communication Guidelines** (VM-210)
  - Parallel operations now default behavior (speak while acting)
  - Ask questions one at a time for clarity in voice interactions
  - Updated skill trigger phrases to include "voice mode"

### Refactored

- **Converse Tool Architecture** (VM-202)
  - Eliminated 120 lines of duplicate code between speak-only and conversation modes
  - Single unified flow with conditional STT execution
  - Maintains identical functionality with simpler codebase
  - Easier to maintain and extend with new features

### Developer

- Added `scripts/compare-voice-modes.sh` for testing voice services against cloud

## [6.0.5] - 2025-10-27

### Added

- **Makefile Target** - New `make run-installer` for quick logo preview
  - Runs installer from source with --dry-run
  - Shows logo and output without installing anything

### Fixed

- **Installer Logo Alignment** - Fixed box drawing character alignment
  - Removed emoji that caused terminal width inconsistencies
  - Adjusted spacing for perfect box alignment
  - Logo now renders correctly on all terminals

## [6.0.4] - 2025-10-27

### Added

- **Automated Installer Publishing** - voice-mode-install now publishes automatically on release
  - GitHub Actions workflow builds and publishes installer alongside main package
  - Both packages publish to PyPI when version tags are pushed
  - Supports both production and TestPyPI publishing

### Fixed

- **Installer Color** - Now uses proper Claude Code orange (ANSI color 208)
  - Changed to ANSI escape code `\033[38;5;208m` for proper orange color
  - Previous `bright_yellow` was not the correct Claude Code orange
  - Works on all 256-color terminals including xterm-256color
- **Installer Version Check** - Fixed "unable to check" latest version error
  - Changed from non-existent `uv pip index versions` command to PyPI JSON API
  - Version checking now works reliably with curl

## [6.0.3] - 2025-10-27

### Fixed

- **CLI Defaults** - Fixed CLI not respecting environment variable configuration (#75)
  - `voicemode converse` now uses DEFAULT_LISTEN_DURATION (120s) instead of hardcoded 30s
  - `voicemode converse` now uses MIN_RECORDING_DURATION from config for min-duration
  - CLI defaults now properly align with environment variable values
- **CLI Logging** - Restored INFO logging for converse command
  - `voicemode converse` now shows detailed progress output
  - Fixed regression caused by logger name standardization

## [6.0.2] - 2025-10-27

### Added

- **GitHub Star Notifications** - Receive notifications when someone stars the repository
  - Integration with ntfy.sh for push notifications
  - Automatic notification on new stargazers

### Changed

- **Logger Names** - Standardized logger names to use "voicemode" without hyphen
  - Consistent logging namespace across all modules
  - Improved log filtering and debugging experience

### Fixed

- **Converse Tool** - Simplified prompt and improved conversation continuation handling
  - Reduced prompt complexity for better LLM understanding
  - Better handling of conversation flow and context

## [6.0.1] - 2025-10-20

### Fixed

- **Installer: Architecture suffix handling** - Fixed dpkg package detection on ARM64 and other multi-arch systems
  - Package names with architecture suffixes (e.g., `python3-dev:arm64`) are now correctly detected as installed
  - Fixes false negatives where installed packages were reported as missing on ARM64 Ubuntu
  - Tested on Ubuntu ARM64 with `libasound2-dev:arm64` and `libportaudio2:arm64`

## [6.0.0] - 2025-10-16

### ⚠️ BREAKING CHANGES

- **Selective Tool Loading by Default** - Dramatically reduced token usage by loading only essential tools
  - Only `converse` and `service` tools loaded by default (2.6k tokens vs previous 26k tokens)
  - **90% reduction in MCP tool token usage** from ~26,000 to ~2,600 tokens
  - New configuration options for controlling tool loading:
    - `VOICEMODE_TOOLS_ENABLED` - Whitelist specific tools (e.g., "converse,service")
    - `VOICEMODE_TOOLS_DISABLED` - Blacklist specific tools (loads all except those listed)
  - Default: `VOICEMODE_TOOLS_ENABLED=converse,service` for minimal token footprint
  - Users who need additional tools can enable them via configuration

- **Converse Tool Parameter Renames** - Clarified listen duration parameter names
  - `listen_duration` → `listen_duration_max` (maximum recording duration)
  - `min_listen_duration` → `listen_duration_min` (minimum recording duration before silence detection)
  - Paired max/min suffixes make parameter relationship clearer

- **Audio Feedback Configuration Variable Renames** - Renamed for clarity
  - `VOICEMODE_PIP_LEADING_SILENCE` → `VOICEMODE_CHIME_LEADING_SILENCE`
  - `VOICEMODE_PIP_TRAILING_SILENCE` → `VOICEMODE_CHIME_TRAILING_SILENCE`
  - Users with custom configurations must update their environment variables

### Added

- **Comprehensive Configuration Template** - Expanded default voicemode.env template with 37 additional variables
  - Recording & VAD configuration (listen duration, silence detection, VAD aggressiveness)
  - Audio format configuration (global and per-operation format settings, bitrate controls)
  - Streaming configuration (chunk size, buffering, playback controls)
  - Event logging configuration (enable/disable, directory, rotation)
  - Pronunciation system configuration (enable, logging, privacy mode)
  - Think Out Loud mode (experimental multi-voice thinking feature)
  - Service management (auto-enable, LiveKit, frontend settings)
  - Advanced configuration (models directory, progress style, VAD debug)
  - All defaults verified to match actual code behavior

- **Tool Loading Configuration System**
  - Fine-grained control over which MCP tools are loaded
  - Whitelist mode (`VOICEMODE_TOOLS_ENABLED`) for explicit tool selection
  - Blacklist mode (`VOICEMODE_TOOLS_DISABLED`) for excluding specific tools
  - Configuration examples in default voicemode.env template
  - Documentation in tool loading architecture reference

### Changed

- Default configuration template now includes tool loading examples
- MCP tool loading optimized for Amazon Q and other token-constrained environments
- Updated documentation to reflect new default minimal tool set

### Fixed

- Converse tool description reduced to under 10,024 characters for Amazon Q compatibility (#84)
- Test suite updated to match Makefile output changes

## [5.1.9] - 2025-10-14

### Fixed

- **Whisper model size display** - Fixed incorrect size calculation in `voicemode whisper model --all`
  - Totals were showing millions of GB instead of reasonable values
  - Changed calculation to use MB values directly from registry
  - Fixes issue #81

## [5.1.8] - 2025-10-13

## [5.1.7] - 2025-10-13

## [5.1.6] - 2025-10-13

## [5.1.7] - 2025-10-13

## [5.1.6] - 2025-10-12

### Added

- **Release Management Script** - Automated script for version bumping and release preparation
- **Homebrew Auto-Installation** - Automatic detection and installation of Homebrew on macOS

### Fixed

- **dpkg False Positives** - Fixed false positive detections in dpkg checks
- **Tart VM Targets** - Added support for Tart VM testing targets

### Changed

- **Makefile Cleanup** - Reorganized and cleaned up Makefile structure

### Documentation

- **Code Reading Guide** - Added comprehensive guide for understanding voicemode converse command

## [5.1.5] - 2025-10-12

## [5.1.4] - 2025-10-12

### Added

- **voice-mode-install Package** - Standalone installer package for simplified VoiceMode setup
  - New PyPI package `voice-mode-install` provides `voice-mode-install` command
  - Handles system dependency detection and installation before main package
  - Cross-platform support for macOS, Ubuntu/Debian, and Fedora
  - Interactive prompts with smart defaults for dependency installation
  - Detects OS, distribution, and architecture automatically
  - Shows concise summary of missing system packages
  - Installs system dependencies using native package managers (brew/apt/dnf)
  - Automatically installs VoiceMode after dependencies are ready
  - Makefile targets for building, testing, and publishing installer package
  - Improved command existence checking using shutil.which

### Fixed

- **Installer Package Naming Consistency**
  - Fixed wheel filename pattern in Makefile from `voicemode_install` to `voice_mode_install`
  - Corrected package name from `voicemode-install` to `voice-mode-install` in all documentation
  - Updated README.md, CLI examples, and test scripts to use correct hyphenated name
  - PyPI package naming now consistent: `voice-mode-install` (package) → `voice_mode_install` (wheel) → `voicemode_install` (module)
  - Synchronized installer version (5.1.4) with voicemode for simpler version management

## [5.1.3] - 2025-10-12

### Fixed

- **Kokoro First-Time Installation Timeout**
  - Fixed systemd timeout error during first kokoro installation
  - Now starts kokoro manually before systemd to download models and dependencies
  - Waits for health check (max 3 minutes) before creating systemd service
  - Eliminates "timeout exceeded" errors on first install
  - Systemd service starts quickly on subsequent boots since everything is cached

## [5.1.2] - 2025-10-12

### Fixed

- **Kokoro Rust Dependency Detection**
  - Fixed `voicemode kokoro install` failing with "can't find Rust compiler" on Fedora
  - Marked Rust (cargo and rustc) as required dependencies for kokoro on Fedora
  - Previously marked as optional (ARM64 only), but sudachipy requires Rust on all architectures
  - Dependency chain: kokoro-fastapi → misaki[ja] → pyopenjtalk-plus → sudachipy
  - `voicemode deps --component kokoro` now correctly checks for Rust compiler

### Changed

- **Service Auto-Enable Default**
  - Changed `SERVICE_AUTO_ENABLE` default from `False` to `True`
  - Services now automatically enable and start after installation by default
  - Users can override with `VOICEMODE_SERVICE_AUTO_ENABLE=false` if desired
  - Improves out-of-box experience - services "just work" after installation

## [5.1.1] - 2025-10-12

### Added

- **Progress Indicator for Dependency Installation**
  - Animated braille spinner shows installation activity by default
  - New `--verbose/-v` flag for `voicemode deps` to show full package manager output
  - Friendly progress messages with emoji (📦, ✅, ❌)
  - Spinner runs in daemon thread for clean shutdown
  - Addresses user feedback about installation appearing to hang with no progress indication

### Fixed

- **Kokoro Service PATH Configuration**
  - Fixed hardcoded `/home/m/.local/bin` in systemd service file
  - Now uses dynamic user home directory expansion with `os.path.expanduser()`
  - Fixes "ModuleNotFoundError: No module named 'loguru'" and "Failed to spawn: uvicorn" errors
  - Affects any Linux user with username other than 'm'
  - Bug present since v2.16.0 (July 2025)

## [5.1.0] - 2025-10-12

### Added

- **Lazy-Loading System Dependency Management** - Complete dependency checking and installation system
  - Automatic detection and installation of system dependencies on-demand
  - Lazy dependency checking that happens when needed (core deps on converse, build deps on service install)
  - Single source of truth in `voice_mode/dependencies.yaml` for all platform dependencies
  - CLI command `voicemode deps` to check and install dependencies interactively
  - Non-interactive mode with `--yes` flag for automation
  - Component-specific checking with `--component` flag (whisper, kokoro, core)
  - Cross-platform support for Fedora, Ubuntu/Debian, and macOS
  - In-memory caching of dependency status for performance
  - WSL2-specific dependency handling (pulseaudio requirements)

### Fixed

- **ALSA Development Libraries Now Required for Core Installation**
  - Fixed installation failures on Linux due to missing ALSA headers
  - `simpleaudio` Python package requires ALSA development libraries to compile
  - Updated dependencies.yaml to mark as required:
    - Fedora: `alsa-lib-devel`
    - Ubuntu/Debian: `libasound2-dev`
  - Previously marked as optional, causing `uv tool install` failures
  - Affects all Linux platforms (native and WSL)
  - Tested on Fedora 42 ARM64

## [5.0.3] - 2025-10-05

### Fixed

- **Whisper Model Default** - Consolidated default Whisper model to single constant
  - Fixed inconsistency where CLI defaulted to `large-v2` while tool used `base`
  - All code now references `DEFAULT_WHISPER_MODEL = "base"` from config.py
  - DRY principle applied across CLI and tool implementations

## [5.0.2] - 2025-10-05

### Fixed

- **CLI Error Messages** - Display meaningful OpenAI error messages in CLI commands
  - Improved error reporting throughout CLI interface
  - Better user feedback when OpenAI API calls fail

## [5.0.1] - 2025-10-04

### Fixed

- **Version Command** - Fixed NameError caused by undefined `current_version` variable

## [5.0.0] - 2025-10-04

### Added

- **Pre-built Core ML Model Support** - Major improvement for Apple Silicon users
  - Downloads pre-built Core ML models from Hugging Face instead of building locally
  - Eliminates need for full Xcode installation (saves ~15GB disk space)
  - Significantly faster whisper model installation (minutes vs hours)
  - Automatic Core ML support detection and installation
  - Progress indicators for all model downloads

- **OpenAI Error Handling** - Clear, actionable error messages
  - Dedicated error parser for OpenAI API failures
  - User-friendly messages for quota exceeded, invalid API key, and rate limits
  - Helpful suggestions and fallback options displayed
  - Improved error reporting throughout TTS/STT pipeline

- **Whisper CLI Improvements**
  - Unified `whisper model` command as getter/setter for active model
  - Auto-restart whisper service when changing models
  - Better command organization with service groups
  - Enhanced progress bars and help text formatting
  - Default model download during whisper installation

### Changed

- **Version Display** - Now shows "VoiceMode" name and git status
- **CLI Structure** - Reorganized whisper commands for better UX
- **Installation** - Automatic Core ML support without manual configuration

### Fixed

- **WSL Detection** - Improved detection to handle WSLInterop-late
- **Error Messages** - Integration of OpenAIErrorParser for clear user feedback
- **CLI Help** - Removed redundant subcommands list from whisper service help
- **Progress Bars** - Improved formatting and reliability

### Removed

- **install_torch Parameter** - No longer needed with automatic Core ML support
- **Legacy Health Check Code** - Cleaned up leftover code from provider system refactoring

### Internal

- **Project Structure** - Cleaned up project root and reorganized files
- **Documentation** - Updated Core ML documentation with new download strategy

## [4.8.0] - 2025-10-03

### Added

- **CI Mode for Installer** - GitHub Actions integration for automated testing
  - New `--ci` flag for non-interactive installer operation
  - Automatic dependency installation and configuration
  - Status display showing installed dependencies with pass/fail indicators
  - Comprehensive system information collection for debugging

- **Enhanced Installer UX**
  - Detailed TTS error reporting with provider-specific failure information
  - Better error handling and user feedback throughout installation
  - Improved shell-specific source command display
  - Flexible working directory selection
  - Status checking for all dependencies before installation

### Fixed

- **Platform Compatibility**
  - Added Debian/Ubuntu support to installer alongside Fedora
  - Simplified Python version checking (UV manages Python installation)
  - Corrected echo escape sequence handling across different shells
  - Made pip optional since UV handles package management

### Documentation

- **Core ML Improvements**
  - Enhanced Core ML specification with pre-built model download strategy
  - Simplified voice selection guide by removing redundant examples
  - Clarified ~/claude directory usage (sandbox for testing, not projects)

## [4.7.1] - 2025-09-23

### Fixed

- **CLI Commands**
  - Fix broken whisper model install command import path after services refactoring

### Changed

- **Testing**
  - Move comprehensive help test from manual to automated testing for CI coverage

## [4.7.0] - 2025-09-22

### Fixed

- **Voice Interaction**
  - Distinguish STT connection errors from genuine "no speech detected" scenarios (#62)
  - Display detailed error messages showing attempted endpoints and specific failures
  - Fix misleading "[no speech detected]" messages when services are unavailable
  - Simplify STT function architecture from 3 layers to 2
  - Clean up "Unclosed client session" asyncio warning on startup

### Added

- **Testing**
  - Add comprehensive test coverage for STT error scenarios
  - Test connection failures, authentication errors, and fallback behavior

### Documentation

- Add troubleshooting guide index with diagnostic flowchart

## [4.6.0] - 2025-09-21

### Added

- **Streamlined Installation Experience**
  - Add OpenAI API key setup with browser integration for quick start
  - Add microphone detection before voice test
  - Improve confirmation prompts with smart defaults ([Y/n] for essential, [y/N] for optional)
  - Position OpenAI as recommended quick-start path (~3 minute setup)
  - Consolidate system dependency prompts into single confirmation

- **Documentation**
  - Add comprehensive tool loading architecture documentation
  - Improve README clarity and simplify getting started
  - Add reference documentation for internal systems

### Changed

- **Installation Flow**
  - Remove local services prompt from initial setup (moved to post-install docs)
  - Focus installation on getting users to Claude Code quickly
  - Update Claude Code configuration to use `uvx --refresh` for latest version
  - Use long flags in install script for better clarity

- **Code Organization**
  - Refactor services directory structure - flatten tools directory hierarchy
  - Move service tools up one level (services/whisper/install.py → whisper_install.py)
  - Simplify tool loading logic for uniform subdirectory handling
  - Move version utilities from tools to utils module

### Fixed

- **macOS Compatibility**
  - Fix bash completion "nosort: invalid option name" error on bash 3.2
  - Remove timeout command usage (not available on macOS by default)
  - Correct microphone device counting (filter input devices only)
  - Ensure voice test works with API keys from config files
  - Simplify voice test command for better compatibility

- **Tool Loading**
  - Handle sound_fonts subdirectory with underscore in name correctly
  - Fix installer tests after services directory restructuring

## [4.5.0] - 2025-09-18

### Added

- **Enhanced STT Logging**
  - Add comprehensive logging for speech-to-text operations
  - Log provider selection and fallback attempts
  - Include transcription details and provider info in logs

- **Configuration Management**
  - Add `voicemode config edit` command for easy configuration file editing
  - Support custom editor selection via --editor flag
  - Automatically open configuration file in default editor

- **Tool Environment Variables**
  - Replace VOICEMODE_TOOLS with VOICEMODE_TOOLS_ENABLED and VOICEMODE_TOOLS_DISABLED
  - Allow fine-grained control over tool availability
  - Support comma-separated lists for enabling/disabling specific tools

### Changed

- **Provider Selection Architecture**
  - Consolidate dual provider selection systems into single simple failover approach
  - Remove SIMPLE_FAILOVER configuration - simple failover is now the only mode
  - Simplify get_tts_config and get_stt_config to use direct configuration
  - Eliminate ~400 lines of unused provider registry selection logic
  - Provider registry now only stores endpoint info without complex selection

### Fixed

- Disable OpenAI client retries for local endpoints to avoid delays
- Fix logger name consistency (voicemode vs voice-mode) for STT logging
- Prevent test_installers from killing running voice services during tests
- Update tests to work with refactored provider system
- Resolve test failures related to new environment variables

## [4.4.0] - 2025-09-10

### Added

- **MCP Registry Support**
  - Add server.json configuration for MCP registry publication
  - Add mcp-name field to README for PyPI package validation
  - Integrate MCP registry publishing into CI/CD workflow
  - Support DNS-based namespace authentication (com.failmode/voicemode)
  - Update Makefile to sync server.json version during releases
- **Cloudflare Worker for voicemode.sh**
  - Serve install script via custom domain
  - Smart user-agent detection for CLI vs browser
  - Cached script delivery with fallback
- **Selective Tool Loading**
  - Reduce token usage by loading tools on demand
  - Implement smart tool filtering based on context
  - Add tool loading configuration options

- **Documentation Improvements**
  - Complete documentation reorganization
  - Add tutorials, guides, and reference sections
  - Improve getting-started guide with clear paths
  - Add universal installer as primary quick start
  - Archive outdated documentation

- **Three Bears Agent Support**
  - Add baby-bear, mama-bear, and papa-bear agent configurations
  - Integrate with sound fonts for agent-specific audio feedback

### Changed

- Consolidate PyPI and MCP Registry publishing workflows
- Update branch references from 'main' to 'master'
- Improve Cloudflare Worker error handling and caching
- Rename hook to hooks, stdin-receiver to receiver

### Fixed

- Fix broken documentation links after refactor
- Restore minimal claude command group for hook support
- Fix Claude settings.json path configuration

## [4.3.2] - 2025-09-03

### Fixed

- Add missing pyyaml dependency to pyproject.toml
- Remove macOS-only restriction from package
- Add Claude hooks configuration to repository settings

## [4.3.1] - 2025-09-03

### Fixed

- Minor bug fixes and improvements

## [4.3.0] - 2025-09-03

### Added

- Sound fonts with MP3 support and Three Bears sounds integration

## [4.2.0] - 2025-09-03

### Added

- **🧠 Think Out Loud Mode - AI Reasoning Made Audible**
  - Revolutionary feature that transforms AI's internal thinking into spoken performances
  - Extracts and voices Claude's reasoning blocks using multiple personas
  - Herman's Head / Inside Out style multi-voice performances for different reasoning types
  - Theditor agent that orchestrates thinking performances with distinct voices
  - Makes AI decision-making transparent and engaging through voice

- **🔊 Sound Fonts Integration - Audio Feedback for Every Action**
  - Play custom sounds for tool operations, errors, and completions
  - Filesystem-based sound font system with automatic discovery
  - Claude Code integration via receiver for hook-based audio
  - CLI command `play-sound` with theme, action, and sound selection
  - Enhances user experience with auditory feedback during operations
  - MP3 support added for 90% file size reduction over WAV
  - Recursive directory copying for complete sound font structure
  - Three Bears sound fonts for baby-bear, mama-bear, and papa-bear agents
  - Sound fonts disabled by default (VOICEMODE_SOUNDFONTS_ENABLED=false)

- **🎭 Claude Code Deep Integration**
  - Extract and analyze Claude's conversation logs in real-time
  - Access Claude's internal thinking blocks for transparency
  - CLI commands for message extraction with multiple output formats
  - Automatic context detection for Claude Code sessions
  - Foundation for advanced AI introspection features

### Changed

- **Enhanced Message Extraction**
  - Generic and flexible extraction supporting full conversations
  - Multiple output formats: full messages, text only, or thinking only
  - Better filtering by message type (user/assistant)
  - Improved integration with voice mode tools

### Removed

- **Redundant get_claude_thinking MCP tool**
  - Consolidated into more powerful get_claude_messages tool

### Documentation

- **Comprehensive Think Out Loud Documentation**
  - Agent specifications for theditor
  - Claude orchestration instructions
  - Voice persona mapping guide
  - Integration patterns and examples

## [4.1.0] - 2025-09-01

### Added

- **Pronunciation middleware for TTS/STT text processing**
  - Configurable pronunciation rules system that processes text before TTS and after STT
  - Regex-based text substitution rules with YAML configuration
  - Separate TTS and STT rule sets for bidirectional corrections
  - Privacy support - rules can be marked private to hide from LLM tool listings
  - Default rules for common patterns (3M, PoE, GbE, etc.)
  - Full CLI interface for managing pronunciation rules
  - MCP tool for LLM-based rule management with `pronounce` tool
  - Integrated into converse tool for automatic text processing
  - New configuration file: `voice_mode/data/default_pronunciation.yaml`

## [4.0.1] - 2025-09-01

### Removed

- Removed `whisperx` optional dependency to fix PyPI upload compatibility
  - The dependency was specified as a Git URL which is not allowed for PyPI packages
  - WhisperX functionality was recently added and not essential for core features

## [4.0.0] - 2025-08-31

### BREAKING CHANGES

- **Unified voice configuration system**
  - **BREAKING**: Replaced `.voices.txt` files with unified `.voicemode.env` configuration
  - Changed environment variable from `VOICEMODE_TTS_VOICES` to `VOICEMODE_VOICES` for simplicity
  - Implemented cascading configuration: env vars > project configs > global config
  - Added directory tree walking for project-specific configuration discovery
  - Supports runtime configuration reloading via MCP tools
  - **Migration Required**: Users must migrate from `.voices.txt` to `.voicemode.env` with `VOICEMODE_VOICES=voice1,voice2` format

### Added

- **Comprehensive test coverage reporting system**
  - Integration with pytest-cov for coverage measurement
  - HTML coverage reports generated in htmlcov/ directory
  - Coverage badges and metrics for monitoring code quality
  - Automated coverage reporting in CI/CD pipeline
- **Word-level timestamps for transcription**
  - Enhanced transcription output with word-level timing information
  - Support for SubRip (SRT) format output with precise word timestamps
  - New transcription CLI command for processing audio files
  - Comprehensive transcription backend supporting multiple formats
  - Word timing data available for improved accessibility and analysis

- **Enhanced voice selection guide**
  - Comprehensive documentation for voice selection across different providers
  - Clear migration instructions from old `.voices.txt` system

### Removed

- **Legacy voice preference system**
  - Removed 578 lines of old `voice_preferences.py` system
  - Eliminated unreliable `.voices.txt` file parsing
  - Removed associated test files for deprecated voice preference system

## [3.34.3] - 2025-08-26

### Changed

- **Service management code cleanup**
  - Removed references to non-existent `start.sh` script in Kokoro service discovery
  - Improved Kokoro start script detection by checking for GPU/CPU specific scripts only
  - Cleaned up code paths for better maintainability

## [2.34.2] - 2025-08-26

## [2.34.1] - 2025-08-26

### Fixed

- **Whisper service enable command**
  - Fixed `voicemode whisper enable` using incorrect template variable names
  - Changed from WHISPER_BIN/MODEL_FILE to START_SCRIPT_PATH/INSTALL_DIR to match plist template
  - Correctly locates start-whisper-server.sh script in whisper install directory
  - Fixes KeyError 'START_SCRIPT_PATH' when enabling whisper service after installation

### Changed

- **Installer reliability**
  - Added `--force` flag to `uv tool install --upgrade` command
  - Ensures voicemode is fully reinstalled even if already present
  - Prevents stale installations when package structure changes
  - Improves update reliability when running install.sh multiple times

## [2.34.0] - 2025-08-26

### Changed

- **Installer improvements**
  - Refactored installer to use permanent `uv tool install --upgrade` instead of `uvx --refresh`
  - Added `uv tool update-shell` for automatic PATH configuration
  - Improved shell completion detection with smart fallbacks
  - Added Homebrew zsh completion directory support on macOS
  - Implemented XDG-compliant paths for bash completions
  - Removed fish shell support to simplify maintenance (bash/zsh only)
  - Zsh completions now correctly use underscore prefix (\_voicemode)
  - MCP configuration now uses plain `voice-mode` command for better performance

### Fixed

- **Service file updates on reinstall**
  - Fixed whisper and kokoro installers to always update service files (plist/systemd) even when service is already installed
  - Ensures paths are properly expanded (no `~` symbols) in service files
  - Fixes issue where broken service files with unexpanded paths would remain broken after running install.sh
  - Service files now updated to latest templates on every install, ensuring users always get working configurations

## [2.33.4] - 2025-08-26

### Fixed

- **CoreML support restoration**
  - Re-enabled CoreML acceleration after fixing plist template path issues
  - Improved CoreML compilation flags handling in whisper installer

## [2.33.3] - 2025-08-26

### Changed

- Version bump for testing installer fixes

## [2.33.2] - 2025-08-26

### Fixed

- **Whisper service installation**
  - Corrected plist template path in whisper installer
  - Fixed CoreML support compilation flags (disabled then re-enabled after testing)
  - Removed duplicate inline plist fallback to prevent template divergence

## [2.33.1] - 2025-08-26

### Fixed

- **Whisper service LaunchAgent fixes**
  - Fixed LaunchAgent plist to call start-whisper-server.sh script instead of binary directly
  - Script provides dynamic model selection via VOICEMODE_WHISPER_MODEL environment variable
  - Added proper command-line arguments (--inference-path, --threads) missing from direct binary call
  - Resolved Signal 15 (SIGTERM) restart loop caused by missing parameters

### Changed

- **Service configuration templates**
  - Refactored Whisper installer to use plist template file instead of inline generation
  - Template approach improves maintainability and makes configuration easier to find
  - Removed duplicate inline plist fallback to prevent template/code divergence
  - Templates are packaged with distribution ensuring availability

## [2.33.0] - 2025-08-26

### Fixed

- **CoreML acceleration improvements**
  - Re-enabled CoreML acceleration in installer after fixing template loading issues
  - Fixed CoreML conversion with dedicated Python environment to avoid dependency conflicts
  - Improved CoreML setup to handle PyTorch dependency management properly
  - Disabled misleading CoreML prompt temporarily while fixing PyTorch installation

- **Whisper service improvements**
  - Implemented unified Whisper startup script for Mac and Linux
  - Fixed Whisper service to respect VOICEMODE_WHISPER_MODEL setting properly
  - Changed default Whisper model from large-v2 to base for faster initial setup

- **Installer script stability**
  - Fixed script exit after Whisper installation when CoreML setup CLI check fails
  - Properly handle check_voice_mode_cli failures in setup_coreml_acceleration
  - Installer now continues with Kokoro and LiveKit even if CoreML setup encounters issues
  - Fixed installer exit issue after Whisper when checking for voicemode CLI

- **Documentation corrections**
  - Removed mention of response_duration from converse prompt to avoid confusion

### Changed

- **Web documentation improvements**
  - Updated Quick Start to use `curl -O && bash install.sh` for proper interactive prompts
  - Clarified OpenAI API key is optional and serves as backup when local services unavailable
  - Added comprehensive list of what the installer automatically configures
  - Changed example to use `claude converse` instead of interactive prompt
  - Updated README to use `/voicemode:converse` for consistent voice usage

- **Configuration updates**
  - Added voicemode MCP to Claude Code configuration for easier integration

## [2.32.0] - 2025-08-25

### Added

- **Safe shell completions in installer**
  - Re-enabled shell completion setup with runtime command availability checks
  - Completions only activate if `voicemode` command is found in PATH
  - Prevents shell startup errors when command is not available
  - Supports bash, zsh, and fish shells with safe fallback behavior

- **Interactive PyTorch installation prompt for Whisper**
  - Added `--install-torch` flag to CLI for explicit PyTorch installation
  - Interactive prompt when Core ML acceleration requires PyTorch (~2.5GB)
  - Clear user choice between Core ML acceleration and standard Metal performance

### Changed

- **CLI consistency improvements**
  - Replaced all user-facing "voice-mode" references with "voicemode"
  - Updated shell completion environment variables from `_VOICE_MODE_COMPLETE` to `_VOICEMODE_COMPLETE`
  - Removed redundant `completion` command, keeping only the superior `completions` command
  - Simplified command help text and examples for consistency
  - Logger name remains "voice-mode" for backward compatibility

### Fixed

- **Installer script reliability**
  - Fixed false positive failure detection when Whisper shows "Make clean" warning
  - Improved service installation success detection
  - Fixed incorrect `whisper model-install` command (should be `whisper model install`)
  - Removed non-existent `--auto-confirm` flag from CoreML installation

- **Clean CLI output**
  - Replaced deprecated `proc.connections()` with `proc.net_connections()` to eliminate warnings
  - Suppressed httpx INFO logging in CLI commands for cleaner output
  - All warnings and debug info still available with `--debug` flag

## [2.30.0] - 2025-08-25

### Added

- **Intelligent update command**
  - Automatic detection of installation method (UV tool, UV pip, or standard pip)
  - Uses appropriate update strategy based on installation type
  - Seamless updates regardless of how Voice Mode was installed

## [2.29.0] - 2025-08-25

### Added

- **CoreML acceleration support for Whisper on Apple Silicon**
  - Added optional dependency group 'coreml' with PyTorch and CoreMLTools
  - Enhanced whisper_model_install tool with install_torch and auto_confirm parameters
  - Automatic detection of Apple Silicon Macs with CoreML acceleration offer
  - User-friendly confirmation prompts for large (~2.5GB) PyTorch download
  - Graceful fallback to Metal acceleration if CoreML requirements not met
  - Clear instructions for enabling CoreML later if initially skipped

- **Beautiful installer experience**
  - Added Voice Mode ASCII art in Claude Code orange color
  - Enhanced preamble with clear value proposition and privacy messaging
  - Early system detection with special recognition for Apple Silicon
  - Professional presentation with centered text and visual hierarchy

### Fixed

- **Improved converse tool documentation**
  - Simplified listen_duration parameter documentation
  - Removed confusing duration recommendations that led to unnecessary overrides
  - Clarified that silence detection handles timing well with sensible defaults
  - Reduces cognitive load and prevents token waste from explicit duration settings

## [2.28.3] - 2025-08-24

### Fixed

- **Parameter type handling for MCP tools**
  - Fixed vad_aggressiveness parameter to accept string values from LLMs
  - Fixed port parameters in kokoro_install and livekit_install
  - Fixed lines parameter in service management tool
  - All numeric parameters now properly convert strings to integers
  - Addresses systemic issue where Claude Code MCP client passes strings

- **Installer script uvx command corrections**
  - Fixed MCP configuration to use correct command `uvx voice-mode` (without --refresh)
  - Installer now always refreshes to latest version at start
  - Removed unnecessary --refresh flags from runtime commands
  - Updated user-facing command examples to show correct usage

## [2.28.2] - 2025-08-24

### Added

- **Configurable audio feedback pip delays**
  - Added VOICEMODE_PIP_LEADING_SILENCE and VOICEMODE_PIP_TRAILING_SILENCE environment variables
  - Allows customization of silence before and after audio feedback chimes
  - Configurable via converse tool parameters pip_leading_silence and pip_trailing_silence
  - Helps prevent audio cutoff on Bluetooth devices and other audio systems with delay

### Fixed

- **Audio feedback for Bluetooth devices**
  - Added silence buffer before chimes to prevent Bluetooth audio cutoff
  - Improved compatibility with devices that have audio activation delay
  - Better audio feedback experience across different output devices

## [2.28.1] - 2025-08-24

### Added

- **Standardized project naming as VoiceMode MCP**
  - Consistent branding across all documentation and code
  - Updated project descriptions and metadata
  - Renamed internal references from "voice-mode" to "VoiceMode MCP"
  - Maintains backward compatibility with existing installations

### Fixed

- **CoreML fallback for whisper.cpp on Apple Silicon**
  - Added proper error handling when CoreML models fail to load
  - Automatically falls back to CPU processing if CoreML initialization fails
  - Prevents whisper-server crashes on systems with CoreML issues
  - Improves reliability on various macOS configurations

## [2.28.0] - 2025-08-23

### Added

- **Comprehensive CLI help support**
  - Added `-h` and `--help` options to all CLI commands and subcommands
  - Consistent help functionality across all command groups (kokoro, whisper, livekit, config, etc.)
  - Help options available for both groups and individual commands
  - Improved user experience with quick access to command documentation

- **Core ML support for whisper.cpp installation**
  - Whisper install now uses CMake instead of Make for better control
  - Automatically enables Core ML support on Apple Silicon Macs
  - Provides ~3x faster encoding performance with Core ML acceleration
  - Core ML models automatically converted during installation
  - Falls back gracefully if Core ML conversion fails
- **Enhanced whisper status command**
  - Shows whisper.cpp version information
  - Displays Core ML support status (enabled/disabled)
  - Shows if Core ML model is active for current model
  - Reports GPU acceleration type (Metal/CUDA)
  - Helper utility in `whisper_version.py` for capability detection
- **Audio conversion optimization for local whisper**
  - Automatically detects truly local whisper (not SSH-forwarded)
  - Skips WAV to MP3 conversion for local whisper, sending WAV directly
  - Adds timing measurements for audio format conversion
  - Logs conversion time at INFO level for performance monitoring
  - Significantly reduces STT processing time for local deployments
- **Whisper model benchmark command**
  - New `whisper model benchmark` CLI command
  - Compares performance across multiple models
  - Shows load time, encode time, and total processing time
  - Calculates real-time factor for each model
  - Fixed timing output by removing --no-prints flag
  - Helps users choose optimal model for speed/accuracy tradeoffs
  - Provides personalized recommendations based on results

### Fixed

- **MCP server configuration**
  - Fixed .mcp.json to use `uv run voicemode` for local development
  - Removed hardcoded paths for better portability
  - Works correctly with project-local development version
- **Whisper model management**
  - Fixed model active command to properly update configuration
  - Fixed naming conflict in model install CLI command
  - Benchmark now correctly shows timing information
  - Core ML conversion errors are now properly reported and handled

## [2.27.0] - 2025-08-20

### Added

- **CLI version and update commands**
  - New `voice-mode version` command to display current version
  - New `voice-mode update` command to upgrade to latest version
  - Comprehensive bats tests for version and update functionality
  - Automatic version detection from package metadata
- **Shell completion support for CLI**
  - New `voice-mode completion` command group with bash, zsh, and fish subcommands
  - Automatic tab completion for all commands, options, and arguments
  - Install.sh automatically configures shell completions during setup
  - Native Click completion mechanism for dynamic suggestions
- **Parallel operations documentation**
  - Documented `wait_for_response=False` pattern in converse tool
  - Enables speaking while performing other operations simultaneously
  - Creates more natural conversations by eliminating dead air
  - Marked as RECOMMENDED pattern with clear usage examples
- **Comprehensive Whisper model management system**
  - New `whisper models` CLI command to list all available models with status
  - `whisper model active` command to get/set the active model
  - `whisper model install` and `whisper model remove` commands
  - Model registry with complete size/hash metadata for all Whisper models
  - Color-coded output showing installed/available models (green=installed, yellow=selected)
  - Support for English-only models and all multilingual variants
  - Automatic Core ML conversion on Apple Silicon for improved performance
  - Shell completion support for all model management commands
- **MCP tools for model management**
  - `list_models` tool to list all available Whisper models with status
  - Enhanced `download_model` tool with registry validation
  - Force download option to re-download corrupted models
  - Skip Core ML option for testing
  - Parity between CLI and MCP interfaces
- **Infrastructure improvements**
  - Centralized model registry in `whisper/models.py` with all model metadata
  - Model categorization: tiny, base, small, medium, large, turbo
  - Size information for all models (39MB to 3.1GB)
  - SHA256 hashes for integrity verification
  - Shared download logic extracted to helpers module
  - Dynamic Click-based shell completions replacing static files
  - Comprehensive test suite for model management

### Changed

- **Configuration file naming**
  - Renamed `.voicemode.env` to `voicemode.env` (removed leading dot)
  - Added backwards compatibility to check for old filename
  - Shows deprecation warning when old filename is used
  - Updated all documentation to reference new filename
  - Updated systemd service templates
- Replaced static shell completions with Click-generated dynamic completions
- Shell completion files now generated from CLI structure
- Whisper model downloads now use centralized registry for validation
- Model status checks now verify both file existence and selection

### Fixed

- **macOS installation improvements**
  - Added coreutils dependency for timeout command support
  - Fixed duplicate launchctl load in service installers
  - Improved zsh PATH configuration by sourcing profile after UV/npm additions
  - Skip sudo prompts on macOS to prevent installation issues
- **Test suite fixes**
  - Fixed deprecation warning appearing in help output
  - Renamed deprecated `.voicemode.env` to `voicemode.env` to fix test failures
- Whisper model management now properly uses voicemode.env configuration file
- Test suite updated for all API changes and return value structures
- Resolved all CI test failures related to service status and diagnostics

### Removed

- Old static shell completion files
- SERVICE_COMMANDS.md (replaced by integrated CLI commands)
- Shell aliases file (functionality moved to Click commands)

## [2.26.0] - 2025-08-18

### Added

- **CLI converse command** - Direct voice conversations from the command line
  - New `voice-mode converse` command for testing voice interactions
  - Supports all MCP tool options (voice, speed, audio format, etc.)
  - Continuous conversation mode with `--continuous` flag
  - Useful for testing TTS/STT services without MCP client
  - Full control over voice parameters and silence detection

### Changed

- **Gitignore update** - Added `*.prof` files to gitignore for profiling output

## [2.25.1] - 2025-08-18

### Fixed

- **WSL2 detection display** - Fixed incorrect WSL2 label on non-WSL systems
  - Parameter expansion bug was showing "(WSL2)" on all Linux systems
  - Now properly checks if IS_WSL equals "true" before adding WSL2 label
  - Fixes false positive on Fedora and other Linux distributions
  - Complements previous detection fix from 2025-08-17

## [git push origin -v2.25.0] - 2025-08-18

## [2.25.0] - 2025-08-18

### Fixed

- **uvx command refresh flag** - Add --refresh flag to all uvx commands in installer
  - Ensures latest version is always fetched when running voice-mode commands
  - Fixes issues with cached old versions being used
  - Applies to service installation, uninstallation, and status commands
- **Performance optimization** - Significantly improved help command performance
  - Lazy load heavy imports (numpy, scipy, webrtcvad) only when needed
  - Help command now runs 10x faster (from ~1.5s to ~0.15s)
  - Faster MCP server startup time for better user experience
- **Config path expansion** - Fixed tilde expansion for user home directories
  - Configuration paths now properly expand `~` to user home directory
  - Fixes issues with paths like `~/Models/kokoro` not being found
  - Added comprehensive tests for path expansion functionality
- **Frontend imports** - Corrected import statements to use single module
  - Fixed import errors in livekit frontend commands
  - All frontend commands now properly import from frontend module

## [2.24.0] - 2025-08-16

### Added

- **Enhanced Voice Activity Detection** - Improved silence detection behavior
  - VAD now waits indefinitely for speech before starting silence detection
  - No more timeouts when user hasn't started speaking yet
  - Silent recordings are not sent to STT, reducing API costs and preventing hallucinations
  - Returns "No speech detected" message instead of processing silence
  - Significantly improves user experience for voice interactions
- **VAD debugging mode** - Comprehensive debugging for Voice Activity Detection
  - New `VOICEMODE_VAD_DEBUG` environment variable enables detailed VAD logging
  - Shows real-time speech detection decisions, state transitions, and timing
  - Helps diagnose issues where recording stops before speech or cuts off early
  - Added test script `scripts/test-vad-enhancement.py` for VAD testing
  - Documented in `docs/vad-debugging.md` with common issues and solutions

## [2.23.0] - 2025-08-16

### Added

- **`skip_tts` parameter** - Dynamic control over text-to-speech in converse tool
  - Add optional `skip_tts` parameter to override global `VOICEMODE_SKIP_TTS` setting
  - When `True`: Skip TTS for faster text-only responses
  - When `False`: Always use TTS regardless of environment setting
  - When `None` (default): Follow `VOICEMODE_SKIP_TTS` environment variable
  - Enables LLM to intelligently choose between voice and text-only responses
- **`VOICEMODE_SKIP_TTS` environment variable** - Global TTS skip configuration
  - Set to `true` for permanent text-only mode (faster responses)
  - Can be overridden per-call with `skip_tts` parameter
  - Useful for rapid development iterations or when voice isn't needed

### Fixed

- **Service status detection** - Correctly identify SSH-forwarded vs locally running services
  - SSH processes listening on service ports are now recognized as port forwards
  - Status command now shows 🔄 for forwarded services vs ✅ for local services
  - Prevents confusion about where services are actually running

## [2.22.3] - 2025-08-16

### Fixed

- **Service auto-enable error** - Fix 'FunctionTool' object is not callable
  - Changed whisper and kokoro installers to use `enable_service` function instead of MCP tool
  - Services can now be properly auto-enabled after installation
- **Whisper build errors** - Remove obsolete make server command
  - whisper-server is now built as part of the main build target
  - Removed unnecessary build step that was causing errors
- **Build output verbosity** - Suppress cmake/make output unless debugging
  - Build output is now captured and only shown on errors
  - Use VOICEMODE_DEBUG=true to see full build output
  - Significantly cleaner installation experience

## [2.22.2] - 2025-08-16

### Fixed

- **CLI deprecation warnings** - Suppress known warnings for cleaner output
  - Hide audioop, pkg_resources, and psutil deprecation warnings by default
  - Warnings can be shown with `VOICEMODE_DEBUG=true` or `--debug` flag
  - Improves user experience when running CLI commands and MCP server
  - Applies to both direct CLI usage and MCP server invocations

## [2.22.1] - 2025-08-16

### Fixed

- **Package size reduction** - Exclude unnecessary files from wheel distribution
  - Exclude `__pycache__`, `node_modules`, `.next/cache` directories
  - Exclude test files, logs, and build artifacts
  - Remove overly broad shared-data section that included entire frontend
  - Significantly reduces installed package size
- **Install.sh service detection** - Fix service command availability check
  - Handle Python deprecation warnings that were causing false negatives
  - Check for actual help output content instead of just exit code
  - Services now install correctly when warnings are present
  - Add `--help` and `--debug` flags for better troubleshooting
  - Support `DEBUG=true` environment variable

## [2.22.0] - 2025-08-16

### Added

- **LiveKit service integration** - Complete support for LiveKit as a managed service
  - Install/uninstall LiveKit server with `voice-mode livekit install/uninstall`
  - Service management commands: `start/stop/status/restart/enable/disable/logs`
  - Frontend management for LiveKit Voice Assistant UI
  - Configurable host/port settings for frontend
  - SSL configuration examples and documentation
  - Production-ready frontend build support
  - Bash completions for all new commands
- **Service installation in install.sh** - Automated service setup during installation
  - Offers to install Whisper, Kokoro, and LiveKit services
  - Quick mode (Y) installs all services automatically
  - Selective mode (s) allows choosing individual services
  - Uses `uvx voice-mode` for robust operation on fresh systems
  - Cross-platform support for Linux and macOS
- **Install.sh automated testing** - Comprehensive test suite (temporarily skipped)
  - Unit tests for individual bash functions
  - Functional tests with environment mocking
  - Integration tests for complete installation flows
  - Foundation for future testing improvements
- **Documentation improvements**
  - YubiKey touch detector setup guide
  - LiveKit SSL configuration examples
  - Install.sh robustness analysis
  - Service installation feature documentation

### Fixed

- **LiveKit local development** - Added dummy API key support for local services
- **Frontend dependency handling** - Improved error messages and dependency resolution
- **Service enable command** - Resolved frontend service enable command issues
- **LiveKit WebSocket URL** - Hardcoded to wss://x1:8443 for reliable connections

### Changed

- **Whisper default port** - Updated from 2000 to 2022 in shell aliases
- **Install.sh robustness** - Always use `uvx voice-mode` for consistency
- **Test infrastructure** - Skip failing tests temporarily to maintain green CI

## [2.21.1] - 2025-08-13

- Late update to changelog for release 2.21.0

## [2.21.0] - 2025-08-13

### Added

- **CLI service commands** - New subcommands for managing Whisper and Kokoro services
  - `voice-mode service whisper start/stop/status/restart/enable/disable/logs`
  - `voice-mode service kokoro start/stop/status/restart/enable/disable/logs`
  - `voice-mode service whisper update-service-files` - Update systemd/launchd service files
  - `voice-mode service kokoro update-service-files` - Update systemd/launchd service files
  - Unified interface for controlling both STT and TTS services
  - Direct access to service management without needing MCP client
  - Consistent behavior across Linux (systemd) and macOS (launchd)

## [2.20.1] - 2025-08-11

### Fixed

- **Speed parameter validation error** - Fixed MCP validation error when passing speed parameter as string
  - Added type conversion from string to float for speed parameter
  - Now properly handles speed values passed by MCP clients (e.g., via uvx)
  - Added comprehensive validation and error messages for invalid speed values

## [2.20.0] - 2025-08-10

### Added

- **VAD aggressiveness control**
  - New `vad_aggressiveness` parameter in converse tool for controlling Voice Activity Detection sensitivity (0-3)
  - 0 = least aggressive filtering (more permissive), 3 = most aggressive (strict)
  - Allows adapting to different environments: quiet rooms (0-1) vs noisy environments (2-3)
  - Also configurable via VOICEMODE_VAD_AGGRESSIVENESS environment variable

### Changed

- **Improved VAD documentation**
  - Clarified that aggressiveness controls how strictly VAD filters out non-speech
  - Updated examples to better demonstrate appropriate use cases
  - Fixed configuration documentation that had backwards descriptions

## [2.19.0] - 2025-08-10

### Added

- **MCP prompt command: /release-notes**
  - New command to display recent changelog entries directly in Claude Code
  - Shows 5 most recent versions by default (configurable with parameter)
  - Parses and formats CHANGELOG.md for easy reading
  - Inspired by Claude Code's own /release-notes feature
  - Includes comprehensive test coverage

### Fixed

- Release notes prompt now handles empty string parameters correctly
- Command works properly with both source and installed packages
- Changelog is now accessible as an MCP resource when package is installed

### Changed

- Release notes output format now matches Claude Code's clean, minimal style
- Removed decorative headers and footers for cleaner terminal output
- Release notes displayed in chronological order (oldest first)

## [2.18.0] - 2025-08-10

### Added

- **TTS speed control**
  - New `speed` parameter in converse tool for controlling speech rate (0.25 to 4.0)
  - Currently supported by Kokoro TTS and any OpenAI-compatible services that support speed
  - Examples: 0.5 = half speed, 2.0 = double speed
  - Based on user request in issue #15

## [2.17.3] - 2025-08-07

### Fixed

- **STT audio saving with simple failover**
  - Fixed critical bug where STT audio files were not being saved when VOICEMODE_SIMPLE_FAILOVER=true
  - Simple failover now properly saves audio recordings before processing
  - Ensures consistent audio archival behavior across all failover modes

### Changed

- **Post-release improvements from 2.17.2**
  - Improved installer output formatting when Voice Mode is already configured
  - Fixed installer test that was failing due to complex mock setup
  - GitHub release notes now feature universal installer as primary installation method
  - Manual installation methods (pip, claude mcp) moved to subsection

## [2.17.2] - 2025-07-29

### Added

- **Universal installer script** for automatic setup
  - Single command installation: `curl -O https://getvoicemode.com/install.sh && bash install.sh`
  - Cross-platform support: Linux (Ubuntu/Fedora), macOS, and Windows WSL
  - Automatic dependency installation (Node.js, audio libraries, etc.)
  - Claude Code installation and Voice Mode MCP configuration
  - WSL2-specific audio setup and troubleshooting guidance
  - Symlink in project root for easy access: `./install.sh`
- **Centralized GPU detection utility**
  - Unified GPU detection across platforms (Metal, CUDA, ROCm)
  - Automatic selection of GPU vs CPU scripts for services
  - Intelligent fallback when specific scripts are missing
- **Service robustness improvements**
  - Systemd services now use `Restart=on-failure` instead of `Restart=always`
  - Added `RestartPreventExitStatus=127` to prevent restart loops when executables are missing
  - Services fail cleanly when installation directory is moved or deleted

### Changed

- **Installation improvements**
  - Installer now detects `ffmpeg` by command presence on Fedora (handles RPM Fusion installs)
  - Fixed installer exiting early due to `dnf check-update` exit codes
  - Automatic fallback for older Claude Code versions without `--scope` flag support
  - Better handling of existing Voice Mode configurations
- **Documentation updates**
  - README now emphasizes Claude Code and AI code editors as primary audience
  - Quick Start section leads with automatic installer
  - Clarified that OpenAI API key is optional (local services available)
  - Added clear explanation of free, open-source alternatives

### Fixed

- **Configuration directory creation**
  - Removed redundant `config/` directory creation (config stored in `voicemode.env`)
  - Fixed issue where services created unexpected directory structures
- **Claude Code compatibility**
  - Fixed `claude mcp list` and `claude mcp add` for versions without `--scope` support
  - Installer now works with all Claude Code versions

### Developer

- Added comprehensive tests for GPU detection and missing script scenarios
- Updated service file versions to 1.1.1 with improved systemd configuration

## [2.17.1] - 2025-07-29

## [2.17.0] - 2025-07-29

### 🎯 Major Voice Activity Detection Improvement

- **Dramatically improved silence detection accuracy** by fixing audio resampling bug
  - VAD was receiving corrupted audio due to improper downsampling from 24kHz to 16kHz
  - Now uses proper signal resampling instead of simple truncation
  - Results in significantly better speech/silence detection and fewer false positives
  - Background noise (fans, traffic) is now properly filtered out

### Added

- **Automatic configuration file loading**
  - Voice Mode now creates `~/.voicemode/voicemode.env` on first run
  - Template file includes all available settings with documentation
  - Environment variables always take precedence over file settings
  - Secure file permissions (0600) automatically set
- **Enhanced conversation logs with provider tracking (Schema v3)**
  - Added `provider_url` and `provider_type` fields to track which endpoint handled requests
  - Added detailed timing metrics: TTFA, generation time, playback time, transcription time
  - Moved conversation logs to `logs/conversations/` subdirectory for better organization
- **Year/month directory structure for audio files**
  - Audio files now saved in `audio/YYYY/MM/` structure to prevent flat directory issues
  - Automatic date extraction from filenames
  - Backward compatible with existing flat structure
- Development version detection with git info for better debugging
- Service file update capability for systemd/launchd services
- Complete service health check implementation
  - Services can report readiness status
  - Better failover decisions based on actual service health
- Enhanced service management with unified `service` tool
- Auto-installation of cmake dependency for whisper.cpp on macOS
- Simple failover mode for provider selection
  - New `VOICEMODE_SIMPLE_FAILOVER` environment variable (default: true)
  - Try each endpoint in order without health checks
  - Immediate failover on connection refused errors
  - No performance penalty as connection failures are instant

### Changed

- **Major project structure reorganization**
  - Moved external dependencies to `vendor/` directory (industry standard naming)
    - `bin/livekit-admin-mcp` → `vendor/livekit-admin-mcp/`
    - `livekit/` → `vendor/livekit-voice-assistant/`
  - Moved development docs to `docs/development/`
    - `DUAL_PACKAGE_NAMES.md`, `TESTING-CHECKLIST.md`
    - `insights/` → `docs/development/insights/`
  - Moved test files from root to `tests/` directory
  - Merged `config-examples/` into `docs/integrations/`
  - Removed directories moved to shadow repository: `assets/`, `notebooks/`, `npm-voicemode/`
  - Cleaned up root directory following Python best practices
  - Moved `testing/` to `docs/testing/` for manual testing procedures
  - Removed backup files (`.mcp.json-20250728`) and temporary files (`COMMIT-MESSAGE.txt`)
  - Removed outdated `.env.example` from root (superseded by auto-generated config)
- Renamed `conversation.py` to `converse.py` for consistency
- Reorganized service directory structure for better maintainability
- Consolidated service management prompts and documentation
- Separated MCP templates and data from resources
- **Improved configuration documentation**
  - Added comprehensive configuration reference guide
  - Documented auto-generation of `~/.voicemode/voicemode.env`
  - Clarified that environment variables take precedence over file settings
- **Configuration management now uses user-level config only**
  - Removed project-level `voicemode.env` support for security
  - All configuration stored in `~/.voicemode/voicemode.env`

### Fixed

- Fixed `wait_for_response=false` being ignored in converse tool
  - Added proper string-to-boolean conversion for MCP parameters
- Fixed critical TTS failover issue when Kokoro is stopped
  - Simple failover now maps Kokoro voices to OpenAI-compatible voices
  - af_sky → nova, af_alloy → alloy, etc.
  - Prevents "Failed to speak message" errors when primary TTS is unavailable
- Fixed provider failover issues when local services are stopped
  - Previously, stopping a service (like Kokoro) would cause "All TTS providers failed" errors
  - Now correctly fails over to next available endpoint (e.g., OpenAI)
- Removed unnecessary soundfile dependency from simple failover
- Fixed various import issues with TTS_VOICES and TTS_MODELS
- **Fixed whisper model download tool**
  - Now correctly checks `~/.voicemode/services/whisper/` installation path
  - Support for both new and legacy whisper installation locations
  - Fixed model type validation

## [2.16.0] - 2025-07-28 [YANKED]

### Added

- Version management for whisper.cpp and kokoro-fastapi services
  - Track installed versions and support upgrades
  - Install only tagged releases by default (not latest commits)
  - `version` parameter added to install tools
  - Version info displayed in service status
- Uninstall tools for whisper and kokoro services
  - Clean removal of services and optionally models/data
  - Automatic service stop before uninstall
- Migration helpers for old service naming conventions
  - Automatically migrate from old naming (e.g., whisper-server) to new (whisper)
  - Built into installers, no separate tool needed

### Changed

- Reorganized helper functions from tools/ to utils/
  - `voice_mode/tools/services/common.py` → `voice_mode/utils/services/common.py`
  - `voice_mode/tools/services/*/helpers.py` → `voice_mode/utils/services/*_helpers.py`
  - `voice_mode/tools/services/version_helpers.py` → `voice_mode/utils/version_helpers.py`
  - Helper functions are no longer exposed as MCP tools

### Fixed

- Fixed test failures caused by version management implementation
  - Fixed version parsing bug with mixed int/string comparisons
  - Updated test mocks to use correct import paths
  - Made subprocess mocks command-specific to avoid breaking git commands
- Fixed unified service test failures
  - Added missing subprocess.run and Path.exists mocks
  - Fixed incomplete Popen mock setup

## [2.15.0] - 2025-07-23

## [2.14.0] - 2025-07-20

### Added

- New `VOICEMODE_DEFAULT_LISTEN_DURATION` environment variable to customize default listening time (defaults to 120s)

### Changed

- Changed default listen_duration parameter from 45s to 120s for more natural conversations
- Updated recommended listen durations in converse tool documentation
  - Normal conversational responses: 20s → 30s
  - Open-ended questions: 30s → 60s
  - Detailed explanations: 100s → 120s (now the default)
  - Stories or long explanations: 300s (unchanged)
  - Provides more generous time for users giving longer responses
- **BREAKING**: Voice preference files renamed from `voices.txt` to `.voices.txt`
  - Now uses hidden files to avoid cluttering project directories
  - Affects both standalone files and those in `.voicemode` directories

### Fixed

- Improved error messages when OpenAI API key is missing to provide helpful guidance
  - Now explicitly mentions need to set OPENAI_API_KEY or use local services
  - Differentiates between missing API key and other connection failures

## [2.13.0] - 2025-07-14

### Added

- Unified CLI system with shared exchanges library
  - New `voicemode` command with multiple subcommands (`show`, `tell`, `diagnose`, etc.)
  - Centralized exchange processing library for consistent behavior across scripts
  - Modular command architecture for easy extension
- Enhanced exchange logging capabilities:
  - STT entries logged even when no speech is detected for better debugging
  - Real-time logging of both TTS and STT exchanges
  - Split timing metrics between STT and TTS for accurate performance attribution
  - Additional metadata in exchange logs for better analysis

### Changed

- Migrated all standalone scripts to use the unified CLI system
  - Scripts now accessible as subcommands of the main `voicemode` command
  - Consistent argument parsing and help documentation across all commands
  - Improved code reuse through shared libraries

### Fixed

- Fixed undefined `audio_path` variable in STT logging
- Fixed incorrect hardcoded audio format in STT logs (now uses actual format)

## [2.12.0] - 2025-07-06

### Fixed

- Fixed TypeError in `refresh_provider_registry` tool that prevented TTS service detection (#6)
  - Changed incorrect `url=` parameter to `base_url=` when creating EndpointInfo objects
  - Added unit tests to prevent regression

## [2.11.0] - 2025-07-06

### Added

- Password protection for LiveKit voice assistant frontend
  - Prevents unauthorized access to voice conversation interface
  - Configurable via `LIVEKIT_ACCESS_PASSWORD` environment variable
  - Includes `.env.local.example` template with secure defaults
  - Password validation on API endpoint before token generation
- Prominent language support guidance in conversation tool
  - Clear language-specific voice recommendations for 8 languages
  - Mandatory voice selection for non-English text
  - Warning about American accent when using default voices
  - Examples for Spanish, French, Italian, Portuguese, Chinese, Japanese, and Hindi

### Changed

- Updated convention paths from `.conventions/` to `docs/conventions/` in CLAUDE.md
- Enhanced language voice selection documentation with explicit requirements

### Documentation

- Added Spanish voice conversation example demonstrating language-specific voice selection
- Added blind community outreach contacts and resources for accessibility collaboration
- Updated LiveKit frontend README with password protection instructions

## [2.10.0] - 2025-07-06

### Added

- All 67 Kokoro TTS voices now available for local text-to-speech
  - Complete set of high-quality voices across multiple accents and languages
  - Voices include various English accents (American, British, Australian, Indian, Nigerian, Scottish)
  - Multiple voices per accent for variety (e.g., 9 American female, 13 American male voices)
  - Support for international English speakers
  - Automatically available when Kokoro TTS service is running
- Voice preference files support for project and user-level voice settings
  - Supports both standalone `voices.txt` and `.voicemode/voices.txt` files
  - Automatic discovery by walking up directory tree from current working directory
  - User-level fallback to `~/voices.txt` or `~/.voicemode/voices.txt`
  - Standalone files take precedence over .voicemode directory files
  - Simple text format with one voice name per line
  - Comments and empty lines supported
  - Preferences take priority over environment variables
- New `check_audio_dependencies` MCP tool for diagnosing audio system setup
  - Checks for required system packages on Linux/WSL
  - Verifies PulseAudio status
  - Provides platform-specific installation commands
  - Helpful for troubleshooting audio initialization errors
- Enhanced audio error handling with helpful diagnostics
  - Detects missing system packages and suggests installation commands
  - WSL-specific guidance for audio setup
  - Better error messages when audio recording fails

### Fixed

- Mock voice preferences in provider selection tests to prevent test pollution
- Skip conversation browser playback test when Flask is not installed

### Documentation

- Updated Roo Code integration guide with comprehensive MCP interface instructions
- Added visual guide to MCP settings and troubleshooting section
- Added comprehensive Voice Preferences section to configuration documentation
- Updated README with voice preference file examples
- Updated Ubuntu/Debian installation instructions to include all required audio packages (pulseaudio, libasound2-plugins)
- Added WSL2-specific note in README pointing to detailed troubleshooting guide

## [2.9.0] - 2025-07-03

### Added

- Version logging on server startup for better debugging and support

### Fixed

- Cleaned up debug output by removing duplicate print statements
- Suppressed known upstream deprecation warnings from dependencies:
  - pydub SyntaxWarnings for invalid escape sequences
  - audioop deprecation (already handled with audioop-lts for Python 3.13+)
  - pkg_resources deprecation in webrtcvad
- Converted debug print statements to proper logger calls

## [2.8.0] - 2025-07-03

### Changed

- Changed default `min_listen_duration` from 1.0 to 2.0 seconds to provide more time for users to think before responding

## [2.7.1] - 2025-07-03

### Changed

- Changed default `min_listen_duration` from 0.0 to 1.0 seconds to prevent premature cutoffs

## [2.7.1] - 2025-07-03

### Fixed

- Fixed failing test for stdio restoration on recording error
- Added Flask to project dependencies for conversation browser script

## [2.7.0] - 2025-07-03

### Added

- Minimum listen duration control for voice responses
  - New `min_listen_duration` parameter in `converse()` tool (default: 0.0)
  - Prevents silence detection from stopping recording before minimum duration
  - Useful for preventing premature cutoffs when users need thinking time
  - Works alongside existing `listen_duration` (max) parameter
  - Validates that min_listen_duration <= listen_duration
  - Examples:
    - Complex questions: 2-3 seconds minimum
    - Open-ended prompts: 3-5 seconds minimum
    - Quick responses: 0.5-1 second minimum

## [2.6.0] - 2025-06-30

### Changed

- Updated Discord link to new community server
- Increased default listen duration to 45 seconds for better user experience
- Fixed config import issue in conversation tool
- Improved FFmpeg detection for MCP mode

### Added

- Screencast preparation materials including title cards
- Initial screencast planning documentation

## [2.5.1] - 2025-06-28

## [2.5.0] - 2025-06-28

### Added

- Automatic silence detection for voice recording
  - Uses WebRTC VAD (Voice Activity Detection) to detect when user stops speaking
  - Automatically stops recording after configurable silence threshold (default: 1000ms)
  - Significantly reduces latency for short responses (e.g., "yes" now takes ~1s instead of 20s)
  - Configurable via environment variables:
    - `VOICEMODE_ENABLE_SILENCE_DETECTION` - Enable/disable feature (default: true)
    - `VOICEMODE_VAD_AGGRESSIVENESS` - VAD sensitivity 0-3 (default: 2)
    - `VOICEMODE_SILENCE_THRESHOLD_MS` - Silence duration before stopping (default: 1000)
    - `VOICEMODE_MIN_RECORDING_DURATION` - Minimum recording time (default: 0.5s)
  - Added `disable_vad` parameter to converse() for per-interaction control
  - Automatic fallback to fixed-duration recording if VAD unavailable or errors occur
  - Comprehensive test suite and manual testing tools
  - Full documentation in docs/silence-detection.md
- Voice-first provider selection algorithm
  - TTS providers are now selected based on voice availability rather than base URL order
  - Ensures Kokoro is automatically selected when af_sky voice is preferred
  - Added provider_type field to EndpointInfo for clearer provider identification
  - Improved model selection to respect provider capabilities
  - Comprehensive test coverage for voice-first selection logic
- Configurable initial silence grace period
  - New `VOICEMODE_INITIAL_SILENCE_GRACE_PERIOD` environment variable (default: 4.0s)
  - Prevents premature cutoff when users need time to think before speaking
  - Gives users more time to start speaking before VAD stops recording
- Trace-level debug logging
  - Enabled with `VOICEMODE_DEBUG=trace` environment variable
  - Includes httpx and openai library debug output
  - Writes to `~/.voicemode/logs/debug/voicemode_debug_YYYY-MM-DD.log`
  - Helps diagnose provider connection issues

### Fixed

- Fixed WebRTC VAD sample rate compatibility issue
  - VAD requires 8kHz, 16kHz, or 32kHz but voice_mode uses 24kHz
  - Implemented proper sample extraction for VAD processing
  - Silence detection now works correctly with 24kHz audio
- Added automatic STT (Speech-to-Text) failover mechanism
  - STT now automatically tries all configured endpoints when one fails
  - Matches the existing TTS failover behavior for consistency
  - Prevents complete STT failure when primary endpoint has connection issues
- Implemented optimistic endpoint initialization
  - All endpoints now assumed healthy at startup instead of pre-checked
  - Endpoints only marked unhealthy when they actually fail during use
  - Prevents false negatives from overly strict health checks
  - Added optimistic mode to refresh_provider_registry tool (default: True)
- Fixed EndpointInfo attribute naming bug
  - Renamed 'url' to 'base_url' for consistency across codebase
  - Fixed AttributeError that was preventing STT failover from working
- Fixed Kokoro TTS not being selected despite being available
  - Provider registry now initializes with known Kokoro voices
  - Enables automatic Kokoro selection when af_sky is preferred
- Prevented microphone indicator flickering on macOS
  - Changed from start/stop recording for each interaction to continuous stream
  - Microphone stays active during voice session preventing UI flicker
  - More responsive recording start times

### Changed

- Replaced all localhost URLs with 127.0.0.1 for better IPv6 compatibility
  - Prevents issues with SSH port forwarding on dual-stack systems
  - Affects TTS, STT, and LiveKit default URLs throughout codebase

### Removed

- Cleaned up temporary and development files
  - Removed unused debug scripts and test files
  - Removed obsolete documentation and analysis files

### Planned

- In-memory buffer for conversation timing metrics
  - Track full conversation lifecycle including Claude response times
  - Maintain recent interaction history without persistent storage
  - Enable better performance analysis and debugging
- Sentence-based TTS streaming
  - Send first sentence to TTS immediately while rest is being generated
  - Significant reduction in time to first audio (TTFA)
  - More responsive conversation experience

## [2.4.1] - 2025-06-25

## [2.4.0] - 2025-06-25

### Added

- Unified event logging system for tracking voice interaction events
  - JSONL format for easy parsing and analysis
  - Automatic daily log rotation
  - Thread-safe async file writing
  - Session-based event grouping
  - Configurable via `VOICEMODE_EVENT_LOG_ENABLED` and `VOICEMODE_EVENT_LOG_DIR`
- Event types tracked:
  - TTS events: request, start, first audio, playback start/end, errors
  - Recording events: start, end, saved
  - STT events: request, start, complete, no speech, errors
  - System events: session start/end, transport switches, provider switches
- Automatic timing metric calculation from event timestamps
- Integration with conversation flow for accurate performance tracking
- Provider management tools for voice-mode
  - `refresh_provider_registry` tool to manually update health checks
  - `get_provider_details` tool to inspect specific endpoints
  - Support for filtering by service type (tts/stt) or specific URL
- Automatic TTS failover support in conversation tools
  - Systematic failover through all configured endpoints
  - Failed endpoints marked as unhealthy for automatic exclusion
  - Better error tracking and debugging information

### Changed

- TTS provider selection algorithm now uses URL-priority based selection
  - Iterates through TTS_BASE_URLS in preference order
  - Supports both voice and model preference matching
  - More predictable provider selection behavior
- Default TTS configuration updated for local-first experience
  - Kokoro (127.0.0.1:8880) prioritized over OpenAI
  - Default voices: af_sky, alloy (available on both providers)
  - Model preference order: gpt-4o-mini-tts, tts-1-hd, tts-1
- Voice parameter selection guidelines added to CLAUDE.md
  - Encourages auto-selection over manual specification
  - Clear examples of when to specify parameters

### Fixed

- Negative response time calculation in conversation metrics
  - Response time now correctly measured from end of recording
  - Event-based timing provides more accurate measurements

### Removed

- VOICE_ALLOW_EMOTIONS environment variable (emotional TTS now automatic with gpt-4o-mini-tts)

## [2.3.0] - 2025-06-23

### Added

- Comprehensive uv/uvx documentation (`docs/uv.md`)
  - Installation and version management guide
  - Development setup instructions
  - Integration with Claude Desktop
- Documentation section in README with organized links to all guides
- WSL2 microphone troubleshooting guide and diagnostic script
- Test script for direct STT verification

### Fixed

- STT audio format now defaults to MP3 when base format is PCM, fixing OpenAI Whisper compatibility
  - OpenAI Whisper API doesn't support PCM format for uploads
  - Automatic fallback ensures STT continues to work with default configuration

### Changed

- Simplified audio feedback configuration to boolean AUDIO_FEEDBACK_ENABLED
- Removed voice feedback functionality, keeping only chime feedback
- Updated provider base URL specification to use comma-separated lists
- PCM remains the default format for TTS streaming (best performance)
- Standardized audio sample rate to 24kHz across codebase (was 44.1kHz)
  - Updated SAMPLE_RATE configuration constant
  - Replaced all hardcoded sample rate values with config constant
  - Aligned test mocks with new standard rate
  - Ensures consistency between OpenAI and Kokoro TTS providers

## [2.2.0] - 2025-06-22

### Added

- Configurable audio format support with PCM as the default for TTS streaming
- Environment variables for audio format configuration:
  - `VOICEMODE_AUDIO_FORMAT` - Primary format (default: pcm)
  - `VOICEMODE_TTS_AUDIO_FORMAT` - TTS-specific override (default: pcm)
  - `VOICEMODE_STT_AUDIO_FORMAT` - STT-specific override
- Support for multiple audio formats: pcm, mp3, wav, flac, aac, opus
- Format-specific quality settings:
  - `VOICEMODE_OPUS_BITRATE` (default: 32000)
  - `VOICEMODE_MP3_BITRATE` (default: 64k)
  - `VOICEMODE_AAC_BITRATE` (default: 64k)
- Automatic format validation based on provider capabilities
- Provider-aware format fallback logic
- Test suite for audio format configuration
- Streaming audio playback infrastructure:
  - `VOICEMODE_STREAMING_ENABLED` (default: true)
  - `VOICEMODE_STREAM_CHUNK_SIZE` (default: 4096)
  - `VOICEMODE_STREAM_BUFFER_MS` (default: 150)
  - `VOICEMODE_STREAM_MAX_BUFFER` (default: 2.0)
- TTFA (Time To First Audio) metric in timing output
- Per-request audio format override via `audio_format` parameter in conversation tools
- **Live Statistics Dashboard**: Comprehensive conversation performance tracking
  - Real-time performance metrics (TTFA, TTS generation, STT processing, total turnaround)
  - Session statistics (interaction counts, success rates, provider usage)
  - MCP tools: `voice_statistics`, `voice_statistics_summary`, `voice_statistics_recent`, `voice_statistics_reset`, `voice_statistics_export`
  - MCP resources: `voice://statistics/{type}`, `voice://statistics/summary/{format}`, `voice://statistics/export/{timestamp}`
  - Automatic integration with conversation tools - no manual tracking required
  - Thread-safe statistics collection across concurrent operations
  - Memory-efficient storage (maintains last 1000 interactions)

### Changed

- **BREAKING**: All `VOICE_MODE_` environment variables renamed to `VOICEMODE_`
  - `VOICE_MODE_DEBUG` → `VOICEMODE_DEBUG`
  - `VOICE_MODE_SAVE_AUDIO` → `VOICEMODE_SAVE_AUDIO`
  - `VOICE_MODE_AUDIO_FEEDBACK` → `VOICEMODE_AUDIO_FEEDBACK`
  - `VOICE_MODE_FEEDBACK_VOICE` → `VOICEMODE_FEEDBACK_VOICE`
  - `VOICE_MODE_FEEDBACK_MODEL` → `VOICEMODE_FEEDBACK_MODEL`
  - `VOICE_MODE_FEEDBACK_STYLE` → `VOICEMODE_FEEDBACK_STYLE`
  - `VOICE_MODE_PREFER_LOCAL` → `VOICEMODE_PREFER_LOCAL`
  - `VOICE_MODE_AUTO_START_KOKORO` → `VOICEMODE_AUTO_START_KOKORO`
- Also renamed non-prefixed variables to use `VOICEMODE_` prefix:
  - `VOICE_ALLOW_EMOTIONS` → `VOICEMODE_ALLOW_EMOTIONS`
  - `VOICE_EMOTION_AUTO_UPGRADE` → `VOICEMODE_EMOTION_AUTO_UPGRADE`
- Default audio format changed from MP3 to PCM for zero-latency TTS streaming
- Audio format is now validated against provider capabilities before use
- Dynamic audio loading based on format instead of hardcoded MP3
- Centralized all configuration in `voice_mcp/config.py` to eliminate duplication
- Logger names updated from "voice-mcp" to "voicemode"
- Debug directory paths updated:
  - `~/voice-mcp_recordings/` → `~/voicemode_recordings/`
  - `~/voice-mcp_audio/` → `~/voicemode_audio/`

### Benefits

- Zero-latency TTS streaming with PCM format
- Best real-time performance for voice conversations
- Universal compatibility with all audio systems
- Maintains backward compatibility with compressed formats
- Cleaner, consistent environment variable naming

### Known Issues

- OpenAI TTS with Opus format produces poor audio quality - NOT recommended for streaming
  - Use PCM (default) or MP3 for TTS instead
  - Opus still works well for STT uploads and file storage

## [2.1.3] - 2025-06-20

## [2.1.2] - 2025-06-20

## [2.1.1] - 2025-06-20

### Fixed

- Fixed `voice_status` tool error where `get_provider_display_status` was called with incorrect arguments
- Updated `.mcp.json` to use local package installation with `--refresh` flag

### Added

- Audio feedback chimes for recording start/stop (inspired by PR #1 from @jtuffin)
- New `VOICE_MODE_AUDIO_FEEDBACK` configuration with options: `chime` (default), `voice`, `both`, `none`
- Backward compatibility for boolean audio feedback values

### Changed

- Replaced all references from `voice-mcp` to `voice-mode` throughout documentation
- Updated MCP configuration examples to use `uvx` instead of outdated `./mcp-servers/` directory
- Removed hardcoded version from `server_new.py`
- Changed default listen duration to 15 seconds (from 10s/20s) in all voice conversation functions for better balance
- Audio feedback now defaults to chimes instead of voice for faster, less intrusive feedback

## [2.1.0] - 2025-06-20

## [2.0.3] - 2025-06-20

## [2.0.2] - 2025-06-20

## [2.0.1] - 2025-06-20

### Changed

- Consolidated package structure from three to two pyproject.toml files
- Removed unpublishable `voicemode` package configuration
- Made `voice-mode` the primary package (in pyproject.toml)
- Moved `voice-mcp` to secondary configuration (pyproject-voice-mcp.toml)

### Added

- Documentation for local development with uvx (`docs/local-development-uvx.md`)

## [2.0.0] - 2025-06-20

### 🎉 Major Project Rebrand: VoiceMCP → VoiceMode

We're excited to announce that **voice-mcp** has been rebranded to **VoiceMode**!

This change reflects our vision for the project's future. While MCP (Model Context Protocol) describes the underlying technology, VoiceMode better captures what this tool actually delivers - a seamless voice interaction mode for AI assistants.

#### Why the Change?

- **Clarity**: VoiceMode immediately communicates the tool's purpose
- **Timelessness**: The name isn't tied to a specific protocol that may evolve
- **Simplicity**: Easier to remember and more intuitive for users

#### What's Changed?

- Primary command renamed from `voice-mcp` to `voicemode`
- GitHub repository moved to `mbailey/voicemode`
- Primary PyPI package is now `voice-mode` (hyphenated due to naming restrictions)
- Legacy `voice-mcp` package maintained for backward compatibility
- Documentation and branding updated throughout
- Simplified package structure to dual-package configuration

#### Backward Compatibility

- The `voice-mcp` command remains available for existing users
- Both `voice-mode` and `voice-mcp` packages available on PyPI
- All packages provide the `voicemode` command

### Changed

- Consolidated package configuration to two pyproject.toml files
- Made `voice-mode` the primary package with VoiceMode branding
- Updated package descriptions to reflect the rebrand

### Added

- Local development documentation for uvx usage

## [0.1.30] - 2025-06-19

### Added

- Audio feedback with whispered responses by default
- Configurable audio feedback style (whisper or shout) via VOICE_MODE_FEEDBACK_STYLE environment variable
- Support for overriding audio feedback settings per conversation

## [0.1.29] - 2025-06-17

### Changed

- Refactored MCP prompt names to use kebab-case convention (kokoro-start, kokoro-stop, kokoro-status, voice-status)
- Renamed Kokoro tool functions to follow consistent naming pattern (start_kokoro → kokoro_start, stop_kokoro → kokoro_stop)

## [0.1.28] - 2025-06-17

### Added

- MCP prompts for Kokoro TTS management:
  - `kokoro-start` - Start the local Kokoro TTS service
  - `kokoro-stop` - Stop the local Kokoro TTS service
  - `kokoro-status` - Check the status of Kokoro service
  - `voice-status` - Check comprehensive status of all voice services
- Instructions in CLAUDE.md for AI assistants on when to use Kokoro tools

## [0.1.27] - 2025-06-17

### Added

- Voice chat prompt/command (`/voice-mcp:converse`) for interactive voice conversations
- Automatic local provider preference with VOICE_MODE_PREFER_LOCAL environment variable
- Documentation improvements with better organization and cross-linking

### Changed

- Renamed voice_chat prompt to converse for clarity
- Simplified voice_chat prompt to take no arguments

## [0.1.26] - 2025-06-17

### Fixed

- Added missing voice_mode() function to cli.py for voice-mode command

## [0.1.25] - 2025-06-17

### Added

- Build tooling improvements for dual package maintenance

### Fixed

- Missing psutil dependency in voice-mode package

## [0.1.24] - 2025-06-17

### Fixed

- Improved signal handling for proper Ctrl-C shutdown
  - First Ctrl-C attempts graceful shutdown
  - Second Ctrl-C forces immediate exit

## [0.1.23] - 2025-06-17

### Added

- Provider registry system MVP for managing TTS/STT providers
  - Dynamic provider discovery and registration
  - Automatic availability checking
  - Feature-based provider filtering
- Dual package name support (voice-mcp and voice-mode)
  - Both commands now available in voice-mode package
  - Maintains backward compatibility
- Service management tools for Kokoro TTS:
  - `start_kokoro` - Start the Kokoro TTS service using uvx
  - `stop_kokoro` - Stop the running Kokoro service
  - `kokoro_status` - Check service status with CPU/memory usage
- Automatic cleanup of services on server shutdown
- psutil dependency for process monitoring
- `list_tts_voices` tool to list all available TTS voices by provider
  - Shows OpenAI standard and enhanced voices with characteristics
  - Lists Kokoro voices with descriptions
  - Includes usage examples and emotional speech guidance
  - Checks API/service availability for each provider

### Changed

- Default TTS voices updated: alloy for OpenAI, af_sky for Kokoro

## [0.1.22] - 2025-06-16

### Added

- Local STT/TTS configuration support in .mcp.json
- Split TTS metrics into generation and playback components for better performance insights
  - Tracks TTS generation time (API call) separately from playback time
  - Displays metrics as tts_gen, tts_play, and tts_total

### Changed

- Modified text_to_speech() to return (success, metrics) tuple
- Updated all tests to handle new TTS return format

## [0.1.21] - 2025-06-16

### Added

- VOICE_MODE_SAVE_AUDIO environment variable to save all TTS/STT audio files
- Audio files saved to ~/voice-mcp_audio/ with timestamps
- Improved voice selection documentation and guidance

### Changed

- Voice parameter changed from Literal to str for flexibility in voice selection

## [0.1.19] - 2025-06-15

### Added

- TTS provider selection parameter to converse function ("openai" or "kokoro")
- Auto-detection of TTS provider based on voice selection
- Support for multiple TTS endpoints with provider-specific clients

## [0.1.18] - 2025-06-15

### Changed

- Removed mcp-neovim-server from .mcp.json configuration

## [0.1.17] - 2025-06-15

### Changed

- Minor version bump (no functional changes)

## [0.1.16] - 2025-06-15

## [0.1.16] - 2025-06-15

### Added

- Voice parameter to converse function for dynamic TTS voice selection
- Support for Kokoro voices: af_sky, af_sarah, am_adam, af_nicole, am_michael
- Python 3.13 support with conditional audioop-lts dependency

### Fixed

- BrokenResourceError when concurrent voice operations interfere with MCP stdio communication
- Enhanced sounddevice stderr redirection workaround to prevent stdio corruption
- Added concurrency lock to serialize audio operations and prevent race conditions
- Protected stdio file descriptors during audio recording and playback operations
- Added anyio.BrokenResourceError to exception handling for MCP disconnections
- Configure pytest to exclude manual test scripts from CI builds

## [0.1.15] - 2025-06-14

### Fixed

- Removed load_dotenv call that was causing import error

## [0.1.14] - 2025-06-14

### Fixed

- Updated GitHub workflows for new project structure

## [0.1.13] - 2025-06-14

### Added

- Performance timing in voice responses showing TTS, recording, and STT durations
- Local STT/TTS documentation for Whisper.cpp and Kokoro
- CONTRIBUTING.md with development setup instructions
- CHANGELOG.md for tracking changes

### Changed

- Refactored from python-package subdirectory to top-level Python package
- Moved MCP server symlinks from mcp-servers/ to bin/ directory
- Updated wrapper script to properly resolve symlinks for venv detection
- Improved signal handlers to prevent premature exit
- Configure build to only include essential files in package

### Fixed

- Audio playback dimension mismatch when adding silence buffer
- MCP server connection persistence (was disconnecting after each request)
- Event loop cleanup errors on shutdown
- Wrapper script path resolution for symlinked execution
- Critical syntax errors in voice-mcp script

### Removed

- Unused python-dotenv dependency
- Temporary test files (test_audio.py, test_minimal_mcp.py)
- Redundant test dependencies in pyproject.toml
- All container/Docker support

## [0.1.12] - 2025-06-14

### Added

- Kokoro TTS support with configuration examples
- Export examples in .env.example for various setups
- Centralized version management and automatic PyPI publishing

### Changed

- Simplified project structure with top-level package

## [0.1.11] - 2025-06-13

### Added

- Initial voice-mcp implementation
- OpenAI-compatible STT/TTS support
- LiveKit integration for room-based voice communication
- MCP tool interface with converse, listen_for_speech, check_room_status, and check_audio_devices
- Debug mode with audio recording capabilities
- Support for multiple transport methods (local microphone and LiveKit)

## [0.1.0 - 0.1.10] - 2025-06-13

### Added

- Initial development and iteration of voice-mcp
- Basic MCP server structure
- OpenAI API integration for STT/TTS
- Audio recording and playback functionality
- Configuration via environment variables
