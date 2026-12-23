import importlib
import io
import ipaddress
import re
import socket
from collections.abc import Callable, Generator
from pathlib import Path
from typing import Any

import keyring
import keyring.backend
import pytest

from bake import Context, console
from bake.cli.common.context import context
from bake.utils.settings import bake_settings
from bakelib.managed_content.testing import STAND_IN_GITIGNORE
from bakelib.spaces.base import BaseSpace
from bakelib.spaces.base import _tools as tools_module
from tests.utils.stepped import NoLive


class _InMemoryKeyring(keyring.backend.KeyringBackend):
    priority = 99

    def __init__(self) -> None:
        self._store: dict[tuple[str, str], str] = {}

    def set_password(self, service: str, username: str, password: str) -> None:
        self._store[(service, username)] = password

    def get_password(self, service: str, username: str) -> str | None:
        return self._store.get((service, username))

    def delete_password(self, service: str, username: str) -> None:
        self._store.pop((service, username), None)


@pytest.fixture(autouse=True)
def isolate_keyring_backend():
    # Unit tests must not touch the OS keychain: xdist workers race on shared entries
    original = keyring.get_keyring()
    keyring.set_keyring(_InMemoryKeyring())
    yield
    keyring.set_keyring(original)


@pytest.fixture(autouse=True)
def offline_gitignore_templates(monkeypatch: pytest.MonkeyPatch) -> None:
    # syncing a managed .gitignore fetches github/gitignore templates; unit tests stay offline
    monkeypatch.setattr(BaseSpace, "_get_gitignore_upstream", lambda _self: STAND_IN_GITIGNORE)


@pytest.fixture(autouse=True)
def no_local_mise_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    # the real lookup reads this checkout's mise config and fails while mise does not trust it
    for target in (
        "bakelib.utils._mise",
        "bakelib.spaces.rust.space",
    ):
        monkeypatch.setattr(f"{target}.local_mise_tools", lambda _ctx, **_: set())
    for target in (
        "bakelib.spaces.github_actions.space",
        "bakelib.spaces.rust._migrations",
        "bakelib.spaces.rust.space",
    ):
        monkeypatch.setattr(f"{target}.mise_file_listing", lambda _ctx, _tool: None)


@pytest.fixture(autouse=True)
def no_git_clean_lookup(monkeypatch: pytest.MonkeyPatch) -> None:
    # clean runs its git lookup even in dry-run, so print it only, as a dry run did before
    def print_only(ctx: Context) -> str:
        return ctx.run(
            "git -c core.quotePath=false clean -fdX -n",
            stream=False,
            capture_output=True,
            dry_run=True,
        ).stdout

    monkeypatch.setattr("bakelib.bakebooks.misc.clean.list_git_clean_candidates", print_only)


@pytest.fixture(autouse=True)
def no_rustup_temp_cleanup(monkeypatch: pytest.MonkeyPatch) -> None:
    # the cleanup rmtrees the real ~/.rustup/tmp and downloads; xdist workers race on them
    monkeypatch.setattr("bakelib.spaces.rust.space._cleanup_rustup_temp_dirs", lambda **_: None)


@pytest.fixture(autouse=True)
def pin_platform(monkeypatch: pytest.MonkeyPatch) -> None:
    # on any other host the unsupported-platform context adds rows to setup-dev and update plans
    monkeypatch.setattr(bake_settings, "platform", "macos")


@pytest.fixture
def log_console(monkeypatch: pytest.MonkeyPatch) -> None:
    # under `bake test` on a terminal the console is interactive; most tests read the log shape
    monkeypatch.setattr(console.err, "is_interactive", False)
    monkeypatch.setattr(bake_settings, "github_actions", False)


