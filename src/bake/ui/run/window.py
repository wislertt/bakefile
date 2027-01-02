import threading
import time

from rich.live import Live

from bake.ui import console
from bake.ui.look import gutter_block, print_lines
from bake.ui.run.core import End
from bake.ui.run.display import BatchDisplay, Entry, EntryEnded, EntryStarted, EntryWrote, LiveFrame
from bake.ui.run.lines import line_text
from bake.ui.run.plain import OnFailure, Plain, how_it_ended
from bake.ui.run.step import COLLAPSE_LINES, Window, _make_live, fit_result

CLOSE_LIMIT = 1.0


# `collapse=True`: one row with a window of the last lines, then the result
class Folded:
    def __init__(
        self,
        *,
        name: str,
        quiet_pass: bool,
        name_style: str,
    ) -> None:
        self.wants_lines = True
        self._quiet_pass = quiet_pass
        self._display = BatchDisplay(
            [Entry(name, None)],
            window=COLLAPSE_LINES,
            show_fail_output=False,
            name_style=name_style,
        )
        self._lock = threading.Lock()
        self._live: Live | None = None
        self._began = 0.0

    def starting(self) -> None:
        self._began = time.monotonic()
        self._display.apply(EntryStarted(0, 0.0))
        self._live = _make_live(LiveFrame(self._display, self._lock, self._now))
        self._live.start()

    def started(self, pid: int) -> None:  # NOSONAR
        pass

    def line(self, raw: bytes) -> None:
        line = line_text(raw)
        with self._lock:
            self._display.apply(EntryWrote(0, line))

    def ended(self, end: End) -> None:
        if self._live is not None:
            self._live.stop()
            self._live = None
        if isinstance(end.error, KeyboardInterrupt):
            return
        code, state = how_it_ended(end)
        failed = end.error is not None or code != 0
        # a failure is never silent: its output was only ever in the window
        if failed or not self._quiet_pass:
            event = EntryEnded(0, code, end.seconds, state=state)
            print_lines(console.err, self._display.apply(event))
        if failed:
            print_lines(console.err, gutter_block(self._display.output(0)))

    # `ended` did not get this far: the terminal may take no output, so the wait has a limit
    def close(self) -> None:
        # read once: a runner that comes free now sets it to None
        live = self._live
        if live is not None:
            thread = threading.Thread(target=live.stop, name="bake-live", daemon=True)
            thread.start()
            thread.join(CLOSE_LIMIT)

    def _now(self) -> float:
        return time.monotonic() - self._began


# a command inside a step whose lines bake holds: they go into the step's window and its record
class InStep:
    def __init__(
        self,
        window: Window,
        *,
        name: str,
        echo: bool,
        on_failure: OnFailure,
        streams: bool,
        quiet_pass: bool,
    ) -> None:
        self.wants_lines = streams
        self._window = window
        self._name = name
        self._echo = echo
        self._on_failure = on_failure
        self._quiet_pass = quiet_pass

    def starting(self) -> None:
        self._window.command_started(self._name, echo=self._echo)

    def started(self, pid: int) -> None:  # NOSONAR
        pass

    def line(self, raw: bytes) -> None:
        self._window.wrote(line_text(raw))

    def ended(self, end: End) -> None:
        if isinstance(end.error, KeyboardInterrupt):
            return
        code, state = how_it_ended(end)
        failed = end.error is not None or code != 0
        for line in self._on_failure.below(end):
            self._window.wrote(line)
        self._window.command_ended(
            fit_result(self._name, code, end.seconds, state=state),
            keep_output=self._on_failure.raises(end),
            # a quiet command the caller lets fail (check=False) is a probe, not a failure
            show=self._echo and (failed or not self._quiet_pass),
        )

    def close(self) -> None:
        pass


# its lines also print above the paused window; the step never stops it: it is in bake's group
class InteractiveInStep:
    wants_lines = False

    def __init__(self, plain: Plain, in_step: InStep) -> None:
        self._plain = plain
        self._in_step = in_step

    def starting(self) -> None:
        self._plain.starting()
        self._in_step.starting()

    def started(self, pid: int) -> None:  # NOSONAR
        pass

    # part of the display, but `wants_lines` is False
    def line(self, raw: bytes) -> None:  # NOSONAR
        pass  # pragma: no cover

    def ended(self, end: End) -> None:
        self._plain.ended(end)
        self._in_step.ended(end)

    def close(self) -> None:  # NOSONAR
        pass
