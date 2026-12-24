import functools
import glob
import os
import re
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Annotated, ClassVar, Self

import typer
from pydantic import Field, model_validator
from rich.markup import escape

from bake import (
    Bakebook,
    BakeCommand,
    CliTask,
    ParallelCliTaskRunner,
    SequentialCliTaskRunner,
    console,
    spawn_env,
)
from bake._typer_compat import (
    ClickCommand,
    ClickContext,
    HelpFormatter,
    TyperGroup,
    UsageError,
    print_help_panel,
    uses_rich_help,
)
from bake.bakebook.bakebook import CommandFunction, CommandKwargs, GroupKwargs
from bake.steps.runner import tally_message
from bake.ui.run.batch import CliTaskRunner
from bake.ui.run.step import INTERRUPTED_EXIT_CODE, current_step, mark_step
from bake.ui.summary import StepsResult
from bake.utils._concurrency import auto_concurrency
from bake.utils.constants import DEFAULT_FILE_NAME
from bake.utils.settings import ENV__BAKE_CONCURRENCY_BUDGET, ENV__BAKE_RUN_SUMMARY_FILE
from bakelib.utils.clean_excludes import CleanExcludesHook
from bakelib.utils.deploy_units import ENV__BAKE_DECLARED_DEPLOY_UNITS, SubDeployUnitsHook
from bakelib.utils.repo_root import folder_in_repo


@dataclass(frozen=True)
class SubBakebook:
    path: str
    env_vars: Mapping[str, str] = field(default_factory=dict)
    envs: Sequence[str] | None = None
    deploy_units: Sequence[str] | None = None

    def __new__(cls, *_args: object, **kwargs: object) -> Self:
        # Python's own error suggests 'envs', which means something else
        if "env" in kwargs:
            raise TypeError("SubBakebook takes no 'env'. Use 'env_vars'")
        return super().__new__(cls)

    def __post_init__(self) -> None:
        # a tuple, so a list and a tuple of the same values compare equal
        if self.envs is not None:
            object.__setattr__(self, "envs", tuple(self.envs))
        if self.deploy_units is not None:
            object.__setattr__(self, "deploy_units", tuple(self.deploy_units))


@dataclass(frozen=True)
class ForeachCommand:
    args: Sequence[str] | Callable[..., Sequence[str]] = ()
    concurrency: int | None = None
    sub_bakebooks: Sequence[str] = ()
    verbose: bool = False
    help: str | None = None

    @property
    def takes_options(self) -> bool:
        return not isinstance(self.args, Sequence)

    def command_args(self, **options: object) -> list[str]:
        args = self.args
        return list(args if isinstance(args, Sequence) else args(**options))

    def default_args(self) -> list[str]:
        return self.command_args()

    def args_or_default(self, typed: Sequence[str]) -> list[str]:
        # --plan alone asks what the default run would do
        if all(arg == "--plan" for arg in typed):
            return [*self.default_args(), *typed]
        return list(typed)


FOREACH_GROUP = "foreach"
_FOREACH_OPTIONS = "bakelib.foreach_options"


@dataclass(frozen=True)
class _ForeachOptions:
    include: list[str]
    exclude: list[str]
    concurrency: int | None
    fail_fast: bool
    verbose: bool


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


def _as_stored(folder: Path, root: Path) -> Path:
    # macOS opens a folder by another letter case or Unicode form of its name
    if folder == root:
        return root
    found = folder.stat()
    return next(
        child
        for child in _as_stored(folder.parent, root).iterdir()
        if os.path.samestat(child.lstat(), found)
    )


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


def _overlaps_any(path: str, patterns: Sequence[str]) -> bool:
    return any(_overlaps(path, pattern) for pattern in patterns)


def _filter_names(pattern: str, names: Sequence[str], not_covered: Sequence[str]) -> list[str]:
    if matches := [name for name in names if fnmatchcase(name, pattern)]:
        return matches
    matches = [name for name in names if name.split("/")[-1] == pattern]
    if not matches:
        raise _fail(f"Filter {pattern!r} matches no SubBakebook")
    if len(matches) > 1:
        raise _fail(
            f"Filter {pattern!r} matches several SubBakebooks: {', '.join(matches)}. "
            "Use the full path"
        )
    if outside := [name for name in not_covered if name.split("/")[-1] == pattern]:
        raise _fail(
            f"Filter {pattern!r} also matches a SubBakebook this command does not cover: "
            f"{', '.join(outside)}. Use the full path: {matches[0]}"
        )
    return matches


