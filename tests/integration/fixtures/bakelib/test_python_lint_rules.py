from pathlib import Path

import pytest
import typer

from bake import context
from bake.ui.logger import strip_ansi
from bakelib.spaces.python.space import PythonSpace

COMMENTED_OUT_CODE = "value = 1\n# value = compute(2)\n"
PLAIN_COMMENT = "value = 1\n# two would overflow the buffer\n"
TWO_LINE_COMMENT = "value = 1\n# the buffer must stay under 4 KiB\n# so the header fits one frame\n"


def lint_check(
    folder: Path,
    source: str | bytes,
    monkeypatch: pytest.MonkeyPatch,
    include: str,
) -> int:
    path = folder / "module.py"
    if isinstance(source, bytes):
        path.write_bytes(source)
    else:
        path.write_text(source, encoding="utf-8")
    # bakelib reads the project from the process cwd, which context(chdir=) does not change
    monkeypatch.chdir(folder)
    try:
        with context(chdir=folder):
            PythonSpace().lint(include=[include])
    except typer.Exit as e:
        return int(e.exit_code)
    return 0


def ruff_check(folder: Path, source: str, monkeypatch: pytest.MonkeyPatch) -> int:
    return lint_check(folder, source, monkeypatch, include="ruff-check")


def test_lint_fails_on_a_comment_of_two_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture
) -> None:
    assert lint_check(tmp_path, TWO_LINE_COMMENT, monkeypatch, "one-line-comments") != 0

    captured = capfd.readouterr()
    output = strip_ansi(captured.out + captured.err)
    assert "module.py:2" in output
    assert "a comment is one line" in output
    assert (tmp_path / "module.py").read_text(encoding="utf-8") == TWO_LINE_COMMENT


def test_lint_passes_one_line_comments_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert lint_check(tmp_path, PLAIN_COMMENT, monkeypatch, "one-line-comments") == 0


def test_lint_passes_two_one_line_comments_separated_by_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = "value = 1\n# kept for the why\nother = 2\n# another why\n"
    assert lint_check(tmp_path, source, monkeypatch, "one-line-comments") == 0


def test_lint_passes_pep723_inline_script_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = (
        "# /// script\n"
        '# requires-python = ">=3.14"\n'
        "# dependencies = [\n"
        '#     "bakefile[lib]>=0.0.0",\n'
        "# ]\n"
        "# ///\n"
        "value = 1\n"
    )
    assert lint_check(tmp_path, source, monkeypatch, "one-line-comments") == 0


def test_lint_fails_on_an_unterminated_pep723_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture
) -> None:
    source = (
        "# /// script\n"
        '# requires-python = ">=3.14"\n'
        "value = 1\n"
        "# a comment worth keeping\n"
        "# needs its second line\n"
    )
    assert lint_check(tmp_path, source, monkeypatch, "one-line-comments") != 0

    captured = capfd.readouterr()
    output = strip_ansi(captured.out + captured.err)
    assert "module.py:1" in output
    assert "module.py:4" in output


def test_lint_passes_a_licence_header(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = (
        "# Copyright 2026 The bakefile authors\n"
        "# Licensed under the MIT license found in the\n"
        "# LICENSE file in the root directory.\n"
        "value = 1\n"
    )
    assert lint_check(tmp_path, source, monkeypatch, "one-line-comments") == 0


def test_a_comment_run_below_a_licence_header_still_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture
) -> None:
    source = (
        "# Copyright 2026 The bakefile authors\n"
        "# Licensed under the MIT license found in the\n"
        "# LICENSE file in the root directory.\n"
        "\n"
        "value = 1\n"
        "# a comment worth keeping\n"
        "# needs its second line\n"
    )
    assert lint_check(tmp_path, source, monkeypatch, "one-line-comments") != 0

    captured = capfd.readouterr()
    assert "module.py:6" in strip_ansi(captured.out + captured.err)


def test_prose_in_the_licence_run_below_the_notice_still_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture
) -> None:
    source = (
        "# Copyright 2026 The bakefile authors\n"
        "# Licensed under the MIT license found in the\n"
        "# LICENSE file in the root directory.\n"
        "# This module frobs the widgets.\n"
        "# It keeps each frob under a second.\n"
        "value = 1\n"
    )
    assert lint_check(tmp_path, source, monkeypatch, "one-line-comments") != 0

    captured = capfd.readouterr()
    assert "module.py:4" in strip_ansi(captured.out + captured.err)


def test_lint_fails_on_commented_out_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture
) -> None:
    assert ruff_check(tmp_path, COMMENTED_OUT_CODE, monkeypatch) != 0

    captured = capfd.readouterr()
    assert "ERA001" in strip_ansi(captured.out + captured.err)
    assert (tmp_path / "module.py").read_text(encoding="utf-8") == COMMENTED_OUT_CODE


def test_lint_reports_an_unreadable_file_and_still_checks_the_rest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture
) -> None:
    (tmp_path / "other.py").write_text(TWO_LINE_COMMENT, encoding="utf-8")
    source = b"value = 1\n# caf\xe9 is latin-1, not utf-8\n"
    assert lint_check(tmp_path, source, monkeypatch, "one-line-comments") != 0

    captured = capfd.readouterr()
    output = strip_ansi(captured.out + captured.err)
    assert "module.py: unreadable" in output
    assert "other.py:2" in output


def test_lint_passes_a_plain_comment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert ruff_check(tmp_path, PLAIN_COMMENT, monkeypatch) == 0
