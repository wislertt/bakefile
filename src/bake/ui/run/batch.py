import os
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import typer

from bake.ui import console
from bake.ui.look import print_lines
from bake.ui.run.display import BatchDisplay, Entry, EntryEnded, EntryStarted, EntryWrote, Event
from bake.ui.run.main import (
    CmdType,
    StrOrNoneCompletedProcess,
    _format_cmd_str,
    run,
    run_lines,
)


@dataclass(frozen=True, slots=True)
class CliTask:
    name: str
    command: CmdType
    cwd: Path | str | None = None
    env: dict[str, str] | None = None
    echo: bool = True


@dataclass(frozen=True, slots=True)
class CompletedCliTask:
    task: CliTask
    result: StrOrNoneCompletedProcess


def spawn_env(cwd: Path | str | None = None, prepend_venv: bool = False) -> dict[str, str]:
    """Build a spawn-safe env dict for a child :class:`CliTask`.

    Clears ``VIRTUAL_ENV`` so a parent PEP723 script env does not leak
    into a spawned child ``bake`` process (which would load the wrong
    bakebook). When ``prepend_venv`` is set, prepends the child's
    ``.venv/bin`` to ``PATH`` so the child's subprocesses resolve the
    child's tools first.

    Parameters
    ----------
    cwd
        Child project directory. Used to locate ``.venv/bin``; only
        required when ``prepend_venv`` is set. Defaults to the current
        working directory.
    prepend_venv
        Prepend ``<cwd>/.venv/bin`` to ``PATH``. Default ``False``.
    """
    env: dict[str, str] = {"VIRTUAL_ENV": ""}
    if prepend_venv:
        base = os.getcwd() if cwd is None else os.path.abspath(cwd)
        venv_bin = os.path.join(base, ".venv", "bin")
        env["PATH"] = f"{venv_bin}:{os.environ['PATH']}"
    return env


class CliTaskRunner:
    def __init__(
        self,
        tasks: list[CliTask],
        *,
        dry_run: bool = False,
        show_summary: bool = True,
        fail_fast: bool = False,
    ) -> None:
        self.tasks = tasks
        self.dry_run = dry_run
        self.fail_fast = fail_fast
        self.show_summary = show_summary
        self.completed: list[CompletedCliTask] = []
        self._display = self._make_display()
        self._t0 = 0.0

    def run(self) -> None:
        self.completed = []
        self._display = self._make_display()
        if self.dry_run:
            print_lines(console.err, self._display.dry_run())
            return
        self._t0 = time.monotonic()
        self._run_tasks()
        if self.show_summary:
            print_lines(console.err, self._display.summary(self._now()))
        if any(item.result.returncode for item in self.completed):
            raise typer.Exit(1)

    def _run_tasks(self) -> None:
        raise NotImplementedError

    def _make_display(self) -> BatchDisplay:
        return BatchDisplay([Entry(t.name, _format_cmd_str(t.command)) for t in self.tasks])

    def _now(self) -> float:
        return time.monotonic() - self._t0


class ParallelCliTaskRunner(CliTaskRunner):
    def __init__(
        self,
        tasks: list[CliTask],
        *,
        dry_run: bool = False,
        max_workers: int | None = None,
        show_fail_output: bool = True,
        show_success_output: bool = False,
        show_summary: bool = True,
        fail_fast: bool = False,
    ) -> None:
        self.max_workers = max_workers
        self.show_fail_output = show_fail_output
        self.show_success_output = show_success_output
        super().__init__(tasks, dry_run=dry_run, show_summary=show_summary, fail_fast=fail_fast)

    def _make_display(self) -> BatchDisplay:
        return BatchDisplay(
            [Entry(t.name, _format_cmd_str(t.command)) for t in self.tasks],
            show_success_output=self.show_success_output,
            show_fail_output=self.show_fail_output,
        )

    def _run_tasks(self) -> None:
        if not self.tasks:
            return
        workers = min(self.max_workers or (os.cpu_count() or 4), len(self.tasks))
        stop = threading.Event()
        lock = threading.Lock()

        def emit(event: Event) -> None:
            with lock:
                print_lines(console.err, self._display.apply(event))

        def _run(task: CliTask) -> None:
            if stop.is_set():
                return
            emit(EntryStarted(task.name, self._now()))
            lines: list[str] = []

            def on_line(line: str) -> None:
                lines.append(line)
                emit(EntryWrote(task.name, line))

            code = run_lines(task.command, on_line=on_line, cwd=task.cwd, env=task.env)
            # set before the end event, so this worker cannot pick up the next task first
            if self.fail_fast and code:
                stop.set()
            result = subprocess.CompletedProcess(task.command, code, "\n".join(lines), None)
            with lock:
                self.completed.append(CompletedCliTask(task=task, result=result))
            emit(EntryEnded(task.name, code, self._now()))

        with ThreadPoolExecutor(max_workers=workers) as executor:
            for future in [executor.submit(_run, task) for task in self.tasks]:
                future.result()
        pos = {id(t): i for i, t in enumerate(self.tasks)}
        self.completed.sort(key=lambda i: pos[id(i.task)])


class SequentialCliTaskRunner(CliTaskRunner):
    # Keeps its start and status lines until ticket 04 gives it the new look.
    def _run_tasks(self) -> None:
        for i, task in enumerate(self.tasks):
            if i:
                console.err.print()
            console.start(f"Running {task.name}")
            self._display.apply(EntryStarted(task.name, self._now()))
            result = run(
                task.command,
                cwd=task.cwd,
                env=task.env,
                stream=True,
                capture_output=False,
                check=False,
                echo=task.echo,
            )
            self._display.apply(EntryEnded(task.name, result.returncode, self._now()))
            self.completed.append(CompletedCliTask(task=task, result=result))
            if result.returncode:
                console.error(f"{task.name} failed (exit {result.returncode})")
            else:
                console.success(task.name)
            if self.fail_fast and result.returncode:
                break
