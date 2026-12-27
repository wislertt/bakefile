import contextlib
import os
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

import typer
from rich.live import Live
from rich.text import Text

from bake.ui import console
from bake.ui.look import print_lines, result_line, to_ansi
from bake.ui.run.display import (
    BatchDisplay,
    Entry,
    EntryEnded,
    EntryStarted,
    EntryWrote,
    Event,
    LiveFrame,
)
from bake.ui.run.main import (
    COLLAPSE_LINES,
    CmdType,
    StrOrNoneCompletedProcess,
    SubprocessEnv,
    _can_spin,
    _format_cmd_str,
    _kill_all,
    _kill_process_tree,
    _make_live,
    _sigint_guard,
    run,
    run_lines,
    run_relayed,
    wait_interruptibly,
)
from bake.ui.run.step import ROW_INDENT, StepWindow, Window, current_step, step_depth, widen_step
from bake.ui.run.step_batch import StepBatch
from bake.utils._sigterm import InterruptOnce
from bake.utils.settings import bake_settings


@dataclass(frozen=True, slots=True)
class CliTask:
    name: str
    command: CmdType
    cwd: Path | str | None = None
    env: SubprocessEnv | None = None
    skip: str = ""


@dataclass(frozen=True, slots=True)
class CompletedCliTask:
    task: CliTask
    result: StrOrNoneCompletedProcess


