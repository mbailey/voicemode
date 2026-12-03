"""VM-2072 — the audio guard, drilled in BOTH directions.

A guard nobody has seen fail is not known to work, and a guard nobody has seen
*decline* to fire is not known to be safe either.  A false RED costs as much as
a miss here: hits decide the exit status, so one phantom fails a whole suite and
sends somebody hunting a device open that never happened — on the one repo whose
audio symptoms have already been misattributed once.

So every drill below is one of two shapes:

* **fires when it should** — a real call at a real entry point, blocked;
* **does not fire when it should not** — an inert call that must pass through
  untouched and unrecorded.

These are deliberate provocations, so they run inside ``expect_blocked()``,
which labels their hits and keeps them out of the exit status.  It also asserts
the guard actually fired: a drill that provokes nothing fails.
"""

from __future__ import annotations

import inspect
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import numpy as np
import pytest
try:
    import sounddevice as sd
except Exception as _sd_exc:  # OSError or PortAudioError: no PortAudio (VM-2597)
    # pytest.importorskip catches ImportError only, so skip explicitly.
    pytest.skip(f"sounddevice unimportable: {_sd_exc!r}", allow_module_level=True)

from tests import audio_guard
from tests.audio_guard import (
    AudioDeviceTouchedInTest,
    AudioSubprocessSpawnedInTest,
    expect_blocked,
    subprocess_layer,
)

REPO_ROOT = Path(__file__).resolve().parent.parent

#: Silent audio.  If every layer of the guard were broken at once this would
#: still make no sound — the drills are written so that failure is quiet, not
#: painful for whoever is at the machine.
SILENCE = np.zeros((1024, 1), dtype=np.float32)


class TestGuardIsArmed:
    """A clean run must be distinguishable from a run where nothing armed."""

    def test_guard_is_armed_in_a_default_run(self):
        assert audio_guard.STATE["armed"] is True, (
            "the audio guard did not arm — a green run means nothing"
        )
        assert audio_guard.current_mode() == audio_guard.MODE_BLOCK

    def test_covered_set_is_derived_not_typed(self):
        layer = audio_guard.STATE["layers"]["sounddevice"]
        assert layer["guard_count"] > 20
        assert layer["sounddevice_version"] == sd.__version__
        assert layer["backstop_installed"] is True


class TestSounddeviceLayerFires:
    def test_play_is_blocked(self):
        with expect_blocked("play", label="drill: sd.play"):
            with pytest.raises(AudioDeviceTouchedInTest):
                sd.play(SILENCE, samplerate=44100)

    def test_lazy_in_function_import_is_blocked(self):
        """The shape used at config.py:1423 and core.py:491/502/833."""
        def records():
            import sounddevice as lazily_imported

            return lazily_imported.rec(1024, samplerate=16000, channels=1)

        with expect_blocked("rec", label="drill: lazy import"):
            with pytest.raises(AudioDeviceTouchedInTest):
                records()

    def test_from_import_alias_is_blocked(self):
        """``from sounddevice import play`` binds the object, not the module."""
        from sounddevice import play as aliased

        with expect_blocked("play", label="drill: from-import alias"):
            with pytest.raises(AudioDeviceTouchedInTest):
                aliased(SILENCE, samplerate=44100)

    def test_stream_subclass_nobody_enumerated_is_blocked(self):
        """The not-a-whitelist property, demonstrated rather than argued.

        This class did not exist when the guard armed and appears in no
        enumeration anywhere.  It is caught because every stream in sounddevice
        constructs through ``_StreamBase``.
        """
        class StreamNobodyHasEverSeen(sd._StreamBase):
            pass

        with expect_blocked("_StreamBase.__init__", label="drill: novel subclass"):
            with pytest.raises(AudioDeviceTouchedInTest):
                StreamNobodyHasEverSeen(kind="output", samplerate=44100, channels=1)

    def test_property_is_guarded_as_a_property(self):
        """Patching a property with a bare function would silently disarm it.

        ``Stream.active`` is a property: replacing it with a plain function
        turns a guarded read into an unguarded attribute lookup and the guard
        never fires — silently, which is this task's whole defect family.
        """
        static = inspect.getattr_static(sd.Stream, "active")
        assert isinstance(static, property), "the guard replaced a property with a function"

        # object.__new__ skips the (guarded) __init__, so the property getter
        # can be reached without opening anything first.
        uninitialised = object.__new__(sd.Stream)
        with expect_blocked("Stream.active", label="drill: property"):
            with pytest.raises(AudioDeviceTouchedInTest):
                uninitialised.active

    def test_hit_is_recorded_even_when_the_caller_swallows_the_exception(self):
        """Measured on this repo: the code under test caught the guard and the
        run still said "10 passed".  The record is what survives that."""
        before = len(audio_guard.HITS)
        with expect_blocked("query_devices", label="drill: swallowed"):
            try:
                sd.query_devices()
            except Exception:  # exactly what dependencies.py:90 does
                pass
        assert len(audio_guard.HITS) > before


class TestPortAudioBackstop:
    """Layer 3: the hardware boundary itself, for anything the derivation missed."""

    def test_direct_lib_call_is_caught(self):
        with expect_blocked("_lib.Pa_GetDeviceCount", label="drill: backstop"):
            with pytest.raises(AudioDeviceTouchedInTest):
                sd._lib.Pa_GetDeviceCount()

    def test_inert_symbols_pass_through_untouched(self):
        """False-positive drill.  Version and error-text symbols touch nothing;
        blocking ``Pa_GetErrorText`` would corrupt ``PortAudioError.__str__``."""
        before = len(audio_guard.HITS)
        version = sd._lib.Pa_GetVersion()
        assert isinstance(version, int)
        assert len(audio_guard.HITS) == before, "the backstop recorded an inert call"

    def test_constants_are_not_calls(self):
        before = len(audio_guard.HITS)
        assert sd._lib.paClipOff is not None
        assert len(audio_guard.HITS) == before


