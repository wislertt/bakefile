from collections.abc import Iterable, Mapping

from rich.padding import Padding
from rich.table import Table
from rich.text import Text

from bake import console
from bake.ui.look import supports_unicode
from bake.ui.style import BOLD_BLUE, BOLD_GREEN
from bakelib.utils.data_branch import shown_path

from .record import STORAGE_FOLDER
from .report import Metric, MetricsTable, Note, Report, pruned_head

_FIGURE = "bold cyan"
_INDENT = (0, 0, 0, 2)
_BULLET = "  - "


def _separator() -> str:
    return " · " if supports_unicode() else ", "


def _echo(renderable: Text | Table) -> None:
    shown = (
        renderable if isinstance(renderable, Text) else Padding(renderable, _INDENT, expand=False)
    )
    console.echo(shown, highlight=False, crop=False)


def _title(report: Report) -> Text:
    title = Text.assemble(("Deploy report", "bold"), f" {report.period.label}: ")
    if not report.early:
        return Text.assemble(title, (report.figures, BOLD_GREEN))
    early, _, until = report.figures.partition(" (")
    return Text.assemble(title, (early, "yellow"), (f" ({until}", "dim"))


def _value(metric: Metric) -> Text:
    if not metric.detail:
        return Text(metric.figure, style="dim")
    return Text.assemble((metric.figure, _FIGURE), (metric.detail, "dim"))


def _heading(table: MetricsTable) -> Text:
    if table.production:
        return Text.assemble((table.heading, BOLD_BLUE), ("  production", "magenta"))
    return Text.assemble((table.heading, BOLD_BLUE), (f"  {table.label}", "dim"))


def _metrics(table: MetricsTable) -> None:
    _echo(Text())
    _echo(_heading(table))
    width = max(len(metric.name) for metric in table.metrics)
    for metric in table.metrics:
        _echo(Text.assemble(f"  {metric.name:<{width}}  ", _value(metric)))
    _notes(table.notes)


def _notes(notes: Iterable[Note]) -> None:
    for note in notes:
        _note(note.plain)


def _note(note: str) -> None:
    lines = Text(note).wrap(console.out, max(console.out.width - len(_BULLET), 1))
    for index, line in enumerate(lines):
        line.rstrip()
        _echo(Text.assemble(" " * len(_BULLET) if index else _BULLET, line))


def _breakdown(report: Report) -> None:
    per_env = Table(box=None, padding=(0, 2), header_style="dim", pad_edge=False)
    if report.several_units:
        per_env.add_column("Deploy unit", style="blue")
    per_env.add_column("Env", style="blue")
    per_env.add_column("From default branch", justify="right")
    per_env.add_column("From PRs", justify="right")
    for pair, row in report.per_env.items():
        unit = [pair.unit] if report.several_units else []
        cells = [*unit, pair.env, str(row.from_default_branch), str(row.from_prs)]
        per_env.add_row(*map(Text, cells))
    _echo(per_env)
    sources = Text.assemble(("  By source  ", "dim"))
    for index, (source, count) in enumerate(report.by_source.items()):
        if index:
            sources.append(_separator(), style="dim")
        sources.append(f"{source} ")
        sources.append(str(count), style=_FIGURE)
    _echo(sources)


def print_report(report: Report) -> None:
    console.line(_title(report), stderr=False)
    if not report.per_env:
        _echo(Text("No deploys in this month."))
        _notes(report.notes)
        console.line(stderr=False)
        return
    _echo(Text(report.fix_window_rule, style="dim"))
    _notes(report.notes)
    for table in report.tables:
        _metrics(table)
    _echo(Text())
    console.thin_line(Text("Deploy breakdown", style="bold"), stderr=False)
    _breakdown(report)
    console.line(stderr=False)


def print_pruned(branch: str, doomed: Mapping[str, str], commit: str | None, *, done: bool) -> None:
    console.line(Text(f"Pruned from {branch}", style="bold"), stderr=False)
    _echo(Text(pruned_head(doomed, commit, done=done, folder=f"{STORAGE_FOLDER}/")))
    shown = {shown_path(path): why for path, why in doomed.items()}
    width = max(map(len, shown), default=0)
    for path, why in shown.items():
        _echo(Text.assemble(f"  {path:<{width}}  ", (why, "dim")))
    console.line(stderr=False)