def _bake_args(bakefile: Path) -> list[str]:
    args = ["bake", "-C", bakefile.parent.as_posix()]
    if bakefile.name != DEFAULT_FILE_NAME:
        args += ["-f", bakefile.name]
    return args


def _failed_outside_a_step(code: int, reported: list[StepsResult]) -> bool:
    if not code or code == INTERRUPTED_EXIT_CODE:
        return False
    return not any(result.failed or result.interrupted for result in reported)


def _fail(message: str) -> typer.Exit:
    console.error(message)
    return typer.Exit(1)


def _check_same_settings(name: str, first: SubBakebook, second: SubBakebook) -> None:
    settings = (first.env_vars, first.envs, first.deploy_units)
    if settings != (second.env_vars, second.envs, second.deploy_units):
        raise _fail(
            f"SubBakebook {name!r} is reached by entries {first.path!r} and {second.path!r} "
            "with different env_vars, envs or deploy_units"
        )


def _declared_deploy_units(bakefile: Path, sub: SubBakebook) -> tuple[str, ...]:
    if sub.deploy_units is not None:
        return tuple(sub.deploy_units)
    folder = folder_in_repo(bakefile.parent)
    # a bakefile at the git root takes its unit from its own settings, which only it reads
    return (folder,) if folder else ()


def _undeclared(name: str, declared: Sequence[str]) -> str:
    names = ", ".join(declared) or "none declared"
    return f"{name!r} is not a foreach command. Foreach commands: {names}"


def _short_help(name: str, foreach_command: ForeachCommand) -> str:
    if foreach_command.takes_options:
        parts = [f"{name} [OPTIONS]"]
    else:
        parts = [" ".join([name, *foreach_command.default_args()])]
    if foreach_command.sub_bakebooks:
        parts.append(f"in {', '.join(foreach_command.sub_bakebooks)}")
    if foreach_command.verbose:
        parts.append("verbose")
    return "; ".join(parts)


def _epilog(foreach_command: ForeachCommand) -> str:
    if foreach_command.takes_options:
        lines = []
    else:
        lines = [f"Default arguments: {' '.join(foreach_command.default_args()) or 'none'}"]
    if foreach_command.concurrency is not None:
        lines.append(f"Concurrency: {foreach_command.concurrency}")
    lines.append(f"SubBakebooks: {', '.join(foreach_command.sub_bakebooks) or 'all'}")
    lines.append(
        "Verbose: yes, bake foreach -v also passes -v" if foreach_command.verbose else "Verbose: no"
    )
    if foreach_command.takes_options:
        return "\n".join(lines)
    return "\n\n".join(
        [
            "\n".join(lines),
            "Arguments typed after the command replace its default arguments whole; "
            "--plan alone keeps them. "
            "Put -- before --help to pass it to each SubBakebook.",
        ]
    )


class _ForeachCommand(BakeCommand):
    def format_help(self, ctx: ClickContext, formatter: HelpFormatter) -> None:
        # the epilog is generated: never read as markup, and click keeps its first paragraph's lines
        epilog = self.epilog or ""
        self.epilog = escape(epilog) if uses_rich_help(self.rich_markup_mode) else "\b\n" + epilog
        try:
            super().format_help(ctx, formatter)
        finally:
            self.epilog = epilog


class _ForeachGroup(TyperGroup):
    sub_bakebook_paths: ClassVar[Callable[[], list[str]]]

    def resolve_command(
        self, ctx: ClickContext, args: list[str]
    ) -> tuple[str | None, ClickCommand | None, list[str]]:
        name = args[0]
        if name not in self.commands and not name.startswith("-"):
            raise UsageError(_undeclared(name, list(self.commands)), ctx)
        return super().resolve_command(ctx, args)

    def format_help(self, ctx: ClickContext, formatter: HelpFormatter) -> None:
        super().format_help(ctx, formatter)
        paths = type(self).sub_bakebook_paths()
        if uses_rich_help(self.rich_markup_mode):
            print_help_panel("SubBakebooks", paths)
            return
        with formatter.section("SubBakebooks"):
            # \b keeps click from rewrapping the paths into one line
            formatter.write_text("\b\n" + "\n".join(paths))


