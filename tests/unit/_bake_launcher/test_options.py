import re
import sys
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

import pytest
import typer
import typer.core
import typer.main
from typer._click.core import ParameterSource
from typer._click.utils import _expand_args
from typer.main import get_command_from_info

from _bake_launcher.options import (
    REINVOKING_COMMANDS,
    BakefileArgs,
    BakeOptions,
    expand_args,
    parse_bake_options,
    parse_bakefile_args,
)
from bake.cli.bakefile.env import _parse_env_input
from bake.cli.bakefile.main import create_bakefile_app
from bake.cli.common.obj import BakefileObject, bakefile_obj_app, bakefile_obj_app_args
from bake.utils.constants import GET_BAKEFILE_OBJECT

FALLBACK = None

CASES = [
    [],
    ["hello"],
    ["hello", "--name", "x"],
    ["--help"],
    ["--version"],
    ["hello", "--help"],
    ["-C", "sub", "hello"],
    ["--chdir", "sub", "hello"],
    ["--chdir=sub", "hello"],
    ["-C=sub", "hello"],
    ["-Csub", "hello"],
    ["-C"],
    ["--chdir"],
    ["-g", "hello"],
    ["--global", "hello"],
    ["--global=1", "hello"],
    ["-g", "-C", "sub", "hello"],
    ["--file-name", "other.py", "hello"],
    ["--file-name=other.py", "hello"],
    ["-f", "other.py", "hello"],
    ["-fother.py", "hello"],
    ["--file-name", "other.txt", "hello"],
    ["--file-name", "a/b.py", "hello"],
    ["--book-name", "book2", "hello"],
    ["--book-name=book2", "hello"],
    ["-b", "book2", "hello"],
    ["-v", "hello"],
    ["--verbose", "hello"],
    ["-vv", "hello"],
    ["-v", "-v", "hello"],
    ["-vvv", "hello"],
    ["-vvvv", "hello"],
    ["--verbose=1", "hello"],
    ["-gv", "hello"],
    ["-gvb", "book2", "hello"],
    ["-n", "hello"],
    ["--dry-run", "hello"],
    ["-c", "hello", "other"],
    ["--chain", "hello"],
    ["-nc", "hello"],
    ["hello", "-n"],
    ["-n", "hello", "-n", "--include", "x"],
    ["--log-pretty", "hello"],
    ["--no-log-pretty", "hello"],
    ["--bake-log", "debug", "hello"],
    ["--bake-log=warning", "hello"],
    ["--unknown", "hello"],
    ["-x", "hello"],
    ["-gx", "hello"],
    ["--chd", "sub", "hello"],
    ["--", "hello"],
    ["--", "-x"],
    ["-C", "sub", "--", "hello"],
    ["hello", "-C", "other"],
    ["hello", "--", "-v"],
    ["-", "hello"],
    ["-C", "-", "hello"],
    ["-b", "-g", "hello"],
]


def _typer_parse(args: list[str]) -> BakeOptions | None:
    # bake's own parse, reduced to the decision the launcher makes from it
    [info] = [c for c in bakefile_obj_app.registered_commands if c.name == GET_BAKEFILE_OBJECT]
    command = get_command_from_info(
        info,
        pretty_exceptions_short=bakefile_obj_app.pretty_exceptions_short,
        rich_markup_mode=bakefile_obj_app.rich_markup_mode,
    )
    try:
        with command.make_context(
            info_name=GET_BAKEFILE_OBJECT, args=bakefile_obj_app_args(args)
        ) as ctx:
            obj = command.invoke(ctx)
            bake_log_given = ctx.get_parameter_source("bake_log") is ParameterSource.COMMANDLINE
    except Exception:
        return FALLBACK
    assert isinstance(obj, BakefileObject)
    remaining = obj.remaining_args or []
    unknown_option = bool(remaining) and remaining[0].startswith("-") and remaining[0] != "-"
    if bake_log_given or unknown_option or obj.bake_log_verbosity >= 2:
        return FALLBACK
    return BakeOptions(
        chdir=obj.chdir,
        file_name=obj.file_name,
        book_name=obj.bakebook_name,
        use_global=obj.use_global,
        dry_run=obj.dry_run,
    )


