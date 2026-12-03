import glob
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Annotated

import typer
from pydantic import Field, model_validator
from rich.markup import escape

from bake import (
    Bakebook,
    BakeCommand,
    CliTask,
    ParallelCliTaskRunner,
    SequentialCliTaskRunner,
    command,
    console,
    spawn_env,
)
from bake._typer_compat import ClickContext, HelpFormatter
from bake.bakebook.bakebook import CommandFunction, CommandKwargs
from bake.ui.run.step import current_step
from bake.utils.constants import DEFAULT_FILE_NAME
from bake.utils.settings import ENV__BAKE_CONCURRENCY_BUDGET
from bakelib.utils._concurrency import auto_concurrency


@dataclass(frozen=True)
class SubBakebook:
    path: str
    env: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ForeachCommand:
    args: Sequence[str] = ()
    concurrency: int | None = None
    sub_bakebooks: Sequence[str] = ()
    verbose: bool = False


def _find_bakefiles(pattern: str) -> list[Path]:
    is_glob = glob.has_magic(pattern)
    matches = sorted(Path().glob(pattern)) if is_glob else [Path(pattern)]
    found: list[Path] = []
    for match in matches:
        if match.is_dir() and (match / DEFAULT_FILE_NAME).is_file():
            found.append(match / DEFAULT_FILE_NAME)
        elif match.is_file() and match.suffix == ".py":
            found.append(match)
    return found


def _sub_bakebook_name(bakefile: Path) -> str:
    if bakefile.name == DEFAULT_FILE_NAME:
        return bakefile.parent.as_posix()
    return bakefile.as_posix()


def _as_sub_bakebook(entry: "str | SubBakebook") -> SubBakebook:
    return entry if isinstance(entry, SubBakebook) else SubBakebook(entry)


def _path_segments(path: str) -> list[str]:
    return _sub_bakebook_name(Path(path)).split("/")


def _overlaps(path: str, pattern: str) -> bool:
    # segment by segment, so a glob never crosses a "/", as in the SubBakebook globs
    left, right = _path_segments(path), _path_segments(pattern)
    return len(left) == len(right) and all(
        fnmatchcase(a, b) or fnmatchcase(b, a) for a, b in zip(left, right, strict=True)
    )


def _bake_args(bakefile: Path) -> list[str]:
    args = ["bake", "-C", bakefile.parent.as_posix()]
    if bakefile.name != DEFAULT_FILE_NAME:
        args += ["-f", bakefile.name]
    return args


def _fail(message: str) -> typer.Exit:
    console.error(message)
    return typer.Exit(1)


class _ForeachHelpCommand(BakeCommand):
    pass


def _help_command(bakebook: "MetaBakebook") -> type[BakeCommand]:
    # the table is per bakebook, so the help is built when shown, not when declared
    class ForeachHelpCommand(_ForeachHelpCommand):
        def collect_usage_pieces(self, ctx: ClickContext) -> list[str]:
            names = list(bakebook.foreach_commands)
            command = "{" + "|".join(names) + "}" if names else "COMMAND"
            pieces = [self.options_metavar] if self.options_metavar else []
            for param in self.get_params(ctx):
                is_args = param.name == "args"
                pieces += [command, "[ARGS]..."] if is_args else param.get_usage_pieces(ctx)
            return pieces

        def format_help(self, ctx: ClickContext, formatter: HelpFormatter) -> None:
            paragraphs = bakebook._foreach_help()
            if self.rich_markup_mode is None:
                # \b keeps click from rewrapping the lines of a paragraph
                paragraphs = ["\b\n" + p for p in paragraphs]
            else:
                paragraphs = [escape(p) for p in paragraphs]
            self.epilog = "\n\n".join(paragraphs)
            super().format_help(ctx, formatter)

    return ForeachHelpCommand


