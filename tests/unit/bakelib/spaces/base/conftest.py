import importlib
import io
from pathlib import Path

import pytest

from bake import Context, console
from bake.cli.common.context import context
from bake.utils.settings import bake_settings
from tests.utils.stepped import NoLive, PlatformSpace

step_module = importlib.import_module("bake.ui.run.step")
step_batch_module = importlib.import_module("bake.ui.run.step_batch")


@pytest.fixture
def log_console(monkeypatch: pytest.MonkeyPatch) -> None:
    # under `bake test` on a terminal the console is interactive; most tests read the log shape
    monkeypatch.setattr(console.err, "is_interactive", False)
    monkeypatch.setattr(bake_settings, "github_actions", False)


@pytest.fixture
def real_ctx(tmp_path: Path, log_console: None) -> Context:
    _ = log_console
    return context(chdir=tmp_path, dry_run=False)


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
    monkeypatch.setattr(step_module, "_make_live", NoLive)
    monkeypatch.setattr(step_batch_module, "_make_live", NoLive)
    return buf


@pytest.fixture
def platform_space() -> PlatformSpace:
    PlatformSpace.seen = []
    return PlatformSpace()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    return repo


@pytest.fixture
def sub(repo: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    sub = repo / "services" / "api"
    sub.mkdir(parents=True)
    monkeypatch.chdir(sub)
    return sub
