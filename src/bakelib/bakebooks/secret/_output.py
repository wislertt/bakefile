from collections.abc import Iterable

from rich.text import Text

from bake import console
from bake.ui.look import GutterLine, RowStatus, result_line, start_line, total_line
from bake.utils.settings import bake_settings
from bakelib.refreshable_cache import SecretError
from bakelib.refreshable_cache.fnox import SEE_WHY_INTRO


def error_details(error: SecretError) -> list[str]:
    left_out = {SEE_WHY_INTRO, *error.debug_commands}
    return [line for line in error.message.splitlines() if line not in left_out]


def echo_line(text: str | Text, *, stderr: bool = False) -> None:
    console.echo(text, stderr=stderr, soft_wrap=True, **console.VERBATIM)


def echo_details(lines: Iterable[str]) -> None:
    for text in lines:
        for line in text.splitlines():
            # these go out in the gutter, even one that reads as a GitHub workflow command
            echo_line(GutterLine(line, gutter=True), stderr=True)


def echo_commands(commands: Iterable[str]) -> None:
    if unique := list(dict.fromkeys(commands)):
        for line in ("", "To see why, run:", *unique):
            echo_line(line, stderr=True)


def echo_warning(
    rows: Iterable[Text],
    details: Iterable[str] = (),
    *,
    annotation: str,
    commands: Iterable[str] = (),
) -> None:
    if bake_settings.github_actions_workflow_commands():
        # empty when the annotation of another warning says this one too
        if annotation:
            console.warning(annotation, **console.VERBATIM)
    else:
        for row in rows:
            echo_line(row, stderr=True)
        echo_details(details)
    echo_commands(commands)


def echo_failure(
    name: str,
    state: str,
    details: Iterable[str] = (),
    *,
    commands: Iterable[str] = (),
    seconds: float | None = None,
    name_width: int = 0,
) -> None:
    echo_line(result_line(name, 1, seconds, state=state, name_width=name_width), stderr=True)
    echo_details(details)
    echo_commands(commands)


def echo_total(
    name: str,
    said: str,
    *,
    failed: bool = False,
    status: RowStatus = "passed",
    planned: bool = False,
    seconds: float | None = None,
    stderr: bool = True,
) -> None:
    if planned and not failed:
        total = start_line(name, None).append(f"  {said}")
    else:
        total = total_line(name, said, int(failed), seconds, status=status)
    echo_line("", stderr=stderr)
    echo_line(total, stderr=stderr)
