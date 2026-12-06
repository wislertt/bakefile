from pathlib import Path

import pytest
from typer._click.core import ParameterSource
from typer.main import get_command_from_info

from _bake_launcher.options import BakeOptions, parse_bake_options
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