class MetaBakebook(Bakebook, CleanExcludesHook, SubDeployUnitsHook):
    sub_bakebooks: Annotated[list[str | SubBakebook], Field(default_factory=list)]
    foreach_concurrency: int = 0
    foreach_commands: Annotated[Mapping[str, ForeachCommand], Field(default_factory=dict)]
    env_var_name: str = "ENV"

    @model_validator(mode="after")
    def _check_envs_and_env_vars(self) -> "MetaBakebook":
        for entry in self.sub_bakebooks:
            sub = _as_sub_bakebook(entry)
            if sub.envs is not None and self.env_var_name in sub.env_vars:
                raise ValueError(
                    f"SubBakebook {sub.path!r} declares envs and also sets "
                    f"{self.env_var_name!r} in env_vars: drop one"
                )
        return self

    @model_validator(mode="after")
    def _check_foreach_sub_bakebooks(self) -> "MetaBakebook":
        sub_bakebook_paths = [_as_sub_bakebook(e).path for e in self.sub_bakebooks]
        for name, foreach_command in self.foreach_commands.items():
            for entry in foreach_command.sub_bakebooks:
                if not _overlaps_any(entry, sub_bakebook_paths):
                    raise ValueError(
                        f"Foreach command {name!r}: SubBakebook {entry!r} matches none "
                        f"of the MetaBakebook's SubBakebooks"
                    )
        return self

    def get_group_kwargs(self) -> dict[str, GroupKwargs]:
        help_text = (
            "Run a foreach command in each SubBakebook, each in its own bake process"
            f"\n\nRun every SubBakebook in one Env: {self.env_var_name}=p bake foreach deploy"
        )
        if not self.foreach_commands:
            help_text += "\n\nForeach commands: none declared"
        group = type(
            "ForeachGroup",
            (_ForeachGroup,),
            {"sub_bakebook_paths": staticmethod(self._sub_bakebook_help_paths)},
        )
        return {
            **super().get_group_kwargs(),
            FOREACH_GROUP: GroupKwargs(
                cls=group, callback=self._foreach_options, no_args_is_help=True, help=help_text
            ),
        }

    def _register_marked_methods(self) -> None:
        super()._register_marked_methods()
        self._get_or_create_group(FOREACH_GROUP)
        for name, foreach_command in self.foreach_commands.items():
            # a command with its own options takes only those: no pass-through
            pass_through = not foreach_command.takes_options
            self._register_command(
                self._foreach_command(name),
                CommandKwargs(
                    name=name,
                    group_name=FOREACH_GROUP,
                    cls=_ForeachCommand,
                    help=foreach_command.help or f"Run {name} in each SubBakebook",
                    short_help=foreach_command.help or escape(_short_help(name, foreach_command)),
                    epilog=_epilog(foreach_command),
                    context_settings={
                        "ignore_unknown_options": pass_through,
                        "allow_interspersed_args": not pass_through,
                    },
                ),
            )

    def _foreach_command(self, name: str) -> CommandFunction:
        foreach_command = self.foreach_commands[name]
        args_function = foreach_command.args
        if callable(args_function):

            def with_options(**options: object) -> None:
                self._run_foreach_command(name, foreach_command.command_args(**options))

            # typer reads the function's parameters as the command's options
            functools.update_wrapper(with_options, args_function)
            return with_options

        def with_args(
            args: Annotated[
                list[str] | None,
                typer.Argument(
                    metavar="ARGS",
                    help="Arguments for each SubBakebook, replacing the default ones "
                    "(--plan alone keeps them)",
                ),
            ] = None,
        ) -> None:
            self._run_foreach_command(name, foreach_command.args_or_default(args or []))

        return with_args

    def _run_foreach_command(self, name: str, command_args: list[str]) -> None:
        options: _ForeachOptions = self.ctx.meta[_FOREACH_OPTIONS]
        with self.ctx.override_show_output(self.ctx.show_output or options.verbose):
            self._run_foreach(name, command_args, options)

    def _sub_bakebook_help_paths(self) -> list[str]:
        paths: dict[str, None] = {}
        for entry in self.sub_bakebooks:
            path = _as_sub_bakebook(entry).path
            # the help still shows when an entry is wrong, so the user can see which one
            names = [_sub_bakebook_name(b) for b in _find_bakefiles(path)]
            paths.update(dict.fromkeys(names or [f"{path} (matches nothing)"]))
        return list(paths)

    def _command_tasks(self, name: str, tasks: list[CliTask]) -> list[CliTask]:
        entries = self.foreach_commands[name].sub_bakebooks
        if not entries:
            return tasks
        names = [t.name for t in tasks]
        for entry in entries:
            # the load check compares text only: "apps/nope" passes it against "apps/*"
            if not _overlaps_any(entry, names):
                raise _fail(
                    f"Foreach command {name!r}: SubBakebook {entry!r} matches no SubBakebook"
                )
        return [t for t in tasks if _overlaps_any(t.name, entries)]

    def _check_declared(self, args: Sequence[str]) -> None:
        name = args[0] if args else ""
        if name not in self.foreach_commands:
            raise _fail(_undeclared(name, list(self.foreach_commands)))

    def _sub_bakebook_args(self, name: str, command_args: list[str]) -> list[str]:
        args = [name, *command_args]
        # a command without -v would fail with "No such option"
        if self.ctx.show_output and self.foreach_commands[name].verbose:
            args.append("-v")
        return args

    def _concurrency(self, name: str, concurrency: int | None) -> int:
        if concurrency is not None:
            return concurrency
        default = self.foreach_commands[name].concurrency
        return self.foreach_concurrency if default is None else default

    def _reached_by(self) -> dict[str, tuple[Path, SubBakebook]]:
        reached_by: dict[str, tuple[Path, SubBakebook]] = {}
        for entry in self.sub_bakebooks:
            sub = _as_sub_bakebook(entry)
            bakefiles = _find_bakefiles(sub.path)
            if not bakefiles:
                raise _fail(f"SubBakebook {sub.path!r} matches no bakefile.py")
            for bakefile in bakefiles:
                name = _sub_bakebook_name(bakefile)
                _, first = reached_by.setdefault(name, (bakefile, sub))
                if first is not sub:
                    _check_same_settings(name, first, sub)
        return reached_by

    def _get_sub_deploy_units(self) -> set[str]:
        return {
            unit
            for bakefile, sub in self._reached_by().values()
            for unit in _declared_deploy_units(bakefile, sub)
        }

    def _get_default_exclude_patterns(self) -> set[str]:
        root = Path().resolve()
        folders = {
            bakefile.parent.resolve()
            for entry in self.sub_bakebooks
            for bakefile in _find_bakefiles(_as_sub_bakebook(entry).path)
        }
        # a folder that holds the root would exclude the whole repo
        subs = {
            _as_stored(folder, root).relative_to(root)
            for folder in folders
            if root in folder.parents
        }
        # clean lists paths from the root, and an exclude is a gitignore pattern
        return super()._get_default_exclude_patterns() | {
            "/" + re.sub(r"([\\*?\[\]])", r"\\\1", sub.as_posix()) for sub in subs
        }

    def _get_tasks(self, args: list[str]) -> list[CliTask]:
        return [
            CliTask(
                name=name,
                command=[*_bake_args(bakefile), *args],
                env={
                    **spawn_env(bakefile.parent, prepend_venv=True),
                    **sub.env_vars,
                    # bake strips internal variables from every command, so it is set by hand
                    ENV__BAKE_DECLARED_DEPLOY_UNITS: ",".join(
                        _declared_deploy_units(bakefile, sub)
                    ),
                },
                skip=self._env_skip(sub),
            )
            for name, (bakefile, sub) in self._reached_by().items()
        ]

    def _selected_env(self) -> str:
        return os.environ.get(self.env_var_name, "")

    def _env_skip(self, sub: SubBakebook) -> str:
        env = self._selected_env()
        if not env or sub.envs is None or env in sub.envs:
            return ""
        return f"no Env {env}"

    def _no_sub_bakebook_offers_the_env(self, tasks: list[CliTask]) -> typer.Exit:
        reached_by = self._reached_by()
        declared: dict[str, None] = {}
        for task in tasks:
            _, sub = reached_by[task.name]
            declared.update(dict.fromkeys(sub.envs or ()))
        return _fail(
            f"No SubBakebook to run offers Env {self._selected_env()!r}. "
            f"Declared Envs: {', '.join(declared)}"
        )

    def _sub_bakebook_names(self) -> tuple[str, ...]:
        return tuple(task.name for task in self._get_tasks([]))

    def _filter_tasks(
        self, tasks: list[CliTask], include: list[str], exclude: list[str]
    ) -> list[CliTask]:
        names = [task.name for task in tasks]
        not_covered = [name for name in self._reached_by() if name not in names]
        included = {n for pattern in include for n in _filter_names(pattern, names, not_covered)}
        excluded = {n for pattern in exclude for n in _filter_names(pattern, names, not_covered)}
        return [t for t in tasks if (not include or t.name in included) and t.name not in excluded]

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
        name, *command_args = args
        options = _ForeachOptions(
            include=include or [],
            exclude=exclude or [],
            concurrency=concurrency,
            fail_fast=fail_fast,
            verbose=False,
        )
        # the user's arguments replace the defaults whole, so count flags never add up
        self._run_foreach(name, self.foreach_commands[name].args_or_default(command_args), options)

    def _before_foreach(self, name: str, tasks: Sequence[CliTask]) -> None:
        # a hook: foreach itself prepares nothing, and a subclass may
        pass

    def _run_foreach(self, name: str, command_args: list[str], options: _ForeachOptions) -> None:
        # each SubBakebook does its own dry run, so the user sees what it would do
        dry_run = ["-n"] if self.ctx.dry_run else []
        tasks = self._filter_tasks(
            self._command_tasks(
                name, self._get_tasks([*dry_run, *self._sub_bakebook_args(name, command_args)])
            ),
            options.include,
            options.exclude,
        )
        to_start = [task for task in tasks if not task.skip]
        starting = len(to_start)
        if tasks and not starting:
            raise self._no_sub_bakebook_offers_the_env(tasks)
        self._before_foreach(name, to_start)
        budget = self._concurrency(name, options.concurrency) or auto_concurrency()
        at_once = max(1, min(budget, starting))
        # an auto run in a SubBakebook reads its share as its cap, so the runs share one budget
        share = {ENV__BAKE_CONCURRENCY_BUDGET: str(max(1, budget // at_once))}
        # inside a step, that step's row is the result: a second tally reads as a second run
        in_step = current_step() is not None
        with tempfile.TemporaryDirectory(prefix="bake-run-summary-") as folder:
            runs: list[tuple[CliTask, Path]] = []
            for index, task in enumerate(tasks):
                file = Path(folder) / f"{index}.json"
                # the file is passed by hand: bake strips internal variables from every command
                env = {**(task.env or {}), **share, ENV__BAKE_RUN_SUMMARY_FILE: str(file)}
                runs.append((replace(task, env=env), file))
            runner = self._runner(
                [task for task, _ in runs], budget, at_once, options.fail_fast, in_step=in_step
            )
            try:
                runner.run()
            finally:
                exit_codes = {done.task.name: done.result.returncode for done in runner.completed}
                self._roll_up(name, runs, exit_codes, in_step=in_step)

    def _roll_up(
        self,
        name: str,
        runs: list[tuple[CliTask, Path]],
        exit_codes: Mapping[str, int],
        *,
        in_step: bool,
    ) -> None:
        summary = self.ctx.summary
        for task, file in runs:
            # inside a step no tally is added, so an entry names its step in its message
            reported = summary.absorb(file, source=task.name, keep_under=not in_step)
            if reported is None:
                # it printed its own summary, or died first: its row and output show which
                continue
            code = exit_codes.get(task.name, 0)
            if _failed_outside_a_step(code, reported):
                # the tally alone would read as a pass
                summary.error(f"{task.name}: {name} failed (exit {code})", markup=False)
            if reported:
                self._add_steps(name, task.name, reported, in_step=in_step)

    def _add_steps(
        self, name: str, source: str, reported: list[StepsResult], *, in_step: bool
    ) -> None:
        steps = StepsResult(seconds=sum(result.seconds for result in reported))
        for result in reported:
            steps.merge(result)
        if in_step:
            # no tally is added inside a step, so the step's row carries the warning
            if steps.warned:
                mark_step("warned")
            return
        if steps.failed or steps.warned or steps.interrupted:
            message = tally_message(f"{source}: {name}", steps, name_warned=True)
            self.ctx.summary.tally(message, steps.qualified(source))

    def _runner(
        self, tasks: list[CliTask], budget: int, at_once: int, fail_fast: bool, *, in_step: bool
    ) -> CliTaskRunner:
        show_summary = not in_step
        show_output = self.ctx.show_output
        if budget == 1:
            # outside a step output streams whole; inside, a streamed batch folds passing runs
            keep_output = show_output and in_step
            return SequentialCliTaskRunner(
                tasks,
                fail_fast=fail_fast,
                show_summary=show_summary,
                stream=not keep_output,
                show_success_output=True if keep_output else None,
            )
        return ParallelCliTaskRunner(
            tasks,
            max_workers=at_once,
            fail_fast=fail_fast,
            show_summary=show_summary,
            show_success_output=show_output,
        )

    def _foreach_options(
        self,
        ctx: typer.Context,
        include: Annotated[
            list[str] | None,
            typer.Option(
                "--include",
                help="Run only SubBakebooks whose path matches this glob, "
                "or the one with this folder name",
            ),
        ] = None,
        exclude: Annotated[
            list[str] | None,
            typer.Option(
                "--exclude",
                help="Skip SubBakebooks whose path matches this glob, "
                "or the one with this folder name",
            ),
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
        # the foreach command reads them: click shares meta with every child context
        ctx.meta[_FOREACH_OPTIONS] = _ForeachOptions(
            include=include or [],
            exclude=exclude or [],
            concurrency=concurrency,
            fail_fast=fail_fast,
            verbose=verbose,
        )
