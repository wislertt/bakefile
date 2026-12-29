import io
import re
import sys
import textwrap
from collections.abc import Callable, Generator, Iterable, Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext, redirect_stderr
from typing import IO, TYPE_CHECKING, Any, Literal, NotRequired, TextIO, cast

import rich
import rich.style
from rich._null_file import NULL_FILE
from rich.color import ColorSystem
from rich.console import Console as RichConsole
from rich.console import ConsoleOptions, JustifyMethod, OverflowMethod, RenderableType
from rich.emoji import Emoji
from rich.highlighter import ReprHighlighter
from rich.rule import Rule
from rich.segment import Segment
from rich.text import Text
from typing_extensions import TypedDict, Unpack

from bake.ui.logger.capsys import strip_ansi
from bake.ui.look import (
    MARKS,
    GutterLine,
    RowStatus,
    defuse_commands,
    escape_command_data,
    is_workflow_command,
    result_line,
    start_line,
    supports_unicode,
    to_ansi,
    to_plain,
    total_line,
    unstyled,
)
from bake.ui.open_lines import open_lines
from bake.ui.plain_lines import isatty, may_redraw
from bake.ui.run.open_step import current_step
from bake.ui.run.output import unlocked
from bake.ui.style import BLUE, BOLD_BLUE, BOLD_GREEN
from bake.utils.environment import environment

if TYPE_CHECKING:
    from bake.ui.run.step import Window

environment.read_dotenv()

OVERFLOW_DEFAULT = "ignore"
CROP_DEFAULT = False

_FORCE_TERMINAL_DEFAULT = (
    # Force terminal mode in GitHub Actions to enable ANSI color output.
    # Without this, rich auto-detects no TTY and disables colors.
    # By default, use None for auto-detection (preserves normal behavior).
    True if environment.github_actions else None
)


_LEGACY_WINDOWS_DEFAULT = (
    # Force disable legacy Windows mode in GitHub Actions to use ANSI codes.
    # GitHub Actions Windows runners support ANSI, but rich may auto-detect legacy mode.
    False if environment.github_actions else None
)

ARROW = MARKS.cmd

BLOCK_WIDTH = 70

LineStatus = RowStatus | Literal["failed", "planned"]

__all__ = [
    "VERBATIM",
    "LineStatus",
    "block",
    "cmd",
    "details",
    "echo",
    "err",
    "error",
    "flush",
    "github_action_add_mask",
    "info",
    "line",
    "out",
    "plain_err",
    "plain_out",
    "prefix",
    "row",
    "script_block",
    "skip",
    "step",
    "success",
    "text",
    "thin_line",
    "total",
    "warning",
]


class PrintKwargs(TypedDict):
    # Keyword arguments forwarded to RichConsole.print; drift-guarded by
    # tests/unit/bake/ui/test_console.py. Own params never shadow these names:
    # chrome styling uses label_style/arrow_style, shortcodes use emoji_code.
    sep: NotRequired[str]
    end: NotRequired[str]
    justify: NotRequired[JustifyMethod | None]
    overflow: NotRequired[OverflowMethod | None]
    no_wrap: NotRequired[bool | None]
    markup: NotRequired[bool | None]
    highlight: NotRequired[bool | None]
    width: NotRequired[int | None]
    height: NotRequired[int | None]
    crop: NotRequired[bool]
    soft_wrap: NotRequired[bool | None]
    new_line_start: NotRequired[bool]
    style: NotRequired[str | rich.style.Style | None]
    emoji: NotRequired[bool | None]


class _VerbatimKwargs(TypedDict):
    markup: bool
    highlight: bool
    emoji: bool


# for text that must print as written: no tag, shortcode or number is read into it
VERBATIM: _VerbatimKwargs = {"markup": False, "highlight": False, "emoji": False}


class _Highlighter(ReprHighlighter):
    def highlight(self, text: Text) -> None:
        # a style put inside a code breaks it, and one after it ends the code's colour
        if "\x1b" not in text.plain:
            super().highlight(text)


