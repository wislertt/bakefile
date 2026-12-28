from pathlib import Path

import pytest

from tests.utils.text_encoding import calls_without_encoding

REPO = Path(__file__).parents[2]


def test_src_passes_an_encoding_to_every_text_read_and_write() -> None:
    found = [
        f"{path.relative_to(REPO).as_posix()}:{line}"
        for path in sorted((REPO / "src").rglob("*.py"))
        for line in calls_without_encoding(path.read_text(encoding="utf-8"))
    ]

    assert not found, 'pass encoding="utf-8": the default is the code page on Windows'


@pytest.mark.parametrize(
    "call",
    [
        "Path('a').read_text()",
        "path.read_text()",
        "files['a'].read_text(errors='replace')",
        "self._path('a').write_text(text)",
        "open('a')",
        "open('a', 'w')",
        "io.open('a', mode='a')",
        "path.open()",
        "path.open('a')",
        "os.fdopen(fd, 'w')",
        "NamedTemporaryFile('w')",
    ],
)
def test_a_call_with_no_encoding_is_found(call: str) -> None:
    assert calls_without_encoding(f"x = 1\n{call}\n") == [2]


@pytest.mark.parametrize(
    "call",
    [
        "path.read_text(encoding='utf-8')",
        "path.read_text('utf-8')",
        "path.write_text(text, 'utf-8')",
        "path.write_text(text, **options)",
        "formatter.write_text(text)",
        "asks.open()",
        "recorder.open(self)",
        "open('a', 'rb')",
        "path.open('wb')",
        "path.open(mode='ab')",
        "os.open('a', os.O_RDONLY)",
        "tarfile.open('a')",
        "NamedTemporaryFile()",
        "NamedTemporaryFile('wb')",
    ],
)
def test_a_call_with_an_encoding_or_no_text_is_not_found(call: str) -> None:
    assert calls_without_encoding(call) == []


def test_the_suite_refuses_a_non_ascii_read_or_write_with_no_encoding(tmp_path: Path) -> None:
    path = tmp_path / "notes.txt"
    path.write_text("café", encoding="utf-8")

    with pytest.raises(pytest.fail.Exception, match=r"notes\.txt holds non-ASCII text"):
        path.read_text()
    with pytest.raises(pytest.fail.Exception, match=r"notes\.txt holds non-ASCII text"):
        path.write_text("naïve")
    assert path.read_text(encoding="utf-8") == "café"
    assert path.write_text("plain") == 5