@pytest.fixture(autouse=True)
def _no_log_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("BAKE_LOG", "BAKE_LOG_VERBOSITY", "BAKE_LOG_PRETTY"):
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize("args", CASES, ids=lambda args: " ".join(args) or "(none)")
def test_launcher_parser_matches_bakes_typer_parse(args: list[str]) -> None:
    assert parse_bake_options(args) == _typer_parse(args)


def test_launcher_parser_keeps_the_equals_sign_of_a_short_chdir() -> None:
    options = parse_bake_options(["-C=path", "hello"])

    assert options is not None
    assert options.chdir == Path("=path")


BAKEFILE_CASES = [
    [],
    ["which"],
    ["init", "--inline"],
    ["lint"],
    ["sync", "--upgrade"],
    ["--help"],
    ["env", "--help"],
    ["export", "--version"],
    ["env", "greeting"],
    ["env", "greeting", "-s"],
    ["env", "--secret", "greeting"],
    ["env", "a", "b"],
    ["env", "--", "echo", "hi"],
    ["env", "a", "b", "--", "echo", "hi"],
    ["env", "-s", "a", "--", "echo", "-x", "--help-me"],
    ["env"],
    ["env", "-s"],
    ["env", "--"],
    ["env", "a", "--"],
    ["env", "-x", "a"],
    ["env", "--secret=1", "a"],
    ["env", "-", "a"],
    ["-C", "sub", "env", "greeting"],
    ["--chdir=sub", "env", "greeting"],
    ["-C=sub", "env", "greeting"],
    ["-g", "env", "greeting"],
    ["--file-name", "other.py", "env", "greeting"],
    ["-b", "book2", "env", "greeting"],
    ["-v", "env", "greeting"],
    ["-vv", "env", "greeting"],
    ["-n", "env", "greeting"],
    ["--log-pretty", "env", "greeting"],
    ["--bake-log", "debug", "env", "greeting"],
    ["-c", "env", "greeting"],
    ["--chain", "env", "greeting"],
    ["-gc", "env", "greeting"],
    ["--unknown", "env", "greeting"],
    ["-g", "-C", "sub", "env", "greeting"],
    ["--", "env", "greeting"],
    ["-b", "--", "env", "greeting"],
    ["-b", "env", "env", "greeting"],
    ["env", "greeting", "-C", "sub"],
    ["export"],
    ["export", "--format", "json"],
    ["export", "--format=dotenv", "-o", "out.env"],
    ["export", "-f", "yaml", "-s"],
    ["export", "-sf", "json"],
    ["export", "-fjson"],
    ["export", "-i", "a", "--include", "b"],
    ["export", "--format", "xml"],
    ["export", "--format", "JSON"],
    ["export", "--format"],
    ["export", "extra"],
    ["export", "--", "-s"],
    ["export", "--unknown"],
    ["export", "-x"],
    ["export", "--secret=1"],
    ["-C", "sub", "export", "-f", "sh"],
    ["envy", "greeting"],
    ["run", "env", "greeting"],
]


@dataclass(frozen=True)
class _GroupParse:
    options: list[str]
    command: str | None
    command_parses: bool


def _bakefile_group_parse(args: list[str]) -> _GroupParse | None:
    obj = BakefileObject(chdir=None, file_name="bakefile.py", bakebook_name="bakebook")
    group = typer.main.get_command(create_bakefile_app(obj))
    assert isinstance(group, typer.core.TyperGroup)
    try:
        ctx = group.make_context("bakefile", list(args))
    except Exception:
        return FALLBACK
    rest = [*ctx._protected_args, *ctx.args]
    head = args[: len(args) - len(rest)]
    if not rest:
        return _GroupParse(head, None, command_parses=False)
    try:
        name, command, command_args = group.resolve_command(ctx, rest)
        assert command is not None
        command.make_context(name, list(command_args), parent=ctx)
    except Exception:
        # an unknown command or a bad command argument: bake reports it without the bakebook
        return _GroupParse(head, rest[0], command_parses=False)
    return _GroupParse(head, name, command_parses=True)