# a code whose `[` and what follows read as a markup tag, as in `\x1b[m]`
_CODE_LIKE_A_TAG = re.compile(r"\x1b(?=\[[a-z#/@][^\[]*?\])")
_BEL_CODE = re.compile(r"\x1b\][^\x07\x1b]*\x07")


# a Text drops the BEL that ends a link or title code; a code stays, or `[<link>ok]` reads as a tag
def _without_bel_codes(text: str) -> str:
    return _BEL_CODE.sub("\x1b[0m", text)


# has no __set__, so a value set by hand on a console wins until it is deleted
class _DecidedOnUse:
    def __init__(self, decide: Callable[[Any], Any]) -> None:
        self._decide = decide

    def __get__(self, console: RichConsole, owner: type) -> Any:
        return self._decide(console)


def _redraws_now(console: RichConsole) -> bool:
    # not `console.file`: NULL_FILE would be imported inside a run, where Python can drop a Ctrl-C
    shown = console._file or (sys.stderr if console.stderr else sys.stdout)
    stream = cast("TextIO | None", getattr(shown, "rich_proxied_file", shown))
    is_tty = bool(console._force_terminal) or isatty(stream)
    return may_redraw(stream, is_tty=is_tty, is_terminal=console.is_terminal)


class Console(RichConsole):
    is_interactive: bool = cast("Any", _DecidedOnUse(_redraws_now))
    _color_system: ColorSystem | None = cast("Any", _DecidedOnUse(RichConsole._detect_color_system))

    def __init__(self, **kwargs: Any) -> None:
        kwargs.setdefault("highlighter", _Highlighter())
        super().__init__(**kwargs)
        # rich decides both once, from the stream at construction
        if kwargs.get("force_interactive") is None:
            vars(self).pop("is_interactive", None)
        if kwargs.get("color_system", "auto") == "auto":
            vars(self).pop("_color_system", None)

    def render_str(self, text: str, *, markup: bool | None = None, **kwargs: Any) -> Text:
        if markup or (markup is None and self._markup):
            text = _CODE_LIKE_A_TAG.sub(r"\g<0>\\", text)
        return super().render_str(text, markup=markup, **kwargs)

    @RichConsole.file.getter
    def file(self) -> IO[str]:
        file = super().file
        if getattr(file, "closed", False):
            # bake's own lines are dropped where the program closed its stderr
            return NULL_FILE if self.stderr else file
        return unlocked(cast("TextIO", file))

    def print(
        self,
        *objects: Any,
        sep: str = " ",
        end: str = "\n",
        style: str | rich.style.Style | None = None,
        justify: JustifyMethod | None = None,
        overflow: OverflowMethod | None = OVERFLOW_DEFAULT,
        no_wrap: bool | None = None,
        emoji: bool | None = None,
        markup: bool | None = None,
        highlight: bool | None = None,
        width: int | None = None,
        height: int | None = None,
        crop: bool = CROP_DEFAULT,
        soft_wrap: bool | None = None,
        new_line_start: bool = False,
    ) -> None:
        breaks_line = self._breaks_open_line(objects)
        if end.endswith("\n"):
            # before the print: a command that ends meanwhile may leave a new one
            open_lines.close(self._fd)
        # one write for both, so no command gets in between
        with self if breaks_line else nullcontext():
            if breaks_line:
                super().print()
            super().print(
                *objects,
                sep=sep,
                end=end,
                style=style,
                justify=justify,
                overflow=overflow,
                no_wrap=no_wrap,
                emoji=emoji,
                markup=markup,
                highlight=highlight,
                width=width,
                height=height,
                crop=crop,
                soft_wrap=soft_wrap,
                new_line_start=new_line_start,
            )

    @property
    def _fd(self) -> int:
        return 2 if self.stderr else 1

    # GitHub runs a workflow command only at the start of a line
    def _breaks_open_line(self, objects: tuple[Any, ...]) -> bool:
        if not (environment.github_actions and objects and open_lines.may_be_open(self._fd)):
            return False
        return is_workflow_command(str(objects[0]))


