import contextlib
import os
import signal
import sys
import threading
from functools import partial

import typer

from bake import Bakebook, command
from bake.ui import console
from bake.ui.summary import StepsResult
from bake.utils.settings import INTERNAL_ENV_PREFIX


def fill(pipe: int) -> None:
    os.set_blocking(pipe, False)
    with contextlib.suppress(BlockingIOError):
        while True:
            os.write(pipe, b"x")
    os.set_blocking(pipe, True)


class RunSummaryBakebook(Bakebook):
    @command()
    def notes(self) -> None:
        self.ctx.summary.warning("2 packages held back")
        self.ctx.summary.success("published")
        self.ctx.summary.info("docs at dist/")
        self.ctx.summary.error("lint  6 passed, 1 failed\n  ruff-check (exit 1)")
        console.echo("notes body", stderr=True)

    @command()
    def quiet(self) -> None:
        console.echo("quiet body", stderr=True)

    @command()
    def outer(self) -> None:
        self.ctx.summary.info("outer entry")
        self.quiet()
        self.inner()

    @command()
    def inner(self) -> None:
        self.ctx.summary.success("inner entry")
        console.echo("inner body")

    @command()
    def fail(self) -> None:
        self.ctx.summary.error("fail entry")
        raise typer.Exit(3)

    @command()
    def interrupt(self) -> None:
        self.ctx.summary.info("interrupt entry")
        raise KeyboardInterrupt

    @command()
    def interrupt_caught(self) -> None:
        with contextlib.suppress(KeyboardInterrupt):
            self.interrupt()

    @command()
    def terminate(self) -> None:
        self.ctx.summary.info("terminate entry")
        signal.raise_signal(signal.SIGTERM)

    @command()
    def stop_in_thread(self, name: str) -> None:
        # sent by the command itself, so the thread is in run()
        command = f"kill -{name} $PPID; exec sleep 60"
        thread = threading.Thread(target=partial(self.ctx.run, command, echo=False))
        thread.start()
        thread.join()

    @command()
    def leave_in_thread(self) -> None:
        console.echo("leave-in-thread body")
        # as `fzf` ends when you leave it with Esc
        run = partial(self.ctx.run, "exit 130", interactive=True, echo=False)
        thread = threading.Thread(target=run)
        thread.start()
        thread.join()

    @command()
    def terminate_caught(self) -> None:
        self.ctx.summary.info("caught entry")
        if "FILLS_STDERR" in os.environ:
            fill(sys.stderr.fileno())
        with contextlib.suppress(KeyboardInterrupt):
            signal.raise_signal(signal.SIGTERM)

    @command()
    def terminate_caught_in_step(self) -> None:
        with self.ctx.step("a step"):
            self.terminate_caught()

    @command()
    def terminate_caught_crash(self) -> None:
        self.terminate_caught()
        raise RuntimeError("crash boom")

    @command()
    def crash(self) -> None:
        self.ctx.summary.info("crash entry")
        console.echo("crash body")
        raise RuntimeError("crash boom")

    @command()
    def raw(self) -> None:
        self.ctx.summary.info("[bold]kept[/bold] [as] typed", markup=False)
        self.ctx.summary.info("[bold]styled[/bold]")

    @command()
    def tallied(self) -> None:
        self.ctx.summary.warning("held [bold]back[/bold]\nsecond line", markup=False)
        self.ctx.summary.tally(
            "steps  1 passed, 1 failed, 1 skipped",
            StepsResult(passed=["a"], failed=[("b", 2)], skipped=["c"], seconds=1.5),
        )
        self.ctx.summary.info("after the tally")
        console.echo("tallied body", stderr=True)

    @command()
    def child_env(self) -> None:
        script = (
            "import os; print(sorted(k for k in os.environ"
            f" if k.startswith('{INTERNAL_ENV_PREFIX}') or k == 'BAKE_A_SETTING'))"
        )
        self.ctx.run([sys.executable, "-c", script], env={f"{INTERNAL_ENV_PREFIX}PASSED_ON": "1"})
        internal = sorted(k for k in os.environ if k.startswith(INTERNAL_ENV_PREFIX))
        console.echo(f"parent sees {internal}")


bakebook = RunSummaryBakebook()
