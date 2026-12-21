"""#564: every PCM write in streaming.py goes through _write_without_blocking."""
import ast
from pathlib import Path

import voice_mode.streaming as streaming


def test_no_direct_stream_write_outside_the_helper():
    tree = ast.parse(Path(streaming.__file__).read_text())
    helper = next(n for n in ast.walk(tree)
                  if isinstance(n, ast.AsyncFunctionDef) and n.name == "_write_without_blocking")
    inside = {id(n) for n in ast.walk(helper)}
    direct = [n.lineno for n in ast.walk(tree)
              if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
              and n.func.attr == "write" and isinstance(n.func.value, ast.Name)
              and n.func.value.id == "stream" and id(n) not in inside]
    assert direct == [], f"blocking stream.write at lines {direct}"
