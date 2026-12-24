import io
import sys
from pathlib import Path

import pytest

from _bake_launcher.output import print_using

DIM = "\x1b[2m"
PATH = Path("/work/bakefile.py")


class _Stderr(io.StringIO):
    def __init__(self, *, tty: bool | None) -> None:
        super().__init__()
        self._tty = tty

    def isatty(self) -> bool:
        if self._tty is None:
            raise ValueError("I/O operation on closed file")
        return self._tty


@pytest.fixture(autouse=True)
def plain_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("TTY_COMPATIBLE", "TTY_INTERACTIVE", "FORCE_COLOR", "NO_COLOR", "COLUMNS"):
        monkeypatch.delenv(name, raising=False)


def _printed(
    monkeypatch: pytest.MonkeyPatch,
    *,
    tty: bool | None,
    path: Path = PATH,
    github_actions: bool = False,
    colors_enabled: bool = True,
) -> str:
    stderr = _Stderr(tty=tty)
    monkeypatch.setattr(sys, "stderr", stderr)
    print_using(path, colors_enabled=colors_enabled, github_actions=github_actions)
    return stderr.getvalue()


def test_off_a_terminal_the_line_is_plain(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _printed(monkeypatch, tty=False) == f"Using: {PATH}\n"


def test_on_a_terminal_the_line_is_dim(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _printed(monkeypatch, tty=True)

    assert out.startswith(DIM)
    assert f"Using: {PATH}" in out


def test_no_color_drops_dim_too_on_a_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _printed(monkeypatch, tty=True, colors_enabled=False) == f"Using: {PATH}\n"


def test_a_stream_that_cannot_answer_isatty_gets_the_plain_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert _printed(monkeypatch, tty=None) == f"Using: {PATH}\n"


@pytest.mark.parametrize(("value", "dim"), [("0", False), ("1", True)])
def test_tty_compatible_decides_over_the_stream(
    value: str, dim: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TTY_COMPATIBLE", value)

    out = _printed(monkeypatch, tty=not dim)

    assert out.startswith(DIM) is dim
    assert f"Using: {PATH}" in out


@pytest.mark.parametrize(("value", "dim"), [("", False), ("1", True)])
def test_force_color_decides_over_the_stream(
    value: str, dim: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FORCE_COLOR", value)

    out = _printed(monkeypatch, tty=not dim)

    assert out.startswith(DIM) is dim
    assert f"Using: {PATH}" in out


def test_github_actions_prints_dim_off_a_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _printed(monkeypatch, tty=False, github_actions=True)

    assert out.startswith(DIM)
    assert f"Using: {PATH}" in out


@pytest.mark.parametrize(
    ("name", "shown"),
    [
        ("##[error]x", "Using: ## [error]x"),
        ("#\a#[error]x", "Using: ## [error]x"),
        ("a\n::error::x", "Using: a\n| ::error::x"),
        ("a\n\a::error::x", "Using: a\n| ::error::x"),
    ],
)
def test_a_path_cannot_act_as_a_github_command(
    name: str, shown: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = _printed(
        monkeypatch, tty=False, path=Path(name), github_actions=True, colors_enabled=False
    )

    assert out == f"{shown}\n"


def test_an_emoji_code_in_the_path_renders_as_bake_prints_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    out = _printed(monkeypatch, tty=False, path=Path("/work/:smile:/bakefile.py"))

    expected = Path("/work/\N{SMILING FACE WITH OPEN MOUTH AND SMILING EYES}/bakefile.py")
    assert out == f"Using: {expected}\n"