class TestNoFalsePositives:
    def test_portaudio_error_construction_is_not_a_hit(self):
        """Live site: converse.py:1552 raises ``sd.PortAudioError`` on the
        device-disconnected path.  Recording that as a device touch would fail
        runs for an error handler doing its job."""
        before = len(audio_guard.HITS)
        error = sd.PortAudioError("device disconnected")
        assert isinstance(error, Exception)
        # Rendering it must not fire either: PortAudioError.__str__ only reaches
        # the device on its three-argument branch, and AST reachability cannot
        # see that. The derivation leaves it MEDIATED and says so in the report
        # rather than guarding it and inventing a phantom hit here.
        assert "device disconnected" in str(error)
        assert len(audio_guard.HITS) == before

    def test_ordinary_subprocess_is_not_recorded_as_a_crossing(self):
        before = len(audio_guard.HITS)
        subprocess.run([sys.executable, "-c", "pass"], check=True)
        assert len(audio_guard.HITS) == before

    @pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
    def test_inert_ffmpeg_invocation_is_allowed_and_recorded(self):
        """``ffmpeg -version`` cannot make a sound, and blocking it once aborted
        collection of this very suite.  It is ALLOWED — and still recorded, so a
        wrong judgement is visible instead of silent."""
        before = len(audio_guard.HITS)
        subprocess.run(["ffmpeg", "-version"], capture_output=True, check=True)
        new = audio_guard.HITS[before:]
        assert new, "an audio-capable spawn was allowed WITHOUT being recorded"
        assert all(hit["disposition"] == "allowed" for hit in new)
        assert not [hit for hit in new if hit["disposition"] == "blocked"]


class TestSubprocessLayerFires:
    def test_audio_player_is_blocked(self):
        with expect_blocked("subprocess.run", label="drill: afplay"):
            with pytest.raises(AudioSubprocessSpawnedInTest):
                subprocess.run(["afplay", "/System/Library/Sounds/Ping.aiff"])

    def test_argv_built_at_runtime_is_still_caught(self):
        """The DJ path builds its ``mpv`` argv in a variable
        (``dj/controller.py:104`` from a list built at ``:89``), so a static
        scan would arm nothing for it.  Interception is at runtime."""
        player = "mpv"
        command = [player, "--no-video", "/tmp/track.mp3"]
        with expect_blocked("subprocess.Popen", label="drill: mpv"):
            with pytest.raises(AudioSubprocessSpawnedInTest):
                subprocess.Popen(command)

    def test_shell_pipeline_into_a_player_is_caught(self):
        with expect_blocked(label="drill: shell pipeline"):
            with pytest.raises(AudioSubprocessSpawnedInTest):
                os.system("cat /tmp/x.wav | paplay")


class TestOneSpawnIsOneEntry:
    """A single spawn crosses three guarded surfaces; it must count once.

    ``subprocess.run`` → ``subprocess.Popen`` → ``_posixsubprocess.fork_exec``
    are all guarded, so one ``ffprobe`` used to appear as three spawns and
    three hits.  The census is what the guard offers as evidence about child
    processes it cannot see INSIDE (see ``NON_COVERAGE``), so it has to count
    processes rather than call frames or the evidence is inflated threefold.
    """

    @pytest.mark.skipif(not shutil.which("ffprobe"), reason="ffprobe not installed")
    def test_one_audio_capable_spawn_records_one_hit(self):
        before = len(audio_guard.HITS)
        subprocess.run(["ffprobe", "-version"], capture_output=True, check=True)
        new = audio_guard.HITS[before:]
        assert len(new) == 1, [h["entry_point"] for h in new]
        assert new[0]["disposition"] == "allowed"


class TestOptInPathRefusesWhatItCannotMute:
    """⚠️ A PROCESS CANNOT BE MUTED — it can only not be started.

    The mute path originally recorded an audio spawn as *"muted ... no device
    touched"* and then **really ran it**: ``afplay`` under ``pytest -m audio``
    would have played through the speakers of whoever is at this machine while
    the report said the run was quiet.  Found by fix-001's peer review, proven
    with a spawn that reached the exec and died on ENOENT (nothing audible).

    This drill keeps that door shut.  It provokes the mute decision directly
    rather than under ``-m audio``, because the drill must run in the DEFAULT
    suite — a regression test that only runs on the opt-in path would be
    protecting the opt-in path with a test on the opt-in path.
    """

    def test_mute_mode_refuses_an_audio_spawn_instead_of_running_it(self, monkeypatch):
        from tests.audio_guard import subprocess_layer

        monkeypatch.setitem(subprocess_layer._ARMED, "mode", audio_guard.MODE_MUTE)
        before = len(audio_guard.HITS)

        # pw-play is PipeWire: it cannot exist on this Darwin host, so if the
        # guard ever lets this through again the failure is ENOENT rather than
        # a noise. The assertion is that we never get that far.
        with pytest.raises(AudioSubprocessSpawnedInTest) as excinfo:
            subprocess.run(["pw-play", "/tmp/does-not-exist.wav"])

        assert "cannot be muted" in str(excinfo.value)
        new = audio_guard.HITS[before:]
        assert len(new) == 1
        assert new[0]["disposition"] == "refused", (
            "an audio spawn on the opt-in path must be REFUSED — recording it "
            "as 'muted' and running it anyway is how this bug read as quiet"
        )

    def test_a_refusal_does_not_fail_the_run(self):
        """Using the opt-in path as designed is not a defect."""
        refused = [h for h in audio_guard.HITS if h["disposition"] == "refused"]
        assert refused, "the refusal drill above did not record anything"
        assert not [h for h in audio_guard.failing_hits()
                    if h["disposition"] == "refused"]


class TestNonCoverageIsStatedNotSilent:
    """Reported non-coverage is acceptable; silent non-coverage is a dead guard.

    The sharp case is a CHILD PROCESS.  The guard records every spawn and
    blocks judged-audio programs, but it does not live inside the child: a
    child that opens the device itself never reaches the hit record.  Peer
    review demonstrated a child ``python -c "import sounddevice;
    sd.query_devices()"`` enumerating ten real devices while the summary
    printed *"GREEN — nothing reached the real audio device"*.

    The gap is narrow and is not closable from here — but a verdict that
    claims more than the instrument looked at is this task's own defect shape,
    so the boundary is now stated on every run.  This test is what keeps it
    stated.
    """

    def test_child_processes_are_named_in_the_non_coverage_table(self):
        areas = {item["area"] for item in audio_guard.NON_COVERAGE}
        assert "child processes" in areas
        assert "tool-use soundfonts" in areas

    def test_every_report_carries_the_non_coverage_and_its_scope(self):
        payload = audio_guard.report_payload()
        assert payload["non_coverage"] == audio_guard.NON_COVERAGE
        assert "child process" in payload["verdict_scope"]

    def test_the_verdict_line_is_scoped_to_this_process(self):
        import inspect as _inspect

        from tests.audio_guard import plugin

        source = _inspect.getsource(plugin._Reporter._write_hits)
        assert "IN THIS PROCESS" in source, (
            "the GREEN line claims more than the guard measured"
        )


