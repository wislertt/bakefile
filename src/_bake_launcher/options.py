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


@dataclass(frozen=True)
class BakeOptions:
    chdir: Path | None
    file_name: str
    book_name: str
    use_global: bool


class _UnsupportedArgsError(Exception):
    pass


def expand_args(args: Sequence[str]) -> list[str]:
    # click's _expand_args, which bake applies on Windows before parsing
    from glob import glob

    out: list[str] = []
    for arg in args:
        arg = os.path.expandvars(os.path.expanduser(arg))
        try:
            matches = glob(arg, recursive=True)
        except re.error:
            matches = []
        out.extend(matches or [arg])
    return out


def parse_bake_options(args: Sequence[str]) -> BakeOptions | None:
    try:
        values = _parse([arg for arg in args if arg not in _STRIPPED])
    except _UnsupportedArgsError:
        return None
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
    )


def _parse(args: list[str]) -> dict:
    # click's option parser, with allow_interspersed_args off: options end at the first argument
    values: dict = {}
    rest = list(args)
    while rest:
        arg = rest.pop(0)
        if arg == "--":
            if rest and _looks_like_option(rest[0]):
                raise _UnsupportedArgsError
            break
        if not _looks_like_option(arg):
            break
        if arg.startswith("--"):
            _long(arg, rest, values)
        else:
            _short_cluster(arg, rest, values)
    return values


def _looks_like_option(arg: str) -> bool:
    return arg[:1] == "-" and len(arg) > 1


def _long(arg: str, rest: list[str], values: dict) -> None:
    name, eq, explicit = arg.partition("=")
    if name in _VALUE_OPTIONS:
        if eq:
            rest.insert(0, explicit)
        _take_value(_VALUE_OPTIONS[name], rest, values)
    elif name in _FLAG_OPTIONS and not eq:
        _set_flag(_FLAG_OPTIONS[name], values)
    else:
        raise _UnsupportedArgsError


def _short_cluster(arg: str, rest: list[str], values: dict) -> None:
    for i, ch in enumerate(arg[1:], start=2):
        name = f"-{ch}"
        if name in _VALUE_OPTIONS:
            if i < len(arg):
                rest.insert(0, arg[i:])
            _take_value(_VALUE_OPTIONS[name], rest, values)
            return
        if name not in _FLAG_OPTIONS:
            raise _UnsupportedArgsError
        _set_flag(_FLAG_OPTIONS[name], values)


def _take_value(dest: str, rest: list[str], values: dict) -> None:
    if not rest:
        raise _UnsupportedArgsError
    values[dest] = rest.pop(0)


def _set_flag(dest: str, values: dict) -> None:
    values[dest] = values.get(dest, 0) + 1