def _bake_reinvokes(args: list[str], group: _GroupParse) -> bool:
    # bakefile re-invokes only once env or export runs: their own parse must pass first
    if group.command not in REINVOKING_COMMANDS or not group.command_parses:
        return False
    if group.command == "export":
        return True
    try:
        with patch.object(sys, "argv", ["bakefile", *args]):
            env_input = _parse_env_input()
    except Exception:
        return False
    return bool(env_input.var_names) or env_input.cmd is not None


def _bakefile_typer_parse(args: list[str]) -> BakefileArgs | None:
    if any(arg in ("--help", "--version") for arg in args):
        # bakefile then skips Using: and its bakefile checks: the launcher leaves it all to bake
        return FALLBACK
    options = _typer_parse(args)
    group = _bakefile_group_parse(args)
    if options is FALLBACK or group is FALLBACK:
        return FALLBACK
    # a `--` or an `env` among the options confuses env's own scan of sys.argv
    if "--" in group.options or "env" in group.options:
        return FALLBACK
    return BakefileArgs(options=options, reinvokes=_bake_reinvokes(args, group))


# each differs from a quick case only in its command or its option
SLOW_BAKEFILE_CASES = [
    ["init", "--inline"],
    ["lint"],
    ["env", "a", "b"],
    ["env", "a", "b", "--", "echo", "hi"],
    ["env", "--"],
    ["-v", "env", "greeting"],
    ["-n", "env", "greeting"],
    ["--log-pretty", "env", "greeting"],
    ["--chain", "env", "greeting"],
    ["export"],
    ["export", "--format", "json"],
    ["export", "-fjson"],
    ["export", "--format", "JSON"],
    ["export", "--unknown"],
    ["envy", "greeting"],
]


@pytest.mark.parametrize(
    "args",
    [
        pytest.param(args, marks=pytest.mark.slow if args in SLOW_BAKEFILE_CASES else ())
        for args in BAKEFILE_CASES
    ],
    ids=lambda args: " ".join(args) or "(none)",
)
def test_launcher_parser_matches_bakefiles_typer_parse(args: list[str]) -> None:
    assert parse_bakefile_args(args) == _bakefile_typer_parse(args)


def test_every_slow_bakefile_case_is_a_case() -> None:
    assert [args for args in SLOW_BAKEFILE_CASES if args not in BAKEFILE_CASES] == []


EXPAND_CASES = [
    ["hello"],
    ["*.py"],
    ["**/*.txt"],
    ["nothing-*"],
    ["~/tasks"],
    ["$BAKE_TEST_HOME/x", "${BAKE_TEST_HOME}"],
    ["[z-a]", "sub/[ab].txt"],
    ["-C", "sub", "hello"],
]


@pytest.mark.parametrize("args", EXPAND_CASES, ids=" ".join)
def test_windows_expansion_matches_clicks(
    args: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "a.py").write_text("")
    (tmp_path / "b.py").write_text("")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "a.txt").write_text("")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("BAKE_TEST_HOME", str(tmp_path))

    assert expand_args(args) == _expand_args(args)


def test_windows_expansion_globs_and_keeps_unmatched_args(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "a.py").write_text("")
    monkeypatch.chdir(tmp_path)

    assert expand_args(["*.py", "nothing-*", "hello"]) == ["a.py", "nothing-*", "hello"]


def test_windows_expansion_keeps_an_arg_glob_cannot_parse(monkeypatch: pytest.MonkeyPatch) -> None:
    def raise_re_error(*_args: object, **_kwargs: object) -> list[str]:
        raise re.error("bad pattern")

    monkeypatch.setattr("glob.glob", raise_re_error)

    assert expand_args(["[bad", "hello"]) == ["[bad", "hello"]