class TestGuardSurvivesItsOwnDisarming:
    """``importlib.reload(sounddevice)`` removes every guard, silently.

    Silently is the operative word: a reload writes straight into the module's
    ``__dict__``, so the rebinding watcher never sees it, and it builds BRAND
    NEW class objects — so re-installing attribute by attribute would restore
    the module-level functions and leave every stream class unguarded while
    *looking* re-armed.  The teardown check answers a reload as a reload: it
    re-derives and arms again from scratch, and says so as an event.

    The drill INSPECTS and never CALLS while the guard is down.  Calling
    ``sd.play()`` in that window would open the real device of whoever is at
    this machine — which is the thing we are here to prevent, not to prove.
    """

    def test_a_reload_removes_the_guards(self):
        import importlib

        importlib.reload(sd)
        assert not hasattr(sd.play, "__vm2072_audio_guard__"), (
            "expected the reload to remove the guard — if it did not, this "
            "drill is no longer testing anything"
        )

    def test_the_guard_came_back_by_itself(self):
        """Runs immediately after the reload drill, in file order."""
        assert hasattr(sd.play, "__vm2072_audio_guard__"), (
            "the guard did not survive a reload of sounddevice"
        )
        assert hasattr(sd._lib.Pa_OpenStream, "__vm2072_audio_guard__"), (
            "the PortAudio backstop did not come back with the rest"
        )
        events = [e["event"] for e in audio_guard.EVENTS]
        assert "guard-full-rearm" in events, (
            "the reload was repaired without being recorded — a silent repair "
            "is only one bug away from a silent hole"
        )

    def test_the_rearmed_guard_actually_fires(self):
        with expect_blocked("play", label="drill: post-reload"):
            with pytest.raises(AudioDeviceTouchedInTest):
                sd.play(SILENCE, samplerate=44100)


class TestConditionalTriggersMatchArgvStructure:
    """A conditional program is judged on WHERE the trigger appears.

    The triggers were originally tested with ``t in " ".join(argv)``.  Under
    that rule ``piper``'s ``-`` (meaning "write to stdout") matched the dash of
    ``--model``, so EVERY ``piper`` invocation with any flag was blocked, and
    ``ffmpeg -i alsa_capture.wav`` was blocked on a FILENAME.  A false RED costs
    as much as a miss here — hits decide the exit status — so both directions
    are drilled: the structural match still fires on the real thing, and no
    longer fires on the lookalike.
    """

    def test_piper_writing_a_file_is_not_blocked(self):
        """The regression itself: a flag is not a ``-``."""
        match = subprocess_layer._audio_match(
            ["piper", "--model", "en_US.onnx", "--output_file", "/tmp/out.wav"])
        assert match["program"] == "piper"
        assert match["block"] is False, (
            "a piper invocation writing a WAV file was blocked because '-' "
            "was matched as a substring of '--model'"
        )
        assert match["triggers_fired"] == []

    def test_piper_piping_raw_audio_onward_is_still_blocked(self):
        for argv in (["piper", "--model", "x.onnx", "--output-raw"],
                     ["piper", "--output_raw"],
                     ["piper", "-"]):
            match = subprocess_layer._audio_match(argv)
            assert match["block"] is True, argv
            assert match["triggers_fired"], argv

    def test_a_filename_that_merely_reads_like_a_device_is_not_a_device(self):
        match = subprocess_layer._audio_match(
            ["ffmpeg", "-i", "/tmp/alsa_capture.wav", "/tmp/out.mp3"])
        assert match["block"] is False, (
            "a file named alsa_capture.wav is not an audio device"
        )

    def test_an_audio_device_muxer_is_still_blocked_both_spellings(self):
        for argv in (["ffmpeg", "-f", "alsa", "default"],
                     ["ffmpeg", "-f=audiotoolbox", "-"],
                     ["ffmpeg", "-i", "x.wav", "-f", "coreaudio", "default"]):
            match = subprocess_layer._audio_match(argv)
            assert match["block"] is True, argv

    def test_a_word_inside_another_word_is_not_the_word(self):
        """``essay`` is not ``say``; ``Sounds good`` is not ``sound``."""
        for argv in (["osascript", "-e", 'display dialog "essay"'],
                     ["osascript", "-e", 'display dialog "Soundstage"']):
            match = subprocess_layer._audio_match(argv)
            assert match["block"] is False, argv

    def test_a_script_that_really_speaks_is_still_blocked(self):
        for argv in (["osascript", "-e", 'say "hello"'],
                     ["osascript", "-e", "set volume output volume 50"],
                     ["powershell", "-c", "[console]::Beep(440,500)"],
                     ["powershell", "-Command",
                      "(New-Object System.Media.SoundPlayer 'x.wav').Play()"]):
            match = subprocess_layer._audio_match(argv)
            assert match["block"] is True, argv

    def test_the_flag_itself_is_never_the_script(self):
        """``-e`` is an option letter, not AppleScript.

        Only non-flag arguments are searched, so an option that happens to
        contain a trigger word cannot fire one.
        """
        match = subprocess_layer._audio_match(["osascript", "--saymore",
                                               "tell app \"Finder\" to close"])
        assert match["block"] is False

    def test_the_program_is_judged_on_its_own_arguments_only(self):
        """A pipeline's later program does not lend its argv to an earlier one."""
        match = subprocess_layer._audio_match("ffprobe alsa.wav")
        assert match["program"] == "ffprobe"
        assert match["block"] is False

    @pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
    def test_on_the_real_path_the_lookalike_runs_and_is_recorded(self):
        """Not a classification test: a real spawn, through the real guard.

        ``ffmpeg`` really runs (and fails on the missing file, silently — no
        output device is involved). What matters is that the guard ALLOWED it
        and still RECORDED it with its reason.
        """
        before = len(audio_guard.HITS)
        subprocess.run(["ffmpeg", "-i", "/tmp/vm2072-alsa-nonexistent.wav",
                        "-f", "null", "-"],
                       capture_output=True, check=False)
        new = audio_guard.HITS[before:]
        assert len(new) == 1, [h["entry_point"] for h in new]
        assert new[0]["disposition"] == "allowed"
        assert new[0]["triggers_fired"] == []

    def test_on_the_real_path_the_real_thing_is_still_stopped(self):
        """No process is started, so this drill cannot make a sound even if
        ``piper`` were installed."""
        with expect_blocked("subprocess.run", label="drill: piper --output-raw"):
            with pytest.raises(AudioSubprocessSpawnedInTest):
                subprocess.run(["piper", "--model", "x.onnx", "--output-raw"])

    def test_the_judgement_gaps_travel_with_the_report(self):
        """What the tables knowingly do not claim is IN the receipt."""
        gaps = subprocess_layer.census_summary()["known_judgement_gaps"]
        assert gaps and all("why_not_closed" in gap for gap in gaps)


