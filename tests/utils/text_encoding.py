import ast
from pathlib import Path
from typing import Any

import pytest

# a click HelpFormatter has a write_text of its own; an Asks and a Recorder of `run()` an open
NOT_FILES = {"formatter", "asks", "recorder"}
BINARY_OPENS = {"os.open", "tarfile.open"}


def _mode(call: ast.Call, position: int, default: str = "r") -> str:
    named = [keyword.value for keyword in call.keywords if keyword.arg == "mode"]
    given = [*named, *call.args[position:]]
    return str(given[0].value) if given and isinstance(given[0], ast.Constant) else default


def _misses_encoding(call: ast.Call) -> bool:
    passes_encoding = any(keyword.arg == "encoding" for keyword in call.keywords)
    unpacks_kwargs = any(keyword.arg is None for keyword in call.keywords)
    if passes_encoding or unpacks_kwargs:
        return False
    owner, _, name = ast.unparse(call.func).rpartition(".")
    match name:
        case "read_text":
            return not call.args
        case "write_text":
            return len(call.args) < 2 and owner not in NOT_FILES
        case "open" if f"{owner}.open" not in BINARY_OPENS and owner not in NOT_FILES:
            # open(path, mode), and path.open(mode)
            return "b" not in _mode(call, 1 if owner in ("", "io") else 0)
        case "fdopen":
            return "b" not in _mode(call, 1)
        case "NamedTemporaryFile" | "TemporaryFile":
            return "b" not in _mode(call, 0, default="w+b")
    return False


def calls_without_encoding(source: str) -> list[int]:
    calls = [node for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Call)]
    return sorted(call.lineno for call in calls if _misses_encoding(call))


def _refuse_non_ascii(path: Path, content: bytes) -> None:
    if not content.isascii():
        pytest.fail(
            f'{path} holds non-ASCII text: pass encoding="utf-8", or this fails on Windows '
            "before Python 3.15, whose default is the code page"
        )


def refuse_default_encoding_for_non_ascii(monkeypatch: pytest.MonkeyPatch) -> None:
    read_text, write_text = Path.read_text, Path.write_text

    def checked_read(
        self: Path, encoding: str | None = None, errors: str | None = None, **kwargs: Any
    ) -> str:
        if encoding is None and self.is_file():
            _refuse_non_ascii(self, self.read_bytes())
        return read_text(self, encoding, errors, **kwargs)

    def checked_write(
        self: Path, data: str, encoding: str | None = None, *args: Any, **kwargs: Any
    ) -> int:
        if encoding is None:
            _refuse_non_ascii(self, data.encode())
        return write_text(self, data, encoding, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", checked_read)
    monkeypatch.setattr(Path, "write_text", checked_write)