class _PlainConsole(Console):
    def render_str(self, text: str, **kwargs: Any) -> Text:
        return super().render_str(_without_bel_codes(text), **kwargs)

    def render(
        self, renderable: RenderableType, options: ConsoleOptions | None = None
    ) -> Iterable[Segment]:
        # before rich wraps the text, so a code does not count in the width of a line
        if isinstance(renderable, Text) and "\x1b" in renderable.plain:
            renderable = renderable.blank_copy(strip_ansi(renderable.plain))
        elif isinstance(renderable, str):
            renderable = strip_ansi(renderable)
        return super().render(renderable, options)


out = Console(
    stderr=False,
    no_color=not environment.allows_colors,
    # no_color alone still renders bold and dim
    color_system="auto" if environment.allows_colors else None,
    force_terminal=_FORCE_TERMINAL_DEFAULT,
    legacy_windows=_LEGACY_WINDOWS_DEFAULT,
)
err = Console(
    stderr=True,
    no_color=not environment.allows_colors,
    color_system="auto" if environment.allows_colors else None,
    force_terminal=_FORCE_TERMINAL_DEFAULT,
    legacy_windows=_LEGACY_WINDOWS_DEFAULT,
)
plain_out = _PlainConsole(no_color=True, color_system=None, stderr=False)
plain_err = _PlainConsole(no_color=True, color_system=None, stderr=True)


def _replace_emoji(emoji_code: str) -> str:
    # Shortcode typos fail fast instead of rendering literally; literal glyphs pass through.
    replaced = Emoji.replace(emoji_code)
    if emoji_code.startswith(":") and emoji_code.endswith(":") and replaced == emoji_code:
        raise ValueError(f"unknown emoji code: {emoji_code!r}")
    return replaced


def _get_prefix(console: Console, emoji_code: str | None, label: str, label_style: str) -> Text:
    formatted_label = f"[{label}]" if console.no_color or console.color_system is None else label

    # Strip emoji/unicode in non-UTF contexts (e.g., Windows CI) to avoid encoding issues
    emoji_str = ""
    if emoji_code and supports_unicode():
        emoji_str = _replace_emoji(emoji_code) + " "

    # Text bypasses rich markup/highlight kwargs, so label styling is independent.
    return Text(f"{emoji_str}{formatted_label}", style=unstyled(console, label_style))


def _get_console(stderr: bool, no_color: bool = False) -> Console:
    if no_color:
        return plain_err if stderr else plain_out
    return err if stderr else out


def prefix(
    message: str,
    *,
    label: str,
    emoji_code: str | None = None,
    label_style: str = BOLD_BLUE,
    stderr: bool = True,
    no_color: bool = False,
    **kwargs: Unpack[PrintKwargs],
) -> None:
    console = _get_console(stderr, no_color=no_color)
    label_text = _get_prefix(console, emoji_code=emoji_code, label=label, label_style=label_style)
    _print_message(console, [label_text], message, no_color=no_color, **kwargs)


def _print_message(
    console: Console,
    chrome: list[Text],
    message: Any,
    *,
    no_color: bool,
    message_style: str | None = None,
    fold: bool = False,
    **kwargs: Unpack[PrintKwargs],
) -> None:
    # The highlighter would recolour numbers and paths inside a one-colour line.
    kwargs.setdefault("highlight", False)
    if no_color:
        kwargs.setdefault("markup", False)
    if message_style and not console.no_color:
        kwargs.setdefault("style", message_style)
    if fold and _fold_into_step(console, chrome, message, kwargs):
        return
    target = _loose_target(console)
    if no_color and target is not console:
        # drawn first: the console of the live area has colours
        with console.capture() as drawn:
            console.print(*chrome, message, **kwargs)
        said = defuse_commands(Text(drawn.get()))
        target.print(said, end="", soft_wrap=True, **VERBATIM)
        return
    if isinstance(message, BaseException):
        message = Text(str(message))
    if not isinstance(message, (str, Text)):
        target.print(*chrome, message, **kwargs)
        return
    text = message if isinstance(message, Text) else _rendered(target, message, kwargs)
    said = Text(kwargs.get("sep", " ")).join([*chrome, text])
    target.print(defuse_commands(_coloured_or_plain(target, said)), **kwargs)


