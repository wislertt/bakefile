import os
import select
import sys
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Generic, TypeVar, cast

import typer

from bake._typer_compat import Abort
from bake.cli.common.debug_command import DebugCommandError
from bake.ui import console

if sys.platform != "win32":
    import termios

    # Ctrl-Z, and Ctrl-Y on macOS
    SUSPEND_KEYS = [
        getattr(termios, name) for name in ("VSUSP", "VDSUSP") if hasattr(termios, name)
    ]

T_co = TypeVar("T_co", covariant=True)

PASTE_START = b"\x1b[200~"
PASTE_END = b"\x1b[201~"
MARK_PASTES = "\x1b[?2004h"
STOP_MARKING_PASTES = "\x1b[?2004l"
CTRL_D = b"\x04"
SECONDS_BETWEEN_PASTED_LINES = 0.2


class RefreshNeededError(Exception):
    """Raised when a cached value needs to be refreshed."""


class SecretError(DebugCommandError):
    def __init__(
        self,
        message: str,
        *,
        advice: str | None = None,
        hint: str | None = None,
        how_to_see_why: str | None = None,
        store_causes: Iterable[str] = (),
    ) -> None:
        reason = message if message.strip() else type(self).__name__
        parts = (reason, advice, hint, how_to_see_why)
        super().__init__("\n".join(part for part in parts if part))
        self.reason = reason
        # unlike the hint, it still holds when the store cannot be read
        self.advice = advice
        self.hint = hint
        self.how_to_see_why = how_to_see_why
        self.debug_commands = tuple(how_to_see_why.splitlines()[-1:]) if how_to_see_why else ()
        self.store_causes = tuple(store_causes)

    def without_hint(self) -> "SecretError":
        if not self.hint:
            return self
        return SecretError(
            self.reason,
            advice=self.advice,
            how_to_see_why=self.how_to_see_why,
            store_causes=self.store_causes,
        )


class FetchDeclinedError(SecretError):
    def __init__(
        self,
        key: str | None = None,
        message: str | None = None,
        *,
        advice: str | None = None,
        hint: str | None = None,
        hint_when_stored: str | None = None,
        store_causes: Iterable[str] = (),
        stored: bool = False,
        expired: bool = False,
    ) -> None:
        subject = "Secret" if key is None else f"Secret '{key}'"
        super().__init__(
            message or f"{subject} not set: no value given and none saved.",
            advice=advice,
            hint=hint,
            store_causes=store_causes,
        )
        self.key = key
        self.hint_when_stored = hint_when_stored
        self.stored = stored
        self.expired = expired

    def without_hint(self) -> "FetchDeclinedError":
        return FetchDeclinedError(
            self.key,
            self.reason,
            advice=self.advice,
            store_causes=self.store_causes,
            stored=self.stored,
            expired=self.expired,
        )


@dataclass(frozen=True)
class FetchFn(ABC, Generic[T_co]):
    """Abstract base for structured fetch functions.

    Carries the cache ``key`` it fetches for (mirrors ``RefreshableCache.key``).
    Subclasses are frozen dataclasses that add fetch parameters
    and implement __call__ to return the fetched value::

        @dataclass(frozen=True)
        class MyFetch(FetchFn[str]):
            project_id: str
            secret_id: str

            def __call__(self) -> str:
                return fetch_secret(self.project_id, self.secret_id)
    """

    key: str

    # a dry run calls this in place of a fetch: raise here what would stop one before it starts
    def check_fetch(self) -> None: ...

    @abstractmethod
    def __call__(self) -> T_co: ...


@dataclass(frozen=True)
class NullFetchFn(FetchFn[T_co]):
    """FetchFn that always returns None. Use as a no-op fetch placeholder.

    Generic over T_co: subscript to declare the cached value type so the cache
    can infer it, e.g. ``NullFetchFn[str | None](key)``. The value is always
    None at runtime.
    """

    def __call__(self) -> T_co:
        return cast(T_co, None)


@dataclass(frozen=True)
class CallableFetchFn(FetchFn[T_co]):
    """FetchFn that delegates to an arbitrary callable.

    Generic over T_co: subscript to declare the cached value type, e.g.
    ``CallableFetchFn[str | None](key, fetch=some_callable)``. The callable is
    invoked (no args) on every cache fill.
    """

    fetch: Callable[[], T_co]

    def __call__(self) -> T_co:
        return self.fetch()


def exported_value(name: str) -> str | None:
    value = os.environ.get(name, "")
    return value if value.strip() else None


class NoValueError(SecretError):
    def __init__(self, key: str) -> None:
        super().__init__(f"fnox has no value for '{key}'. Check its entry in fnox.toml.")
        self.key = key


def empty_in_remote_error(key: str, *, store_causes: Iterable[str] = ()) -> SecretError:
    return SecretError(
        f"Secret '{key}' is empty in the remote or, with fnox, in its `default` in fnox.toml. "
        "Give it a value there, then run the same command again.",
        store_causes=store_causes,
    )


