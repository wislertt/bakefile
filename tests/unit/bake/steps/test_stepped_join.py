from typing import Annotated

import pytest
import typer

from bake import Bakebook, Context, Step, Steps, stepped_command
from tests.utils.stepped import (
    commands_ran,
    echo,
    failing,
    invoke,
    plain_text,
    plan_every_stepped_command,
)

VersionOption = Annotated[str | None, typer.Option(help="Version")]
RegistryOption = Annotated[str, typer.Option(help="Registry to upload to")]


class Library(Bakebook):
    def _resolve_version(self, version: str | None) -> str:
        return version or "0.1.0"

    @stepped_command(help="Build the wheel")
    def build(self, version: VersionOption = None) -> Steps[Step]:
        return self._get_build_steps(self._resolve_version(version))

    def _get_build_steps(self, version: str) -> Steps[Step]:
        return Steps(
            {
                "clean": Step(echo(self, "clean"), tier="fast", at="prepare"),
                "wheel": Step(echo(self, f"wheel-{version}"), tier="fast", at="compile"),
                "wheel-check": Step(echo(self, "wheel-check"), tier="slow", at="check"),
            },
            phases=("prepare", "compile", "check"),
            tiers=("fast", "slow"),
            default_tier="fast",
        )

    @stepped_command(help="Upload what build made")
    def deploy(
        self, version: VersionOption = None, registry: RegistryOption = "pypi"
    ) -> Steps[Step]:
        return self._get_deploy_steps(self._resolve_version(version), registry)

    def _get_deploy_steps(self, version: str, registry: str) -> Steps[Step]:
        return Steps(
            {
                "upload": Step(echo(self, f"upload-{version}-{registry}")),
                "tag": Step(echo(self, f"tag-{version}")),
            }
        )

    @stepped_command(help="Build, then deploy", fail_fast=True)
    def bd(self, version: VersionOption = None, registry: RegistryOption = "pypi") -> Steps[Step]:
        version = self._resolve_version(version)
        return Steps.join(self.build(version), self.deploy(version, registry))


def test_plan_of_a_joined_command_prefixes_the_member_phases(real_ctx: Context) -> None:
    result = invoke(Library(), ["bd", "--plan"], real_ctx)

    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == [
        "TIERS  ● fast  ○ slow",
        "",
        "PHASE            STEP         TIER  WAITS FOR  SELECTED",
        "build:prepare    clean        fast  -          yes",
        "build:compile    wheel        fast  -          yes",
        "build:check      wheel-check  slow  -          no",
        "deploy           upload       fast  -          yes",
        "                 tag          fast  -          yes",
    ]
    assert commands_ran(result.output) == []


