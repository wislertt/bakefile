import os
import sys
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Generic, TypeVar, cast

import typer

from bake._typer_compat import ClickException
from bake.ui import console

T_co = TypeVar("T_co", covariant=True)


class RefreshNeededError(Exception):
    """Raised when a cached value needs to be refreshed."""


class SecretError(ClickException):
    def __init__(
        self, message: str, *, hint: str | None = None, store_causes: Iterable[str] = ()
    ) -> None:
        super().__init__(f"{message}\n{hint}" if hint else message)
        self.reason = message
        self.hint = hint
        self.store_causes = tuple(store_causes)

    def without_hint(self) -> "SecretError":
        return SecretError(self.reason, store_causes=self.store_causes) if self.hint else self


class FetchDeclinedError(SecretError):
    def __init__(
        self,
        key: str | None = None,
        message: str | None = None,
        *,
        store_causes: Iterable[str] = (),
    ) -> None:
        subject = "Secret" if key is None else f"Secret '{key}'"
        super().__init__(
            message or f"{subject} not set: no value given and none stored.",
            store_causes=store_causes,
        )
        self.key = key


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


def can_prompt() -> bool:
    return sys.stdin.isatty()


@dataclass(frozen=True)
class UserInputFetchFn(FetchFn[str]):
    """FetchFn whose source is the env var named ``key`` when it is set,
    otherwise the user typing the value (hidden input).

    With no env value, empty input or no terminal declines, so refresh keeps
    the stored value. ``label`` defaults to the ``key``.
    """

    label: str | None = None

    def _no_terminal_hint(self) -> str:
        return "run this command in an interactive terminal to set it"

    def __call__(self) -> str:
        if value := os.environ.get(self.key):
            return value
        label = self.label or self.key
        if not can_prompt():
            console.warning(
                f"{self.key} needs a terminal to prompt for {label}; {self._no_terminal_hint()}"
            )
            raise FetchDeclinedError(self.key)
        value = typer.prompt(
            f"Paste your {label} (empty to skip)",
            default="",
            show_default=False,
            hide_input=True,
        )
        if not value:
            raise FetchDeclinedError(self.key)
        return value
