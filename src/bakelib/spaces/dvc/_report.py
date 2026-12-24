from rich.text import Text

from bake import console, style
from bake.ui.look import result_line
from bake.ui.rows import echo_line


def _emit(items: list[tuple[str, str]], *, warned: bool = False) -> None:
    width = max(len(path) for _, path in items)
    for label, path in items:
        if warned:
            row = result_line(path, status="warned", note=label, indent=2, name_width=width)
        else:
            row = result_line(path, 1, state=label, indent=2, name_width=width)
        echo_line(row)


def _emit_remedies(items: list[tuple[str, str]]) -> None:
    width = max(len(label) for label, _ in items)
    for label, remedy in items:
        echo_line(Text.assemble((f"    {label.ljust(width)}  ", "dim"), remedy))


def _emit_report(
    problems: list[tuple[str, str]],
    warnings: list[tuple[str, str]],
    required: list[tuple[str, str]],
    optional: list[tuple[str, str]],
) -> None:
    if problems:
        console.error(f"{len(problems)} problem(s):")
        _emit(problems)
    if warnings:
        if problems:
            console.echo("")
        console.warning(f"{len(warnings)} warning(s):")
        _emit(warnings, warned=True)
    if required or optional:
        console.echo("")
        console.echo(style.dim("remedies:"))
        if required:
            console.echo(style.dim("  required:"))
            _emit_remedies(required)
        if optional:
            console.echo(style.dim("  optional:"))
            _emit_remedies(optional)


def _remedies(
    needs_add: bool, has_metas: bool, needs_pull: bool, needs_push: bool
) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    # required = fix a consistency break (the problems dvc_check found);
    # optional = transfer gaps only — skip freely if bytes not needed.
    required: list[tuple[str, str]] = []
    if needs_add:
        required.append(("fix", "bake dvc add"))
    if has_metas:
        # glob, not paths: stages exactly what this report flagged
        required.append(("stage", "git add '*.dvc'"))
    optional: list[tuple[str, str]] = []
    if needs_pull:
        optional.append(("pull", "bake dvc pull"))
    if needs_push:
        optional.append(("push", "bake dvc push"))
    return required, optional
