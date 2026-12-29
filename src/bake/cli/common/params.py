from pathlib import Path
from typing import Annotated

import typer

from _bake_launcher.settings import InvalidSettingsError
from bake._typer_compat import BadParameter
from bake.bakebook.utils import parse_bake_log
from bake.cli.utils.version import make_version_callback


def validate_file_name(value: str) -> str:
    """Validate file name for --file-name option."""
    if "/" in value or "\\" in value:
        raise BadParameter(f"File name must not contain path separators: {value}")
    if not value.endswith(".py"):
        raise BadParameter(f"File name must end with .py: {value}")
    return value


def verbosity_callback(
    _ctx: typer.Context, _param: typer.CallbackParam, value: int | None
) -> int | None:
    """Validate verbosity level (max 3)."""
    if value is not None and (value < 0 or value > 3):
        raise BadParameter("Maximum verbosity is -vvv")
    return value


def validate_bake_log(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        parse_bake_log(value)
    except ValueError:
        # from None: the error may end up in a public CI log, and the parser's shows the value
        raise InvalidSettingsError(
            "Invalid --bake-log or environment variable BAKE_LOG: "
            "Input should be a default level, then any module=level pairs, "
            "such as 'warning,bake=debug'"
        ) from None
    return value


# ==========================================================
# Bakefile CLI Parameters
# ==========================================================
ChdirOption = Annotated[
    Path | None,
    typer.Option(
        "-C",
        "--chdir",
        help="Change directory before running",
    ),
]
FileNameOption = Annotated[
    str,
    typer.Option(
        "--file-name",
        "-f",
        help="Name of bakefile.py",
        callback=validate_file_name,
    ),
]
GlobalOption = Annotated[
    bool,
    typer.Option("-g", "--global", help="Use the Global bakefile.py"),
]
BakebookNameOption = Annotated[
    str, typer.Option("--book-name", "-b", help="Name of bakebook object to retrieve")
]
BakeVersionOption = Annotated[
    bool,
    typer.Option(
        "--version",
        help="Show version",
        callback=make_version_callback("bake"),
        is_eager=True,
    ),
]
BakefileVersionOption = Annotated[
    bool,
    typer.Option(
        "--version",
        help="Show version",
        callback=make_version_callback("bakefile"),
        is_eager=True,
    ),
]
IsChainCommandsOption = Annotated[bool, typer.Option("--chain", "-c", help="Chain commands")]
RemainingArgsArgument = Annotated[list[str] | None, typer.Argument()]

VerbosityOption = Annotated[
    int | None,
    typer.Option(
        "-v",
        "--verbose",
        envvar="BAKE_LOG_VERBOSITY",
        help="Increase verbosity (-v for warning, -vv for info, -vvv for debug)",
        count=True,
        callback=verbosity_callback,
    ),
]
DryRunOption = Annotated[
    bool,
    typer.Option("-n", "--dry-run", help="Dry run (show what would be done without executing)"),
]
BakeLogOption = Annotated[
    str | None,
    typer.Option(
        "--bake-log",
        envvar="BAKE_LOG",
        help="Log level configuration (e.g., 'warning,bake=debug,bakelib=debug')",
        callback=validate_bake_log,
    ),
]
BakeLogPrettyOption = Annotated[
    bool,
    typer.Option(
        "--log-pretty/--no-log-pretty",
        envvar="BAKE_LOG_PRETTY",
        help="Use pretty log format (vs JSON)",
    ),
]

# ==========================================================
# Bakefile Local CLI Frequently Used Params
# ==========================================================
ForceOption = Annotated[
    bool | None, typer.Option("--force/--no-force", "-f", help="Force execution")
]
