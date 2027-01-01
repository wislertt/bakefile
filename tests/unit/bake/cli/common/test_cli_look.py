import re
import sys
from collections.abc import Callable, Generator
from pathlib import Path
from types import ModuleType

import pytest
import typer
import typer.rich_utils
from rich.console import Console
from rich.text import Text
from typer.testing import CliRunner, Result

from bake import Bakebook, command
from bake._typer_compat import (
    MarkupMode,
    TyperCommand,
    give_help_bake_look,
    print_help_section,
)
from bake.cli.bakefile.main import create_bakefile_app
from bake.cli.common.debug_command import DebugCommandGroup
from bake.cli.common.obj import BakefileObject
from bake.ui import console
from bake.ui.logger import strip_ansi
from bake.utils.settings import bake_settings

# green, cyan and red, as rich reads them back from the output
HEADING = "bold color(2)"
COMMAND = "bold color(6)"
PLACEHOLDER = "color(6)"
FAIL = "bold color(1)"
BOX = re.compile(r"[╭╰│─┌└]")


class OwnCommand(TyperCommand):
    pass


class _Bakebook(Bakebook):
    @command(name="deploy", cls=OwnCommand)
    def deploy(
        self,
        env: str,
        *,
        count: int = typer.Option(1, "--count", "-c", help="How many"),
        force: bool = typer.Option(False, "--force/--no-force", rich_help_panel="Danger"),
    ) -> None: ...

    @command(name="get", group_name="secret")
    def secret_get(self, key: str) -> None: ...


def _bake(markup_mode: MarkupMode = "rich") -> typer.Typer:
    app = typer.Typer(cls=DebugCommandGroup, rich_markup_mode=markup_mode)
    app.add_typer(_Bakebook()._app)
    return app


def _bakefile() -> typer.Typer:
    return create_bakefile_app(
        BakefileObject(
            chdir=None,
            file_name="bakefile.py",
            bakebook_name="bakebook",
            bake_log_verbosity=0,
            dry_run=False,
        )
    )


@pytest.fixture
def terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TERM", "xterm")
    monkeypatch.delenv("COLORTERM", raising=False)
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setattr(typer.rich_utils, "FORCE_TERMINAL", True)
    for stream in (console.out, console.err):
        monkeypatch.setattr(stream, "_force_terminal", True)


@pytest.fixture
def rename_in_typer(monkeypatch: pytest.MonkeyPatch) -> Generator[Callable[[str], None]]:
    def rename(name: str) -> None:
        source = Path(typer.rich_utils.__file__).read_text(encoding="utf-8")
        later = ModuleType("typer.rich_utils")
        later.__package__ = "typer"
        exec(re.sub(rf"\b{name}\b", f"{name}_renamed", source), vars(later))
        monkeypatch.setitem(sys.modules, "typer.rich_utils", later)
        monkeypatch.setattr(typer, "rich_utils", later)

    give_help_bake_look.cache_clear()
    yield rename
    give_help_bake_look.cache_clear()


def _style_of(words: str, shown: str) -> str:
    text = Text.from_ansi(shown)
    start = text.plain.index(words)
    styles = {
        str(text.get_style_at_offset(Console(), at)) for at in range(start, start + len(words))
    }
    assert len(styles) == 1, (words, styles)
    return styles.pop()


def _invoke(app: typer.Typer, *args: str) -> Result:
    return CliRunner().invoke(app, list(args), prog_name="bake")


@pytest.mark.usefixtures("terminal")
def test_help_has_green_headings_and_cyan_commands_and_flags() -> None:
    shown = _invoke(_bake(), "deploy", "--help").stdout

    for heading in ("Usage:", "Arguments", "Options", "Danger"):
        assert _style_of(heading, shown) == HEADING
    for name in ("bake deploy", "--count", "-c", "--force", "--no-force"):
        assert _style_of(name, shown) == COMMAND
    for placeholder in ("[OPTIONS] {env}", "<int>"):
        assert _style_of(placeholder, shown) == PLACEHOLDER


@pytest.mark.usefixtures("terminal")
@pytest.mark.parametrize(
    ("make_app", "name"), [(_bake, "deploy"), (_bakefile, "find-python")], ids=["bake", "bakefile"]
)
def test_the_list_of_commands_has_cyan_names(
    make_app: Callable[[], typer.Typer], name: str
) -> None:
    shown = _invoke(make_app(), "--help").stdout

    assert _style_of("Commands", shown) == HEADING
    assert _style_of(f"{name} ", shown) == COMMAND


