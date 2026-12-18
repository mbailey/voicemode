"""VOICEMODE_CONFIG_WALK_STOP: the walk for a project voicemode.env looks in that directory last and
never climbs above it. The test suite sets it to the checkout (tests/conftest.py), so no run reads a
developer's real ~/.voicemode through the walk (hermetic suites; Cora's rule B, 18 Dec 2026)."""

from pathlib import Path

from voice_mode import config


def tree(tmp_path):
    """tmp/outer/.voicemode/voicemode.env above tmp/outer/inner/work, the working directory."""
    outer = tmp_path / "outer"
    (outer / ".voicemode").mkdir(parents=True)
    found = outer / ".voicemode" / "voicemode.env"
    found.write_text("VOICEMODE_TTS_VOICE=af_sky\n")
    work = outer / "inner" / "work"
    work.mkdir(parents=True)
    return outer, work, found


def project_files(monkeypatch, cwd):
    monkeypatch.chdir(cwd)
    return [p for p in config.find_voicemode_env_files() if p.parent.parent != Path.home()]


def test_without_the_stop_the_walk_finds_a_file_above(tmp_path, monkeypatch):
    _, work, found = tree(tmp_path)
    monkeypatch.delenv("VOICEMODE_CONFIG_WALK_STOP", raising=False)
    assert found in project_files(monkeypatch, work)


def test_the_walk_climbs_no_higher_than_the_stop(tmp_path, monkeypatch):
    outer, work, found = tree(tmp_path)
    monkeypatch.setenv("VOICEMODE_CONFIG_WALK_STOP", str(outer / "inner"))
    assert found not in project_files(monkeypatch, work)


def test_the_stop_directory_itself_is_still_looked_in(tmp_path, monkeypatch):
    outer, work, found = tree(tmp_path)
    monkeypatch.setenv("VOICEMODE_CONFIG_WALK_STOP", str(outer))
    assert found in project_files(monkeypatch, work)


def test_the_suite_stops_the_walk_at_this_checkout():
    import os
    assert Path(os.environ["VOICEMODE_CONFIG_WALK_STOP"]) == Path(__file__).resolve().parent.parent
