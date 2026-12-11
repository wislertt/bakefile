from collections.abc import Mapping
from dataclasses import FrozenInstanceError, fields

import pytest

from bake import Step
from bakelib import LINT_TIERS, LintStep, LintSteps
from tests.utils.stepped import documented_first_column


def _noop() -> None: ...


def test_the_stepped_commands_page_lists_every_step_field() -> None:
    documented = [cell.strip("`") for cell in documented_first_column("## A step")]

    assert documented == [field.name for field in fields(Step)]


class TestStep:
    def test_step_defaults_to_alone_with_no_place_lock_or_prompt(self) -> None:
        step = Step(_noop, tier="any")

        assert step.run is _noop
        assert step.tier == "any"
        assert step.at is None
        assert step.after == ()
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

    def test_lint_step_is_slow_unless_marked_fast(self) -> None:
        assert LintStep(_noop).tier == "slow"


A = LintStep(_noop, tier="fast")
B = LintStep(_noop, tier="fast")
C = LintStep(_noop)
NAMES = r"Existing steps: a, b\."


def _lint_steps(steps: Mapping[str, LintStep] | None = None) -> LintSteps:
    return LintSteps(steps, tiers=LINT_TIERS, default_tier="fast")


def _steps() -> LintSteps:
    return _lint_steps({"a": A, "b": B})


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
        assert list(_lint_steps()) == []

    def test_steps_does_not_share_the_mapping_it_was_built_from(self) -> None:
        source = {"a": A}
        steps = _lint_steps(source)

        steps.add({"b": B})

        assert list(source) == ["a"]

    def test_steps_repr_names_its_class_and_steps(self) -> None:
        assert repr(_lint_steps({"a": A})) == f"Steps({{'a': {A!r}}})"


class TestStepsAdd:
    def test_add_appends_in_the_given_order_and_returns_the_collection(self) -> None:
        steps = _steps()

        returned = steps.add({"c": C, "d": A})

        assert returned is steps
        assert list(steps) == ["a", "b", "c", "d"]
        assert steps["c"] is C

    def test_add_under_an_existing_name_fails(self) -> None:
        steps = _steps()

        with pytest.raises(ValueError, match=rf"Step 'b' already exists\. {NAMES}"):
            steps.add({"c": C, "b": C})

        assert list(steps) == ["a", "b"]
        assert steps["b"] is B


class TestStepsReplace:
    def test_replace_with_changes_keeps_every_other_attribute_and_the_position(self) -> None:
        locked = LintStep(_noop, tier="fast", machine_lock="brew", interactive=True)
        steps = _lint_steps({"a": locked, "b": B})

        def other() -> None: ...

        returned = steps.replace("a", run=other)

        assert returned is steps
        assert list(steps) == ["a", "b"]
        assert steps["a"] == LintStep(other, tier="fast", machine_lock="brew", interactive=True)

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
