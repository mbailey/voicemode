"""Subtitle timestamps and rollover at minute and hour boundaries."""

import pytest

from voice_mode.tools.transcription.formats import convert_to_srt, convert_to_vtt


@pytest.mark.parametrize(
    "start, end, expected",
    [
        (0, 1.125, "00:00:00.000 --> 00:00:01.125"),
        (59.9994, 60.001, "00:00:59.999 --> 00:01:00.001"),
        (59.9996, 3599.9996, "00:01:00.000 --> 01:00:00.000"),
    ],
)
def test_subtitle_timestamps(start, end, expected):
    transcript = {"segments": [{"start": start, "end": end, "text": "Hello"}]}

    assert convert_to_vtt(transcript).splitlines()[2] == expected
    assert convert_to_srt(transcript).splitlines()[1] == expected.replace(".", ",")