@pytest.mark.parametrize("args", [["--help"], ["deploy", "--help"], ["secret", "get", "--help"]])
def test_piped_help_is_plain_text_without_a_box(args: list[str]) -> None:
    result = _invoke(_bake(), *args)

    assert result.exit_code == 0
    assert "\n Options\n" in result.stdout
    assert "\x1b" not in result.stdout
    assert not BOX.search(result.stdout)


@pytest.mark.parametrize("name", ["OptionHighlighter", "STYLE_SWITCH"])
def test_help_keeps_typers_own_look_when_typer_renames_a_name_bake_sets(
    name: str, rename_in_typer: Callable[[str], None]
) -> None:
    rename_in_typer(name)

    result = _invoke(_bake(), "deploy", "--help")

    assert result.exit_code == 0, repr(result.exception)
    assert "Usage: bake deploy [OPTIONS] {env}" in strip_ansi(result.stdout)
    assert BOX.search(result.stdout)


def test_a_help_section_prints_when_typer_renames_its_console(
    rename_in_typer: Callable[[str], None], capsys: pytest.CaptureFixture
) -> None:
    rename_in_typer("_get_rich_console")

    print_help_section("SubBakebooks", ["apps/api", "apps/web"])

    lines = [line.strip() for line in capsys.readouterr().out.splitlines()]
    assert [line for line in lines if line] == ["SubBakebooks", "apps/api", "apps/web"]


@pytest.mark.usefixtures("terminal")
def test_a_usage_error_starts_with_a_red_mark() -> None:
    result = _invoke(_bake(), "deploy", "--nope")

    assert result.exit_code == 2
    assert result.stdout == ""
    assert strip_ansi(result.stderr).startswith("✗ No such option: --nope")
    assert _style_of("✗", result.stderr) == FAIL
    assert _style_of("No such option: --nope", result.stderr) == "none"
    assert _style_of("Usage:", result.stderr) == HEADING
    assert _style_of("bake deploy", result.stderr) == COMMAND
    assert _style_of("[OPTIONS] {env}", result.stderr) == PLACEHOLDER
    assert _style_of("bake deploy --help", result.stderr) == COMMAND


@pytest.mark.parametrize("markup_mode", ["rich", None])
@pytest.mark.parametrize(
    ("args", "message", "path"),
    [
        (["nope"], "No such command 'nope'.", "bake"),
        (["--nope"], "No such option: --nope", "bake"),
        (["deploy", "p", "-c", "x"], "Invalid value for '--count' / '-c': ", "bake deploy"),
        (["secret", "get"], "Missing argument ", "bake secret get"),
    ],
)
def test_a_piped_usage_error_is_plain_text(
    args: list[str], message: str, path: str, markup_mode: MarkupMode
) -> None:
    result = _invoke(_bake(markup_mode), *args)

    first, blank, usage, hint = result.stderr.splitlines()
    assert result.exit_code == 2
    assert first.startswith(f"✗ {message}")
    assert blank == ""
    assert usage.startswith(f"Usage: {path} [OPTIONS]")
    assert hint == f"Try '{path} --help' for help."
    assert "\x1b" not in result.stderr


def test_a_usage_error_of_bakefile_has_the_same_look() -> None:
    result = _invoke(_bakefile(), "which", "--nope")

    assert result.exit_code == 2
    assert result.stderr.startswith("✗ No such option: --nope\n\nUsage: bake which [OPTIONS]\n")


def test_a_usage_error_is_an_annotation_in_github_actions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", True)

    result = _invoke(_bake(None), "nope")

    assert result.exit_code == 2
    assert result.stderr.startswith("::error::No such command 'nope'.\n")


@pytest.mark.parametrize("markup_mode", ["rich", None])
def test_a_group_that_shows_help_without_arguments_shows_no_error(markup_mode: MarkupMode) -> None:
    app = _bake(markup_mode)
    group = typer.Typer(no_args_is_help=True)
    group.command("one")(lambda: None)
    group.command("two")(lambda: None)
    app.add_typer(group, name="group")

    result = _invoke(app, "group")

    assert result.exit_code == 2
    assert "Usage: bake group [OPTIONS] COMMAND" in result.output
    assert "✗" not in result.output
