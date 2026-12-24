import threading
import time
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass

from rich.text import Text

from bake.ui import console
from bake.ui.look import RowStatus, result_line, start_line
from bake.ui.run.display import BatchDisplay, Entry, EntryStarted, LiveFrame
from bake.ui.run.step import _make_live, current_step, exit_code_of

__all__ = ["Wait", "waiting"]


@dataclass(slots=True)
class Wait:
    exit_code: int = 0
    status: RowStatus = "passed"
    state: str = ""
    note: str = ""
    # False when the caller prints the row itself; a wait that raises always prints one
    shows_row: bool = True
    seconds: float = 0.0

    def _failed_with(self, exc: BaseException) -> None:
        self.exit_code, self.shows_row = exit_code_of(exc), True
        if self.exit_code:
            self.note = ""
            self.state = self.state or (
                "interrupted" if isinstance(exc, KeyboardInterrupt) else "failed"
            )


def _print(row: Text) -> None:
    console.echo(row, stderr=True, soft_wrap=True, **console.VERBATIM)


@contextmanager
def waiting(
    name: str,
    command: str | None = None,
    *,
    name_width: int = 0,
    animated: bool = True,
    start_row: bool = True,
    result_row: bool = True,
) -> Generator[Wait]:
    display = BatchDisplay([Entry(name, command)], name_width=name_width)
    display.apply(EntryStarted(0, 0.0))
    t0 = time.monotonic()
    live = _make_live(LiveFrame(display, threading.Lock(), lambda: time.monotonic() - t0))
    step = current_step()
    wait = Wait()
    try:
        # a collapsing step owns the live area, so the rows fold into its window
        if animated and console.err.is_interactive and (step is None or step.window is None):
            live.start()
        elif start_row:
            _print(start_line(name, command, name_width=name_width))
        yield wait
    except BaseException as exc:
        wait._failed_with(exc)
        raise
    finally:
        live.stop()
        wait.seconds = time.monotonic() - t0
        if result_row and wait.shows_row:
            row = result_line(
                name,
                wait.exit_code,
                wait.seconds,
                name_width=name_width,
                status=wait.status,
                state=wait.state,
                note=wait.note,
            )
            _print(row)
