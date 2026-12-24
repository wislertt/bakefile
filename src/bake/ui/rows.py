import contextlib
import io
from collections.abc import Generator, Iterable

from rich.console import RenderableType
from rich.text import Text

from bake.ui import console
from bake.ui.look import GutterLine, RowStatus, defuse_commands, start_line, total_line
from bake.utils.settings import bake_settings

__all__ = [
    "echo_details",
    "echo_error",
    "echo_line",
    "echo_rendered",
    "echo_total",
    "guarded_stderr",
]


def echo_line(text: str | Text, *, stderr: bool = False) -> None:
    row = defuse_commands(Text(text) if isinstance(text, str) else text)
    console.echo(row, stderr=stderr, soft_wrap=True, **console.VERBATIM)


def echo_rendered(renderable: RenderableType) -> None:
    # drawn first: a table's cell or its wrap can put a command at the start of a line
    options = console.out.options.update(overflow="ignore", highlight=False)
    drawn = console.out.render(renderable, options)
    rows = Text.assemble(*((part.text, part.style or "") for part in drawn))
    rows.right_crop(1)
    echo_line(rows)


@contextlib.contextmanager
def guarded_stderr() -> Generator[None]:
    if not bake_settings.github_actions:
        yield
        return
    with contextlib.redirect_stderr(io.StringIO()) as held:
        yield
    echo_line(Text.from_ansi(held.getvalue()), stderr=True)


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