class MetaBakebook(Bakebook):
    sub_bakebooks: Annotated[list[str | SubBakebook], Field(default_factory=list)]
    foreach_concurrency: int = 0
    foreach_commands: Annotated[Mapping[str, ForeachCommand], Field(default_factory=dict)]

    @model_validator(mode="after")
    def _check_foreach_sub_bakebooks(self) -> "MetaBakebook":
        own = [_as_sub_bakebook(e).path for e in self.sub_bakebooks]
        for name, foreach_command in self.foreach_commands.items():
            for entry in foreach_command.sub_bakebooks:
                if not any(_overlaps(entry, path) for path in own):
                    raise ValueError(
                        f"Foreach command {name!r}: SubBakebook {entry!r} matches none "
                        f"of the MetaBakebook's SubBakebooks"
                    )
        return self

    def _register_command(self, method: CommandFunction, cmd_kwargs: CommandKwargs) -> None:
        if cmd_kwargs.cls is _ForeachHelpCommand:
            cmd_kwargs = replace(cmd_kwargs, cls=_help_command(self))
        super()._register_command(method, cmd_kwargs)

    def _foreach_help(self) -> list[str]:
        lines = [
            "Foreach commands:" if self.foreach_commands else "Foreach commands: none declared"
        ]
        width = max(map(len, self.foreach_commands), default=0)
        for name, foreach_command in self.foreach_commands.items():
            details = [f"default args: {' '.join(foreach_command.args) or 'none'}"]
            if foreach_command.concurrency is not None:
                details.append(f"concurrency: {foreach_command.concurrency}")
            details.append(f"SubBakebooks: {', '.join(foreach_command.sub_bakebooks) or 'all'}")
            lines.append(f"  {name.ljust(width)}  {'; '.join(details)}")
        paths: dict[str, None] = {}
        for entry in self.sub_bakebooks:
            path = _as_sub_bakebook(entry).path
            # the help still shows when an entry is wrong, so the user can see which one
            names = [_sub_bakebook_name(b) for b in _find_bakefiles(path)]
            paths.update(dict.fromkeys(names or [f"{path} (matches nothing)"]))
        return [
            "\n".join(lines),
            "\n".join(["SubBakebook paths:", *(f"  {path}" for path in paths)]),
            "Arguments typed after the command replace its default args whole.",
        ]

    def _command_tasks(self, name: str, tasks: list[CliTask]) -> list[CliTask]:
        entries = self.foreach_commands[name].sub_bakebooks
        if not entries:
            return tasks
        for entry in entries:
            # the load check compares text only: "apps/nope" passes it against "apps/*"
            if not any(_overlaps(t.name, entry) for t in tasks):
                raise _fail(
                    f"Foreach command {name!r}: SubBakebook {entry!r} matches no SubBakebook"
                )
        return [t for t in tasks if any(_overlaps(t.name, entry) for entry in entries)]

    def _check_declared(self, args: Sequence[str]) -> None:
        name = args[0] if args else ""
        if name in self.foreach_commands:
            return
        declared = ", ".join(self.foreach_commands) or "none declared"
        raise _fail(f"{name!r} is not a foreach command. Foreach commands: {declared}")

    def _sub_bakebook_args(self, args: Sequence[str]) -> list[str]:
        default = self.foreach_commands.get(args[0]) if args else None
        # the user's arguments replace the defaults whole, so count flags never add up
        given = list(args) if default is None or len(args) > 1 else [*args, *default.args]
        # a command without -v would fail with "No such option"
        if self.ctx.show_output and default is not None and default.verbose:
            given.append("-v")
        return given

    def _concurrency(self, args: Sequence[str], concurrency: int | None) -> int:
        if concurrency is not None:
            return concurrency
        default = self.foreach_commands.get(args[0]) if args else None
        if default is not None and default.concurrency is not None:
            return default.concurrency
        return self.foreach_concurrency

    def _get_tasks(self, args: list[str]) -> list[CliTask]:
        tasks: dict[str, CliTask] = {}
        for entry in self.sub_bakebooks:
            sub = _as_sub_bakebook(entry)
            bakefiles = _find_bakefiles(sub.path)
            if not bakefiles:
                raise _fail(f"SubBakebook {sub.path!r} matches no bakefile.py")
            for bakefile in bakefiles:
                name = _sub_bakebook_name(bakefile)
                tasks.setdefault(
                    name,
                    CliTask(
                        name=name,
                        command=[*_bake_args(bakefile), *args],
                        env={**spawn_env(), **sub.env},
                    ),
                )
        return list(tasks.values())

    def _sub_bakebook_names(self) -> tuple[str, ...]:
        return tuple(task.name for task in self._get_tasks([]))

    def _filter_tasks(
        self, tasks: list[CliTask], include: list[str], exclude: list[str]
    ) -> list[CliTask]:
        for pattern in [*include, *exclude]:
            if not any(fnmatchcase(task.name, pattern) for task in tasks):
                raise _fail(f"Filter {pattern!r} matches no SubBakebook")
        if include:
            tasks = [t for t in tasks if any(fnmatchcase(t.name, p) for p in include)]
        return [t for t in tasks if not any(fnmatchcase(t.name, p) for p in exclude)]

    def _foreach(
        self,
        args: list[str],
        *,
        include: list[str] | None = None,
        exclude: list[str] | None = None,
        concurrency: int | None = None,
        fail_fast: bool = True,
    ) -> None:
        self._check_declared(args)
        # each SubBakebook does its own dry run, so the user sees what it would do
        dry_run = ["-n"] if self.ctx.dry_run else []
        tasks = self._filter_tasks(
            self._command_tasks(
                args[0], self._get_tasks([*dry_run, *self._sub_bakebook_args(args)])
            ),
            include or [],
            exclude or [],
        )
        budget = self._concurrency(args, concurrency) or auto_concurrency()
        at_once = max(1, min(budget, len(tasks)))
        # an auto run in a SubBakebook reads its share as its cap, so the runs share one budget
        share = {ENV__BAKE_CONCURRENCY_BUDGET: str(max(1, budget // at_once))}
        tasks = [replace(task, env={**(task.env or {}), **share}) for task in tasks]
        # inside a step, that step's row is the result: a second tally reads as a second run
        in_step = current_step() is not None
        show_summary = not in_step
        show_output = self.ctx.show_output
        if budget == 1:
            # outside a step output streams whole; inside, a streamed batch folds passing runs
            keep_output = show_output and in_step
            runner = SequentialCliTaskRunner(
                tasks,
                fail_fast=fail_fast,
                show_summary=show_summary,
                stream=not keep_output,
                show_success_output=True if keep_output else None,
            )
        else:
            runner = ParallelCliTaskRunner(
                tasks,
                max_workers=at_once,
                fail_fast=fail_fast,
                show_summary=show_summary,
                show_success_output=show_output,
            )
        runner.run()

    @command(
        help="Run a bake command in each SubBakebook, each in its own bake process",
        context_settings={"allow_interspersed_args": False},
        cls=_ForeachHelpCommand,
    )
    def foreach(
        self,
        args: Annotated[
            list[str],
            typer.Argument(
                metavar="COMMAND [ARGS]...",
                help="Command and arguments passed to each SubBakebook; foreach flags go before it",
            ),
        ],
        include: Annotated[
            list[str] | None,
            typer.Option("--include", help="Run only SubBakebooks whose path matches this glob"),
        ] = None,
        exclude: Annotated[
            list[str] | None,
            typer.Option("--exclude", help="Skip SubBakebooks whose path matches this glob"),
        ] = None,
        concurrency: Annotated[
            int | None,
            typer.Option(
                "--concurrency",
                "-c",
                min=0,
                help="SubBakebooks run at once: 0 is one per CPU, 1 runs them in order",
            ),
        ] = None,
        fail_fast: Annotated[
            bool,
            typer.Option(
                "--fail-fast/--no-fail-fast", help="Start no SubBakebook after one has failed"
            ),
        ] = True,
        verbose: Annotated[
            bool,
            typer.Option(
                "-v",
                "--verbose",
                help="Show each SubBakebook's output, passing ones included; "
                "a command declared verbose also gets -v",
            ),
        ] = False,
    ) -> None:
        with self.ctx.override_show_output(self.ctx.show_output or verbose):
            self._foreach(
                args, include=include, exclude=exclude, concurrency=concurrency, fail_fast=fail_fast
            )
