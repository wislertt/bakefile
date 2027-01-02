import os
import subprocess
from contextlib import suppress
from dataclasses import dataclass, replace
from typing import Self

from bake.ui import plain_lines
from bake.ui.line_parts import command_parts, result_parts
from bake.ui.run.apart import apart
from bake.ui.run.core import End
from bake.ui.run.open_step import current_step
from bake.ui.run.options import Options
from bake.ui.run.output import TAIL_LINES
from bake.ui.run.result import HIDDEN_OUTPUT
from bake.utils.environment import environment


# what a command prints when it fails: `below` stands under its result line
@dataclass(frozen=True, kw_only=True)
class OnFailure:
    check: bool
    shows_tail: bool = False
    hides_output: bool = False

    @classmethod
    def of(cls, options: Options) -> Self:
        return cls(
            check=options.check,
            shows_tail=not (options.shows_output or options.redact),
            hides_output=options.redact,
        )

    def raises(self, end: End) -> bool:
        return end.error is not None or (self.check and end.code != 0)

    def below(self, end: End) -> list[str]:
        if not self.raises(end):
            return []
        if self.shows_tail:
            return last_lines(end)
        return [HIDDEN_OUTPUT] if self.hides_output and end.error is None else []


# the lines of one command alone: its name before the output, the result after it
class Plain:
    wants_lines = False

    def __init__(
        self,
        text: str,
        *,
        name: str,
        echo: bool,
        on_failure: OnFailure,
        is_announced: bool = False,
        quiet_pass: bool = False,
        name_style: str = "bold",
    ) -> None:
        self._text = text
        self._name = name
        self._echo = echo
        self._on_failure = on_failure
        self._is_announced = is_announced
        self._quiet_pass = quiet_pass
        self._name_style = name_style

    def starting(self) -> None:
        if self._echo and not self._is_announced:
            plain_lines.print_parts(command_parts(self._text))

    def started(self, pid: int) -> None:  # NOSONAR
        pass

    # part of the display, but `wants_lines` is False
    def line(self, raw: bytes) -> None:  # NOSONAR
        pass  # pragma: no cover

    def ended(self, end: End) -> None:
        if end.open_line and _breaks_open_line():
            plain_lines.print_parts([])
        if isinstance(end.error, KeyboardInterrupt):
            return
        passed = end.error is None and end.code == 0
        if (self._quiet_pass and passed) or not (self._echo or self._on_failure.raises(end)):
            return
        code, state = how_it_ended(end)
        plain_lines.print_parts(
            result_parts(self._name, code, end.seconds, name_style=self._name_style, state=state),
            self._on_failure.below(end),
        )

    def close(self) -> None:
        pass


# with `check=False, echo=False` nothing is said, until `check_returncode()` raises the failure
class Unsaid:
    def __init__(self, name: str, options: Options, end: End) -> None:
        self._name = name
        self._on_failure = OnFailure.of(replace(options, check=True))  # NOSONAR
        is_needed = self._on_failure.shows_tail
        self._end = replace(
            end,
            stdout=end.stdout if is_needed else None,
            stderr=end.stderr if is_needed else None,
            open_line=False,
        )

    # a broken screen must not take the place of the error
    def say(self) -> None:
        def job() -> None:
            with suppress(Exception):
                self._say()

        apart(job)

    def _say(self) -> None:
        step = current_step()
        name, on_failure = self._name, self._on_failure
        if step is None or step.window is None:
            style = "bold" if step is None else "dim"
            plain = Plain(name, name=name, echo=False, on_failure=on_failure, name_style=style)
            plain.ended(self._end)
            return
        from bake.ui.run.window import InStep  # pre-3.15-lazy

        in_step = InStep(
            step.window,
            name=name,
            echo=False,
            on_failure=on_failure,
            streams=False,
            quiet_pass=step.quiet_commands,
        )
        in_step.starting()
        in_step.ended(self._end)


# a line break after `50%`, where bake holds a shown output and so knows how it ended
def _breaks_open_line() -> bool:
    if environment.takes_workflow_commands:
        return True
    return plain_lines.is_interactive() and os.isatty(1)


# the exit code and the words of a result line
def how_it_ended(end: End) -> tuple[int, str]:
    if end.error is None:
        return end.code or 0, ""
    if isinstance(end.error, subprocess.TimeoutExpired):
        return 1, "timed out"
    return 1, "could not start" if end.code is None else "stopped"


def last_lines(end: End) -> list[str]:
    # a progress bar redraws with \r, so only \n ends a line
    return [
        line.decode("utf-8", "replace").rstrip("\r")
        for data in (end.stdout, end.stderr)
        if data
        for line in data.rstrip(b"\r\n").rsplit(b"\n", TAIL_LINES)[-TAIL_LINES:]
    ][-TAIL_LINES:]
