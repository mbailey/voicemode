"""The standalone installer must survive a non-UTF-8 stdout (Windows cp1252).

On Windows, piped output or a non-console terminal (Git Bash, Claude Code's
``!`` shell, CI) gets the ANSI code page. The installer printed its box-drawing
logo first and died with UnicodeEncodeError before detecting the platform,
then died again printing the error line's emoji.
"""

import io
import pathlib
import sys

INSTALLER = pathlib.Path(__file__).resolve().parent.parent / 'installer'
if str(INSTALLER) not in sys.path:
    sys.path.insert(0, str(INSTALLER))

from voicemode_install.cli import LOGO, ensure_utf8_stdio  # noqa: E402


def _cp1252_stream():
    return io.TextIOWrapper(io.BytesIO(), encoding='cp1252', newline='')


def test_cp1252_stream_cannot_print_the_logo_unfixed():
    stream = _cp1252_stream()
    try:
        stream.write(LOGO)
        stream.flush()
    except UnicodeEncodeError:
        return
    raise AssertionError('expected cp1252 to reject the logo; the test premise is wrong')


def test_reconfigured_stream_prints_logo_and_emoji_as_utf8():
    stream = _cp1252_stream()
    ensure_utf8_stdio([stream])

    stream.write(LOGO + '❌ failed\n')
    stream.flush()

    assert stream.encoding == 'utf-8'
    assert stream.buffer.getvalue().decode('utf-8') == LOGO + '❌ failed\n'


def test_utf8_stream_is_left_alone():
    stream = io.TextIOWrapper(io.BytesIO(), encoding='utf-8', errors='strict')
    ensure_utf8_stdio([stream])
    assert stream.errors == 'strict'


def test_stream_without_reconfigure_is_skipped():
    class Plain:
        encoding = 'cp1252'

    ensure_utf8_stdio([Plain()])  # must not raise
