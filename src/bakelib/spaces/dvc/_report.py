from rich.text import Text

from bake import console, style


def _styled_path(path: str) -> Text:
    """Path as rich Text, final component colored — Text skips rich's
    markup and number highlighter, which would mangle paths."""
    parent, _, name = path.rpartition("/")
    text = Text(parent + "/") if parent else Text()
    text.append(name, style=style.BOLD_BLUE)
    return text


def _emit(items: list[tuple[str, str]]) -> None:
    width = max(len(label) for label, _ in items)
    for label, path in items:
        console.echo(Text(f"  {label.ljust(width)}  ") + _styled_path(path))


def _emit_remedies(items: list[tuple[str, str]]) -> None:
    width = max(len(label) for label, _ in items)
    for label, remedy in items:
        console.echo(f"    {label.ljust(width + 1)} {style.code(remedy)}")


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
        _emit(warnings)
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
