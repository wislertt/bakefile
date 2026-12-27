import os
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

DEFAULT_FILE_NAME = "bakefile.py"
DEFAULT_BAKEBOOK_NAME = "bakebook"

# bake strips these before its own parse, wherever they appear
_STRIPPED = frozenset({"--help", "--version"})

_VALUE_OPTIONS = {
    "-C": "chdir",
    "--chdir": "chdir",
    "-f": "file_name",
    "--file-name": "file_name",
    "-b": "book_name",
    "--book-name": "book_name",
    "--bake-log": "bake_log",
}
_FLAG_OPTIONS = {
    "-g": "use_global",
    "--global": "use_global",
    "-v": "verbosity",
    "--verbose": "verbosity",
    "-c": "chain",
    "--chain": "chain",
    "-n": "dry_run",
    "--dry-run": "dry_run",
    "--log-pretty": "log_pretty",
    "--no-log-pretty": "log_pretty",
}


# bakefile has no chain option
_BAKEFILE_FLAG_OPTIONS = {k: v for k, v in _FLAG_OPTIONS.items() if v != "chain"}

# the bakefile commands that load the bakebook, and so may need the target Python
REINVOKING_COMMANDS = ("env", "export")
_ENV_OPTIONS = frozenset({"-s", "--secret"})
_EXPORT_VALUE_OPTIONS = {
    "-f": "format",
    "--format": "format",
    "-o": "output",
    "--output": "output",
    "-i": "include",
    "--include": "include",
}
_EXPORT_FLAG_OPTIONS = {"-s": "secret", "--secret": "secret"}
_EXPORT_FORMATS = frozenset({"sh", "dotenv", "json", "yaml"})


@dataclass(frozen=True)
class BakeOptions:
    chdir: Path | None
    file_name: str
    book_name: str
    use_global: bool
    dry_run: bool


@dataclass(frozen=True)
class BakefileArgs:
    options: BakeOptions
    reinvokes: bool


class _UnsupportedArgsError(Exception):
    pass


def expand_args(args: Sequence[str]) -> list[str]:
    # click's _expand_args, which bake applies on Windows before parsing
    from glob import glob

    out: list[str] = []
    for arg in args:
        arg = os.path.expandvars(os.path.expanduser(arg))
        try:
            matches = glob(arg, recursive=True)  # NOSONAR
        except re.error:
            matches = []
        out.extend(matches or [arg])
    return out


# not typer: importing it costs about 30ms against a launcher of about 55ms
def parse_bake_options(args: Sequence[str]) -> BakeOptions | None:
    try:
        values, rest = _parse([arg for arg in args if arg not in _STRIPPED], _FLAG_OPTIONS)
    except _UnsupportedArgsError:
        return None
    if rest[:1] == ["--"] and len(rest) > 1 and _looks_like_option(rest[1]):
        return None
    return _options(values)


def parse_bakefile_args(args: Sequence[str]) -> BakefileArgs | None:
    # with --help or --version anywhere, bakefile skips Using: and its bakefile checks
    if any(arg in _STRIPPED for arg in args):
        return None
    try:
        values, rest = _parse(list(args), _BAKEFILE_FLAG_OPTIONS)
    except _UnsupportedArgsError:
        return None
    options = _options(values)
    head = args[: len(args) - len(rest)]
    # env scans sys.argv for the first `env` and `--`, so neither may sit among the options
    if options is None or rest[:1] == ["--"] or "--" in head or "env" in head:
        return None
    command = rest[0] if rest else None
    command_args = rest[1:]
    if command == "env":
        reinvokes = _env_runs(command_args)
    elif command == "export":
        reinvokes = _export_runs(command_args)
    else:
        reinvokes = False
    return BakefileArgs(options=options, reinvokes=reinvokes)


def _options(values: dict) -> BakeOptions | None:
    if "bake_log" in values or values.get("verbosity", 0) >= 2:
        return None
    file_name = values.get("file_name", DEFAULT_FILE_NAME)
    if "/" in file_name or "\\" in file_name or not file_name.endswith(".py"):
        return None
    chdir = values.get("chdir")
    use_global = "use_global" in values
    if use_global and chdir is not None:
        return None
    return BakeOptions(
        chdir=None if chdir is None else Path(chdir),
        file_name=file_name,
        book_name=values.get("book_name", DEFAULT_BAKEBOOK_NAME),
        use_global=use_global,
        dry_run="dry_run" in values,
    )


def _env_runs(args: list[str]) -> bool:
    # env's own reading of its arguments, short of the errors it raises after loading the bakebook
    dash = args.index("--") if "--" in args else len(args)
    names, cmd = args[:dash], args[dash + 1 :]
    if any(arg.startswith("-") and arg not in _ENV_OPTIONS for arg in names):
        return False
    if dash < len(args):
        return bool(cmd)
    return any(not arg.startswith("-") for arg in names)


def _export_runs(args: list[str]) -> bool:
    values: dict = {}
    rest = list(args)
    try:
        while rest:
            arg = rest.pop(0)
            if not _looks_like_option(arg):
                return False
            if arg.startswith("--"):
                _long(arg, rest, values, _EXPORT_VALUE_OPTIONS, _EXPORT_FLAG_OPTIONS)
            else:
                _short_cluster(arg, rest, values, _EXPORT_VALUE_OPTIONS, _EXPORT_FLAG_OPTIONS)
    except _UnsupportedArgsError:
        return False
    return values.get("format", "sh") in _EXPORT_FORMATS


def _parse(args: list[str], flags: dict[str, str]) -> tuple[dict, list[str]]:
    # click's option parser, with allow_interspersed_args off: options end at the first argument
    values: dict = {}
    rest = list(args)
    while rest and rest[0] != "--" and _looks_like_option(rest[0]):
        arg = rest.pop(0)
        if arg.startswith("--"):
            _long(arg, rest, values, _VALUE_OPTIONS, flags)
        else:
            _short_cluster(arg, rest, values, _VALUE_OPTIONS, flags)
    return values, rest


def _looks_like_option(arg: str) -> bool:
    return arg.startswith("-") and len(arg) > 1


def _long(
    arg: str, rest: list[str], values: dict, options: dict[str, str], flags: dict[str, str]
) -> None:
    name, eq, explicit = arg.partition("=")
    if name in options:
        if eq:
            rest.insert(0, explicit)
        _take_value(options[name], rest, values)
    elif name in flags and not eq:
        _set_flag(flags[name], values)
    else:
        raise _UnsupportedArgsError


def _short_cluster(
    arg: str, rest: list[str], values: dict, options: dict[str, str], flags: dict[str, str]
) -> None:
    for i, ch in enumerate(arg[1:], start=2):
        name = f"-{ch}"
        if name in options:
            if i < len(arg):
                rest.insert(0, arg[i:])
            _take_value(options[name], rest, values)
            return
        if name not in flags:
            raise _UnsupportedArgsError
        _set_flag(flags[name], values)


def _take_value(dest: str, rest: list[str], values: dict) -> None:
    if not rest:
        raise _UnsupportedArgsError
    values[dest] = rest.pop(0)


def _set_flag(dest: str, values: dict) -> None:
    values[dest] = values.get(dest, 0) + 1