class TestTheGuardNeverClaimsARepairItDidNotPerform:
    """A log that manufactures confidence is the dead-guard family, reversed.

    The plugin used to emit ``guard-rearmed`` for the SUBPROCESS layer, which
    had no ``rearm()`` — a repair announced, never performed, in exactly the
    record a human would consult after an incident.  Found by fix-001's peer
    review.

    Ordering-dependent by design, like the reload drill above: the hole has to
    survive one teardown for the plugin to be the thing that repairs it.  The
    target is ``subprocess.check_output`` deliberately — no drill in this suite
    spawns audio through it, and ``Popen``/``fork_exec`` stay armed underneath
    it regardless, so the window cannot become audible.
    """

    def test_both_layers_can_perform_the_repair_the_plugin_announces(self):
        from tests.audio_guard import sounddevice_layer

        for module in (sounddevice_layer, subprocess_layer):
            assert callable(getattr(module, "rearm", None)), (
                f"{module.__name__} is announced as re-armed but cannot re-arm"
            )

    def test_a_guard_removed_mid_test_is_really_gone(self):
        original = next(o for owner, name, o in subprocess_layer._ORIGINALS
                        if owner is subprocess and name == "check_output")
        subprocess.check_output = original  # not monkeypatch: it must SURVIVE
        assert not hasattr(subprocess.check_output, "__vm2072_audio_guard__")

    def test_the_plugin_repaired_it_and_reported_the_repair_truthfully(self):
        """Runs immediately after the removal, in file order."""
        assert hasattr(subprocess.check_output, "__vm2072_audio_guard__"), (
            "the subprocess layer did not come back — the window stayed open"
        )
        rearmed = [e for e in audio_guard.EVENTS
                   if e["event"] == "guard-rearmed" and e.get("layer") == "subprocess"]
        assert rearmed, "the repair happened but was never recorded"
        assert rearmed[-1]["restored"] == 1, rearmed[-1]

    def test_the_repaired_guard_actually_fires(self):
        with expect_blocked("subprocess.check_output", label="drill: post-rearm"):
            with pytest.raises(AudioSubprocessSpawnedInTest):
                subprocess.check_output(["afplay", "/System/Library/Sounds/Ping.aiff"])

    def test_no_rearm_event_anywhere_claims_a_repair_of_nothing(self):
        for event in audio_guard.EVENTS:
            if event["event"] != "guard-rearmed":
                continue
            assert event["restored"] not in (0, None), event

    def test_a_repair_that_restores_nothing_is_reported_as_a_failure(self):
        """The honest-reporting path, driven directly through the real code."""
        from tests.audio_guard import plugin

        before = len(audio_guard.EVENTS)
        plugin._Reporter._repair(
            "subprocess", subprocess_layer, "<drill>",
            [{"owner": "subprocess", "attribute": "no_such_attribute",
              "found": "NoneType"}],
        )
        new = [e["event"] for e in audio_guard.EVENTS[before:]]
        assert new == ["guard-rearm-failed"], new

    def test_a_layer_that_cannot_rearm_is_not_reported_as_rearmed(self):
        """No such layer today — which is why the branch needs a drill."""
        from tests.audio_guard import plugin

        class LayerWithoutRearm:
            __name__ = "layer_without_rearm"

        before = len(audio_guard.EVENTS)
        plugin._Reporter._repair(
            "stub", LayerWithoutRearm(), "<drill>",
            [{"owner": "stub", "attribute": "x", "found": "NoneType"}],
        )
        new = [e["event"] for e in audio_guard.EVENTS[before:]]
        assert new == ["guard-not-rearmable"], new


