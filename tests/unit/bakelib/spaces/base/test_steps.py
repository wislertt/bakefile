from collections.abc import Mapping
from dataclasses import FrozenInstanceError
from typing import ClassVar

import pytest

from bakelib.spaces.base.steps import LintStage, LintStep, LintSteps, Step, Steps


def _noop() -> None: ...


class TestStep:
    def test_step_defaults_to_alone_with_no_priority_lock_or_prompt(self) -> None:
        step = Step(_noop, tier="any")

        assert step.run is _noop
        assert step.tier == "any"
        assert step.priority is None
        assert step.parallel is False
        assert step.machine_lock is None
        assert step.interactive is False

    def test_step_is_frozen(self) -> None:
        step = LintStep(_noop)

        with pytest.raises(FrozenInstanceError):
            step.tier = "fast"  # ty: ignore[invalid-assignment]

    def test_interactive_with_parallel_fails_when_the_step_is_built(self) -> None:
        with pytest.raises(ValueError, match="interactive step cannot be parallel"):
            LintStep(_noop, interactive=True, parallel=True)

    def test_lint_stages_leave_gaps(self) -> None:
        assert (LintStage.PRE_FORMAT, LintStage.FORMAT, LintStage.CHECK) == (10, 20, 30)

    def test_lint_step_is_slow_unless_marked_fast(self) -> None:
        assert LintStep(_noop).tier == "slow"

    @pytest.mark.parametrize("tier", ["fast", "slow"])
    def test_lint_step_priority_resolves_to_check_when_unset(self, tier: str) -> None:
        step = LintStep(_noop, tier=tier)  # ty: ignore[invalid-argument-type]

        assert step.priority is None
        assert step.resolved_priority == 30

    def test_explicit_priority_wins_over_the_tier_default(self) -> None:
        assert LintStep(_noop, priority=LintStage.FORMAT + 5).resolved_priority == 25


A = LintStep(_noop, tier="fast")
B = LintStep(_noop, tier="fast")
C = LintStep(_noop)
FORMATTER = LintStep(_noop, tier="fast", priority=LintStage.FORMAT)
NAMES = r"Existing steps: a, b\."


def _steps() -> LintSteps:
    return LintSteps({"a": A, "b": B})


class TestStepsReading:
    def test_steps_reads_like_a_mapping(self) -> None:
        steps = _steps()

        assert steps["a"] is A
        assert list(steps) == ["a", "b"]
        assert "a" in steps
        assert "z" not in steps
        assert len(steps) == 2
        assert list(steps.items()) == [("a", A), ("b", B)]
        assert steps.get("z") is None
        assert isinstance(steps, Mapping)

    def test_steps_is_not_a_dict(self) -> None:
        assert not isinstance(_steps(), dict)

    def test_steps_starts_empty_without_arguments(self) -> None:
        assert list(LintSteps()) == []

    def test_steps_does_not_share_the_mapping_it_was_built_from(self) -> None:
        source = {"a": A}
        steps = LintSteps(source)

        steps.add({"b": B})

        assert list(source) == ["a"]


