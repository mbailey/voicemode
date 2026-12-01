"""The whisper://models resource's empty-state advice names a command that exists.

VM-2717: it used to tell users to run an `install_whisper_cpp` tool, which was
removed (VM-2689); whisper.cpp is installed from the CLI now.
"""

import asyncio
import json
from unittest.mock import patch

from voice_mode.resources import whisper_models


def _call(fn):
    return asyncio.run(getattr(fn, "fn", fn)())


def test_no_models_recommends_the_cli_installer(tmp_path):
    empty_models = tmp_path / "models"
    empty_models.mkdir()
    with patch.object(whisper_models, "WHISPER_MODEL_PATH", str(empty_models)):
        data = json.loads(_call(whisper_models.list_whisper_models))

    assert data["installed_models"] == []
    assert "voicemode service install whisper" in data["recommendation"]
    assert "install_whisper_cpp" not in data["recommendation"]