# rich drops its own styles there, not the codes inside a text; stdout is data, kept as given
def _drops_codes(console: Console) -> bool:
    return isinstance(console, _PlainConsole) or (console.stderr and console.color_system is None)


def _coloured_or_plain(console: Console, said: Text) -> Text:
    return _without_codes(said) if _drops_codes(console) else said


def _without_codes(said: Text) -> Text:
    return Text(strip_ansi(said.plain)) if "\x1b" in said.plain else said


def _rendered(console: Console, message: str, kwargs: PrintKwargs) -> Text:
    return console.render_str(
        _without_bel_codes(message) if _drops_codes(console) else message,
        emoji=kwargs.get("emoji"),
        markup=kwargs.get("markup"),
        highlight=kwargs.get("highlight"),
    )


def _step_window() -> "Window | None":
    step = current_step()
    return None if step is None else step.window


def _shares_live_area(console: Console) -> bool:
    if console.stderr or not console.is_terminal:
        return False
    window = _step_window()
    return window is not None and window.live


def _loose_target(console: Console) -> Console:
    # the live area redraws around err's prints only, and on one terminal the streams look alike
    return err if _shares_live_area(console) else console


def _fold_into_step(
    console: Console, chrome: list[Text], message: Any, kwargs: PrintKwargs
) -> bool:
    window = _step_window() if console.stderr or _shares_live_area(console) else None
    if window is None:
        return False
    # a step that shows as one row keeps its messages with its output: gone on a pass
    if isinstance(message, GutterLine):
        text = message.body()
    elif isinstance(message, Text):
        text = message.copy()
    else:
        text = _rendered(console, str(message), kwargs)
    text.stylize_before(text.style)
    text.style = kwargs.get("style") or ""
    said = Text(" ").join([*chrome, text])
    # no chrome is echo: its text is data and prints as written
    defused = chrome or isinstance(message, GutterLine)
    for line in (defuse_commands(said) if defused else said).split():
        window.wrote(strip_ansi(line.plain) if console.no_color else to_ansi(line))
    return True


def _marked(
    message: Any,
    *,
    mark: str,
    mark_style: str,
    stderr: bool,
    no_color: bool,
    message_style: str | None = None,
    fold: bool = False,
    **kwargs: Unpack[PrintKwargs],
) -> None:
    console = _get_console(stderr, no_color=no_color)
    # Text bypasses rich markup/highlight kwargs.
    mark_text = Text(mark, style=unstyled(console, mark_style))
    _print_message(
        console,
        [mark_text],
        message,
        no_color=no_color,
        message_style=message_style,
        fold=fold,
        **kwargs,
    )


def success(
    message: str,
    *,
    stderr: bool = True,
    no_color: bool = False,
    **kwargs: Unpack[PrintKwargs],
) -> None:
    _marked(
        message,
        mark=MARKS.ok,
        mark_style=BOLD_GREEN,
        stderr=stderr,
        no_color=no_color,
        fold=True,
        **kwargs,
    )


def info(
    message: str,
    *,
    label: str = "",
    stderr: bool = True,
    no_color: bool = False,
    **kwargs: Unpack[PrintKwargs],
) -> None:
    if label:
        console = _get_console(stderr, no_color=no_color)
        label_text = _get_prefix(console, emoji_code=None, label=label, label_style=BLUE)
        _print_message(console, [label_text], message, no_color=no_color, fold=True, **kwargs)
        return
    _marked(
        message,
        mark=MARKS.start,
        mark_style=BLUE,
        stderr=stderr,
        no_color=no_color,
        fold=True,
        **kwargs,
    )