@pytest.mark.parametrize("flags", [[], ["-s"], ["-f"], ["-a"]], ids=["default", "s", "f", "a"])
def test_a_joined_command_runs_what_its_members_run_in_turn(
    flags: list[str], real_ctx: Context
) -> None:
    alone = [
        commands_ran(invoke(Library(), [name, *flags, "--version", "2.0"], real_ctx).output)
        for name in ("build", "deploy")
    ]

    result = invoke(Library(), ["bd", *flags, "--version", "2.0"], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == alone[0] + alone[1]
    *_, tally = real_ctx.summary.entries
    assert plain_text(tally).startswith(f"bd  {len(alone[0]) + len(alone[1])} passed")


class Clash(Library):
    def _get_deploy_steps(self, version: str, registry: str) -> Steps[Step]:
        return super()._get_deploy_steps(version, registry).add({"clean": Step(echo(self, "rm"))})


@pytest.mark.parametrize("flags", [[], ["--plan"]], ids=["run", "plan"])
def test_a_step_name_in_two_member_commands_fails_the_joined_command_with_exit_2(
    flags: list[str], real_ctx: Context
) -> None:
    result = invoke(Clash(), ["bd", *flags], real_ctx)

    assert result.exit_code == 2
    assert commands_ran(result.output) == []
    assert " ".join(result.output.split()).endswith(
        "Step 'clean' is in both 'build' and 'deploy', so they cannot be joined. "
        "Rename one of the two after what it serves."
    )


class Child(Library):
    def _get_build_steps(self, version: str) -> Steps[Step]:
        sdist = Step(echo(self, "sdist"), tier="fast", at="compile")
        return super()._get_build_steps(version).add({"sdist": sdist})

    def bd(self, version: VersionOption = None, registry: RegistryOption = "pypi") -> Steps[Step]:
        return (
            super()
            .bd(version, registry)
            .add_phase("gate", after="build:check")
            .add({"approve": Step(echo(self, "approve"), tier="fast", at="gate")})
            .add_tier("release", after="slow")
            .replace("tag", tier="release")
        )

    @stepped_command(help="Build, deploy, then verify", fail_fast=True)
    def ship(self, version: VersionOption = None) -> Steps[Step]:
        verify = self.verify()
        return Steps.join(
            self.bd(version), verify, tiers=("fast", "slow", "release"), default_tier="release"
        )

    @stepped_command(help="Check the deployed version")
    def verify(self) -> Steps[Step]:
        return Steps({"smoke": Step(echo(self, "smoke"))})

    @stepped_command(help="Deploy alone")
    def release(self) -> Steps[Step]:
        return Steps.join(self.deploy())


def test_a_member_changed_through_its_builder_carries_into_the_joined_command(
    real_ctx: Context,
) -> None:
    result = invoke(Child(), ["bd"], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == [
        "clean",
        "wheel-0.1.0",
        "sdist",
        "approve",
        "upload-0.1.0-pypi",
    ]


def test_a_joined_command_is_a_member_command_with_its_phases_prefixed_again(
    real_ctx: Context,
) -> None:
    result = invoke(Child(), ["ship", "--plan"], real_ctx)

    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == [
        "TIERS  ● fast  ● slow  ● release",
        "",
        "PHASE               STEP         TIER     WAITS FOR  SELECTED",
        "bd:build:prepare    clean        fast     -          yes",
        "bd:build:compile    wheel        fast     -          yes",
        "                    sdist        fast     -          yes",
        "bd:build:check      wheel-check  slow     -          yes",
        "bd:gate             approve      fast     -          yes",
        "bd:deploy           upload       fast     -          yes",
        "                    tag          release  -          yes",
        "verify              smoke        fast     -          yes",
    ]


def test_a_join_of_one_member_names_its_phase_after_the_member(real_ctx: Context) -> None:
    result = invoke(Child(), ["release", "--plan"], real_ctx)

    assert result.exit_code == 0, result.output
    assert [line.split()[0] for line in result.output.splitlines()[1:2]] == ["deploy"]


class Failing(Library):
    def _get_build_steps(self, version: str) -> Steps[Step]:
        return super()._get_build_steps(version).replace("wheel", run=failing(1))


@pytest.mark.parametrize(
    ("command", "ran"),
    [("bd", ["clean"]), ("just-build", ["clean", "upload-0.1.0-pypi", "tag-0.1.0"])],
)
def test_fail_fast_is_decided_by_the_command_that_was_run(
    command: str, ran: list[str], real_ctx: Context
) -> None:
    class Both(Failing):
        @stepped_command(help="bd without fail_fast")
        def just_build(self, version: VersionOption = None) -> Steps[Step]:
            return Steps.join(self.build(version), self.deploy(version))

    result = invoke(Both(), [command], real_ctx)

    assert result.exit_code == 1
    assert commands_ran(result.output) == ran


@pytest.mark.parametrize(
    ("bakebook", "failed"),
    [(Library(), {}), (Child(), {}), (Clash(), {"bd": 2})],
    ids=["library", "child", "clash"],
)
def test_planning_every_stepped_command_of_a_bakebook_catches_a_clash(
    bakebook: Bakebook, failed: dict[str, int], real_ctx: Context
) -> None:
    results = plan_every_stepped_command(bakebook, real_ctx)

    assert "bd" in results
    assert {name: code for name, code in results.items() if code} == failed


class FormatsThenDeploys(Library):
    def __init__(self) -> None:
        super().__init__()
        self._ran: list[str] = []

    @stepped_command()
    def tidy(self) -> Steps[Step]:
        def fix() -> None:
            self._ran.append("fix")
            if len(self._ran) == 1:
                raise typer.Exit(1)

        return Steps({"fix": Step(fix, at="format")}, phases=["format"]).rerun_on_failure("format")

    @stepped_command()
    def tidy_twice(self) -> Steps[Step]:
        return Steps.join(self.tidy())


def test_a_member_phase_still_runs_again_after_a_failure_when_joined(real_ctx: Context) -> None:
    bakebook = FormatsThenDeploys()

    result = invoke(bakebook, ["tidy-twice"], real_ctx)

    assert result.exit_code == 0, result.output
    assert bakebook._ran == ["fix", "fix"]