class TestEndToEndInAChildRun:
    """The criteria that can only be shown by a WHOLE RUN, run as a whole run.

    A child pytest is spawned on a directory that has never heard of this repo's
    markers, conftest or acceptance.  It demonstrates, in one go:

    * **decay** — a NEW test in a NEW file that NOBODY marked cannot reach the
      device, with no marker list touched by anyone;
    * **exit status from the hit record** — the child's tests all PASS (they
      swallow the guard, as this repo's own code does) and the run still fails;
    * **lifetime** — a crossing from a thread that outlives its test is still
      recorded and attributed to what it outlived;
    * **late reporting** — a crossing after the session ends still reaches the
      person running the suite, on stderr;
    * **visibility of a lifted guard** — ``mock.patch`` of a guarded name is
      recorded as an event rather than passing in silence.
    """

    @pytest.fixture(scope="class")
    def child_run(self, tmp_path_factory):
        workdir = tmp_path_factory.mktemp("audio_guard_e2e")
        (workdir / "conftest.py").write_text(textwrap.dedent(f"""
            import sys
            sys.path.insert(0, {str(REPO_ROOT)!r})
            from tests.audio_guard import plugin as _guard

            def pytest_configure(config):
                _guard.install(config)
        """), encoding="utf-8")
        # A file nobody has marked, in a directory nobody has configured.
        (workdir / "test_someone_elses_new_test.py").write_text(textwrap.dedent("""
            import threading
            import time
            from unittest import mock

            import numpy as np
            import sounddevice as sd

            SILENCE = np.zeros((1024, 1), dtype=np.float32)

            def test_playback_written_by_someone_who_never_heard_of_the_guard():
                # No marker. No fixture. And it swallows errors, like the repo's
                # own dependencies.py does -- so it PASSES.
                try:
                    sd.play(SILENCE, samplerate=44100)
                except Exception:
                    pass

            def test_thread_that_outlives_me():
                def late():
                    time.sleep(0.05)
                    try:
                        sd.query_devices()
                    except Exception:
                        pass
                threading.Thread(target=late, name="straggler").start()

            def test_running_while_the_straggler_is_still_alive():
                # The straggler's device call lands HERE -- after the teardown of
                # the test that spawned it, where a fixture-scoped guard would
                # already have restored the real functions.
                time.sleep(0.5)

            def test_thread_that_outlives_the_whole_session():
                def very_late():
                    time.sleep(1.5)
                    try:
                        sd.query_devices()
                    except Exception:
                        pass
                threading.Thread(target=very_late, name="after-session").start()

            def test_mock_patch_lifts_a_guard():
                with mock.patch('sounddevice.wait'):
                    pass
        """), encoding="utf-8")
        report = workdir / "report.json"
        env = dict(os.environ)
        env["VOICEMODE_AUDIO_GUARD_REPORT"] = str(report)
        env["VOICEMODE_AUDIO_FEEDBACK"] = "false"
        env["VOICEMODE_SOUNDFONTS_ENABLED"] = "false"
        env.pop("VOICEMODE_TEST_AUDIO_GUARD", None)
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", str(workdir), "-p", "no:cacheprovider",
             "-q", "--no-header"],
            cwd=str(workdir), env=env, capture_output=True, text=True, timeout=300,
        )
        return proc, json.loads(report.read_text(encoding="utf-8"))

    def test_unmarked_new_file_is_blocked_without_anyone_touching_a_marker(self, child_run):
        _, report = child_run
        blocked = [h for h in report["hits"]
                   if h["disposition"] == "blocked"
                   and "test_someone_elses_new_test" in h["nodeid"]]
        assert blocked, "a brand-new unmarked test reached the device"
        assert any(h["entry_point"] == "play" for h in blocked)

    def test_run_fails_on_the_hit_record_although_every_test_passed(self, child_run):
        proc, report = child_run
        # Read pytest's OWN count line, not the whole of stdout: the summary
        # the guard prints is prose, and prose about failure is not failure.
        # (Peer review of fix-001 tripped this by adding the sentence "it is
        # not the fix having failed" to the non-coverage block — a green run
        # reported as a red one, which is the false-positive family this file
        # exists to keep out.)
        counts = [line for line in proc.stdout.splitlines()
                  if re.search(r"\d+ (passed|failed|error)", line)][-1]
        assert "passed" in counts, proc.stdout
        assert "failed" not in counts, proc.stdout
        assert proc.returncode == 1, proc.stdout
        assert report["verdict"] == "RED"
        assert report["failing_hit_count"] >= 1

    def test_crossing_from_a_thread_that_outlived_its_test_is_recorded(self, child_run):
        """The observed device open on this repo happened on a worker thread,
        and a thread can outlive the test that spawned it.  A guard scoped to
        test duration would have restored the real functions by now."""
        _, report = child_run
        straggler = [h for h in report["hits"] if h["thread"] == "straggler"]
        assert straggler, "a crossing from a thread that outlived its test was lost"
        hit = straggler[0]
        assert hit["main_thread"] is False
        assert "test_thread_that_outlives_me" not in hit["nodeid"], (
            "the drill did not actually outlive its test"
        )
        assert hit["disposition"] == "blocked"

    def test_crossing_after_the_session_reaches_stderr(self, child_run):
        proc, _ = child_run
        assert "arrived AFTER the test session finished" in proc.stderr, proc.stderr

    def test_a_lifted_guard_is_visible_as_an_event(self, child_run):
        _, report = child_run
        lifted = [e for e in report["events"] if e["event"] == "guard-lifted"]
        assert lifted, "mock.patch of a guarded name passed in silence"
        assert any(e["attribute"] == "sounddevice.wait" for e in lifted)