def skip(
    message: str,
    *,
    stderr: bool = True,
    no_color: bool = False,
    **kwargs: Unpack[PrintKwargs],
) -> None:
    _marked(
        message,
        mark=MARKS.skip,
        mark_style="dim",
        stderr=stderr,
        no_color=no_color,
        fold=True,
        **kwargs,
    )


def _in_step() -> bool:
    return current_step() is not None


def step(
    name: str, *, collapse: bool = False, dry_run: bool = False, name_width: int = 0
) -> AbstractContextManager[None]:
    # lazy: bake.ui.run imports this module
    from bake.ui.run.apart import STEP, load

    load(*STEP)
    from bake.ui.run.step import step as _step

    return _step(name, collapse=collapse, dry_run=dry_run, name_width=name_width)


def echo(
    message: Any, *, stderr: bool = False, no_color: bool = False, **kwargs: Unpack[PrintKwargs]
) -> None:
    console = _get_console(stderr, no_color=no_color)
    if _fold_into_step(console, [], message, kwargs):
        return
    console.print(message, **kwargs)


def _print_guarded(message: Text, *, fold: bool, stderr: bool, no_color: bool) -> None:
    console = _get_console(stderr, no_color=no_color)
    said = defuse_commands(message)
    if fold and _fold_into_step(console, [], said, {}):
        return
    target = _loose_target(console)
    # a plain print can go out through err, which has colours
    shown = _without_codes(to_plain(said)) if no_color else _coloured_or_plain(target, said)
    target.print(shown, soft_wrap=True, **VERBATIM)


def text(message: str | Text, *, stderr: bool = True, no_color: bool = False) -> None:
    said = Text(message) if isinstance(message, str) else message
    _print_guarded(said, fold=True, stderr=stderr, no_color=no_color)


def row(
    name: str,
    note: str = "",
    *,
    status: LineStatus = "passed",
    state: str = "",
    seconds: float | None = None,
    name_width: int = 0,
    stderr: bool = True,
    no_color: bool = False,
) -> None:
    if status == "planned":
        said = start_line(name, None, name_width=name_width, note=note)
    elif status == "failed":
        said = result_line(
            name, 1, seconds, name_width=name_width, state=state or "failed", note=note
        )
    else:
        said = result_line(
            name, 0, seconds, name_width=name_width, status=status, state=state, note=note
        )
    text(said, stderr=stderr, no_color=no_color)


def _gutter_lines(texts: Iterable[str]) -> Iterator[GutterLine]:
    # these go out in the gutter, even one that reads as a GitHub workflow command
    return (GutterLine(said, gutter=True) for lines in texts for said in lines.splitlines())


def details(
    text_or_lines: str | Iterable[str], *, stderr: bool = True, no_color: bool = False
) -> None:
    texts = [text_or_lines] if isinstance(text_or_lines, str) else text_or_lines
    for said in _gutter_lines(texts):
        text(said, stderr=stderr, no_color=no_color)


def total(
    name: str,
    said: str,
    *,
    status: LineStatus = "passed",
    seconds: float | None = None,
    stderr: bool = True,
    no_color: bool = False,
) -> None:
    if status == "planned":
        shown = start_line(name, None).append(f"  {said}")
    elif status == "failed":
        shown = total_line(name, said, 1, seconds)
    else:
        shown = total_line(name, said, 0, seconds, status=status)
    text("", stderr=stderr, no_color=no_color)
    text(shown, stderr=stderr, no_color=no_color)


def echo_rendered(renderable: RenderableType) -> None:
    # drawn first: a table's cell or its wrap can put a command at the start of a line
    options = out.options.update(overflow="ignore", highlight=False)
    drawn = out.render(renderable, options)
    rows = Text.assemble(*((part.text, part.style or "") for part in drawn))
    rows.right_crop(1)
    text(rows, stderr=False)