def spawn_env(cwd: Path | str | None = None, prepend_venv: bool = False) -> dict[str, str | None]:
    """Build a spawn-safe env dict for a child :class:`CliTask`.

    Removes ``VIRTUAL_ENV`` (a ``None`` value) so a parent PEP723 script
    env does not leak into a spawned child ``bake`` process (which would
    load the wrong bakebook). When ``prepend_venv`` is set, prepends the child's
    ``.venv/bin`` (``.venv\\Scripts`` on Windows) to ``PATH`` so the
    child's subprocesses resolve the child's tools first.

    Parameters
    ----------
    cwd
        Child project directory. Used to locate the venv scripts dir;
        only required when ``prepend_venv`` is set. Defaults to the
        current working directory.
    prepend_venv
        Prepend ``<cwd>/.venv/bin`` (``<cwd>\\.venv\\Scripts`` on
        Windows) to ``PATH``. Default ``False``.
    """
    # an empty VIRTUAL_ENV is a venv at the cwd to maturin, so the child gets none
    env: dict[str, str | None] = {"VIRTUAL_ENV": None}
    if prepend_venv:
        base = os.getcwd() if cwd is None else os.path.abspath(cwd)
        scripts = "Scripts" if sys.platform == "win32" else "bin"
        venv_bin = os.path.join(base, ".venv", scripts)
        env["PATH"] = f"{venv_bin}{os.pathsep}{os.environ['PATH']}"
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
        self.tasks = [task for task in tasks if not task.skip]
        self.skipped = [task for task in tasks if task.skip]
        self._skip_places = _skips_with_started_count(tasks)
        self._unprinted_skips: list[tuple[int, CliTask]] = []
        self.dry_run = dry_run
        self.fail_fast = fail_fast
        self.show_summary = show_summary
        self.completed: list[CompletedCliTask] = []
        outer = current_step()
        # inside a step the rows sit under it, and line up with its row where they can
        self._indent = ROW_INDENT * step_depth()
        step_width = max(0, outer.name_width - self._indent) if outer is not None else 0
        self._name_width = max([step_width, *(len(task.name) for task in self.skipped)])
        # a step's live row holds the rows, so the step's row stays above them
        window = outer.window if outer is not None else None
        self._window = window if isinstance(window, StepWindow) else None
        # a step that prints whole when it ends, as a parallel one off a terminal, holds the rows
        self._record = window if window is not None and not window.live else None
        # a step outside opened the group already
        self._group = outer is None and bake_settings.github_actions_workflow_commands()
        self._display = self._make_display()
        self._t0 = 0.0

    def run(self) -> None:
        self.completed = []
        self._display = self._make_display()
        if current_step() is not None:
            names = [task.name for task in [*self.tasks, *self.skipped]]
            widen_step(self._indent + max(map(len, names), default=0))
        self._unprinted_skips = list(self._skip_places)
        if self.dry_run:
            lines: list[Text] = []
            for index, line in enumerate(self._display.dry_run()):
                lines += [*self._skip_rows_before(index), line]
            self._print([*lines, *self._skip_rows_before(len(self.tasks))])
            return
        self._t0 = time.monotonic()
        self._run_tasks()
        self._print(self._skip_rows_before(len(self.tasks)))
        if self.show_summary:
            self._print(self._display.summary(self._now(), skipped=len(self.skipped)))
        if any(item.result.returncode for item in self.completed):
            raise typer.Exit(1)

    def _run_tasks(self) -> None:
        raise NotImplementedError

    def _skip_rows_before(self, started_index: int) -> list[Text]:
        due = [task for at, task in self._unprinted_skips if at <= started_index]
        self._unprinted_skips = [
            (at, task) for at, task in self._unprinted_skips if at > started_index
        ]
        return [
            result_line(
                task.name,
                0,
                0.0,
                name_width=self._name_width,
                status="skipped",
                note=f"skipped ({task.skip})",
                indent=self._indent,
            )
            for task in due
        ]

    def _print(self, lines: list[Text]) -> None:
        if self._window is not None:
            self._window.keep(lines)
        elif self._record is not None:
            for line in lines:
                self._record.wrote(to_ansi(line))
        else:
            print_lines(console.err, lines)

    def _make_display(self) -> BatchDisplay:
        return self._new_display()

    def _new_display(self, **options: Any) -> BatchDisplay:
        return BatchDisplay(
            self._entries(), name_width=self._name_width, indent=self._indent, **options
        )

    def _captured_display(self, **options: Any) -> BatchDisplay:
        return self._new_display(
            show_success_output=self.show_success_output,
            show_fail_output=self.show_fail_output,
            group=self._group,
            **options,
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
        # read here: the executor's threads have no current step
        outer = _outer_window()

        def is_interrupted() -> bool:
            return interrupted.is_set() or outer.interrupted

        def emit(event: Event) -> None:
            with print_lock:
                if is_interrupted():
                    return
                with state_lock:
                    lines = self._display.apply(event)
                self._print(lines)

        def started(proc: subprocess.Popen[bytes]) -> None:
            with state_lock:
                procs.add(proc)
                ended = interrupted.is_set()
            _register_or_kill(proc, outer, ended=ended)

        def _run(index: int, task: CliTask) -> None:
            if stop.is_set() or is_interrupted():
                return
            self._print_skip_rows(index, print_lock, is_interrupted)
            emit(EntryStarted(index, self._now()))
            lines: list[str] = []

            def on_line(line: str) -> None:
                lines.append(line)
                emit(EntryWrote(index, line))

            code = run_lines(
                task.command, on_line=on_line, on_start=started, cwd=task.cwd, env=task.env
            )
            if is_interrupted():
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
        with _sigint_guard() as once:
            try:
                with self._live(state_lock):
                    try:
                        once.release()
                        futures = [executor.submit(_run, *item) for item in enumerate(self.tasks)]
                        _wait_for_all(futures, is_interrupted, once)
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

    def _print_skip_rows(
        self, started_index: int, print_lock: threading.Lock, is_interrupted: Callable[[], bool]
    ) -> None:
        with print_lock:
            if not is_interrupted():
                self._print(self._skip_rows_before(started_index))

    def _live(self, lock: threading.Lock) -> AbstractContextManager[object]:
        if self._window is not None:
            return self._window.nest(self._display, lock, self._now)
        if not console.err.is_interactive:
            return nullcontext()
        return self._make_live(lock)

    def _make_live(self, lock: threading.Lock) -> Live:
        return _make_live(LiveFrame(self._display, lock, self._now))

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

    def _run_tasks(self) -> None:
        # a skipped task ends before any task starts, so its row prints first
        self._print(self._skip_rows_before(len(self.tasks)))
        if not self.tasks:
            return
        batch = StepBatch(
            [task.name for task in self.tasks],
            collapse=not self.show_success_output,
            name_width=self._name_width,
            show_fail_output=self.show_fail_output,
        )
        self._display = batch.display
        stop = threading.Event()
        lock = threading.Lock()
        done: list[tuple[int, CompletedCliTask]] = []

        def work(index: int, task: CliTask) -> None:
            if stop.is_set():
                return
            with contextlib.suppress(typer.Exit), batch.step(task.name, index=index):
                row = current_step()
                assert row is not None and row.window is not None
                code, output = self._run_in_row(task, row.window)
                if batch.interrupted:
                    raise KeyboardInterrupt
                # set before the row ends, so this worker cannot pick up the next task first
                if self.fail_fast and code:
                    stop.set()
                result = subprocess.CompletedProcess(task.command, code, output, None)
                with lock:
                    done.append((index, CompletedCliTask(task=task, result=result)))
                if code:
                    raise typer.Exit(code)

        futures: list[Future[None]] = [Future() for _ in self.tasks]
        try:
            with _sigint_guard() as once:
                try:
                    with batch:
                        try:
                            once.release()
                            _start_workers(self._worker_count(), work, self.tasks, futures)
                            for future in futures:
                                wait_interruptibly(future.result, once)
                        except BaseException:
                            # a signal must not cut short the kill as the batch ends
                            once.hold()
                            stop.set()
                            raise
                except BaseException:
                    # the worker of a command still starting kills it, and no signal cuts that short
                    batch.wait_for_workers([future for future in futures if not future.cancel()])
                    raise
        finally:
            self.completed = [item for _, item in sorted(done, key=lambda d: d[0])]

    def _worker_count(self) -> int:
        return min(self.max_workers or (os.cpu_count() or 4), len(self.tasks))

    @staticmethod
    def _run_in_row(task: CliTask, window: Window) -> tuple[int, str]:
        lines: list[str] = []

        def on_line(line: str) -> None:
            lines.append(line)
            window.wrote(line)

        code = run_lines(
            task.command,
            on_line=on_line,
            on_start=window.process_started,
            cwd=task.cwd,
            env=task.env,
        )
        return code, "\n".join(lines)


class SequentialCliTaskRunner(CliTaskRunner):
    def __init__(
        self,
        tasks: list[CliTask],
        *,
        dry_run: bool = False,
        stream: bool = True,
        collapse: bool = False,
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
        if collapse and not stream:
            raise ValueError("collapse needs stream=True: it shows streamed output while it runs")
        self.stream = stream
        self.collapse = collapse
        self.show_fail_output = True if show_fail_output is None else show_fail_output
        self.show_success_output = bool(show_success_output)
        super().__init__(tasks, dry_run=dry_run, show_summary=show_summary, fail_fast=fail_fast)

    def _make_display(self) -> BatchDisplay:
        if not self.stream:
            return self._captured_display()
        if self._collapses():
            return self._new_display(window=COLLAPSE_LINES)
        # with the spinner, the start line waits for the entry's first output
        return self._new_display(show_start=not _can_spin())

    def _run_tasks(self) -> None:
        if not self.stream or self._collapses():
            self._run_captured(1)
            return
        spin = _can_spin()
        for index, task in enumerate(self.tasks):
            self._print(self._skip_rows_before(index))
            print_lines(console.err, self._display.apply(EntryStarted(index, self._now())))
            code = self._run_spinning(index, task) if spin else self._run_inherited(task)
            result = subprocess.CompletedProcess(task.command, code, None, None)
            self.completed.append(CompletedCliTask(task=task, result=result))
            print_lines(console.err, self._display.apply(EntryEnded(index, code, self._now())))
            if self.fail_fast and code:
                break

    def _collapses(self) -> bool:
        # the window needs a live area; elsewhere a collapsed batch streams like the default
        # inside a step's live row, raw output would break the row, so the batch collapses there
        return self._window is not None or (self.collapse and console.err.is_interactive)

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


def _outer_window() -> Window:
    step = current_step()
    if step is None or step.window is None:
        return Window(None, 0, threading.Lock())
    return step.window


def _register_or_kill(proc: subprocess.Popen[bytes], outer: Window, *, ended: bool) -> None:
    if ended:
        _kill_process_tree(proc)
    else:
        outer.process_started(proc)


def _wait_for_all(
    futures: list[Future[None]], is_interrupted: Callable[[], bool], once: InterruptOnce
) -> None:
    def check_interrupt() -> None:
        if is_interrupted():
            raise KeyboardInterrupt

    def wait_for(future: Future[None], timeout: float) -> None:
        check_interrupt()
        future.result(timeout)

    for future in futures:
        wait_interruptibly(partial(wait_for, future), once)
    # the last entry may end because the outer step was interrupted
    check_interrupt()


def _start_workers(
    count: int,
    work: Callable[[int, CliTask], None],
    tasks: list[CliTask],
    futures: list[Future[None]],
) -> None:
    pending = deque(enumerate(zip(tasks, futures, strict=True)))

    def run_pending() -> None:
        while True:
            try:
                index, (task, future) = pending.popleft()
            except IndexError:
                return
            if not future.set_running_or_notify_cancel():
                continue
            try:
                work(index, task)
            except BaseException as exc:  # NOSONAR the caller raises it from the future
                future.set_exception(exc)
            else:
                future.set_result(None)

    for _ in range(count):
        # daemon, since Python joins an executor's threads at exit without a limit
        threading.Thread(target=run_pending, daemon=True).start()


def _skips_with_started_count(tasks: list[CliTask]) -> list[tuple[int, CliTask]]:
    started = 0
    skips: list[tuple[int, CliTask]] = []
    for task in tasks:
        if task.skip:
            skips.append((started, task))
        else:
            started += 1
    return skips
