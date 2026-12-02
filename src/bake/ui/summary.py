from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from bake.ui import console

Severity = Literal["success", "info", "warning", "error"]

_INDENT = "  "

_PRINTERS: dict[Severity, Callable[..., None]] = {
    "success": console.success,
    "info": console.info,
    "warning": console.warning,
    "error": console.error,
}

__all__ = ["RunSummary", "Severity", "SummaryEntry"]


@dataclass(frozen=True, slots=True)
class SummaryEntry:
    severity: Severity
    message: str
    markup: bool = True


class RunSummary:
    def __init__(self) -> None:
        self._entries: list[SummaryEntry] = []

    @property
    def entries(self) -> tuple[SummaryEntry, ...]:
        return tuple(self._entries)

    def success(self, message: str, *, markup: bool = True) -> None:
        self._entries.append(SummaryEntry("success", message, markup))

    def info(self, message: str, *, markup: bool = True) -> None:
        self._entries.append(SummaryEntry("info", message, markup))

    def warning(self, message: str, *, markup: bool = True) -> None:
        self._entries.append(SummaryEntry("warning", message, markup))

    def error(self, message: str, *, markup: bool = True) -> None:
        self._entries.append(SummaryEntry("error", message, markup))

    def print(self) -> None:
        if not self._entries:
            return
        console.err.print()
        for entry in self._entries:
            _print_entry(entry)
        console.flush()


def _print_entry(entry: SummaryEntry) -> None:
    first, *rest = entry.message.split("\n")
    # emoji follows markup, so raw text keeps a `:name:` as typed
    _PRINTERS[entry.severity](first, markup=entry.markup, emoji=entry.markup)
    if rest:
        # separate from the first line, which is all a GitHub Actions annotation carries
        console.echo(
            "\n".join(f"{_INDENT}{line}" for line in rest),
            stderr=True,
            markup=entry.markup,
            emoji=entry.markup,
            highlight=False,
        )