@contextmanager
def guarded_stderr() -> Generator[None]:
    if not environment.github_actions:
        yield
        return
    held = io.StringIO()
    try:
        with redirect_stderr(held):
            yield
    finally:
        if said := held.getvalue():
            _print_guarded(Text.from_ansi(said), fold=False, stderr=True, no_color=False)


def cmd(
    cmd_str: str,
    *,
    arrow_style: str = BOLD_GREEN,
    stderr: bool = True,
    no_color: bool = False,
    **kwargs: Unpack[PrintKwargs],
) -> None:
    console = _get_console(stderr, no_color=no_color)
    arrow = Text(MARKS.cmd, style=unstyled(console, arrow_style))
    said = Text(kwargs.get("sep", " ")).join([arrow, Text(cmd_str)])
    console.print(defuse_commands(_coloured_or_plain(console, said)), **kwargs)


def _block_width(console: Console) -> int:
    return min(BLOCK_WIDTH, console.size.width)


def line(
    text: str | Text = "",
    *,
    char: str = "=",
    style: str = BOLD_GREEN,
    stderr: bool = True,
    no_color: bool = False,
) -> None:
    title = text if isinstance(text, Text) else Text(text)
    _rule(title, char=char, style=style, stderr=stderr, no_color=no_color)


def thin_line(
    text: str | Text = "",
    *,
    char: str = "-",
    style: str = "dim",
    stderr: bool = True,
    no_color: bool = False,
) -> None:
    line(text, char=char, style=style, stderr=stderr, no_color=no_color)


def _rule(title: Text, *, char: str, style: str, stderr: bool, no_color: bool) -> None:
    console = _get_console(stderr, no_color=no_color)
    if console.no_color:
        title = to_plain(title)
    # before the rule measures it: the rule characters fill what the title leaves
    title = _coloured_or_plain(console, title)
    # a rule draws its title on one line, after the rule characters
    title = defuse_commands(title, keep_first=True)
    rule = Rule(title, characters=char, style=unstyled(console, style))
    console.print(rule, width=_block_width(console))


def _block_title(console: Console, label: str, title: str, title_style: str) -> Text:
    # Text, not markup, so a title like "Install [dev]" prints as written.
    text = Text(title, style=unstyled(console, title_style))
    if label:
        text = Text.assemble((label, unstyled(console, BLUE)), " ", text)
    return text


@contextmanager
def block(
    title: str,
    *,
    line_style: str = BOLD_GREEN,
    title_style: str = "bold",
    title_mode: Literal["framed", "inline"] = "framed",
    start_label: str = "",
    end_label: str = "END",
    end_title: bool = True,
    outer_line_char: str = "=",
    inner_line_char: str = "-",
    stderr: bool = True,
    no_color: bool = False,
):
    console = _get_console(stderr, no_color=no_color)
    start = _block_title(console, start_label, title, title_style)
    end = _block_title(console, end_label, title, title_style) if end_title else Text()
    rule_kwargs = {"style": line_style, "stderr": stderr, "no_color": no_color}
    if title_mode == "inline":
        _rule(start, char=outer_line_char, **rule_kwargs)
    else:
        _rule(Text(), char=outer_line_char, **rule_kwargs)
        console.print(defuse_commands(_coloured_or_plain(console, start)), highlight=False)
        _rule(Text(), char=inner_line_char, **rule_kwargs)
    try:
        yield
    finally:
        _rule(end, char=outer_line_char, **rule_kwargs)