class TestStepsAdd:
    def test_add_appends_in_the_given_order_and_returns_the_collection(self) -> None:
        steps = _steps()

        returned = steps.add({"c": C, "d": A})

        assert returned is steps
        assert list(steps) == ["a", "b", "c", "d"]
        assert steps["c"] is C

    def test_add_after_places_the_steps_right_after_the_anchor(self) -> None:
        assert list(_steps().add({"c": C, "d": A}, after="a")) == ["a", "c", "d", "b"]

    def test_add_before_places_the_steps_right_before_the_anchor(self) -> None:
        assert list(_steps().add({"c": C, "d": A}, before="b")) == ["a", "c", "d", "b"]

    def test_add_under_an_existing_name_fails(self) -> None:
        steps = _steps()

        with pytest.raises(ValueError, match=rf"Step 'b' already exists\. {NAMES}"):
            steps.add({"c": C, "b": C})

        assert list(steps) == ["a", "b"]
        assert steps["b"] is B

    def test_add_after_an_unknown_anchor_fails(self) -> None:
        with pytest.raises(ValueError, match=rf"No step named 'z'\. {NAMES}"):
            _steps().add({"c": C}, after="z")

    def test_add_before_an_unknown_anchor_fails(self) -> None:
        with pytest.raises(ValueError, match=rf"No step named 'z'\. {NAMES}"):
            _steps().add({"c": C}, before="z")

    def test_add_with_both_anchors_fails(self) -> None:
        with pytest.raises(ValueError, match=rf"Pass after or before, not both\. {NAMES}"):
            _steps().add({"c": C}, after="a", before="b")

    def test_add_at_an_anchor_of_another_priority_fails(self) -> None:
        steps = _steps()

        with pytest.raises(
            ValueError,
            match=r"Step 'fmt' has priority 20 but 'a' has priority 30, "
            rf"so its position would be ignored\. {NAMES}",
        ):
            steps.add({"fmt": FORMATTER}, after="a")

        assert list(steps) == ["a", "b"]

    def test_step_added_after_an_anchor_stays_when_the_anchor_is_removed(self) -> None:
        steps = _steps().add({"c": C}, after="a")

        steps.remove("a")

        assert list(steps) == ["c", "b"]


class TestStepsReplace:
    def test_replace_with_changes_keeps_every_other_attribute_and_the_position(self) -> None:
        locked = LintStep(_noop, tier="fast", priority=15, machine_lock="brew", interactive=True)
        steps = LintSteps({"a": locked, "b": B})

        def other() -> None: ...

        returned = steps.replace("a", run=other)

        assert returned is steps
        assert list(steps) == ["a", "b"]
        assert steps["a"] == LintStep(
            other, tier="fast", priority=15, machine_lock="brew", interactive=True
        )

    def test_replace_with_a_whole_step_restates_it_in_place(self) -> None:
        steps = _steps().replace("a", C)

        assert list(steps) == ["a", "b"]
        assert steps["a"] is C

    def test_replace_under_an_unknown_name_fails(self) -> None:
        with pytest.raises(ValueError, match=rf"No step named 'z'\. {NAMES}"):
            _steps().replace("z", tier="slow")

    def test_replace_with_a_step_and_changes_fails(self) -> None:
        with pytest.raises(ValueError, match=rf"Pass a whole step or changes, not both\. {NAMES}"):
            _steps().replace("a", C, tier="fast")

    def test_replace_with_nothing_fails(self) -> None:
        with pytest.raises(ValueError, match=rf"Pass a whole step or changes\. {NAMES}"):
            _steps().replace("a")

    def test_replacing_the_tier_moves_a_step_unless_its_priority_is_set(self) -> None:
        class StagedStep(Step):
            _default_priorities: ClassVar[Mapping[str, int]] = {"early": 10, "late": 20}

        steps = Steps(
            {
                "moves": StagedStep(_noop, tier="late"),
                "pinned": StagedStep(_noop, tier="late", priority=7),
            }
        )

        steps.replace("moves", tier="early").replace("pinned", tier="early")

        assert steps["moves"].resolved_priority == 10
        assert steps["pinned"].resolved_priority == 7


class TestStepsRemove:
    def test_remove_drops_one_or_more_names_and_returns_the_collection(self) -> None:
        steps = _steps().add({"c": C})

        returned = steps.remove("a", "c")

        assert returned is steps
        assert list(steps) == ["b"]

    def test_remove_under_an_unknown_name_fails_and_removes_nothing(self) -> None:
        steps = _steps()

        with pytest.raises(ValueError, match=rf"No step named 'z'\. {NAMES}"):
            steps.remove("a", "z")

        assert list(steps) == ["a", "b"]
