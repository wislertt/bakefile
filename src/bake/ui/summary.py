import json
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Literal, Self

from rich.markup import escape
from rich.text import Text

from bake.ui import console
from bake.ui.look import MARKS, RowStatus, defuse_commands, unstyled
from bake.utils.settings import bake_settings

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
    warned: list[str] = field(default_factory=list)
    failed: list[tuple[str, int]] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    seconds: float = 0.0
    interrupted: bool = False
    # left out by tier: never started, so neither passed nor skipped
    not_run: list[str] = field(default_factory=list)
    # the end of a failed step's output, so the tally says why without scrolling back
    failed_output: dict[str, list[str]] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        return cls(
            passed=list(data["passed"]),
            warned=list(data["warned"]),
            failed=[(name, code) for name, code in data["failed"]],
            skipped=list(data["skipped"]),
            seconds=data["seconds"],
            interrupted=data["interrupted"],
            # a bake from before not_run writes none
            not_run=list(data.get("not_run", ())),
            failed_output=dict(data.get("failed_output", {})),
        )

    def record(self, name: str, code: int, status: RowStatus, output: Sequence[str] = ()) -> None:
        if code:
            self.failed.append((name, code))
            if output:
                self.failed_output[name] = list(output)
        elif status == "warned":
            self.warned.append(name)
        elif status == "skipped":
            self.skipped.append(name)
        else:
            self.passed.append(name)

    def merge(self, other: "StepsResult") -> None:
        # the time stays this result's own: its caller timed the run that produced the other
        self.passed += other.passed
        self.warned += other.warned
        self.failed += other.failed
        self.skipped += other.skipped
        self.not_run += other.not_run
        self.failed_output |= other.failed_output
        self.interrupted = self.interrupted or other.interrupted

    def step_names(self) -> set[str]:
        return {*self.passed, *self.warned, *self.skipped, *(name for name, _ in self.failed)}

    def qualified(self, source: str) -> "StepsResult":
        return replace(
            self,
            passed=[_qualify(source, name) for name in self.passed],
            warned=[_qualify(source, name) for name in self.warned],
            failed=[(_qualify(source, name), code) for name, code in self.failed],
            skipped=[_qualify(source, name) for name in self.skipped],
            not_run=[_qualify(source, name) for name in self.not_run],
            failed_output={
                _qualify(source, name): output for name, output in self.failed_output.items()
            },
        )


def _qualify(source: str, name: str) -> str:
    return f"{source}: {name}"


@dataclass(frozen=True, slots=True)
class SummaryEntry:
    severity: Severity
    message: str
    markup: bool = True
    # set on a tally: what a parent process merges into its own tally
    steps: StepsResult | None = field(default=None, compare=False)
    # set by the caller: the entry prints under the tally that counts this name, named after it
    under: str | None = None
    # command output, colour codes kept: printed dimmed under the message, behind the gutter
    output: tuple[str, ...] = ()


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

    def warning(
        self,
        message: str,
        *,
        markup: bool = True,
        output: tuple[str, ...] = (),
        under: str | None = None,
    ) -> None:
        self._entries.append(SummaryEntry("warning", message, markup, under=under, output=output))
        _mark_step_warned()

    def error(self, message: str, *, markup: bool = True) -> None:
        self._entries.append(SummaryEntry("error", message, markup))

    def tally(self, message: str, steps: StepsResult, *, markup: bool = True) -> None:
        severity: Severity = "success"
        if steps.failed or steps.interrupted:
            severity = "error"
        elif steps.warned:
            severity = "warning"
        self._entries.append(SummaryEntry(severity, message, markup, steps))

    def write(self, path: Path) -> None:
        # a tally goes as its step results: the reading process words the merged tally itself
        content = {
            "entries": [
                {
                    "severity": entry.severity,
                    "message": entry.message,
                    "markup": entry.markup,
                    "under": entry.under,
                    "output": list(entry.output),
                }
                for entry in self._entries
                if entry.steps is None
            ],
            "step_results": [
                asdict(entry.steps) for entry in self._entries if entry.steps is not None
            ],
        }
        path.write_text(json.dumps(content), encoding="utf-8")

    def absorb(
        self, path: Path, *, source: str | None = None, keep_under: bool = True
    ) -> list[StepsResult] | None:
        try:
            content = json.loads(path.read_text(encoding="utf-8"))
            entries = [
                SummaryEntry(
                    entry["severity"],
                    entry["message"],
                    entry["markup"],
                    # a bake from before these fields writes neither
                    under=entry.get("under"),
                    output=tuple(entry.get("output", ())),
                )
                for entry in content["entries"]
            ]
            results = [StepsResult.from_dict(steps) for steps in content["step_results"]]
        except (OSError, ValueError, KeyError, TypeError):
            # the process that was to write it died first, or is a bake that does not know how
            return None
        if source is not None:
            entries = [_from_source(entry, source, keep_under=keep_under) for entry in entries]
        self._entries += entries
        if any(entry.severity == "warning" for entry in entries):
            _mark_step_warned()
        return results

    def print(self) -> None:
        if not self._entries:
            return
        under = self._under_tallies()
        nested = {id(child) for children in under.values() for child in children}
        console.err.print()
        for index, entry in enumerate(self._entries):
            if id(entry) in nested:
                continue
            _print_entry(entry)
            for child in under.get(index, []):
                _print_entry(child, nested=True)
        console.flush()

    def _under_tallies(self) -> dict[int, list[SummaryEntry]]:
        # an entry goes under the first tally after it that counts the name it was given
        under: dict[int, list[SummaryEntry]] = {}
        for index, entry in enumerate(self._entries):
            if entry.under is None:
                continue
            for later, tally in enumerate(self._entries[index + 1 :], index + 1):
                if tally.steps is not None and entry.under in tally.steps.step_names():
                    under.setdefault(later, []).append(entry)
                    break
        return under


