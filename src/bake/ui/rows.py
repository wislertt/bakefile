from collections.abc import Iterable

from rich.text import Text

from bake.ui import console
from bake.ui.look import GutterLine, RowStatus, start_line, total_line

__all__ = ["echo_details", "echo_error", "echo_line", "echo_total"]


def echo_line(text: str | Text, *, stderr: bool = False) -> None:
    console.echo(text, stderr=stderr, soft_wrap=True, **console.VERBATIM)


def echo_details(lines: Iterable[str], *, stderr: bool = True) -> None:
    for text in lines:
        for line in text.splitlines():
            # these go out in the gutter, even one that reads as a GitHub workflow command
            echo_line(GutterLine(line, gutter=True), stderr=stderr)


def echo_error(message: str, cause: str, *, fold: bool = False) -> None:
    # a GitHub annotation shows only the error itself, so it names the cause too
    first, *rest = cause.strip().splitlines() or [""]
    said = f"{message}: {first}" if first else message
    console.error(said, fold=fold, **console.VERBATIM)
    if rest:
        echo_details([cause])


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
