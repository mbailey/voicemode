"""Issue #632: soundfont players must be bounded.

A busy agent fires PreToolUse/PostToolUse many times a second. When Core Audio
is slow, ``afplay`` hangs, and every further hook added another player that
never exited (~150 orphans livelocked coreaudiod). The hook receiver now kills
each player after VOICEMODE_SOUNDFONT_TIMEOUT seconds and skips the sound when
VOICEMODE_SOUNDFONT_MAX_PLAYERS are already running.

These tests put a fake ``afplay`` that hangs forever first on PATH, in an
isolated HOME, so they need no audio device and run on any OS with bash.
"""

import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
HOOK_RECEIVER = REPO_ROOT / "voice_mode" / "data" / "hooks" / "voicemode-hook-receiver.sh"

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None, reason="bash required for hook receiver test"
)

FAKE_AFPLAY = """#!/usr/bin/env bash
# A hung player: records its pid, then never exits on its own.
echo $$ >> "{pids}"
exec sleep 600
"""


@pytest.fixture
def rig(tmp_path):
    home = tmp_path / "home"
    sound = home / ".voicemode" / "soundfonts" / "current" / "PreToolUse"
    sound.mkdir(parents=True, exist_ok=True)
    (sound / "default.mp3").write_bytes(b"not really audio")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    pids = tmp_path / "player-pids.txt"
    afplay = bindir / "afplay"
    afplay.write_text(FAKE_AFPLAY.format(pids=pids))
    afplay.chmod(0o755)
    env = dict(
        os.environ,
        HOME=str(home),
        PATH=f"{bindir}{os.pathsep}{os.environ.get('PATH', '')}",
        VOICEMODE_HOOK_DEBUG="1",
    )
    env.pop("VOICEMODE_SOUNDFONTS_ENABLED", None)
    started = []

    def run(**extra):
        result = subprocess.run(
            ["bash", str(HOOK_RECEIVER), "--tool-name", "Bash", "--event", "PreToolUse"],
            input="",
            capture_output=True,
            text=True,
            env={**env, **extra},
            timeout=15,
        )
        return result

    def player_pids():
        if not pids.exists():
            return []
        return [int(x) for x in pids.read_text().split()]

    yield run, player_pids, started
    for pid in player_pids():  # never leave a hung fake behind
        try:
            os.kill(pid, 9)
        except ProcessLookupError:
            pass


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def wait_for(cond, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if cond():
            return True
        time.sleep(0.1)
    return cond()


def watch_records(players_dir):
    """A condition for wait_for that is true once the hook has recorded a
    player; every pid it sees is kept in ``.seen``, in order. The hook writes
    the record at fork, so a 1 s timeout never races the player's own start:
    a fresh fake script took 1.6 s to start on ms1 (#632)."""
    def cond():
        names = [] if not players_dir.exists() else sorted(p.name for p in players_dir.iterdir())
        cond.seen.extend(int(n) for n in names if int(n) not in cond.seen)
        return bool(cond.seen)
    cond.seen = []
    return cond


def test_a_hung_player_is_killed_after_the_timeout(rig, players_dir):
    run, _, _ = rig
    result = run(VOICEMODE_SOUNDFONT_TIMEOUT="1")
    assert result.returncode == 0, result.stderr
    assert "timeout 1s" in result.stderr
    seen = watch_records(players_dir)
    assert wait_for(seen, 5), "the hook never recorded a player"
    pid = seen.seen[0]
    assert alive(pid)
    # Before the fix the player lived until killed by hand; now it dies at 1 s.
    assert wait_for(lambda: not alive(pid), 5), "the hung player outlived its timeout"


def test_the_hook_returns_at_once_while_the_player_hangs(rig):
    run, _, _ = rig
    t0 = time.monotonic()
    result = run(VOICEMODE_SOUNDFONT_TIMEOUT="30")
    assert result.returncode == 0, result.stderr
    assert time.monotonic() - t0 < 5, "the hook waited on its player"


def test_no_new_player_once_max_are_running(rig):
    run, player_pids, _ = rig
    for _ in range(2):
        run(VOICEMODE_SOUNDFONT_TIMEOUT="30", VOICEMODE_SOUNDFONT_MAX_PLAYERS="2")
    assert wait_for(lambda: len(player_pids()) == 2, 5)
    third = run(VOICEMODE_SOUNDFONT_TIMEOUT="30", VOICEMODE_SOUNDFONT_MAX_PLAYERS="2")
    assert third.returncode == 0, third.stderr
    assert "players already running (max 2)" in third.stderr
    time.sleep(0.5)
    assert len(player_pids()) == 2, "a third player started past the cap"


def test_a_finished_player_frees_its_slot(rig, players_dir):
    run, _, _ = rig
    run(VOICEMODE_SOUNDFONT_TIMEOUT="1", VOICEMODE_SOUNDFONT_MAX_PLAYERS="1")
    seen = watch_records(players_dir)
    assert wait_for(seen, 5), "the hook never recorded a player"
    first = seen.seen[0]
    assert wait_for(lambda: not alive(first), 5)
    again = run(VOICEMODE_SOUNDFONT_TIMEOUT="1", VOICEMODE_SOUNDFONT_MAX_PLAYERS="1")
    assert "players already running" not in again.stderr
    assert wait_for(lambda: seen() and len(seen.seen) == 2, 5), "the slot was never freed"


@pytest.mark.parametrize("bad", ["0", "-3", "abc", ""])
def test_a_bad_setting_falls_back_to_the_default(rig, bad):
    run, _, _ = rig
    result = run(VOICEMODE_SOUNDFONT_TIMEOUT=bad)
    assert result.returncode == 0, result.stderr
    assert "timeout 5s" in result.stderr


def records(home_env_run):
    d = home_env_run
    return [] if not d.exists() else sorted(p.name for p in d.iterdir())


@pytest.fixture
def players_dir(tmp_path):
    return tmp_path / "home" / ".voicemode" / "run" / "soundfont-players"


def test_a_timed_out_player_leaves_no_record(rig, players_dir):
    run, _, _ = rig
    run(VOICEMODE_SOUNDFONT_TIMEOUT="1")
    seen = watch_records(players_dir)
    assert wait_for(seen, 5), "the hook never recorded a player"
    # The receiver runs under errexit: a killed player must not stop the
    # subshell before it clears its record (the Doctor's review).
    assert wait_for(lambda: records(players_dir) == [], 4), records(players_dir)
    assert not alive(seen.seen[0]), "the watchdog must have killed the player"


def test_a_failing_player_leaves_no_record(rig, players_dir, tmp_path):
    run, _, _ = rig
    failing = tmp_path / "bin" / "afplay"
    failing.write_text("#!/usr/bin/env bash\nexit 1\n")
    run(VOICEMODE_SOUNDFONT_TIMEOUT="30")
    assert wait_for(lambda: records(players_dir) == [], 3), records(players_dir)


def test_a_record_older_than_its_timeout_holds_no_slot(rig, players_dir):
    run, _, _ = rig
    players_dir.mkdir(parents=True, exist_ok=True)
    # A live pid (this test's own) under a record from long ago: a reused pid.
    (players_dir / str(os.getpid())).write_text("1000\n")
    result = run(VOICEMODE_SOUNDFONT_TIMEOUT="30", VOICEMODE_SOUNDFONT_MAX_PLAYERS="1")
    assert "players already running" not in result.stderr