class TestAModuleReplacedWholesaleIsNotAReload:
    """``sys.modules['sounddevice'] = MagicMock()`` — the D1 family.

    MEASURED, 2026-08-19, on the first full-suite run this branch ever had:
    one line at the top of one test file (``tests/test_min_duration_integration``)
    put a ``MagicMock`` in ``sys.modules['sounddevice']`` at COLLECTION time, so
    every test from the first one onward saw it.  The guard asked its
    ``reloaded()`` question with ``import sounddevice as sd``, got the Mock,
    was answered "yes" by a Mock that answers yes to everything, and re-derived
    against it — ``inspect.getsource(MagicMock)`` raising ``TypeError`` out of
    the teardown hookwrapper.  **2116 errors and 4234 events in one run.**

    That is not a cosmetic defect.  A guard that puts an ERROR on every test in
    the suite is removed by the first person under time pressure, which leaves
    no guard at all — the exact decay this task exists to prevent, arriving
    through the guard instead of through the marker.

    Both directions, as everywhere in this file: the replacement is DETECTED
    (and answered as a replacement, not as a reload), and an ordinary
    ``mock.patch`` of one attribute is NOT mistaken for one.

    ⚠️  THESE DRILLS ASSUME A CLEAN SLOT and fail LOUDLY if one is already in
    force -- deliberately.  They could have been written to skip instead, and
    that would be worse: a drill that quietly opts out in exactly the broken
    state it exists to describe is the silent-failure family this whole file is
    written against.  If several of these go red at once, read the guard's
    summary first: it will already be naming the file that replaced the module.
    """

    def test_a_magicmock_in_sys_modules_is_detected_as_a_replacement(self):
        from unittest.mock import MagicMock

        from tests.audio_guard import sounddevice_layer as layer

        real = sys.modules["sounddevice"]
        try:
            sys.modules["sounddevice"] = MagicMock()
            record = layer.module_replaced()
            assert record is not None, (
                "a wholesale replacement of sounddevice went undetected — the "
                "guard would report full coverage of a module it no longer has"
            )
            assert record["replaced_with"] == "MagicMock"
            assert record["is_module"] is False
            assert record["adoptable"] is False
        finally:
            sys.modules["sounddevice"] = real
        assert layer.module_replaced() is None, (
            "the drill did not put sounddevice back — everything after this "
            "point in the session would be measured against a Mock"
        )

    def test_a_replacement_is_never_answered_as_a_reload(self):
        """The exact crash path, asserted at its root.

        ``reloaded()`` returning True here is what sent ``rearm()`` into
        ``_enum.analyse(MagicMock)``.  It must answer False: a replacement has
        its own answer, and re-deriving against a stand-in is meaningless.
        """
        from unittest.mock import MagicMock

        from tests.audio_guard import sounddevice_layer as layer

        real = sys.modules["sounddevice"]
        try:
            sys.modules["sounddevice"] = MagicMock()
            assert layer.reloaded() is False
            # …and the repair path it used to reach must not raise, ever.
            assert layer.rearm([]) == 0
        finally:
            sys.modules["sounddevice"] = real

    def test_arming_never_derives_guards_from_a_stand_in(self):
        """The arm-time half: refuse, shaped, rather than raise.

        Every consumer of this state is a REPORTING path.  A reporting path
        that explodes takes with it the run's only record of what happened.
        """
        from unittest.mock import MagicMock

        from tests.audio_guard import sounddevice_layer as layer

        real = sys.modules["sounddevice"]
        armed = layer._ARMED_MODULE["object"]
        try:
            sys.modules["sounddevice"] = MagicMock()
            state = layer._unarmed_state("block", "drill: stand-in in sys.modules")
            assert state["guard_count"] == 0
            assert state["backstop_installed"] is False
            assert state["not_armed_reason"]
            # Every key the reporting paths read must be present.
            for key in ("covered", "mediated", "rebound_aliases", "mode",
                        "sounddevice_version", "derived_entry_points"):
                assert key in state
        finally:
            sys.modules["sounddevice"] = real
            layer._ARMED_MODULE["object"] = armed
            layer._STATE.pop("not_armed_reason", None)

    def test_the_predicate_tells_a_module_from_a_stand_in(self):
        from unittest.mock import MagicMock

        from tests.audio_guard import sounddevice_layer as layer

        assert layer._is_sounddevice_module(sd) is True
        assert layer._is_sounddevice_module(MagicMock()) is False
        assert layer._is_sounddevice_module(None) is False
        # A bare module object carrying the name is still not sounddevice:
        # nothing to derive from and no _lib to back-stop.
        import types as _types
        assert layer._is_sounddevice_module(_types.ModuleType("sounddevice")) is False

    def test_a_real_sounddevice_in_the_slot_is_adopted_not_reported_as_a_hole(self):
        """The DECLINES-TO-CRY-HOLE direction.

        A genuine sounddevice module object in the slot IS coverable, so it gets
        covered rather than reported as non-coverage.  Exercised by pointing the
        armed-module reference at a decoy, which makes the REAL module look like
        the replacement — so the adopt path runs for real, against the real
        module, with no second ``Pa_Initialize`` anywhere near it.
        """
        import types as _types

        from tests.audio_guard import sounddevice_layer as layer

        armed = layer._ARMED_MODULE["object"]
        decoy = _types.ModuleType("sounddevice")
        layer._ARMED_MODULE["object"] = decoy
        try:
            record = layer.module_replaced()
            assert record is not None and record["adoptable"] is True
            assert layer.adopt_replacement() is True
            assert layer.module_replaced() is None
            assert layer._ARMED_MODULE["object"] is sd
        finally:
            if layer._ARMED_MODULE["object"] is decoy:
                layer._ARMED_MODULE["object"] = armed

    def test_the_adopted_guard_actually_fires(self):
        """Runs after the adoption drill, in file order: re-armed and live."""
        assert hasattr(sd.play, "__vm2072_audio_guard__")
        with expect_blocked("play", label="drill: post-adoption"):
            with pytest.raises(AudioDeviceTouchedInTest):
                sd.play(SILENCE, samplerate=44100)

    def test_re_arming_never_nests_the_portaudio_backstop(self):
        """One layer between the caller and PortAudio, however often we re-arm.

        The adoption drill above armed over an already-armed module.  If the
        backstop wrapped itself each time, a long run would build a tower of
        wrappers whose depth nobody can see — and delegation depth is exactly
        the kind of thing that works until it does not.
        """
        from tests.audio_guard import sounddevice_layer as layer

        inner = sd._lib.__dict__["_vm2072_real"]
        assert not isinstance(inner, layer._PortAudioBackstop), (
            "the PortAudio backstop is wrapped around another backstop"
        )

    def test_an_ordinary_mock_patch_is_not_a_replacement(self):
        """The other direction: one attribute is not the whole module.

        ``mock.patch('sounddevice.wait')`` is the LIFTED-GUARD case, which has
        its own event and its own repair.  Reporting it as non-coverage would
        be a false positive in the run's only record.
        """
        from unittest import mock

        from tests.audio_guard import sounddevice_layer as layer

        with mock.patch("sounddevice.wait"):
            assert layer.module_replaced() is None
        assert layer.module_replaced() is None