def empty_value_error(key: str, *, hint: str | None = None) -> SecretError:
    return SecretError(f"Could not save '{key}': the value is empty.", hint=hint)


def can_prompt() -> bool:
    return sys.stdin is not None and sys.stdin.isatty()


def decode_value(key: str, data: bytes, source: str) -> str:
    try:
        return data.decode()
    except UnicodeDecodeError:
        raise SecretError(f"Could not save '{key}': {source} is not UTF-8 text.") from None


def ask_hidden(key: str, text: str) -> str:
    if sys.stdin is None:
        return ""
    if sys.platform == "win32":
        try:
            return typer.prompt(text, default="", show_default=False, hide_input=True, err=True)
        except Abort as e:
            # typer raises Abort for Ctrl-C and for the end of input
            if isinstance(e.__context__, KeyboardInterrupt):
                raise KeyboardInterrupt from None
            raise
    controls = termios.tcgetattr(sys.stdin.fileno())[6]
    typed = _read_hidden(f"{text}: ").replace(PASTE_START, b"").replace(PASTE_END, b"")
    if CTRL_D in typed:
        raise Abort()
    line = decode_value(key, typed, "the input").replace("\r", "\n").rstrip("\n")
    if "\n" in line:
        raise SecretError(
            f"Could not save '{key}': the prompt takes one line, and the input has several. "
            f"Pipe the value in: `some-command | bake secret set {key}`."
        )
    return _without_erased(line, controls)


def _read_hidden(prompt: str) -> bytes:
    fd = sys.stdin.fileno()
    before = termios.tcgetattr(fd)
    hidden = termios.tcgetattr(fd)
    # line mode would cut a long line, at 1024 bytes on macOS
    hidden[3] &= ~(termios.ICANON | termios.ECHO)
    hidden[6][termios.VMIN] = 1
    hidden[6][termios.VTIME] = 0
    for key in SUSPEND_KEYS:
        # after a suspend, the shell's `fg` turns echo back on
        hidden[6][key] = bytes([os.fpathconf(fd, "PC_VDISABLE")])
    typed = b""
    try:
        termios.tcsetattr(fd, termios.TCSAFLUSH, hidden)
        # stdout may be captured, as in $(bake secret get KEY)
        typer.echo(f"{MARK_PASTES}{prompt}", nl=False, err=True)
        while not _has_ended(typed):
            typed += _read_some(fd)
        while select.select([fd], [], [], SECONDS_BETWEEN_PASTED_LINES)[0]:
            typed += _read_some(fd)
    except EOFError:
        raise Abort() from None
    finally:
        termios.tcsetattr(fd, termios.TCSAFLUSH, before)
        typer.echo(STOP_MARKING_PASTES, err=True)
    return typed


def _read_some(fd: int) -> bytes:
    if data := os.read(fd, 4096):
        return data
    raise EOFError


def _has_ended(typed: bytes) -> bool:
    is_inside_paste = typed.rfind(PASTE_START) > typed.rfind(PASTE_END)
    return not is_inside_paste and any(end in typed for end in (b"\r", b"\n", CTRL_D))


def _without_erased(line: str, controls: list[bytes]) -> str:
    erase, erase_word, erase_line = (
        controls[name].decode("latin-1")
        for name in (termios.VERASE, termios.VWERASE, termios.VKILL)
    )
    suspends = {controls[key].decode("latin-1") for key in SUSPEND_KEYS}
    kept = ""
    for char in line:
        if char in suspends:
            continue
        if char == erase:
            kept = kept[:-1]
        elif char == erase_word:
            words = kept.split()
            kept = kept.rstrip().removesuffix(words[-1]) if words else ""
        elif char == erase_line:
            kept = ""
        else:
            kept += char
    return kept


@dataclass(frozen=True)
class UserInputFetchFn(FetchFn[str]):
    """FetchFn whose source is the env var named ``key`` when it is set,
    otherwise the user typing the value (hidden input).

    A blank env value counts as not set. Blank input or no terminal declines, so refresh keeps
    the stored value. ``label`` defaults to the ``key``.
    """

    label: str | None = None
    can_skip: bool = field(default=False, kw_only=True)

    def _no_terminal_hint(self) -> str:
        return "run this command in an interactive terminal to set it"

    def can_answer(self) -> bool:
        return exported_value(self.key) is not None or can_prompt()

    def __call__(self) -> str:
        if value := exported_value(self.key):
            return value
        label = self.label or self.key
        if not can_prompt():
            console.warning(
                f"{self.key} needs a terminal to prompt for {label}; {self._no_terminal_hint()}"
            )
            raise FetchDeclinedError(self.key)
        if_empty = "skip" if self.can_skip else "stop, nothing is saved"
        value = ask_hidden(self.key, f"Paste your {label} (empty to {if_empty})")
        if not value.strip():
            raise FetchDeclinedError(self.key)
        return value