@pytest.fixture
def terminal(
    log_console: None, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> io.StringIO:
    # an interactive terminal, where steps fold to rows; capfd swallows the commands' own output
    _ = log_console, capfd
    buf = io.StringIO()
    tty = console.Console(
        file=buf, force_terminal=True, color_system="standard", width=100, legacy_windows=False
    )
    monkeypatch.setattr(console, "err", tty)
    monkeypatch.setattr(console.err, "is_interactive", True)
    monkeypatch.setattr(importlib.import_module("bake.ui.run.step"), "_make_live", NoLive)
    monkeypatch.setattr(importlib.import_module("bake.ui.run.step_batch"), "_make_live", NoLive)
    return buf


@pytest.fixture
def real_ctx(tmp_path: Path, log_console: None) -> Context:
    _ = log_console
    return context(chdir=tmp_path, dry_run=False)


@pytest.fixture(autouse=True)
def isolate_machine_locks(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    # a step with a machine lock must not wait on, or block, a real bake on this machine
    locks_dir = tmp_path_factory.mktemp("machine-locks")
    monkeypatch.setattr("bake.steps.machine_lock.machine_locks_dir", lambda: locks_dir)


# what setup-dev and update run to change the machine or the project's dependencies
_MACHINE_CHANGING_COMMANDS = re.compile(
    r"^\s*(?:"
    r"brew\b|rustup\b|mise\s+(?:upgrade|install|use|unuse|lock)\b|uv\s+tool\s+upgrade\b"
    r"|uv\s+python\s+(?:install|upgrade)\b"
    r"|uv\s+lock\s+--upgrade\b|uv\s+sync\b|cargo\s+update\b|(?:bun|npm)\s+update\b"
    r"|pre-commit\s+autoupdate\b|bakefile\s+(?:lock|sync)\b|actions-up\b"
    r"|git\s+submodule\s+update\b|bake\b.*\bpost-update\b"
    r")"
)


@pytest.fixture(autouse=True)
def no_real_platform_tools(monkeypatch: pytest.MonkeyPatch) -> Generator[list[str]]:
    # a test with a context that is not dry must never upgrade this machine's tools or this repo
    reached: list[str] = []

    def refuse(what: str) -> None:
        reached.append(what)
        raise AssertionError(
            f"{what} reached outside a dry run: use the mock context, "
            "or give the test Space its own steps"
        )

    def guard(name: str) -> None:
        real = getattr(tools_module, name)

        def guarded(ctx: Context) -> None:
            if not ctx.dry_run:
                refuse(name)
            real(ctx)

        monkeypatch.setattr(tools_module, name, guarded)

    for name in ("setup_mise", "install_mise_tools"):
        guard(name)

    real_run = Context.run

    def guarded_run(self: Context, cmd: Any, **kwargs: Any) -> Any:
        dry_run = kwargs.get("dry_run")
        text = cmd if isinstance(cmd, str) else " ".join(map(str, cmd))
        if not (self.dry_run if dry_run is None else dry_run) and _MACHINE_CHANGING_COMMANDS.match(
            text
        ):
            refuse(f"`{text}`")
        return real_run(self, cmd, **kwargs)

    monkeypatch.setattr(Context, "run", guarded_run)
    yield reached
    # the step runner turns the refusal into a failed step, so it is raised again here
    assert not reached, f"reached outside a dry run: {', '.join(reached)}"


def _is_loopback(host: str | bytes | None) -> bool:
    name = host.decode() if isinstance(host, bytes) else host
    if not name or name == "localhost":
        return True
    try:
        return ipaddress.ip_address(name).is_loopback
    except ValueError:
        return False


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> Generator[list[str]]:
    reached: list[str] = []

    def guard(target: Any, name: str, host_of: Callable[..., Any]) -> None:
        real = getattr(target, name)

        def guarded(*args: Any, **kwargs: Any) -> Any:
            host = host_of(*args, **kwargs)
            if not _is_loopback(host):
                reached.append(str(host))
                raise AssertionError(f"a unit test reached the network at {host}: mock the call")
            return real(*args, **kwargs)

        monkeypatch.setattr(target, name, guarded)

    def address_host(_sock: socket.socket, address: Any) -> Any:
        # a Unix socket's address is a path, not a (host, port) tuple
        return address[0] if isinstance(address, tuple) else None

    guard(socket.socket, "connect", address_host)
    guard(socket.socket, "connect_ex", address_host)
    guard(socket, "getaddrinfo", lambda host, *_, **__: host)
    yield reached
    # code under test may swallow the refusal, so it is raised again here
    assert not reached, f"reached the network at: {', '.join(reached)}"