def _mark_step_warned() -> None:
    # lazy: bake.ui.run imports console, which this module imports
    from bake.ui.run.step import mark_step

    # the row of the step that raised it must not read as a clean pass
    mark_step("warned")


def _from_source(entry: SummaryEntry, source: str, *, keep_under: bool) -> SummaryEntry:
    # an entry under a step names the source with the step, so it still finds its tally
    if entry.under is not None and keep_under:
        return replace(entry, under=_qualify(source, entry.under))  # NOSONAR
    named = source if entry.under is None else _qualify(source, entry.under)
    prefix = escape(named) if entry.markup else named
    return replace(entry, message=_qualify(prefix, entry.message), under=None)  # NOSONAR


def _print_entry(entry: SummaryEntry, *, nested: bool = False) -> None:
    first, *rest = entry.message.split("\n")
    indent = _INDENT * 2 if nested else _INDENT
    if nested:
        _print_nested_first(entry, first)
    else:
        # emoji follows markup, so raw text keeps a `:name:` as typed
        # a tally's counts keep the normal colour: only its mark says how the run went
        plain = {} if entry.steps is None else {"style": ""}
        _PRINTERS[entry.severity](first, markup=entry.markup, emoji=entry.markup, **plain)
    # a GitHub Actions annotation gets the first line alone, so the rest prints apart
    # a tally's further lines hold command output, so a `:name:` there stays as typed
    emoji = entry.markup and entry.steps is None
    for line in rest:
        text = console.err.render_str(line, markup=entry.markup, emoji=emoji, highlight=False)
        for part in _wrapped(defuse_commands(text), indent):
            _echo(Text(indent).append_text(part))
    gutter = f"{indent}{MARKS.gutter} "
    for line in entry.output:
        text = _cut(defuse_commands(Text.from_ansi(line), keep_first=True), gutter)
        text.stylize("dim")
        _echo(Text.assemble(indent, (f"{MARKS.gutter} ", "dim"), text))


def _print_nested_first(entry: SummaryEntry, first: str) -> None:
    step = entry.under or ""
    if bake_settings.github_actions_workflow_commands():
        # an annotation stands alone, so it names its step and keeps the line start
        named = f"{escape(step) if entry.markup else step}: {first}"
        _PRINTERS[entry.severity](named, markup=entry.markup, emoji=entry.markup)
        return
    err = console.err
    line = Text(_INDENT)
    line.append(MARKS.warn, style=unstyled(err, "bold yellow"))
    line.append(" ")
    line.append(f"{step}: ", style=unstyled(err, "bold yellow"))
    line.append_text(
        err.render_str(
            first,
            markup=entry.markup,
            emoji=entry.markup,
            highlight=False,
            style=unstyled(err, "yellow"),
        )
    )
    head, *tail = _wrapped(defuse_commands(line), _INDENT * 2)
    _echo(head)
    for part in tail:
        _echo(Text(_INDENT * 2).append_text(part))


def _echo(text: Text) -> None:
    console.echo(text, stderr=True, crop=False, soft_wrap=True)


def _wrapped(text: Text, indent: str) -> list[Text]:
    # a wrapped line stays under the indent; a log keeps each line whole
    if not console.err.is_interactive:
        return [text]
    width = max(10, console.err.size.width - len(indent))
    return list(text.wrap(console.err, width, overflow="fold"))


def _cut(text: Text, indent: str) -> Text:
    # output is evidence, not the message: on a terminal a line ends at the edge, a log keeps it
    width = max(10, console.err.size.width - len(indent))
    if not console.err.is_interactive or text.cell_len <= width:
        return text
    ellipsis = MARKS.ellipsis
    text.truncate(width - len(ellipsis))
    text.append(ellipsis)
    return text
