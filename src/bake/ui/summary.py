import json
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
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

__all__ = ["RunSummary", "Severity", "StepsResult", "SummaryEntry"]


@dataclass
class StepsResult:
    passed: list[str] = field(default_factory=list)
    failed: list[tuple[str, int]] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    seconds: float = 0.0
    interrupted: bool = False


@dataclass(frozen=True, slots=True)
class SummaryEntry:
    severity: Severity
    message: str
    markup: bool = True
    # set on a tally: what a parent process merges into its own tally
    steps: StepsResult | None = field(default=None, compare=False)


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

    def tally(self, message: str, steps: StepsResult, *, markup: bool = True) -> None:
        severity: Severity = "error" if steps.failed or steps.interrupted else "success"
        self._entries.append(SummaryEntry(severity, message, markup, steps))

    def write(self, path: Path) -> None:
        # a tally goes as its step results: the reading process words the merged tally itself
        content = {
            "entries": [
                {"severity": entry.severity, "message": entry.message, "markup": entry.markup}
                for entry in self._entries
                if entry.steps is None
            ],
            "step_results": [
                asdict(entry.steps) for entry in self._entries if entry.steps is not None
            ],
        }
        path.write_text(json.dumps(content), encoding="utf-8")

    def absorb(self, path: Path) -> list[StepsResult] | None:
        try:
            content = json.loads(path.read_text(encoding="utf-8"))
            entries = [
                SummaryEntry(entry["severity"], entry["message"], entry["markup"])
                for entry in content["entries"]
            ]
            results = [
                StepsResult(
                    passed=list(steps["passed"]),
                    failed=[(name, code) for name, code in steps["failed"]],
                    skipped=list(steps["skipped"]),
                    seconds=steps["seconds"],
                    interrupted=steps["interrupted"],
                )
                for steps in content["step_results"]
            ]
        except (OSError, ValueError, KeyError, TypeError):
            # the process that was to write it died first, or is a bake that does not know how
            return None
        self._entries += entries
        return results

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