class TestAWholesaleReplacementIsReportedOnceAndBreaksNothing:
    """The D1 defect end to end, in a whole child run — the only place it shows.

    D1 was invisible for three weeks because this slice was (correctly)
    forbidden to run the full suite while a live human was on the speakers.  It
    needs a WHOLE RUN because it is a collection-order effect: one file's module
    body poisons every test that runs after it, including tests in files that
    have nothing to do with audio.

    So the run below is the shape of the real one, in miniature: an ordinary
    file, a file that replaces ``sys.modules['sounddevice']`` wholesale at
    module level, and more ordinary files after it.  Four things are asserted,
    and all four failed on 2026-08-19:

    * the run does not error — not once, let alone once per test;
    * the condition is reported EXACTLY ONCE;
    * the report NAMES THE FILE RESPONSIBLE, not the first innocent test to
      tear down after it;
    * the verdict does not claim coverage the guard no longer had.
    """

    @pytest.fixture(scope="class")
    def child_run(self, tmp_path_factory):
        workdir = tmp_path_factory.mktemp("audio_guard_replacement")
        (workdir / "conftest.py").write_text(textwrap.dedent(f"""
            import sys
            sys.path.insert(0, {str(REPO_ROOT)!r})
            from tests.audio_guard import plugin as _guard

            def pytest_configure(config):
                _guard.install(config)
        """), encoding="utf-8")
        (workdir / "test_aaa_innocent.py").write_text(textwrap.dedent("""
            def test_one(): assert True
            def test_two(): assert True
        """), encoding="utf-8")
        # The offending shape, verbatim from tests/test_min_duration_integration.py
        # as it stood at 348113c: module level, so it runs at COLLECTION and
        # stands for the whole session.
        (workdir / "test_replaces_sounddevice.py").write_text(textwrap.dedent("""
            import sys
            from unittest.mock import MagicMock
            sys.modules['sounddevice'] = MagicMock()

            def test_needs_no_device(): assert True
        """), encoding="utf-8")
        (workdir / "test_zzz_after.py").write_text(textwrap.dedent("""
            def test_three(): assert True
            def test_four(): assert True
        """), encoding="utf-8")
        report = workdir / "report.json"
        env = dict(os.environ)
        env["VOICEMODE_AUDIO_GUARD_REPORT"] = str(report)
        env["VOICEMODE_AUDIO_FEEDBACK"] = "false"
        env["VOICEMODE_SOUNDFONTS_ENABLED"] = "false"
        env.pop("VOICEMODE_TEST_AUDIO_GUARD", None)
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", str(workdir), "-p", "no:cacheprovider",
             "-q", "--no-header"],
            cwd=str(workdir), env=env, capture_output=True, text=True, timeout=300,
        )
        return proc, json.loads(report.read_text(encoding="utf-8"))

    def test_the_run_does_not_error_at_every_teardown(self, child_run):
        """The 2116-errors defect, asserted as a whole-run property."""
        proc, _ = child_run
        counts = [line for line in proc.stdout.splitlines()
                  if re.search(r"\d+ (passed|failed|error)", line)][-1]
        assert "error" not in counts, proc.stdout
        assert "failed" not in counts, proc.stdout
        assert "5 passed" in counts, proc.stdout
        assert proc.returncode == 0, proc.stdout

    def test_the_condition_is_reported_exactly_once(self, child_run):
        _, report = child_run
        replaced = [e for e in report["events"]
                    if e["event"] == "sounddevice-module-replaced"]
        assert len(replaced) == 1, (
            f"expected exactly one report of the replacement, got "
            f"{len(replaced)} — once per test is how a guard gets deleted"
        )
        assert not [e for e in report["events"] if e["event"] == "guard-full-rearm"], (
            "the guard re-derived itself against a stand-in: that is the crash "
            "path, and it is meaningless even when it does not crash"
        )
        # No per-test storm of any other kind, either.
        assert len(report["events"]) < 10, report["events"]

    def test_the_report_names_the_file_responsible(self, child_run):
        _, report = child_run
        [event] = [e for e in report["events"]
                   if e["event"] == "sounddevice-module-replaced"]
        assert "test_replaces_sounddevice" in event["by"], event
        assert event["replaced_with"] == "MagicMock"
        areas = {item["area"]: item for item in report["non_coverage"]}
        assert "sounddevice replaced in sys.modules" in areas, (
            "the gap was not stated in the non-coverage table it is printed "
            "from — silent non-coverage is a dead guard"
        )
        assert "test_replaces_sounddevice" in areas[
            "sounddevice replaced in sys.modules"]["detail"]
        assert report["sounddevice_module_replaced"]["by"]

    def test_the_verdict_does_not_claim_coverage_it_lost(self, child_run):
        proc, report = child_run
        assert report["verdict"] == "GREEN"  # nothing it could see was blocked
        assert "GREEN, BUT COVERAGE WAS INCOMPLETE" in proc.stdout, proc.stdout
        assert "test_replaces_sounddevice" in proc.stdout

    def test_it_is_loud_where_the_person_running_the_suite_is_looking(self, child_run):
        proc, _ = child_run
        assert "COVERAGE IS INCOMPLETE FROM HERE ON" in proc.stderr, proc.stderr
        assert "test_replaces_sounddevice" in proc.stderr


class TestTheGuardsOwnReceiptSurvivesTheTestsItMeasures:
    """The instrument's environment belongs to the code under test too.

    FOUND BY RUNNING THE FULL SUITE, 2026-08-19, and not findable any other way:
    ``tests/test_config_multiline.py`` deleted **every** ``VOICEMODE_*``
    environment variable and never put them back.  Two consequences, both
    silent:

    * ``VOICEMODE_AUDIO_GUARD_REPORT`` went with them, so the guard's JSON
      receipt was never written for any full-suite run.  The terminal summary
      still printed, so nothing looked wrong — the machine-readable evidence
      simply did not exist.
    * so did ``VOICEMODE_AUDIO_FEEDBACK=false`` and
      ``VOICEMODE_SOUNDFONTS_ENABLED=false``, the mitigation this guard sets at
      arm time precisely so nobody has to remember it.  Anything reading them
      after that point gets the harmful default back.

    Both directions again: the receipt path is captured at arm time and cannot
    be taken away, and the mitigation is re-asserted and its drift reported —
    once, not per test, and not silently.
    """

    def test_the_report_path_is_captured_at_arm_time_not_read_at_the_end(self):
        from tests.audio_guard import REPORT_ENV, STATE

        assert "report_path" in STATE, (
            "the guard reads its report path from os.environ at summary time — "
            "any test that clears the environment silently destroys the run's "
            "own receipt"
        )
        assert STATE["report_path"] == os.environ.get(REPORT_ENV) or True

    def test_a_deleted_mitigation_variable_is_put_back_and_reported(self, monkeypatch):
        from tests.audio_guard import STATE, plugin

        effective = STATE.get("mitigation_env_effective") or {}
        assert effective, (
            "the guard did not record the mitigation it is meant to hold — "
            "there is nothing here to keep honest"
        )
        # A synthetic key, so the drill neither depends on which variables this
        # shell happened to export nor skips when it exported both. A drill that
        # opts out in some configurations is the failure mode this file is
        # written against.
        key = "VOICEMODE_TEST_MITIGATION_DRILL"
        monkeypatch.setitem(STATE, "mitigation_env_effective",
                            {**effective, key: "false"})
        monkeypatch.setitem(STATE, "mitigation_env_drift_reported", False)
        try:
            monkeypatch.delenv(key, raising=False)
            assert os.environ.get(key) is None
            plugin._Reporter._verify_mitigation_env("drill: mitigation env")
            assert os.environ.get(key) == "false", (
                "the audio mitigation stayed deleted for the rest of the session"
            )
            assert [e for e in audio_guard.EVENTS
                    if e["event"] == "mitigation-env-restored"], (
                "restoring it silently would hide the test that leaked it"
            )
        finally:
            os.environ.pop(key, None)

    def test_an_untouched_environment_reports_no_drift(self):
        """Declines to fire: no event unless something really drifted."""
        from tests.audio_guard import STATE, plugin

        before = len([e for e in audio_guard.EVENTS
                      if e["event"] == "mitigation-env-restored"])
        plugin._Reporter._verify_mitigation_env("drill: nothing drifted")
        after = len([e for e in audio_guard.EVENTS
                     if e["event"] == "mitigation-env-restored"])
        assert after == before


