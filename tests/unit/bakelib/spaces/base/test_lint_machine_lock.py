import importlib
import io
import os
import threading
import time
from collections.abc import Callable, Generator
from pathlib import Path

import pytest
import typer
from filelock import FileLock, Timeout

from bake import Context, console
from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.utils.settings import bake_settings
from bakelib import BaseSpace, LintStep, LintSteps
from bakelib.spaces.base import machine_lock as machine_lock_module
from bakelib.spaces.base.machine_lock import machine_lock
from bakelib.spaces.base.steps import Steps

step_module = importlib.import_module("bake.ui.run.step")


@pytest.fixture
def real_ctx(tmp_path: Path) -> Context:
    return context(chdir=tmp_path, dry_run=False)


class _NoLive:
    def __init__(self, _frame: object) -> None: ...

    def start(self) -> None: ...

    def stop(self) -> None: ...


@pytest.fixture
def terminal(monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]) -> io.StringIO:
    # an interactive terminal, where a step collapses; capfd swallows the commands' own output
    _ = capfd
    buf = io.StringIO()
    tty = console.Console(
        file=buf, force_terminal=True, color_system="standard", width=100, legacy_windows=False
    )
    monkeypatch.setattr(console, "err", tty)
    monkeypatch.setattr(console.err, "is_interactive", True)
    monkeypatch.setattr(step_module, "_make_live", _NoLive)
    monkeypatch.setattr(bake_settings, "github_actions", False)
    return buf


def _is_held(name: str) -> bool:
    lock = FileLock(
        machine_lock_module.machine_locks_dir() / f"{name}.lock",
        preserve_lock_file=True,
        fallback_to_soft=False,
    )
    try:
        lock.acquire(timeout=0)
    except Timeout:
        return True
    lock.release()
    return False


def _lock_space(held: dict[str, bool]) -> BaseSpace:
    def record(name: str) -> Callable[[], None]:
        def run() -> None:
            held[name] = _is_held("brew")

        return run

    class LockSpace(BaseSpace):
        def _get_lint_steps(self) -> LintSteps:
            return Steps(
                {
                    "brew": LintStep(record("brew"), tier="fast", machine_lock="brew"),
                    "plain": LintStep(record("plain"), tier="fast"),
                    "rustup": LintStep(record("rustup"), tier="fast", machine_lock="rustup"),
                }
            )

    return LockSpace()


@pytest.fixture
def held_elsewhere() -> Generator[threading.Event]:
    # stands in for a second bake process: any other holder of the OS lock blocks the same way
    release, taken = threading.Event(), threading.Event()

    def hold() -> None:
        with machine_lock("brew", command="bake update", folder=Path("/repos/zerv")):
            taken.set()
            release.wait(timeout=30)

    thread = threading.Thread(target=hold)
    thread.start()
    assert taken.wait(timeout=10)
    yield release
    release.set()
    thread.join(timeout=10)


def test_a_step_holds_its_machine_lock_only_while_it_runs(real_ctx: Context) -> None:
    held: dict[str, bool] = {}

    with real_ctx:
        _lock_space(held).lint()

    assert held == {"brew": True, "plain": False, "rustup": False}
    assert not _is_held("brew")


def test_a_failed_step_releases_its_machine_lock(real_ctx: Context) -> None:
    class FailingLockSpace(BaseSpace):
        def _get_lint_steps(self) -> LintSteps:
            return Steps(
                {"brew": LintStep(lambda: 1 / 0, tier="fast", machine_lock="brew")},
            )

    with real_ctx, pytest.raises(typer.Exit):
        FailingLockSpace().lint()

    assert not _is_held("brew")


def test_a_step_waits_for_its_machine_lock_and_names_the_holder(
    real_ctx: Context,
    capsys: pytest.CaptureFixture,
    held_elsewhere: threading.Event,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # a log: on a terminal the waiting line is in the step's window and goes with a pass
    monkeypatch.setattr(console.err, "is_interactive", False)
    held: dict[str, bool] = {}
    threading.Timer(0.3, held_elsewhere.set).start()
    t0 = time.monotonic()

    with real_ctx:
        _lock_space(held).lint()

    assert time.monotonic() - t0 >= 0.3
    err = strip_ansi(capsys.readouterr().err)
    assert (
        f'waiting for machine lock "brew": held by pid {os.getpid()} (bake update in /repos/zerv)'
    ) in err
    assert held["brew"] is True
    assert f"{MARKS.ok} brew" in err


def test_a_dry_run_takes_no_machine_lock(tmp_path: Path, held_elsewhere: threading.Event) -> None:
    _ = held_elsewhere
    held: dict[str, bool] = {}

    with context(chdir=tmp_path, dry_run=True):
        _lock_space(held).lint()

    assert held["brew"] is True


class PromptSpace(BaseSpace):
    def _get_lint_steps(self) -> LintSteps:
        return Steps(
            {
                "quiet": LintStep(lambda: self.ctx.run("echo fine"), tier="fast"),
                "prompts": LintStep(
                    lambda: self.ctx.run("echo asked", interactive=True),
                    tier="fast",
                    interactive=True,
                ),
            }
        )


def test_an_interactive_step_is_an_open_block_on_a_terminal_while_the_others_fold(
    real_ctx: Context, terminal: io.StringIO
) -> None:
    with real_ctx:
        PromptSpace().lint()

    lines = strip_ansi(terminal.getvalue()).splitlines()
    assert lines[0].rsplit("  ", 1)[0] == f"{MARKS.ok} quiet  "
    assert lines[1:3] == ["● prompts", f"{MARKS.cmd} echo asked"]
    assert f"{MARKS.cmd} echo fine" not in lines


def test_an_interactive_step_runs_with_no_terminal(
    real_ctx: Context, capfd: pytest.CaptureFixture[str]
) -> None:
    with real_ctx:
        PromptSpace().lint()

    out, err = capfd.readouterr()
    assert "asked" in out
    assert f"{MARKS.ok} prompts" in strip_ansi(err)
