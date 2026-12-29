import importlib.util
import inspect
import io
import os
import subprocess
import sys
import threading
from collections.abc import Callable
from types import ModuleType
from typing import Any, Literal
from unittest import mock

import pytest
from rich.console import Console as RichConsole
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from bake.ui import console
from bake.ui.logger.capsys import strip_ansi
from bake.ui.look import ASCII_MARKS, MARKS, is_workflow_command, result_line, start_line
from bake.utils.settings import BakeSettings, bake_settings

Capture = pytest.CaptureFixture[str]


@pytest.fixture
def colour_err(monkeypatch: pytest.MonkeyPatch) -> io.StringIO:
    buf = io.StringIO()
    tty = console.Console(
        file=buf,
        force_terminal=True,
        color_system="truecolor",
        # overrides the NO_COLOR the autouse disable_colors fixture sets
        no_color=False,
        width=60,
        # legacy Windows mode trims the width by one when LINES is set
        legacy_windows=False,
    )
    monkeypatch.setattr(console, "err", tty)
    return buf


@pytest.fixture
def local_run(monkeypatch: pytest.MonkeyPatch) -> BakeSettings:
    monkeypatch.setattr(bake_settings, "github_actions", False)
    monkeypatch.setattr(bake_settings, "bake_nested", False)
    return bake_settings


def _text(buf: io.StringIO) -> str:
    return strip_ansi(buf.getvalue())


class TestConsoleSignature:
    """Test that our custom Console matches Rich's Console signature."""

    def test_print_signature_matches_rich(self) -> None:
        """Our Console.print should have the same signature as Rich's Console.print."""
        rich_sig = inspect.signature(RichConsole.print)
        our_sig = inspect.signature(console.Console.print)

        rich_params = rich_sig.parameters
        our_params = our_sig.parameters

        # All parameter names should match
        assert set(rich_params.keys()) == set(our_params.keys()), (
            f"Parameter names don't match.\n"
            f"Rich: {set(rich_params.keys())}\n"
            f"Our:  {set(our_params.keys())}"
        )

    def test_print_has_custom_overflow_default(self) -> None:
        """Our Console.print should default overflow='ignore'."""
        our_sig = inspect.signature(console.Console.print)
        overflow_param = our_sig.parameters["overflow"]
        assert overflow_param.default == "ignore", (
            f"Expected overflow default='ignore', got '{overflow_param.default}'"
        )

    def test_print_has_custom_crop_default(self) -> None:
        """Our Console.print should default crop=False."""
        our_sig = inspect.signature(console.Console.print)
        crop_param = our_sig.parameters["crop"]
        assert crop_param.default is False, (
            f"Expected crop default=False, got '{crop_param.default}'"
        )

    def test_other_params_match_rich_defaults(self) -> None:
        """Other parameters should match Rich's defaults (except overflow, crop)."""
        rich_sig = inspect.signature(RichConsole.print)
        our_sig = inspect.signature(console.Console.print)

        for name, rich_param in rich_sig.parameters.items():
            if name in ("overflow", "crop", "self"):
                continue
            our_param = our_sig.parameters[name]
            assert rich_param.default == our_param.default, (
                f"Parameter '{name}' default mismatch.\n"
                f"Rich: {rich_param.default}\n"
                f"Our:  {our_param.default}"
            )

    def test_print_kwargs_matches_rich_print_params(self) -> None:
        """PrintKwargs keys should match Rich's Console.print keyword params."""
        rich_params = {
            name
            for name, param in inspect.signature(RichConsole.print).parameters.items()
            if name not in ("self", "objects")
            and param.kind is not inspect.Parameter.POSITIONAL_ONLY
        }
        kwargs_keys = set(console.PrintKwargs.__annotations__.keys())
        assert kwargs_keys == rich_params, (
            f"PrintKwargs out of sync with rich Console.print.\n"
            f"Rich params: {sorted(rich_params)}\n"
            f"PrintKwargs: {sorted(kwargs_keys)}"
        )


HELPER_LINES = [
    ("success", "✓ Lint passed\n"),
    ("error", "✗ Lint passed\n"),
    ("warning", "! Lint passed\n"),
    ("info", "● Lint passed\n"),
    ("skip", "- Lint passed\n"),
]


@pytest.mark.usefixtures("local_run")
class TestHelperLines:
    @pytest.mark.parametrize("func_name,expected", HELPER_LINES)
    def test_colour_on(self, colour_err: io.StringIO, func_name: str, expected: str) -> None:
        getattr(console, func_name)("Lint passed")
        assert _text(colour_err) == expected

    @pytest.mark.parametrize("func_name,expected", HELPER_LINES)
    def test_colour_off(
        self, capsys: pytest.CaptureFixture[str], func_name: str, expected: str
    ) -> None:
        getattr(console, func_name)("Lint passed", no_color=True)
        captured = capsys.readouterr()
        assert captured.err == expected
        assert captured.out == ""

    @pytest.mark.parametrize(
        "func_name,expected",
        [
            ("success", "+ done\n"),
            ("error", "x done\n"),
            ("warning", "! done\n"),
            ("cmd", "> done\n"),
            ("info", "* done\n"),
            ("skip", "- done\n"),
        ],
    )
    def test_ascii_marks_without_unicode(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        func_name: str,
        expected: str,
    ) -> None:
        monkeypatch.setattr(console, "MARKS", ASCII_MARKS)
        getattr(console, func_name)("done", no_color=True)
        assert capsys.readouterr().err == expected

    def test_info_with_label_colour_on(self, colour_err: io.StringIO) -> None:
        console.info("Using Python 3.15", label="NOTE")
        assert _text(colour_err) == "NOTE Using Python 3.15\n"

    def test_info_with_label_colour_off(self, capsys: pytest.CaptureFixture[str]) -> None:
        console.info("Using Python 3.15", label="NOTE", no_color=True)
        assert capsys.readouterr().err == "[NOTE] Using Python 3.15\n"

    @pytest.mark.parametrize("func_name", ["success", "error", "warning", "info"])
    def test_no_builtin_words_or_emoji(self, colour_err: io.StringIO, func_name: str) -> None:
        getattr(console, func_name)("msg")
        output = _text(colour_err)
        for word in ("SUCCESS", "START", "END", "ERROR", "WARNING", "INFO", "✅", "❌", "⚠"):
            assert word not in output

    def test_message_markup_still_parsed(self, colour_err: io.StringIO) -> None:
        console.success("Published to [bold cyan]pypi[/bold cyan]")
        assert _text(colour_err) == "✓ Published to pypi\n"

    def test_markup_false_prints_message_literally(self, colour_err: io.StringIO) -> None:
        console.info("would write tests[unit]", markup=False)
        assert _text(colour_err) == "● would write tests[unit]\n"

    @pytest.mark.parametrize(
        ("func_name", "expected"),
        [("info", "\x1b[34m●\x1b[0m Lint passed\n"), ("skip", "\x1b[2m-\x1b[0m Lint passed\n")],
    )
    def test_only_the_mark_of_a_plain_message_is_styled(
        self, colour_err: io.StringIO, func_name: str, expected: str
    ) -> None:
        getattr(console, func_name)("Lint passed")
        assert colour_err.getvalue() == expected