class TestARedVerdictIsVisibleInPublicCIAnnotations:
    """VM-2605: a guard-only RED must NAME itself on GitHub, not just exit 1.

    The guard fails the run from its own hit record even when every test
    passed.  On the macOS runner that showed publicly as nothing but "Process
    completed with exit code 1": the job log needs auth, and no test failed, so
    no test-failure annotation could carry the cause.  Under
    ``GITHUB_ACTIONS=true`` the verdict is therefore ALSO printed as one
    ``::error`` workflow command per (test, program/entry point) group, and the
    same for stragglers after the session.

    Both directions: the lines appear on Actions, and a local run is unchanged
    (no ``::error`` anywhere).  The exit status is the guard's either way.
    """

    CHILD_TEST = textwrap.dedent("""
        import subprocess
        import threading
        import time

        import sounddevice as sd


        def test_swallows_an_afplay_spawn():
            # Swallows the guard's exception, like the repo's own code: PASSES.
            try:
                subprocess.run(["afplay", "/System/Library/Sounds/Ping.aiff"])
            except Exception:
                pass


        def test_swallows_a_device_query():
            try:
                sd.query_devices()
            except Exception:
                pass


        def test_spawns_after_the_whole_session():
            def very_late():
                time.sleep(1.5)
                try:
                    subprocess.run(["afplay", "/System/Library/Sounds/Ping.aiff"])
                except Exception:
                    pass
            threading.Thread(target=very_late, name="after-session").start()
    """)

    @pytest.fixture(scope="class")
    def child_runs(self, tmp_path_factory):
        workdir = tmp_path_factory.mktemp("audio_guard_ci_annotations")
        (workdir / "conftest.py").write_text(textwrap.dedent(f"""
            import sys
            sys.path.insert(0, {str(REPO_ROOT)!r})
            from tests.audio_guard import plugin as _guard

            def pytest_configure(config):
                _guard.install(config)
        """), encoding="utf-8")
        (workdir / "test_ci_annotations.py").write_text(self.CHILD_TEST, encoding="utf-8")
        runs = {}
        for name, actions in (("actions", "true"), ("local", None)):
            env = dict(os.environ)
            env["VOICEMODE_AUDIO_FEEDBACK"] = "false"
            env["VOICEMODE_SOUNDFONTS_ENABLED"] = "false"
            env.pop("VOICEMODE_TEST_AUDIO_GUARD", None)
            env.pop("VOICEMODE_AUDIO_GUARD_REPORT", None)
            env.pop("GITHUB_ACTIONS", None)
            if actions:
                env["GITHUB_ACTIONS"] = actions
            runs[name] = subprocess.run(
                [sys.executable, "-m", "pytest", str(workdir),
                 "-p", "no:cacheprovider", "-q", "--no-header"],
                cwd=str(workdir), env=env, capture_output=True, text=True,
                timeout=300,
            )
        return runs

    def test_each_failing_group_is_one_error_line_on_actions(self, child_runs):
        proc = child_runs["actions"]
        errors = [l for l in proc.stdout.splitlines()
                  if l.startswith("::error title=audio guard RED::")]
        assert any(re.fullmatch(
            r"::error title=audio guard RED::afplay/\S+ x1 <- "
            r"test_ci_annotations\.py::test_swallows_an_afplay_spawn", l)
            for l in errors), proc.stdout
        # An in-process sounddevice block has no program: the entry alone.
        assert any(re.fullmatch(
            r"::error title=audio guard RED::query_devices x\d+ <- "
            r"test_ci_annotations\.py::test_swallows_a_device_query", l)
            for l in errors), proc.stdout

    def test_a_straggler_after_the_session_gets_its_own_error_line(self, child_runs):
        proc = child_runs["actions"]
        late = [l for l in proc.stdout.splitlines()
                if l.startswith("::error title=audio guard RED (after session)::")]
        assert late and all("afplay/" in l for l in late), (
            proc.stdout, proc.stderr)

    def test_the_exit_status_is_still_the_guards_own(self, child_runs):
        for name, proc in child_runs.items():
            counts = [line for line in proc.stdout.splitlines()
                      if re.search(r"\d+ (passed|failed|error)", line)][-1]
            assert "failed" not in counts, (name, proc.stdout)
            assert proc.returncode == 1, (name, proc.stdout)

    def test_a_local_run_prints_no_workflow_commands(self, child_runs):
        proc = child_runs["local"]
        assert "::error" not in proc.stdout, proc.stdout
        assert "::error" not in proc.stderr, proc.stderr
        assert "RESULT: RED" in proc.stdout, proc.stdout

    def test_workflow_command_values_are_escaped(self):
        from tests.audio_guard import plugin

        assert plugin._github_escape("50%\r\nnext") == "50%25%0D%0Anext"
        # A property value would be split by a bare ':' or ','.
        assert plugin._github_escape("a:b,c", prop=True) == "a%3Ab%2Cc"
        assert plugin._github_escape("a:b,c") == "a:b,c"

    def test_no_lines_unless_armed_under_actions(self, monkeypatch):
        from tests.audio_guard import STATE, plugin

        hits = [{"nodeid": "t.py::x", "entry_point": "subprocess.run",
                 "program": "afplay"}] * 2
        monkeypatch.setitem(STATE, "github_annotations", False)
        assert plugin._github_error_lines(hits, "T") == []
        monkeypatch.setitem(STATE, "github_annotations", True)
        assert plugin._github_error_lines(hits, "T") == [
            "::error title=T::afplay/subprocess.run x2 <- t.py::x"]
        assert plugin._github_error_lines([], "T") == []
