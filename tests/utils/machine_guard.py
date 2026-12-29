import os
import re
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest

from bake import Context
from bakelib.spaces.base import _tools as tools_module

MISE_FOLDERS = ("MISE_DATA_DIR", "MISE_CACHE_DIR", "MISE_CONFIG_DIR", "MISE_STATE_DIR")

_MACHINE_CHANGING_COMMANDS = re.compile(
    r"^\s*(?:"
    r"brew\b|rustup\b|mise\s+(?:upgrade|install|use|unuse|lock|trust)\b|uv\s+tool\s+upgrade\b"
    r"|uv\s+python\s+(?:install|upgrade)\b"
    r"|uv\s+lock\s+--upgrade\b|uv\s+sync\b|cargo\s+update\b|bun\s+(?:update|install)\b"
    r"|npm\s+(?:update|ci)\b|pre-commit\s+(?:autoupdate|install)\b"
    r"|bakefile\s+(?:lock|sync)\b|actions-up\b|git\s+submodule\s+update\b|bake\b.*\bpost-update\b"
    r")"
)


@pytest.fixture
def allowed_machine_commands() -> tuple[str, ...]:
    return ()


def _runs_in(tmp_path: Path, cwd: Path | str | None) -> bool:
    folders = [Path(cwd or "."), *(Path(os.environ.get(name, os.sep)) for name in MISE_FOLDERS)]
    return all(folder.resolve().is_relative_to(tmp_path.resolve()) for folder in folders)


@pytest.fixture(autouse=True)
def no_real_platform_tools(
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    allowed_machine_commands: tuple[str, ...],
) -> Generator[list[str]]:
    # a test with a context that is not dry must never upgrade this machine's tools or this repo
    reached: list[str] = []

    def refuse(what: str) -> None:
        reached.append(what)
        raise AssertionError(
            f"{what} reached outside a dry run: use the mock context, "
            "or give the test Space its own steps"
        )

    def is_allowed(text: str, cwd: Path | str | None) -> bool:
        words = text.split()
        named = any(words[: len(cmd.split())] == cmd.split() for cmd in allowed_machine_commands)
        # asked for only here: most tests need no tmp_path
        return named and _runs_in(request.getfixturevalue("tmp_path"), cwd)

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
        if (
            not (self.dry_run if dry_run is None else dry_run)
            and _MACHINE_CHANGING_COMMANDS.match(text)
            and not is_allowed(text, kwargs.get("cwd"))
        ):
            refuse(f"`{text}`")
        return real_run(self, cmd, **kwargs)

    monkeypatch.setattr(Context, "run", guarded_run)
    yield reached
    # the step runner turns the refusal into a failed step, so it is raised again here
    assert not reached, f"reached outside a dry run: {', '.join(reached)}"
