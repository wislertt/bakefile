import re
from collections.abc import Mapping, Sequence

import pytest

from bakelib import Step, Steps
from bakelib.spaces.base.steps import StepsError


def _noop() -> None: ...


def member(
    command: str | None,
    steps: Mapping[str, Step],
    *,
    tiers: Sequence[str] = (),
    default_tier: str | None = None,
) -> Steps[Step]:
    collection = Steps(steps, tiers=tiers, default_tier=default_tier)
    collection.command = command
    return collection


def build(tiers: Sequence[str] = ("fast", "slow"), default_tier: str = "fast") -> Steps[Step]:
    return member(
        "build", {"wheel": Step(_noop, tier=tiers[0])}, tiers=tiers, default_tier=default_tier
    )


def verify() -> Steps[Step]:
    return member(
        "verify",
        {"smoke-test": Step(_noop, tier="smoke"), "soak": Step(_noop, tier="soak")},
        tiers=("smoke", "soak"),
        default_tier="smoke",
    )


def test_members_that_share_a_tier_list_give_it_to_the_joined_command() -> None:
    joined = Steps.join(build(), member("deploy", {"upload": Step(_noop)}))

    assert joined.tiers == ("fast", "slow")
    assert joined.default_tier == "fast"
    assert {name: step.tier for name, step in joined.items()} == {
        "wheel": "fast",
        "upload": "fast",
    }


def test_members_whose_tier_lists_differ_are_refused_naming_each_list() -> None:
    with pytest.raises(StepsError) as error:
        Steps.join(build(), verify())

    assert str(error.value) == (
        "The member commands' tiers differ: 'build' has fast, slow (default fast); "
        "'verify' has smoke, soak (default smoke). "
        "Give Steps.join tiers= and default_tier=."
    )


def test_a_different_default_is_a_different_tier_list() -> None:
    package = member(
        "package", {"sdist": Step(_noop, tier="fast")}, tiers=("fast", "slow"), default_tier="slow"
    )

    with pytest.raises(StepsError, match="'package' has fast, slow \\(default slow\\)"):
        Steps.join(build(), package)


def test_stated_tiers_decide_and_a_member_without_tiers_takes_the_first() -> None:
    joined = Steps.join(
        build(),
        verify(),
        member("deploy", {"upload": Step(_noop)}),
        tiers=("fast", "smoke", "slow", "soak"),
        default_tier="slow",
    )

    assert joined.tiers == ("fast", "smoke", "slow", "soak")
    assert joined.default_tier == "slow"
    assert joined["upload"].tier == "fast"
    assert joined["soak"].tier == "soak"


def test_a_step_on_a_tier_outside_the_stated_list_fails_by_name() -> None:
    with pytest.raises(
        StepsError, match=re.escape("Step 'soak' has tier 'soak', which is no tier")
    ):
        Steps.join(build(), verify(), tiers=("fast", "smoke", "slow"), default_tier="slow")


def test_a_default_tier_without_tiers_is_refused() -> None:
    with pytest.raises(
        StepsError, match=re.escape("Steps.join takes default_tier= only with tiers=.")
    ):
        Steps.join(build(), default_tier="fast")


def test_a_collection_straight_from_a_builder_is_refused() -> None:
    with pytest.raises(StepsError) as error:
        Steps.join(build(), member(None, {"upload": Step(_noop)}))

    assert str(error.value) == (
        "Steps.join takes what a stepped command returns, and got steps that no stepped command "
        "returned (upload): call the command, as in self.build(...), "
        "not its builder, as in self._get_build_steps(...)."
    )


def test_a_plain_command_is_refused() -> None:
    with pytest.raises(StepsError) as error:
        Steps.join(build(), None)  # ty: ignore[invalid-argument-type]

    assert str(error.value) == (
        "Steps.join takes what a stepped command returns, and got NoneType: "
        "a plain command is no member command, use its method as a step: Step(self.plan)."
    )


def test_the_same_member_command_twice_is_refused() -> None:
    with pytest.raises(StepsError, match=re.escape("'build' is a member command twice.")):
        Steps.join(build(), build())


def test_a_step_name_in_two_member_commands_is_refused_naming_both() -> None:
    package = member(
        "package", {"wheel": Step(_noop, tier="fast")}, tiers=("fast", "slow"), default_tier="fast"
    )

    with pytest.raises(StepsError) as error:
        Steps.join(build(), package)

    assert str(error.value) == (
        "Step 'wheel' is in both 'build' and 'package', so they cannot be joined. "
        "Rename one of the two after what it serves."
    )
