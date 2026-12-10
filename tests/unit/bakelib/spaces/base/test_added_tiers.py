from typing import Any
from unittest.mock import patch

import pytest

from bake import Context
from bake.utils.settings import bake_settings
from bakelib import LintStep, LintSteps, SetupDevStep, SetupDevSteps, UpdateStep, UpdateSteps
from tests.utils.stepped import SteppedSpace, commands_ran, echo, invoke


class MediumSpace(SteppedSpace):
    def _get_lint_steps(self, **options: object) -> LintSteps:
        return (
            super()
            ._get_lint_steps(**options)
            .add_tier("medium", after="fast")
            .add({"medium-check": LintStep(echo(self, "medium-check"), tier="medium", at="check")})
        )

    def _get_setup_dev_steps(self, **options: object) -> SetupDevSteps:
        return (
            super()
            ._get_setup_dev_steps(**options)
            .add_tier("cheap", before="project")
            .add_phase("first", before="pre")
            .add({"cheap-a": SetupDevStep(echo(self, "cheap-a"), tier="cheap", at="first")})
        )

    def _get_update_steps(self, **options: object) -> UpdateSteps:
        return (
            super()
            ._get_update_steps(**options)
            .add_tier("cheap", before="project")
            .add({"cheap-a": UpdateStep(echo(self, "cheap-a"), tier="cheap", at="pre")})
        )


class MediumDefaultSpace(MediumSpace):
    def _get_lint_steps(self, **options: object) -> LintSteps:
        return super()._get_lint_steps(**options).set_default_tier("medium")


def _lint_ran(
    capsys: pytest.CaptureFixture, ctx: Context, space: SteppedSpace, **kwargs: Any
) -> list[str]:
    with ctx:
        space.lint(**kwargs)
    return commands_ran(capsys.readouterr().err)


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({}, ["format-a", "check-a", "check-b"]),
        ({"slow": 1}, ["format-a", "check-a", "check-b", "medium-check"]),
        ({"slow": 2}, ["format-a", "check-a", "slow-check", "check-b", "medium-check"]),
        ({"tier": ["medium"]}, ["medium-check"]),
        ({"all_tiers": True}, ["format-a", "check-a", "slow-check", "check-b", "medium-check"]),
    ],
)
def test_lint_selects_a_step_on_an_added_tier_by_its_place_in_the_order(
    kwargs: dict[str, Any], expected: list[str], real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    assert _lint_ran(capsys, real_ctx, MediumSpace(), **kwargs) == expected


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({}, ["format-a", "check-a", "check-b", "medium-check"]),
        ({"fast": 1}, ["format-a", "check-a", "check-b"]),
    ],
)
def test_lint_default_changed_to_an_added_tier_selects_it_in_a_plain_run(
    kwargs: dict[str, Any], expected: list[str], real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    assert _lint_ran(capsys, real_ctx, MediumDefaultSpace(), **kwargs) == expected


def test_lint_cli_takes_an_added_tier(real_ctx: Context) -> None:
    result = invoke(MediumSpace(), ["lint", "--tier", "medium"], real_ctx)

    assert result.exit_code == 0
    assert commands_ran(result.output) == ["medium-check"]


def test_lint_plan_shows_an_added_tier_in_the_tier_line_and_the_table(real_ctx: Context) -> None:
    result = invoke(MediumSpace(), ["lint", "-s", "--plan"], real_ctx)

    assert result.exit_code == 0
    lines = result.output.splitlines()
    assert lines[0] == "TIERS  ● fast  ● medium  ○ slow"
    assert [line.split() for line in lines[3:]] == [
        ["format", "format-a", "fast", "-", "yes"],
        ["check", "check-a", "fast", "-", "yes"],
        ["slow-check", "slow", "-", "no"],
        ["check-b", "fast", "-", "yes"],
        ["medium-check", "medium", "-", "yes"],
    ]


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"fast": 3}, ["cheap-a"]),
        ({"fast": 2}, ["cheap-a", "pre", "project-a", "project-b"]),
        ({"tier": ["cheap"]}, ["cheap-a"]),
    ],
)
def test_setup_dev_selects_a_step_on_a_tier_added_before_the_first_at_its_own_first_phase(
    kwargs: dict[str, Any], expected: list[str], real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx, patch.object(bake_settings, "platform", "macos"):
        MediumSpace().setup_dev(**kwargs)

    assert commands_ran(capsys.readouterr().err) == expected


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"fast": 3}, ["cheap-a"]),
        ({"tier": ["cheap", "tools"]}, ["cheap-a", "tools-anchor", "tools-a"]),
    ],
)
def test_update_selects_a_step_on_an_added_tier(
    kwargs: dict[str, Any], expected: list[str], real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx, patch.object(bake_settings, "platform", "macos"):
        MediumSpace().update(**kwargs)

    assert commands_ran(capsys.readouterr().err) == expected
