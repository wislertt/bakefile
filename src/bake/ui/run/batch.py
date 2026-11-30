import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from pathlib import Path

import typer
from rich.console import Console, ConsoleOptions, RenderResult
from rich.live import Live

from bake.ui import console
from bake.ui.look import print_lines, to_plain
from bake.ui.run.display import BatchDisplay, Entry, EntryEnded, EntryStarted, EntryWrote, Event
from bake.ui.run.main import (
    CmdType,
    StrOrNoneCompletedProcess,
    _format_cmd_str,
    _kill_process_tree,
    run,
    run_lines,
    run_relayed,
)


@dataclass(frozen=True, slots=True)
class CliTask:
    name: str
    command: CmdType
    cwd: Path | str | None = None
    env: dict[str, str] | None = None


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
    show_fail_output: bool = True
    show_success_output: bool = False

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
        return BatchDisplay(self._entries())

    def _captured_display(self) -> BatchDisplay:
        return BatchDisplay(
            self._entries(),
            show_success_output=self.show_success_output,
            show_fail_output=self.show_fail_output,
        )

    def _run_captured(self, workers: int) -> None:
        if not self.tasks:
            return
        stop = threading.Event()
        interrupted = threading.Event()
        # state_lock guards the display; print_lock keeps an entry's lines together in the log
        state_lock = threading.Lock()
        print_lock = threading.Lock()
        procs: set[subprocess.Popen[bytes]] = set()
        done: list[tuple[int, CompletedCliTask]] = []

        def emit(event: Event) -> None:
            with print_lock:
                if interrupted.is_set():
                    return
                with state_lock:
                    lines = self._display.apply(event)
                print_lines(console.err, lines)

        def started(proc: subprocess.Popen[bytes]) -> None:
            with state_lock:
                procs.add(proc)
                if not interrupted.is_set():
                    return
            _kill_process_tree(proc)

        def _run(index: int, task: CliTask) -> None:
            if stop.is_set():
                return
            emit(EntryStarted(index, self._now()))
            lines: list[str] = []

            def on_line(line: str) -> None:
                lines.append(line)
                emit(EntryWrote(index, line))

            code = run_lines(
                task.command, on_line=on_line, on_start=started, cwd=task.cwd, env=task.env
            )
            if interrupted.is_set():
                return
            # set before the end event, so this worker cannot pick up the next task first
            if self.fail_fast and code:
                stop.set()
            result = subprocess.CompletedProcess(task.command, code, "\n".join(lines), None)
            with state_lock:
                done.append((index, CompletedCliTask(task=task, result=result)))
            emit(EntryEnded(index, code, self._now()))

        executor = ThreadPoolExecutor(max_workers=workers)
        running: list[subprocess.Popen[bytes]] = []
        try:
            with self._live(state_lock):
                try:
                    for future in [executor.submit(_run, *item) for item in enumerate(self.tasks)]:
                        future.result()
                except KeyboardInterrupt:
                    # silence the workers before the live area is erased
                    stop.set()
                    with print_lock, state_lock:
                        interrupted.set()
                        running = list(procs)
                    raise
        except KeyboardInterrupt:
            executor.shutdown(wait=False, cancel_futures=True)
            _kill_all(running)
            raise
        finally:
            self.completed = [item for _, item in sorted(done, key=lambda d: d[0])]
        executor.shutdown()

    def _live(self, lock: threading.Lock) -> AbstractContextManager[object]:
        if not console.err.is_interactive:
            return nullcontext()
        return self._make_live(lock)

    def _make_live(self, lock: threading.Lock) -> Live:
        return Live(
            _LiveFrame(self._display, lock, self._now),
            console=console.err,
            refresh_per_second=12.5,
            transient=True,
            redirect_stdout=False,
            redirect_stderr=False,
        )

    def _entries(self) -> list[Entry]:
        return [Entry(t.name, _format_cmd_str(t.command)) for t in self.tasks]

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
        return self._captured_display()

    def _run_tasks(self) -> None:
        self._run_captured(min(self.max_workers or (os.cpu_count() or 4), len(self.tasks)))


def _kill_all(procs: list[subprocess.Popen[bytes]]) -> None:
    killers = [threading.Thread(target=_kill_process_tree, args=(proc,)) for proc in procs]
    for killer in killers:
        killer.start()
    for killer in killers:
        killer.join()


class _LiveFrame:
    def __init__(
        self, display: BatchDisplay, lock: threading.Lock, now: Callable[[], float]
    ) -> None:
        self._display = display
        self._lock = lock
        self._now = now

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        with self._lock:
            lines = self._display.frame(options.max_width, console.size.height, self._now())
        yield from (to_plain(line) for line in lines) if console.no_color else lines


class SequentialCliTaskRunner(CliTaskRunner):
    def __init__(
        self,
        tasks: list[CliTask],
        *,
        dry_run: bool = False,
        stream: bool = True,
        show_fail_output: bool | None = None,
        show_success_output: bool | None = None,
        show_summary: bool = True,
        fail_fast: bool = False,
    ) -> None:
        if stream and (show_fail_output is not None or show_success_output is not None):
            raise ValueError(
                "show_fail_output and show_success_output need stream=False: "
                "a streamed entry's output goes to the terminal and is not kept"
            )
        self.stream = stream
        self.show_fail_output = True if show_fail_output is None else show_fail_output
        self.show_success_output = bool(show_success_output)
        super().__init__(tasks, dry_run=dry_run, show_summary=show_summary, fail_fast=fail_fast)

    def _make_display(self) -> BatchDisplay:
        if not self.stream:
            return self._captured_display()
        # with the spinner, the start line waits for the entry's first output
        return BatchDisplay(self._entries(), show_start=not _can_spin())

    def _run_tasks(self) -> None:
        if not self.stream:
            self._run_captured(1)
            return
        spin = _can_spin()
        for index, task in enumerate(self.tasks):
            print_lines(console.err, self._display.apply(EntryStarted(index, self._now())))
            code = self._run_spinning(index, task) if spin else self._run_inherited(task)
            result = subprocess.CompletedProcess(task.command, code, None, None)
            self.completed.append(CompletedCliTask(task=task, result=result))
            print_lines(console.err, self._display.apply(EntryEnded(index, code, self._now())))
            if self.fail_fast and code:
                break

    def _run_inherited(self, task: CliTask) -> int:
        # output streams straight to the terminal, so the display never sees it
        return run(
            task.command,
            cwd=task.cwd,
            env=task.env,
            stream=True,
            capture_output=False,
            check=False,
            echo=False,
        ).returncode

    def _run_spinning(self, index: int, task: CliTask) -> int:
        live = self._make_live(threading.Lock())

        def output_began() -> None:
            # the spinner goes before the first raw byte is written
            live.stop()
            print_lines(console.err, self._display.output_began(index))

        # a quiet entry never stops the spinner early, so it ends as one result line
        with live:
            return run_relayed(
                task.command, on_first_output=output_began, cwd=task.cwd, env=task.env
            )


def _can_spin() -> bool:
    # the relay runs on a pty, which Windows lacks; a redirected stdout must stay off a terminal
    return sys.platform != "win32" and console.err.is_interactive and sys.stdout.isatty()
