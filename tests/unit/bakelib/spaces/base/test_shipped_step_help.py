from unittest.mock import patch

import pytest

from bake import Context
from bake.utils.settings import bake_settings
from bakelib import (
    BaseFactory,
    BaseSpace,
    BunSpace,
    GitHubActionsSpace,
    LocalMarkdownTrackerFactory,
    MintlifySpace,
    NpmSpace,
    RustSpace,
    SubmodulesSpace,
)
from bakelib.spaces.misc.fnox import FnoxSpace
from tests.utils.stepped import (
    ConfiguredDvcSpace,
    ManagedPythonSpace,
    plan_help,
    standalone_bakefile,
)

# named for the tool it runs, or the tool and its subcommand: the name says what it does
TOOL_NAMED = {
    "uv-lock",
    "oxfmt",
    "toml-sort-mise",
    "toml-sort-pyproject",
    "pep723-bakefile-lint",
    "pep723-bakefile-sync",
    "pep723-bakefile-upgrade",
    "ruff-format",
    "ruff-check",
    "ty",
    "deptry",
    "cargo-sort",
    "cargo-fmt",
    "clippy",
    "arbitre",
    "arbitre-online",
    "brew-update",
    "brew-upgrade",
    "brew-cleanup",
    "mise",
    "mise-tools",
    "mise-upgrade",
    "uv-python-install",
    "uv-python-upgrade",
    "uv-tool-upgrade",
    "uv-upgrade",
    "rustup",
    "cargo-update",
    "bun-update",
    "npm-update",
    "actions-up",
    "pre-commit-install",
    "pre-commit-autoupdate",
}


class Factory(LocalMarkdownTrackerFactory, BaseFactory):
    bake_manage_content = True


class Fnox(FnoxSpace[str | None]):
    pass


SHIPPED = pytest.mark.parametrize(
    "space",
    [
        ManagedPythonSpace,
        RustSpace,
        BunSpace,
        NpmSpace,
        GitHubActionsSpace,
        MintlifySpace,
        ConfiguredDvcSpace,
        Fnox,
        SubmodulesSpace,
        Factory,
    ],
    ids=lambda space: space.__name__,
)
COMMANDS = pytest.mark.parametrize("command", ["lint", "setup_dev", "update"])


def _plan(space: BaseSpace, command: str, ctx: Context, capsys: pytest.CaptureFixture) -> str:
    with ctx, standalone_bakefile(ctx, True), patch.object(bake_settings, "platform", "macos"):
        getattr(space, command)(plan=True)
    return capsys.readouterr().out


@SHIPPED
@COMMANDS
def test_a_shipped_step_has_help_only_when_its_name_is_not_a_tools(
    space: type[BaseSpace], command: str, mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    helps = plan_help(_plan(space(), command, mock_ctx, capsys))

    assert {name for name, help in helps.items() if not help} <= TOOL_NAMED
    assert {name for name, help in helps.items() if help}.isdisjoint(TOOL_NAMED)


@pytest.mark.parametrize("command", ["setup_dev", "update"])
def test_the_unsupported_platform_context_shows_its_help_on_its_open_row(
    command: str, mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, patch.object(bake_settings, "platform", "linux"):
        getattr(BaseSpace(), command)(plan=True, all_tiers=True)

    [row] = [line for line in capsys.readouterr().out.splitlines() if "open " in line]
    assert row.split("unsupported-platform", 1)[1].strip() == "Run the platform phase as a dry run"


def test_the_lint_plan_shows_a_subject_steps_help_in_the_help_column(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    helps = plan_help(_plan(BaseSpace(), "lint", mock_ctx, capsys))

    assert helps["expired-migrations"] == "Fail on an expired Migration this project defines"
    assert helps["oxfmt"] == ""