class TestPrefix:
    def test_keeps_label_and_emoji_colour_on(self, colour_err: io.StringIO) -> None:
        console.prefix("Deployed v1.2", label="DEPLOY", emoji_code="🚀", label_style="magenta")
        assert _text(colour_err) == "🚀 DEPLOY Deployed v1.2\n"

    def test_colour_off_brackets_label(self, capsys: pytest.CaptureFixture[str]) -> None:
        console.prefix("Deployed v1.2", label="DEPLOY", no_color=True)
        assert capsys.readouterr().err == "[DEPLOY] Deployed v1.2\n"

    def test_colour_off_renders_markup_literally(self, capsys: pytest.CaptureFixture[str]) -> None:
        console.prefix("Run [bold]bake build[/bold]", label="INFO", no_color=True)
        assert capsys.readouterr().err == "[INFO] Run [bold]bake build[/bold]\n"

    def test_to_stdout(self, capsys: pytest.CaptureFixture[str]) -> None:
        console.prefix("Task complete", label="DONE", stderr=False, no_color=True)
        captured = capsys.readouterr()
        assert captured.out == "[DONE] Task complete\n"
        assert captured.err == ""

    def test_unknown_emoji_code_raises(self) -> None:
        with pytest.raises(ValueError, match="unknown emoji code"):
            console.prefix("msg", label="DONE", emoji_code=":white_check_markxxxx:")

    def test_emoji_shortcode_is_replaced(self, colour_err: io.StringIO) -> None:
        console.prefix("Task failed", label="FAIL", emoji_code=":x:")
        assert _text(colour_err) == "❌ FAIL Task failed\n"


