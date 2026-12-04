"""Native Windows support in the standalone installer (installer/).

detect_platform accepts Windows, the dependencies come from winget, and
`winget` is never actually run here -- every subprocess call is patched.
"""

import pathlib
import sys
from unittest.mock import MagicMock, patch

import pytest

INSTALLER = pathlib.Path(__file__).resolve().parent.parent / 'installer'
if str(INSTALLER) not in sys.path:
    sys.path.insert(0, str(INSTALLER))

from voicemode_install import system  # noqa: E402
from voicemode_install.checker import DependencyChecker, PackageInfo  # noqa: E402
from voicemode_install.installer import PackageInstaller  # noqa: E402
from voicemode_install.system import PlatformInfo, detect_platform, get_package_manager  # noqa: E402


def _windows():
    return PlatformInfo(
        os_type='windows', os_name='Windows', distribution='windows',
        architecture='x86_64', is_wsl=False,
    )


def _pkg(name, winget_id=None):
    return PackageInfo(
        name=name, description=name, required=True, installed=False, winget_id=winget_id,
    )


def _run_result(code):
    return MagicMock(returncode=code)


@pytest.mark.parametrize('machine,expected', [('AMD64', 'x86_64'), ('ARM64', 'arm64')])
def test_detect_platform_windows(machine, expected):
    with patch('platform.system', return_value='Windows'), \
         patch('platform.machine', return_value=machine):
        info = detect_platform()
    assert (info.os_type, info.os_name, info.distribution) == ('windows', 'Windows', 'windows')
    assert info.architecture == expected
    assert info.is_wsl is False


def test_unknown_os_still_unsupported():
    with patch('platform.system', return_value='Plan9'), \
         patch('platform.machine', return_value='x86_64'):
        with pytest.raises(RuntimeError, match='Unsupported operating system'):
            detect_platform()


def test_package_manager_is_winget():
    assert get_package_manager('windows') == 'winget'


def test_yaml_windows_entries_load_via_checker():
    checker = DependencyChecker(_windows())
    with patch.object(DependencyChecker, '_run_check_command', return_value=False):
        core = {p.name: p for p in checker.check_core_dependencies()}
        kokoro = {p.name: p for p in checker.check_kokoro_dependencies()}
        whisper = {p.name: p for p in checker.check_whisper_dependencies()}

    # Only ffmpeg: PortAudio is bundled in the sounddevice wheel, and no
    # compiler is needed because webrtcvad-wheels ships Windows wheels.
    assert list(core) == ['ffmpeg']
    assert core['ffmpeg'].winget_id == 'Gyan.FFmpeg'
    assert core['ffmpeg'].required and not core['ffmpeg'].installed

    assert kokoro['espeak-ng'].winget_id == 'eSpeak-NG.eSpeak-NG'
    assert 'libespeak-ng.dll' in kokoro['espeak-ng'].check_command

    # whisper has nothing of its own on Windows (git comes from `common`).
    assert set(whisper) == {'git'}


def test_winget_command_construction():
    with patch('voicemode_install.installer.subprocess.run',
               return_value=_run_result(0)) as run, \
         patch('voicemode_install.installer.ensure_winget_links_on_path'):
        ok = PackageInstaller(_windows()).install_packages([
            _pkg('ffmpeg', 'Gyan.FFmpeg'), _pkg('Some.Id'),
        ])
    assert ok
    cmds = [c.args[0] for c in run.call_args_list]
    assert cmds[0] == [
        'winget', 'install', '--id', 'Gyan.FFmpeg', '-e',
        '--accept-source-agreements', '--accept-package-agreements',
        '--disable-interactivity',
    ]
    # No winget_id: falls back to the package name.
    assert cmds[1][3] == 'Some.Id'


def test_winget_dry_run_prints_commands_and_runs_nothing(capsys):
    with patch('voicemode_install.installer.subprocess.run') as run:
        ok = PackageInstaller(_windows(), dry_run=True).install_packages(
            [_pkg('ffmpeg', 'Gyan.FFmpeg')]
        )
    assert ok
    run.assert_not_called()
    out = capsys.readouterr().out
    assert '[DRY RUN]' in out and 'winget install --id Gyan.FFmpeg -e' in out


@pytest.mark.parametrize('code', [0x8A15002B, 0x8A150061, 0x8A15002B - 2**32])
def test_winget_already_installed_is_success(code):
    # Includes the signed form, which some Python builds report.
    with patch('voicemode_install.installer.subprocess.run',
               return_value=_run_result(code)), \
         patch('voicemode_install.installer.ensure_winget_links_on_path'):
        assert PackageInstaller(_windows()).install_packages([_pkg('ffmpeg')])


def test_winget_other_failure_is_reported_but_continues():
    results = [_run_result(1), _run_result(0)]
    with patch('voicemode_install.installer.subprocess.run', side_effect=results) as run, \
         patch('voicemode_install.installer.ensure_winget_links_on_path'):
        ok = PackageInstaller(_windows()).install_packages([_pkg('a'), _pkg('b')])
    assert ok is False
    assert run.call_count == 2


def test_winget_missing_is_a_clean_failure(capsys):
    with patch('voicemode_install.installer.subprocess.run', side_effect=FileNotFoundError):
        assert PackageInstaller(_windows()).install_packages([_pkg('ffmpeg')]) is False
    assert 'winget not found' in capsys.readouterr().out


def test_links_dir_prepended_to_path_once(tmp_path, monkeypatch):
    links = tmp_path / 'Microsoft' / 'WinGet' / 'Links'
    links.mkdir(parents=True)
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    monkeypatch.setenv('PATH', 'C:\somewhere')

    assert system.ensure_winget_links_on_path() == links
    assert system.ensure_winget_links_on_path() == links
    entries = system.os.environ['PATH'].split(system.os.pathsep)
    assert entries[0] == str(links)
    assert entries.count(str(links)) == 1


def test_links_dir_absent_leaves_path_alone(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    monkeypatch.setenv('PATH', 'C:\somewhere')
    assert system.ensure_winget_links_on_path() is None
    assert system.os.environ['PATH'] == 'C:\somewhere'
