import glob
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Annotated

import typer
from pydantic import Field

from bake import (
    Bakebook,
    CliTask,
    ParallelCliTaskRunner,
    SequentialCliTaskRunner,
    command,
    console,
    spawn_env,
)
from bake.utils.constants import DEFAULT_FILE_NAME


@dataclass(frozen=True)
class MetaChild:
    path: str
    env: dict[str, str] = field(default_factory=dict)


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


def _child_name(bakefile: Path) -> str:
    if bakefile.name == DEFAULT_FILE_NAME:
        return bakefile.parent.as_posix()
    return bakefile.as_posix()


def _bake_args(bakefile: Path) -> list[str]:
    args = ["bake", "-C", bakefile.parent.as_posix()]
    if bakefile.name != DEFAULT_FILE_NAME:
        args += ["-f", bakefile.name]
    return args


def _fail(message: str) -> typer.Exit:
    console.error(message)
    return typer.Exit(1)


class MetaBakebook(Bakebook):
    meta_children: Annotated[list[str | MetaChild], Field(default_factory=list)]
    meta_jobs: int | None = None

    def _get_tasks(self, args: list[str]) -> list[CliTask]:
        tasks: dict[str, CliTask] = {}
        for entry in self.meta_children:
            child = entry if isinstance(entry, MetaChild) else MetaChild(entry)
            bakefiles = _find_bakefiles(child.path)
            if not bakefiles:
                raise _fail(f"MetaBakebook child {child.path!r} matches no bakefile.py")
            for bakefile in bakefiles:
                name = _child_name(bakefile)
                tasks.setdefault(
                    name,
                    CliTask(
                        name=name,
                        command=[*_bake_args(bakefile), *args],
                        env={**spawn_env(), **child.env},
                    ),
                )
        return list(tasks.values())

    def _filter_tasks(
        self, tasks: list[CliTask], include: list[str], exclude: list[str]
    ) -> list[CliTask]:
        for pattern in [*include, *exclude]:
            if not any(fnmatchcase(task.name, pattern) for task in tasks):
                raise _fail(f"Filter {pattern!r} matches no child")
        if include:
            tasks = [t for t in tasks if any(fnmatchcase(t.name, p) for p in include)]
        return [t for t in tasks if not any(fnmatchcase(t.name, p) for p in exclude)]

    @command(
        help="Run a bake command in each child bakefile.py, each in its own bake process",
        context_settings={"allow_interspersed_args": False},
    )
    def foreach(
        self,
        args: Annotated[
            list[str],
            typer.Argument(
                metavar="COMMAND [ARGS]...",
                help="Command and arguments passed to each child; loop flags go before it",
            ),
        ],
        include: Annotated[
            list[str] | None,
            typer.Option("--include", help="Run only children whose path matches this glob"),
        ] = None,
        exclude: Annotated[
            list[str] | None,
            typer.Option("--exclude", help="Skip children whose path matches this glob"),
        ] = None,
        jobs: Annotated[
            int | None,
            typer.Option("--jobs", "-j", min=1, help="Children run at once (1 runs them in order)"),
        ] = None,
        keep_going: Annotated[
            bool,
            typer.Option("--keep-going", help="Start the remaining children after a failure"),
        ] = False,
    ) -> None:
        tasks = self._filter_tasks(self._get_tasks(args), include or [], exclude or [])
        jobs = jobs if jobs is not None else self.meta_jobs
        if jobs == 1:
            runner = SequentialCliTaskRunner(
                tasks, dry_run=self.ctx.dry_run, show_count=True, fail_fast=not keep_going
            )
        else:
            runner = ParallelCliTaskRunner(
                tasks,
                dry_run=self.ctx.dry_run,
                max_workers=jobs,
                show_count=True,
                fail_fast=not keep_going,
            )
        runner.run()