class TestGitHubActions:
    @pytest.mark.parametrize(
        "func_name,annotation", [("error", "::error::"), ("warning", "::warning::")]
    )
    def test_annotation_form_unchanged(
        self,
        local_run: BakeSettings,
        capsys: pytest.CaptureFixture[str],
        func_name: str,
        annotation: str,
    ) -> None:
        local_run.github_actions = True
        getattr(console, func_name)("File not found")
        captured = capsys.readouterr()
        assert captured.err == f"{annotation}File not found\n"
        assert captured.out == ""

    @pytest.mark.parametrize("func_name", ["error", "warning"])
    def test_annotation_holds_every_line_of_the_message(
        self, local_run: BakeSettings, capsys: pytest.CaptureFixture[str], func_name: str
    ) -> None:
        local_run.github_actions = True
        getattr(console, func_name)("50% done\r\nliteral %0A\nlast")
        line = f"::{func_name}::50%25 done%0D%0Aliteral %250A%0Alast"
        assert capsys.readouterr().err == f"{line}\n"
        assert is_workflow_command(line)

    @pytest.mark.parametrize(
        "func_name,annotation", [("error", "::error::"), ("warning", "::warning::")]
    )
    def test_override_routes_annotation_to_chosen_stream(
        self,
        local_run: BakeSettings,
        capsys: pytest.CaptureFixture[str],
        func_name: str,
        annotation: str,
    ) -> None:
        local_run.github_actions = True
        getattr(console, func_name)("verdict text", stderr=False)
        captured = capsys.readouterr()
        assert f"{annotation}verdict text" in captured.out
        assert captured.err == ""

    @pytest.mark.parametrize("func_name", ["error", "warning"])
    def test_annotation_leaves_numbers_in_a_path_uncoloured(
        self, local_run: BakeSettings, colour_err: io.StringIO, func_name: str
    ) -> None:
        local_run.github_actions = True
        path = "deploys/default/pypi/20261220T025748Z-0.0.131b2-deployed-1.json"
        getattr(console, func_name)(f"skipped {path}", markup=False)
        assert colour_err.getvalue() == f"::{func_name}::skipped {path}\n"

    @pytest.mark.parametrize(
        ("message", "kwargs", "said"),
        [
            ("[bold]lint[/bold]  1 failed", {}, "lint  1 failed"),
            ("Exc", {"cause": ValueError("\x1b[31mred\x1b[0m")}, "Exc: red"),
            ("styled", {"style": "red"}, "styled"),
        ],
        ids=["markup", "cause", "style"],
    )
    def test_annotation_holds_no_colour_codes(
        self,
        local_run: BakeSettings,
        colour_err: io.StringIO,
        message: str,
        kwargs: dict[str, Any],
        said: str,
    ) -> None:
        local_run.github_actions = True
        console.error(message, **kwargs)
        assert colour_err.getvalue() == f"::error::{said}\n"

    @pytest.mark.parametrize("func_name", ["error", "warning"])
    def test_nested_bake_prints_no_annotation(
        self, local_run: BakeSettings, capsys: pytest.CaptureFixture[str], func_name: str
    ) -> None:
        # the bake around it holds this output, so it prints as a local run
        local_run.github_actions, local_run.bake_nested = True, True
        getattr(console, func_name)("File not found", no_color=True)
        err = capsys.readouterr().err
        assert "::" not in err
        assert "File not found" in err

    def test_nested_bake_prints_the_script_in_a_framed_block(
        self, local_run: BakeSettings, capsys: pytest.CaptureFixture[str]
    ) -> None:
        local_run.github_actions, local_run.bake_nested = True, True
        console.script_block("Script: deploy", SCRIPT, no_color=True)
        lines = capsys.readouterr().err.splitlines()
        assert lines[1] == "Script: deploy"
        assert "::group::" not in "\n".join(lines)

    def test_nested_bake_still_masks_a_secret(
        self, local_run: BakeSettings, capsys: pytest.CaptureFixture[str]
    ) -> None:
        local_run.github_actions, local_run.bake_nested = True, True
        console.github_action_add_mask("my-secret-token")
        assert "::add-mask::my-secret-token" in capsys.readouterr().err

    @pytest.mark.parametrize(
        ("secret", "masks"),
        [
            ("sk-123[bold]abc", ["sk-123[bold]abc"]),
            ("token:smile:x", ["token:smile:x"]),
            ("http://x.io/123", ["http://x.io/123"]),
            ("abc 123 " * 20, ["abc 123 " * 20]),
            ("a\tb", ["a\tb"]),
            ("p\u00e4ss\u2713", ["p\u00e4ss\u2713"]),
            ("50%25", ["50%2525"]),
            ("one\r\n\n \t\n\r\n two\n", ["one", " two"]),
            ("three\rfour%0D", ["three%0Dfour%250D", "three", "four%250D"]),
            (" \r\n\n", []),
        ],
    )
    def test_mask_prints_each_line_of_the_secret_as_the_runner_reads_it(
        self,
        local_run: BakeSettings,
        capsysbinary: pytest.CaptureFixture[bytes],
        secret: str,
        masks: list[str],
    ) -> None:
        local_run.github_actions = True
        console.github_action_add_mask(secret)
        captured = capsysbinary.readouterr()
        # the line break: a command may have left a line open, and a missed mask leaks the secret
        said = "".join(f"::add-mask::{mask}\n" for mask in masks)
        assert captured.err == (f"\n{said}" if said else "").encode()
        assert captured.out == b""

    def test_mask_reaches_a_stderr_that_takes_only_text(
        self, local_run: BakeSettings, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        local_run.github_actions = True
        shown = io.StringIO()
        monkeypatch.setattr(sys, "stderr", shown)
        console.github_action_add_mask("a\tb")
        assert shown.getvalue() == "\n::add-mask::a\tb\n"

    def test_a_program_without_a_stderr_can_mask(
        self, local_run: BakeSettings, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        local_run.github_actions = True
        monkeypatch.setattr(sys, "stderr", None)
        console.github_action_add_mask("my-secret-token")


def test_a_line_for_a_closed_stderr_is_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    closed = io.StringIO()
    closed.close()
    monkeypatch.setattr(sys, "stderr", closed)

    console.err.print("nobody reads this")


OUTSIDE = "a\n::error::x\n  ::warning file=a::y"


def _live(text: str) -> list[str]:
    return [line for line in strip_ansi(text).splitlines() if line.lstrip().startswith("::")]


def _block(title: str) -> None:
    with console.block(title):
        pass


PRINTERS: dict[str, Callable[[str], None]] = {
    "success": console.success,
    "info": console.info,
    "info with a label": lambda text: console.info(text, label="note"),
    "skip": console.skip,
    "prefix": lambda text: console.prefix(text, label="note"),
    "warning": console.warning,
    "error": console.error,
    "cmd": console.cmd,
    "block": _block,
    "script_block": lambda text: console.script_block("deploy", text),
    "script_block title": lambda text: console.script_block(text, "true"),
}


@pytest.mark.parametrize("nested", [True, False])
@pytest.mark.parametrize("printer", PRINTERS)
def test_no_line_of_outside_text_is_a_live_command(
    local_run: BakeSettings, capsys: pytest.CaptureFixture[str], printer: str, nested: bool
) -> None:
    local_run.github_actions, local_run.bake_nested = True, nested

    PRINTERS[printer](OUTSIDE)

    err = capsys.readouterr().err
    escaped = "a%0A::error::x%0A  ::warning file=a::y"
    own = {
        "warning": [f"::warning::{escaped}"],
        "error": [f"::error::{escaped}"],
        "script_block": ["::group::deploy", "::endgroup::"],
        "script_block title": [f"::group::{escaped}", "::endgroup::"],
    }
    assert _live(err) == ([] if nested else own.get(printer, []))
    assert "::error::x" in err


@pytest.mark.usefixtures("local_run")
@pytest.mark.parametrize(
    "message",
    [
        "a\n:[bold]:error::x[/bold]",
        "a\n\r::error::x",
        Text("a\n::error::x"),
        ValueError("a\n::error::x"),
    ],
)
def test_a_command_that_shows_only_once_rendered_is_defused(
    capsys: pytest.CaptureFixture[str], message: Any
) -> None:
    console.success(message)
    assert capsys.readouterr().err == f"{MARKS.ok} a\n{MARKS.gutter} ::error::x\n"


@pytest.mark.usefixtures("local_run")
def test_a_message_that_is_a_rich_object_still_renders(capsys: pytest.CaptureFixture[str]) -> None:
    console.success({"key": "value"})  # ty: ignore[invalid-argument-type]
    assert "'key': 'value'" in capsys.readouterr().err


@pytest.mark.usefixtures("local_run")
def test_echo_prints_a_command_as_given(capsys: pytest.CaptureFixture[str]) -> None:
    console.echo(OUTSIDE)
    assert capsys.readouterr().out == f"{OUTSIDE}\n"


class TestCmd:
    def test_keeps_arrow_colour_on(self, colour_err: io.StringIO) -> None:
        console.cmd("pytest tests/")
        assert _text(colour_err) == "❯ pytest tests/\n"  # noqa: RUF001

    def test_colour_off(self, capsys: pytest.CaptureFixture[str]) -> None:
        console.cmd("pytest tests/", no_color=True)
        assert capsys.readouterr().err == f"{console.ARROW} pytest tests/\n"


class TestEcho:
    def test_echo_prints_to_stdout(self, capsys: pytest.CaptureFixture[str]) -> None:
        console.echo("Processing data")
        captured = capsys.readouterr()
        assert "Processing data" in captured.out
        assert captured.err == ""

    def test_echo_with_various_types(self, capsys: pytest.CaptureFixture[str]) -> None:
        console.echo(42)
        console.echo(["item1", "item2"])
        captured = capsys.readouterr()
        assert "42" in captured.out
        assert "item1" in captured.out

    def test_echo_no_color_prints_to_plain_stdout(self, capsys: pytest.CaptureFixture[str]) -> None:
        console.echo("plain value", no_color=True)
        assert capsys.readouterr().out == "plain value\n"


def _rule(line: str, char: str, width: int, title: str = "") -> None:
    assert len(line) == width
    if title:
        assert f" {title} " in line
        assert line.startswith(char) and line.endswith(char)
    else:
        assert line == char * width


class TestBlock:
    def test_framed_colour_on(self, colour_err: io.StringIO) -> None:
        with console.block("Running tests"):
            console.err.print("body")
        lines = _text(colour_err).splitlines()
        _rule(lines[0], "=", 60)
        assert lines[1] == "Running tests"
        _rule(lines[2], "-", 60)
        assert lines[3] == "body"
        _rule(lines[4], "=", 60, "END Running tests")
        assert len(lines) == 5

    def test_framed_colour_off(self, capsys: pytest.CaptureFixture[str]) -> None:
        with console.block("Running tests", no_color=True):
            console.plain_err.print("body")
        lines = capsys.readouterr().err.splitlines()
        _rule(lines[0], "=", 70)
        assert lines[1] == "Running tests"
        _rule(lines[2], "-", 70)
        assert lines[3] == "body"
        _rule(lines[4], "=", 70, "END Running tests")

    def test_inline_puts_title_in_the_opening_rule(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with console.block("lint", title_mode="inline", no_color=True):
            pass
        lines = capsys.readouterr().err.splitlines()
        _rule(lines[0], "=", 70, "lint")
        _rule(lines[1], "=", 70, "END lint")
        assert len(lines) == 2

    def test_frame_options_apply(self, capsys: pytest.CaptureFixture[str]) -> None:
        with console.block(
            "lint",
            start_label="GO",
            end_label="DONE",
            outer_line_char="#",
            inner_line_char="~",
            no_color=True,
        ):
            pass
        lines = capsys.readouterr().err.splitlines()
        _rule(lines[0], "#", 70)
        assert lines[1] == "GO lint"
        _rule(lines[2], "~", 70)
        _rule(lines[3], "#", 70, "DONE lint")

    def test_end_without_title_is_a_plain_rule(self, capsys: pytest.CaptureFixture[str]) -> None:
        with console.block("lint", end_title=False, no_color=True):
            pass
        _rule(capsys.readouterr().err.splitlines()[-1], "=", 70)

    def test_title_is_not_read_as_markup(self, capsys: pytest.CaptureFixture[str]) -> None:
        with console.block("Install [dev]", no_color=True):
            pass
        assert capsys.readouterr().err.splitlines()[1] == "Install [dev]"

    def test_closes_after_a_failure(self, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(RuntimeError), console.block("Deploy", no_color=True):
            raise RuntimeError("boom")
        _rule(capsys.readouterr().err.splitlines()[-1], "=", 70, "END Deploy")

    def test_to_stdout(self, capsys: pytest.CaptureFixture[str]) -> None:
        with console.block("Deploy", stderr=False, no_color=True):
            pass
        captured = capsys.readouterr()
        assert "END Deploy" in captured.out
        assert captured.err == ""


SCRIPT = """\
set -euo pipefail
if [ -d .venv ]; then
    echo '[bold]hi[/bold]' "$*" -- {{ value }} https://example.com/a/very/long/path/that/goes/past/the/console/width
fi
uv publish --index "[pypi]" --check-url {{ url }}"""


@pytest.mark.usefixtures("local_run")
class TestScriptBlock:
    @pytest.mark.parametrize("no_color", [False, True])
    def test_script_printed_raw_inside_a_framed_block(
        self, colour_err: io.StringIO, capsys: pytest.CaptureFixture[str], no_color: bool
    ) -> None:
        console.script_block("Script: deploy", SCRIPT, no_color=no_color)
        output = capsys.readouterr().err if no_color else _text(colour_err)
        width = 70 if no_color else 60
        lines = output.splitlines()
        _rule(lines[0], "=", width)
        assert lines[1] == "Script: deploy"
        _rule(lines[2], "-", width)
        assert "\n".join(lines[3:-1]) == SCRIPT
        _rule(lines[-1], "=", width)

    def test_github_actions_folds_the_script_into_a_group(
        self, local_run: BakeSettings, capsys: pytest.CaptureFixture[str]
    ) -> None:
        local_run.github_actions = True
        console.script_block("Script: deploy", SCRIPT)
        assert capsys.readouterr().err == (f"::group::Script: deploy\n{SCRIPT}\n::endgroup::\n")

    def test_a_line_that_reads_as_a_command_is_raw_outside_github_actions(
        self, local_run: BakeSettings, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert not local_run.github_actions
        console.script_block("deploy", "::error::x", no_color=True)
        assert capsys.readouterr().err.splitlines()[3] == "::error::x"

    def test_dedents_when_formatter_fails(self, capsys: pytest.CaptureFixture[str]) -> None:
        with mock.patch("beautysh.BashFormatter") as mock_formatter:
            mock_formatter.return_value.beautify_string.return_value = ("", "error message")
            console.script_block("Test", "    echo 'indented'", no_color=True)
        assert capsys.readouterr().err.splitlines()[3] == "echo 'indented'"


class TestLines:
    def test_line_is_a_bold_rule(self, colour_err: io.StringIO) -> None:
        console.line()
        _rule(_text(colour_err).rstrip("\n"), "=", 60)

    def test_line_with_text(self, capsys: pytest.CaptureFixture[str]) -> None:
        console.line("section", no_color=True)
        _rule(capsys.readouterr().err.rstrip("\n"), "=", 70, "section")

    def test_thin_line_is_a_dash_rule(self, capsys: pytest.CaptureFixture[str]) -> None:
        console.thin_line("stdout", no_color=True)
        _rule(capsys.readouterr().err.rstrip("\n"), "-", 70, "stdout")

    def test_line_keeps_the_styles_of_a_styled_title(self, colour_err: io.StringIO) -> None:
        console.line(Text.assemble(("Report", "bold"), " ", ("early", "yellow")))
        assert "\x1b[1mReport\x1b[0m" in colour_err.getvalue()
        assert "\x1b[33mearly\x1b[0m" in colour_err.getvalue()

    def test_line_drops_the_styles_of_a_styled_title_without_colour(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        console.thin_line(Text("Report", style="bold"), no_color=True)
        _rule(capsys.readouterr().err.rstrip("\n"), "-", 70, "Report")


class TestNoColor:
    def test_get_console_no_color_returns_plain_consoles(self) -> None:
        assert console._get_console(stderr=False, no_color=True) is console.plain_out
        assert console._get_console(stderr=True, no_color=True) is console.plain_err
        assert console._get_console(stderr=False, no_color=False) is console.out
        assert console._get_console(stderr=True, no_color=False) is console.err

    @pytest.mark.usefixtures("local_run")
    def test_no_color_env_console_keeps_marks(self, monkeypatch: pytest.MonkeyPatch) -> None:
        buf = io.StringIO()
        no_colour = console.Console(file=buf, force_terminal=True, no_color=True, width=60)
        monkeypatch.setattr(console, "err", no_colour)
        console.success("Lint passed")
        console.warning("lockfile is stale")
        console.info("Using Python 3.15", label="NOTE")
        assert strip_ansi(buf.getvalue()) == (
            "✓ Lint passed\n! lockfile is stale\n[NOTE] Using Python 3.15\n"
        )


@pytest.mark.usefixtures("local_run")
class TestOutputToCorrectStream:
    @pytest.mark.parametrize(
        "func_name,stream_name",
        [
            ("echo", "out"),
            ("info", "err"),
            ("success", "err"),
            ("warning", "err"),
            ("error", "err"),
            ("text", "err"),
            ("row", "err"),
            ("details", "err"),
            ("script_block", "err"),
        ],
    )
    def test_outputs_to_correct_stream(
        self,
        capsys: pytest.CaptureFixture[str],
        func_name: str,
        stream_name: str,
    ) -> None:
        if func_name == "script_block":
            getattr(console, func_name)("Test Title", "echo 'test'")
        else:
            getattr(console, func_name)("Test message")
        captured = capsys.readouterr()
        output = getattr(captured, stream_name)
        assert "Test" in output
        other_stream = "err" if stream_name == "out" else "out"
        assert getattr(captured, other_stream) == ""


@pytest.mark.usefixtures("local_run")
class TestStderrOverride:
    @pytest.mark.parametrize(
        "func_name,override,expected_stream",
        [
            ("echo", True, "err"),
            ("prefix", True, "err"),
            ("success", False, "out"),
            ("info", False, "out"),
            ("cmd", False, "out"),
            ("warning", False, "out"),
            ("error", False, "out"),
            ("text", False, "out"),
            ("row", False, "out"),
            ("details", False, "out"),
        ],
    )
    def test_stderr_override_routes_to_other_stream(
        self,
        capsys: pytest.CaptureFixture[str],
        func_name: str,
        override: bool,
        expected_stream: str,
    ) -> None:
        label_kwargs = {"label": "TEST"} if func_name == "prefix" else {}
        getattr(console, func_name)("routed message", stderr=override, **label_kwargs)
        captured = capsys.readouterr()
        expected = getattr(captured, expected_stream)
        other = getattr(captured, "out" if expected_stream == "err" else "err")
        assert "routed message" in strip_ansi(expected)
        assert other == ""


def test_github_action_add_mask_does_nothing_when_not_github_actions(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with mock.patch.object(bake_settings, "github_actions", False):
        console.github_action_add_mask("my-secret-token")
        captured = capsys.readouterr()
        assert captured.out == ""
        assert captured.err == ""


class TestFlush:
    def test_flush_calls_both_consoles(self) -> None:
        with (
            mock.patch.object(console.out.file, "flush") as mock_out_flush,
            mock.patch.object(console.err.file, "flush") as mock_err_flush,
        ):
            console.flush()
        mock_out_flush.assert_called_once()
        mock_err_flush.assert_called_once()


_REPORT_CONSOLE = (
    "from bake.ui import console; print(console.err.is_terminal, console.err.is_interactive)"
)
_DECIDES_THE_CONSOLE = (
    "FORCE_COLOR",
    "CLICOLOR_FORCE",
    "TTY_INTERACTIVE",
    "TTY_COMPATIBLE",
    "GITHUB_ACTIONS",
    "NO_COLOR",
)


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        pytest.param({}, "False False", marks=pytest.mark.slow),
        ({"FORCE_COLOR": "1"}, "True False"),
        pytest.param(
            {"FORCE_COLOR": "1", "TTY_INTERACTIVE": "1"}, "True True", marks=pytest.mark.slow
        ),
    ],
    ids=["plain", "forced colour", "asked to redraw"],
)
def test_a_console_on_a_pipe_keeps_forced_colour_but_redraws_only_when_asked(
    env: dict[str, str], expected: str
) -> None:
    inherited = {
        name: value for name, value in os.environ.items() if name not in _DECIDES_THE_CONSOLE
    }
    result = subprocess.run(
        [sys.executable, "-c", _REPORT_CONSOLE],
        env={**inherited, **env},
        capture_output=True,
        text=True,
        check=True,
    )

    assert result.stdout.strip() == expected


def test_no_color_drops_bold_too_on_a_forced_terminal() -> None:
    inherited = {
        name: value for name, value in os.environ.items() if name not in _DECIDES_THE_CONSOLE
    }
    result = subprocess.run(
        [sys.executable, "-c", "from bake.ui import console; console.err.print('[bold]x[/]')"],
        env={**inherited, "NO_COLOR": "1", "FORCE_COLOR": "1"},
        capture_output=True,
        text=True,
        check=True,
    )

    assert result.stderr == "x\n"


def test_a_no_color_call_drops_bold_too_on_a_forced_terminal() -> None:
    inherited = {
        name: value for name, value in os.environ.items() if name not in _DECIDES_THE_CONSOLE
    }
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from bake.ui import console; console.echo('[bold]x[/]', no_color=True)",
        ],
        env={**inherited, "FORCE_COLOR": "1"},
        capture_output=True,
        text=True,
        check=True,
    )

    assert result.stdout == "x\n"


class _Stream(io.StringIO):
    def __init__(self, *, tty: bool) -> None:
        super().__init__()
        self._tty = tty

    def isatty(self) -> bool:
        return self._tty


def _swapped_in(monkeypatch: pytest.MonkeyPatch, name: str, *, tty: bool) -> _Stream:
    stream = _Stream(tty=tty)
    monkeypatch.setattr(sys, name, stream)
    return stream


@pytest.fixture
def terminal_env(monkeypatch: pytest.MonkeyPatch, local_run: BakeSettings) -> pytest.MonkeyPatch:
    _ = local_run
    for name in _DECIDES_THE_CONSOLE:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TERM", "xterm-256color")
    return monkeypatch


_SWAPS_A_STREAM = """
import io, sys

class Stream(io.StringIO):
    def __init__(self, tty):
        super().__init__()
        self.isatty = lambda: tty

real, tty = sys.stdout, sys.argv[1] == "terminal"
sys.stdout, sys.stderr = Stream(tty), Stream(tty)
from bake.ui import console
seen = [console.out.is_interactive, console.err.is_interactive]
sys.stdout, sys.stderr = Stream(not tty), Stream(not tty)
print(*seen, console.out.is_interactive, console.err.is_interactive, file=real, flush=True)
"""


@pytest.mark.parametrize(
    "env",
    [{}, pytest.param({"FORCE_COLOR": "1"}, marks=pytest.mark.slow)],
    ids=["plain", "forced colour"],
)
@pytest.mark.parametrize(
    ("at_import", "expected"),
    [
        ("terminal", "True True False False"),
        pytest.param("captured", "False False True True", marks=pytest.mark.slow),
    ],
)
def test_the_consoles_redraw_by_the_stream_of_now_not_the_one_at_import(
    at_import: str, expected: str, env: dict[str, str]
) -> None:
    inherited = {
        name: value for name, value in os.environ.items() if name not in _DECIDES_THE_CONSOLE
    }
    result = subprocess.run(
        [sys.executable, "-c", _SWAPS_A_STREAM, at_import],
        env={**inherited, "TERM": "xterm-256color", **env},
        capture_output=True,
        text=True,
        check=True,
    )

    assert result.stdout.strip() == expected


def _imported_again() -> ModuleType:
    spec = importlib.util.find_spec("bake.ui.console")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _redraws(module: ModuleType) -> list[bool]:
    return [module.out.is_interactive, module.err.is_interactive]


def test_a_console_imported_while_captured_redraws_on_a_terminal(
    terminal_env: pytest.MonkeyPatch,
) -> None:
    for name in ("stdout", "stderr"):
        _swapped_in(terminal_env, name, tty=False)
    module = _imported_again()
    captured = _redraws(module)
    for name in ("stdout", "stderr"):
        _swapped_in(terminal_env, name, tty=True)

    assert (captured, _redraws(module)) == ([False, False], [True, True])


def test_a_console_on_a_real_pipe_neither_colours_nor_redraws(
    terminal_env: pytest.MonkeyPatch,
) -> None:
    ours, theirs = os.pipe()
    with os.fdopen(ours), os.fdopen(theirs, "w") as stderr:
        terminal_env.setattr(sys, "stderr", stderr)
        err = _imported_again().err

        assert (err.is_terminal, err.is_interactive) == (False, False)


@pytest.mark.parametrize("name", ["stdout", "stderr"])
@pytest.mark.parametrize("tty_first", [True, False], ids=["terminal first", "captured first"])
def test_a_console_colours_by_the_stream_of_now(
    terminal_env: pytest.MonkeyPatch, name: str, tty_first: bool
) -> None:
    first = _swapped_in(terminal_env, name, tty=tty_first)
    made = console.Console(stderr=name == "stderr", no_color=False)
    made.print("[bold]x[/]")
    second = _swapped_in(terminal_env, name, tty=not tty_first)
    made.print("[bold]x[/]")

    on_terminal, captured = (first, second) if tty_first else (second, first)
    assert on_terminal.getvalue() == "\x1b[1mx\x1b[0m\n"
    assert captured.getvalue() == "x\n"


@pytest.mark.parametrize(
    ("env", "tty", "expected"),
    [
        ({}, True, True),
        ({}, False, False),
        ({"FORCE_COLOR": "1"}, False, False),
        ({"TTY_INTERACTIVE": "0"}, True, False),
        ({"TTY_INTERACTIVE": "1"}, False, True),
        ({"TERM": "dumb"}, True, False),
    ],
    ids=lambda value: " ".join(value) or "nothing" if isinstance(value, dict) else None,
)
@pytest.mark.parametrize("name", ["stdout", "stderr"])
def test_a_console_redraws_on_a_terminal_or_when_asked(
    terminal_env: pytest.MonkeyPatch, name: str, env: dict[str, str], tty: bool, expected: bool
) -> None:
    for variable, value in env.items():
        terminal_env.setenv(variable, value)
    _swapped_in(terminal_env, name, tty=not tty)
    made = console.Console(stderr=name == "stderr")
    _swapped_in(terminal_env, name, tty=tty)

    assert made.is_interactive is expected


def test_a_console_told_it_is_a_terminal_redraws_on_any_stream(
    terminal_env: pytest.MonkeyPatch,
) -> None:
    _swapped_in(terminal_env, "stderr", tty=False)

    assert console.Console(stderr=True, force_terminal=True).is_interactive


def test_a_console_never_redraws_in_github_actions(
    terminal_env: pytest.MonkeyPatch, local_run: BakeSettings
) -> None:
    local_run.github_actions = True
    terminal_env.setenv("TTY_INTERACTIVE", "1")
    _swapped_in(terminal_env, "stderr", tty=True)

    assert not console.Console(stderr=True, force_terminal=True).is_interactive


@pytest.mark.parametrize("value", [True, False])
def test_a_value_set_by_hand_outlives_a_swap_until_it_is_dropped(
    terminal_env: pytest.MonkeyPatch, value: bool
) -> None:
    _swapped_in(terminal_env, "stderr", tty=value)
    made = console.Console(stderr=True)
    with mock.patch.object(made, "is_interactive", value):
        _swapped_in(terminal_env, "stderr", tty=not value)
        assert made.is_interactive is value

    assert made.is_interactive is not value


def test_a_no_color_message_inside_a_step_is_recorded_plain(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from bake.ui.run.step import Window

    window = Window(None, 0, threading.Lock())
    monkeypatch.setattr(console, "_step_window", lambda: window)

    console.echo("[bold]held[/bold] back", stderr=True, no_color=True)
    console.info("kept", label="note", no_color=True, style="bold")

    assert window.record == ["held back", "[note] kept"]


def _say_block(said: str, **where: Any) -> None:
    with console.block(said, start_label=said, end_label=said, **where):
        pass


@pytest.mark.usefixtures("local_run")
@pytest.mark.parametrize("color_system", [None, "standard"])
@pytest.mark.parametrize(
    "say",
    [
        console.error,
        lambda said: console.error("Failed", cause=said),
        console.warning,
        console.success,
        console.info,
        console.skip,
        lambda said: console.prefix(said, label="DEPLOY"),
        console.text,
        lambda said: console.row("name", said),
        console.details,
        lambda said: console.total("name", said),
        console.cmd,
        console.line,
        _say_block,
        lambda said: console.script_block(said, f"echo '{said}'"),
    ],
    ids=[
        "error",
        "cause",
        "warning",
        "success",
        "info",
        "skip",
        "prefix",
        "text",
        "row",
        "details",
        "total",
        "cmd",
        "line",
        "block",
        "script_block",
    ],
)
def test_the_colour_codes_in_a_message_reach_stderr_only_with_colour(
    monkeypatch: pytest.MonkeyPatch,
    say: Callable[[str], None],
    color_system: Literal["standard"] | None,
) -> None:
    buf = io.StringIO()
    shown = console.Console(
        file=buf,
        stderr=True,
        force_terminal=color_system is not None,
        color_system=color_system,
        no_color=False,
        legacy_windows=False,
    )
    monkeypatch.setattr(console, "err", shown)

    say("a \x1b[31mred\x1b[0m word")

    assert "a red word" in strip_ansi(buf.getvalue())
    assert ("\x1b[31mred\x1b[0m" in buf.getvalue()) == (color_system is not None)
    assert ("\x1b" in buf.getvalue()) == (color_system is not None)


@pytest.mark.usefixtures("local_run")
@pytest.mark.parametrize(
    "say",
    [
        console.echo,
        lambda said, **where: console.echo(Text(said), **where),
        lambda said, **where: console.echo(Panel(said), **where),
        console.info,
        lambda said, **where: console.info("done", label=said, **where),
        console.text,
        console.details,
        console.cmd,
        console.line,
        lambda said, **where: console.script_block(said, f"echo '{said}'", **where),
    ],
    ids=[
        "echo",
        "echo_text",
        "echo_panel",
        "info",
        "label",
        "text",
        "details",
        "cmd",
        "line",
        "script_block",
    ],
)
def test_a_no_color_call_prints_a_text_with_codes_as_the_text_without_them(
    capsys: Capture, say: Callable[..., None]
) -> None:
    long = "word " * 15

    say(f"a  red [b]word[/b] {long}", stderr=False, no_color=True)
    without = capsys.readouterr()
    say(f"a  \x1b[1;31mred\x1b[0m [b]word[/b] {long}\x1b[m", stderr=False, no_color=True)

    assert capsys.readouterr() == without
    assert "red" in without.out


@pytest.mark.usefixtures("local_run")
@pytest.mark.parametrize(
    "say",
    [lambda said: console.echo(said, stderr=True, no_color=True), console.info],
    ids=["no_color", "stderr_without_colour"],
)
def test_a_link_that_ends_in_bel_leaves_only_its_text(
    capsys: Capture, say: Callable[[str], None]
) -> None:
    say("see [\x1b]8;;https://example.com\x07docs\x1b]8;;\x07] now")

    assert capsys.readouterr().err.endswith("see [docs] now\n")


@pytest.mark.parametrize(
    "say",
    [
        console.echo,
        lambda said, **kwargs: console.echo(ValueError(said), **kwargs),
        console.info,
        console.cmd,
        lambda said, **kwargs: console.script_block("title", said, **kwargs),
    ],
    ids=["echo", "exception", "info", "cmd", "script_block"],
)
@pytest.mark.parametrize("kwargs", [{}, {"highlight": True}], ids=["default", "highlight"])
@pytest.mark.usefixtures("local_run")
def test_the_highlighter_leaves_a_text_with_codes_as_written(
    colour_err: io.StringIO, say: Callable[..., None], kwargs: dict[str, Any]
) -> None:
    text = "\x1b[31mred 12\x1b[0m done"

    say(text, stderr=True, **kwargs)

    assert text in colour_err.getvalue()


@pytest.mark.usefixtures("local_run")
def test_echo_highlights_a_text_without_codes(colour_err: io.StringIO) -> None:
    console.echo("red 12", stderr=True)

    assert colour_err.getvalue() == "red \x1b[1;36m12\x1b[0m\n"


@pytest.mark.usefixtures("local_run")
@pytest.mark.parametrize("say", [console.echo, console.info])
@pytest.mark.parametrize("markup", [True, False])
def test_markup_does_not_read_a_code_as_a_tag(
    colour_err: io.StringIO, capsys: Capture, say: Callable[..., None], markup: bool
) -> None:
    text = "[\x1b[32mok\x1b[m] [bold]x[/bold]"

    say(text, stderr=True, markup=markup)
    say(text, stderr=True, markup=markup, no_color=True)

    shown = "\x1b[1mx\x1b[0m" if markup else "[bold]x[/bold]"
    assert f"[\x1b[32mok\x1b[m] {shown}\n" in colour_err.getvalue()
    assert capsys.readouterr().err.endswith("[ok] x\n" if markup else "[ok] [bold]x[/bold]\n")


@pytest.mark.parametrize("stderr", [False, True])
def test_echo_keeps_the_codes_of_its_text_without_colour(capsys: Capture, stderr: bool) -> None:
    text = "a \x1b[31mred\x1b[0m word"

    console.echo(text, stderr=stderr)

    assert "".join(capsys.readouterr()) == f"{text}\n"


def _err(capsys: Capture) -> str:
    out, err = capsys.readouterr()
    assert out == ""
    return strip_ansi(err)


def test_line_goes_out_whole_and_as_written(capsys: Capture) -> None:
    text = "[bold]a[/bold] :smile: " + "word " * 60 + "end"

    console.text(text, stderr=False)

    out, err = capsys.readouterr()
    assert (strip_ansi(out), err) == (f"{text}\n", "")


@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize(
    "row",
    [
        "a\n::error::x",
        "  ::error::x",
        Text("a\n::error::x"),
        result_line("a\n::error::x"),
        result_line("a", note="b\n  ::error::x"),
        start_line("a\n::error::x", None),
        start_line("a", None, note="b\n::error::x"),
    ],
)
def test_no_line_of_a_row_is_a_live_command(
    capsys: Capture, monkeypatch: pytest.MonkeyPatch, row: str | Text, nested: bool
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", True)
    monkeypatch.setattr(bake_settings, "bake_nested", nested)

    console.text(row)

    shown = _err(capsys)
    assert "::error::x" in shown
    assert not [line for line in shown.splitlines() if line.lstrip().startswith("::")]


def test_a_command_behind_a_dropped_code_is_not_live(
    capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", True)

    console.text("\x1b(B::error::x", no_color=True)

    assert _err(capsys) == f"{MARKS.gutter} ::error::x\n"


def test_no_line_of_a_total_is_a_live_command(capsys: Capture) -> None:
    console.total("check\n::error::x", "2 checked\n::error::y")

    gutter = MARKS.gutter
    assert _err(capsys) == (
        f"\n{MARKS.ok} check\n{gutter} ::error::x  2 checked\n{gutter} ::error::y\n"
    )


def test_every_line_of_the_details_is_in_the_gutter(capsys: Capture) -> None:
    console.details(["one\ntwo", "::error::three"])

    gutter = f"  {MARKS.gutter} "
    assert _err(capsys) == f"{gutter}one\n{gutter}two\n{gutter}::error::three\n"


@pytest.mark.parametrize(
    ("status", "mark"),
    [
        ("passed", MARKS.ok),
        ("warned", MARKS.warn),
        ("skipped", MARKS.skip),
        ("failed", MARKS.fail),
        ("planned", MARKS.start),
    ],
)
def test_total_follows_an_empty_line(
    capsys: Capture, status: console.LineStatus, mark: str
) -> None:
    console.total("check", "2 checked", status=status)

    assert _err(capsys) == f"\n{mark} check  2 checked\n"


@pytest.mark.parametrize(
    ("status", "state", "shown"),
    [
        ("passed", "", "✓ a    why  1m05s"),
        ("warned", "", "! a    why  1m05s"),
        ("skipped", "kept", "- a    kept  why  1m05s"),
        ("failed", "", "✗ a    failed  why  1m05s"),
        ("failed", "missing", "✗ a    missing  why  1m05s"),
        ("planned", "", "● a    why"),
    ],
)
def test_a_row_shows_its_status_and_lines_up(
    capsys: Capture, status: console.LineStatus, state: str, shown: str
) -> None:
    console.row("a", "why", status=status, state=state, seconds=65, name_width=3)

    assert _err(capsys) == f"{shown}\n"


def test_no_line_of_a_built_row_is_a_live_command(capsys: Capture) -> None:
    console.row("a\n::error::x", "b\n::error::y")

    gutter = MARKS.gutter
    assert _err(capsys) == f"{MARKS.ok} a\n{gutter} ::error::x  b\n{gutter} ::error::y\n"


def test_details_take_one_text_too(capsys: Capture) -> None:
    console.details("one\ntwo")

    assert _err(capsys) == f"  {MARKS.gutter} one\n  {MARKS.gutter} two\n"


def test_the_cause_of_an_error_follows_it_to_its_stream(capsys: Capture) -> None:
    console.error("it failed", cause="one\ntwo", stderr=False, no_color=True)

    out, err = capsys.readouterr()
    assert (out, err) == ("✗ it failed: one\n  │ one\n  │ two\n", "")


def test_total_can_show_its_time_and_go_to_stdout(capsys: Capture) -> None:
    console.total("check", "2 checked", seconds=65, stderr=False)

    out, err = capsys.readouterr()
    assert (strip_ansi(out), err) == (f"\n{MARKS.ok} check  2 checked  1m05s\n", "")


@pytest.fixture
def colour_terminal(terminal: io.StringIO, monkeypatch: pytest.MonkeyPatch) -> io.StringIO:
    monkeypatch.setattr(console.err, "no_color", False)
    return terminal


def _shown_by_a_failed_step(terminal: io.StringIO, *rows: Text, details: list[str]) -> list[str]:
    with pytest.raises(ValueError, match="stop"), console.step("deploy", collapse=True):
        for row in rows:
            console.text(row)
        console.details(details)
        raise ValueError("stop")
    return terminal.getvalue().splitlines()[1:]


def test_a_row_in_a_failed_folded_step_keeps_the_colours_of_its_parts(
    colour_terminal: io.StringIO,
) -> None:
    row = result_line("[bold]a[/bold]", 1, state="failed")

    (shown,) = _shown_by_a_failed_step(colour_terminal, row, details=[])

    assert strip_ansi(shown) == f"  {MARKS.gutter} {MARKS.fail} [bold]a[/bold]  failed"
    assert f"\x1b[31m{MARKS.fail}\x1b[0m" in shown
    assert "\x1b[1m[bold]a[/bold]\x1b[0m" in shown
    assert "\x1b[31mfailed\x1b[0m" in shown


def test_details_in_a_failed_folded_step_are_behind_one_gutter(
    colour_terminal: io.StringIO,
) -> None:
    shown = _shown_by_a_failed_step(colour_terminal, details=["one\n  \x1b[31mtwo\x1b[0m"])

    gutter = f"  {MARKS.gutter} "
    assert [strip_ansi(line) for line in shown] == [f"{gutter}one", f"{gutter}  two"]
    assert "\x1b[31mtwo\x1b[0m" in shown[1]


def test_a_style_passed_with_a_folded_row_stays_under_its_own(
    colour_terminal: io.StringIO,
) -> None:
    with pytest.raises(ValueError, match="stop"), console.step("deploy", collapse=True):
        console.echo(Text("own", style="red"), stderr=True, style="blue")
        raise ValueError("stop")

    assert "\x1b[31mown\x1b[0m" in colour_terminal.getvalue()


def test_a_workflow_command_in_the_details_stays_dead_in_a_failed_folded_step(
    colour_terminal: io.StringIO,
) -> None:
    (shown,) = _shown_by_a_failed_step(colour_terminal, details=["::error::x"])

    assert strip_ansi(shown) == f"  {MARKS.gutter} {MARKS.gutter} ::error::x"


def test_a_workflow_command_in_a_row_stays_dead_in_a_failed_folded_step(
    colour_terminal: io.StringIO,
) -> None:
    row = result_line("a\n::error::x")

    shown = _shown_by_a_failed_step(colour_terminal, row, details=[])

    gutter = f"  {MARKS.gutter} "
    assert [strip_ansi(line) for line in shown] == [
        f"{gutter}{MARKS.ok} a",
        f"{gutter}{MARKS.gutter} ::error::x",
    ]


@pytest.mark.parametrize(
    ("cause", "shown"),
    [
        ("", "✗ it failed\n"),
        ("[b]no[/b] :x:\n", "✗ it failed: [b]no[/b] :x:\n"),
        ("one\ntwo", "✗ it failed: one\n  │ one\n  │ two\n"),
    ],
)
def test_an_error_names_the_first_line_of_its_cause(
    cause: str, shown: str, capsys: Capture
) -> None:
    console.error("it failed", cause=cause)

    assert _err(capsys) == shown


@pytest.mark.parametrize("fold", [False, True])
def test_the_cause_of_an_error_goes_where_the_message_goes_in_a_step_that_passes(
    terminal: io.StringIO, fold: bool
) -> None:
    with console.step("deploy", collapse=True):
        console.error("it failed", cause="one\ntwo", fold=fold)

    *shown, _ = strip_ansi(terminal.getvalue()).splitlines()
    whole = [f"{MARKS.fail} it failed: one", f"  {MARKS.gutter} one", f"  {MARKS.gutter} two"]
    assert shown == ([] if fold else whole)


def test_an_error_names_the_type_of_an_exception_with_no_text(capsys: Capture) -> None:
    console.error("it failed", cause=ValueError())

    assert _err(capsys) == f"{MARKS.fail} it failed: ValueError\n"


def test_a_cause_is_guarded_as_details_are(
    monkeypatch: pytest.MonkeyPatch, capsys: Capture
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", True)
    cause = "one\n::add-mask::abc ##[error]x"

    console.details(cause)
    in_details = _err(capsys)
    console.error("it failed", cause=cause)

    assert "##[" not in in_details
    assert _err(capsys) == f"::error::it failed: one\n{in_details}"


def test_a_plain_error_on_stdout_has_a_plain_cause_in_a_live_step(
    colour_terminal: io.StringIO, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(console.plain_out, "_force_terminal", True)

    with console.step("deploy", collapse=True):
        console.error("it failed", cause="a\nb", stderr=False, no_color=True)

    gutter = f"  {MARKS.gutter} "
    shown = f"{MARKS.fail} it failed: a\n{gutter}a\n{gutter}b\n"
    assert shown in colour_terminal.getvalue()


@pytest.mark.parametrize("stderr", [False, True])
@pytest.mark.parametrize("kind", [str, Text])
@pytest.mark.parametrize(
    "say", [console.echo, console.info, console.text, console.error, console.warning]
)
def test_a_no_color_text_with_codes_is_plain_in_a_live_step_that_fails(
    colour_terminal: io.StringIO,
    monkeypatch: pytest.MonkeyPatch,
    say: Callable[..., None],
    kind: type[str] | type[Text],
    stderr: bool,
) -> None:
    for plain in (console.plain_out, console.plain_err):
        monkeypatch.setattr(plain, "_force_terminal", True)
    monkeypatch.setattr(sys, "stderr", colour_terminal)

    with pytest.raises(ValueError, match="stop"), console.step("deploy", collapse=True):
        say(kind("a \x1b[31mred\x1b[0m word"), stderr=stderr, no_color=True)
        raise ValueError("stop")

    assert "a red word\n" in colour_terminal.getvalue()


def test_the_cause_of_an_error_can_be_an_exception(capsys: Capture) -> None:
    console.error("it failed", cause=ValueError("one\ntwo"))

    gutter = f"  {MARKS.gutter} "
    assert _err(capsys) == f"{MARKS.fail} it failed: one\n{gutter}one\n{gutter}two\n"


def test_a_github_annotation_holds_the_first_line_of_the_cause(
    monkeypatch: pytest.MonkeyPatch, capsys: Capture
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", True)

    console.error("it failed", cause="50% of\nthe rest")

    assert _err(capsys) == "::error::it failed: 50%25 of\n  │ 50% of\n  │ the rest\n"


@pytest.mark.parametrize("text", ["a\n::error::x ##[error]y", f"{'a' * 75} ::error::x ##[error]y"])
def test_no_line_of_a_table_or_rule_is_a_live_command(
    capsys: Capture, monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", True)
    table = Table(box=None)
    table.add_column("Env")
    table.add_row(Text(text))

    console.echo_rendered(table)
    console.line(text, stderr=False)

    shown = strip_ansi(capsys.readouterr().out)
    assert "::error::x" in shown
    assert "##[" not in shown
    assert not [line for line in shown.splitlines() if line.lstrip().startswith("::")]


def test_guarded_stderr_shows_what_was_written_before_an_error(
    monkeypatch: pytest.MonkeyPatch, capsys: Capture
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", True)

    with pytest.raises(ValueError, match="stop"), console.guarded_stderr():
        sys.stderr.write("a\n::error::x")
        raise ValueError("stop")

    assert _err(capsys) == f"a\n{MARKS.gutter} ::error::x\n"


def test_guarded_stderr_prints_nothing_for_an_error_before_any_output(
    monkeypatch: pytest.MonkeyPatch, capsys: Capture
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", True)

    with pytest.raises(ValueError, match="stop"), console.guarded_stderr():
        raise ValueError("stop")

    assert _err(capsys) == ""


def test_guarded_stderr_prints_directly_in_a_step_that_passes(
    terminal: io.StringIO, monkeypatch: pytest.MonkeyPatch
) -> None:
    # a nested bake opens no group, so its step has a window
    monkeypatch.setattr(bake_settings, "github_actions", True)
    monkeypatch.setattr(bake_settings, "bake_nested", True)

    with console.step("deploy", collapse=True), console.guarded_stderr():
        sys.stderr.write("a\n::error::x")

    assert strip_ansi(terminal.getvalue()).startswith(f"a\n{MARKS.gutter} ::error::x\n")