def script_block(
    title: str,
    script: str,
    *,
    stderr: bool = True,
    no_color: bool = False,
    **kwargs: Unpack[PrintKwargs],
) -> None:
    # Lazy import: beautysh adds a StreamHandler to logging.root at import time
    from beautysh import BashFormatter

    formatter = BashFormatter()
    formatted, error = formatter.beautify_string(script)

    if error:
        formatted = textwrap.dedent(script)

    # The script must copy cleanly: no markup, emoji, highlight or wrapping touches it.
    print_kwargs: PrintKwargs = {**VERBATIM, "soft_wrap": True}
    print_kwargs.update(kwargs)
    console = _get_console(stderr, no_color=no_color)
    script_text = _coloured_or_plain(
        console, _rendered(console, formatted.strip("\n"), print_kwargs)
    )
    # not takes_workflow_commands: a nested bake's output can reach the log too
    if environment.github_actions:
        script_text = defuse_commands(script_text)
    if environment.takes_workflow_commands and not _in_step():
        # GitHub folds the group into one row; groups cannot nest, so block() keeps its rules.
        group = Text(f"::group::{escape_command_data(title)}")
        console.print(_coloured_or_plain(console, group), **print_kwargs)
        console.print(script_text, **print_kwargs)
        console.print("::endgroup::", **print_kwargs)
        return
    with block(title, end_title=False, stderr=stderr, no_color=no_color):
        console.print(script_text, **print_kwargs)


def _annotation(
    kind: str, message: str, *, stderr: bool, no_color: bool, **kwargs: Unpack[PrintKwargs]
) -> None:
    console = _get_console(stderr, no_color=no_color)
    escaped = strip_ansi(escape_command_data(str(message)))
    # GitHub shows colour codes raw, so only the text of the rendered message goes out
    kwargs["style"] = None
    console.print(Text(f"::{kind}::{_rendered(console, escaped, kwargs).plain}"), **kwargs)


def warning(
    message: str,
    *,
    stderr: bool = True,
    no_color: bool = False,
    **kwargs: Unpack[PrintKwargs],
) -> None:
    if environment.takes_workflow_commands:
        _annotation("warning", message, stderr=stderr, no_color=no_color, **kwargs)
        return
    _marked(
        message,
        mark=MARKS.warn,
        mark_style="bold yellow",
        message_style="yellow",
        stderr=stderr,
        no_color=no_color,
        **kwargs,
    )


def error(
    message: str,
    *,
    cause: str | BaseException | None = None,
    stderr: bool = True,
    no_color: bool = False,
    fold: bool = False,
    **kwargs: Unpack[PrintKwargs],
) -> None:
    rest: list[str] = []
    reason = "" if cause is None else str(cause)
    if isinstance(cause, BaseException) and not reason.strip():
        reason = type(cause).__name__
    if cause is not None:
        # a GitHub annotation shows only the error itself, so it names the cause too
        first, *rest = reason.strip().splitlines() or [""]
        message = f"{message}: {first}" if first else message
        kwargs = {**kwargs, **VERBATIM}
    if environment.takes_workflow_commands:
        fold = False
        _annotation("error", message, stderr=stderr, no_color=no_color, **kwargs)
    else:
        _marked(
            message,
            mark=MARKS.fail,
            mark_style="bold red",
            stderr=stderr,
            no_color=no_color,
            fold=fold,
            **kwargs,
        )
    if not rest:
        return
    for said in _gutter_lines([reason]):
        _print_guarded(said, fold=fold, stderr=stderr, no_color=no_color)


def flush() -> None:
    out.file.flush()
    err.file.flush()


def github_action_add_mask(value: str) -> None:
    # not takes_workflow_commands: a nested bake masks too, or its secret reaches the log
    if not environment.github_actions:
        return
    lines = value.replace("\r\n", "\n").split("\n")
    # a log may show a bare \r as a line break, so its parts are masked too
    parts = dict.fromkeys(part for line in lines for part in (line, *line.split("\r")))
    escaped = [escape_command_data(part) for part in parts if part.strip()]
    if not escaped:
        return
    # always a line break first: any program may have left a line open, and a mask in it is missed
    masks = "\n" + "".join(f"::add-mask::{part}\n" for part in escaped)
    open_lines.close(2)
    # past Rich and as bytes: any change to the value (markup, tab, encoding) masks another string
    _write_stderr(masks)


def _write_stderr(text: str) -> None:
    if sys.stderr is None:
        return
    raw = getattr(sys.stderr, "buffer", None)
    sys.stderr.flush()
    if raw is None:
        sys.stderr.write(text)
    else:
        raw.write(text.encode())
    sys.stderr.flush()
