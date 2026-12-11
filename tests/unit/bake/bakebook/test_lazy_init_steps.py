from collections.abc import Callable

import pytest
from pydantic import PrivateAttr

from bake import Bakebook, LazyInitStep, Skip, Step, StepOutcome, Steps, StepsError, Warn


class Recording(Bakebook):
    _ran: list[str] = PrivateAttr(default_factory=list)

    def _record(self, name: str) -> Callable[[], None]:
        return lambda: self._ran.append(name)

    def setup_logging(self) -> None:
        self._ran.append("setup_logging")


class Heavy(Recording):
    def _get_lazy_init_steps(self) -> Steps[LazyInitStep]:
        return super()._get_lazy_init_steps().add({"heavy": LazyInitStep(self._record("heavy"))})


class TestOrder:
    def test_a_lazy_init_step_runs_after_lazy_setup_logging_by_default(self) -> None:
        bb = Heavy()
        assert bb._ran == []

        bb.lazy_init()

        assert bb._ran == ["setup_logging", "heavy"]

    def test_a_child_step_placed_before_lazy_setup_logging_runs_first(self) -> None:
        class Quiet(Heavy):
            def _get_lazy_init_steps(self) -> Steps[LazyInitStep]:
                steps = super()._get_lazy_init_steps()
                steps.add({"quiet_stdout": LazyInitStep(self._record("quiet_stdout"))})
                return steps.extend("lazy_setup_logging", after="quiet_stdout")

        bb = Quiet()
        bb.lazy_init()

        assert bb._ran == ["quiet_stdout", "setup_logging", "heavy"]

    def test_lazy_init_runs_the_steps_once(self) -> None:
        bb = Heavy()

        bb.lazy_init()
        bb.lazy_init()

        assert bb._ran == ["setup_logging", "heavy"]


class TestChildEdits:
    def test_a_replaced_step_runs_the_child_function_in_its_place(self) -> None:
        class Replacing(Heavy):
            def _get_lazy_init_steps(self) -> Steps[LazyInitStep]:
                return super()._get_lazy_init_steps().replace("heavy", run=self._record("light"))

        bb = Replacing()
        bb.lazy_init()

        assert bb._ran == ["setup_logging", "light"]

    def test_a_removed_step_does_not_run(self) -> None:
        class Removing(Heavy):
            def _get_lazy_init_steps(self) -> Steps[LazyInitStep]:
                return super()._get_lazy_init_steps().remove("lazy_setup_logging")

        bb = Removing()
        bb.lazy_init()

        assert bb._ran == ["heavy"]

    @pytest.mark.parametrize(
        "edit",
        [
            lambda steps: steps.remove("lazy_setup_loging"),
            lambda steps: steps.replace("lazy_setup_loging", run=lambda: None),
            lambda steps: steps.extend("heavy", after="lazy_setup_loging"),
        ],
        ids=["remove", "replace", "extend-after"],
    )
    def test_a_wrong_step_name_raises(self, edit: Callable[[Steps[LazyInitStep]], object]) -> None:
        class Wrong(Heavy):
            def _get_lazy_init_steps(self) -> Steps[LazyInitStep]:
                steps = super()._get_lazy_init_steps()
                edit(steps)
                return steps

        with pytest.raises(StepsError, match=r"'lazy_setup_loging'.*Did you mean"):
            Wrong().lazy_init()


def _returning(bb: Recording, name: str, outcome: StepOutcome) -> Callable[[], StepOutcome]:
    def run() -> StepOutcome:
        bb._ran.append(name)
        return outcome

    return run


class TestOutcomes:
    def test_warn_shows_a_warning_naming_the_step_and_later_steps_run(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        class Warning(Heavy):
            def _get_lazy_init_steps(self) -> Steps[LazyInitStep]:
                steps = super()._get_lazy_init_steps()
                steps.add(
                    {"auth": LazyInitStep(_returning(self, "auth", Warn("token expires [soon]")))}
                )
                return steps.extend("heavy", after="auth")

        bb = Warning()
        bb.lazy_init()

        assert bb._ran == ["setup_logging", "auth", "heavy"]
        err = capsys.readouterr().err
        assert "Lazy-init step 'auth': token expires [soon]" in err

    def test_skip_is_quiet_and_later_steps_run(self, capsys: pytest.CaptureFixture[str]) -> None:
        class Skipping(Heavy):
            def _get_lazy_init_steps(self) -> Steps[LazyInitStep]:
                steps = super()._get_lazy_init_steps()
                steps.add({"auth": LazyInitStep(_returning(self, "auth", Skip("no token")))})
                return steps.extend("heavy", after="auth")

        bb = Skipping()
        bb.lazy_init()

        assert bb._ran == ["setup_logging", "auth", "heavy"]
        assert capsys.readouterr().err == ""

    def test_a_raising_step_fails_and_lazy_init_runs_again_on_the_next_call(self) -> None:
        error = RuntimeError("cannot reach the registry")

        class Raising(Heavy):
            _fail: bool = PrivateAttr(default=True)

            def _get_lazy_init_steps(self) -> Steps[LazyInitStep]:
                return super()._get_lazy_init_steps().add({"registry": LazyInitStep(self._reach)})

            def _reach(self) -> None:
                if self._fail:
                    raise error

        bb = Raising()
        with pytest.raises(RuntimeError) as raised:
            bb.lazy_init()
        assert raised.value is error

        bb._fail = False
        bb.lazy_init()
        bb.lazy_init()

        assert bb._ran == ["setup_logging", "heavy", "setup_logging", "heavy"]


RUN_ONLY_FIELDS = {
    "tier": "fast",
    "parallel": True,
    "machine_lock": "uv",
    "interactive": True,
    "nested_rows": ("row",),
}


class TestRunOnlyFields:
    @pytest.mark.parametrize(("field", "value"), RUN_ONLY_FIELDS.items())
    def test_a_lazy_init_step_that_sets_one_raises_when_declared(
        self, field: str, value: object
    ) -> None:
        with pytest.raises(StepsError, match=rf"A lazy-init step cannot set {field}="):
            LazyInitStep(lambda: None, **{field: value})  # ty: ignore[invalid-argument-type]

    # a tier is refused by the collection itself: lazy-init steps have no tiers
    @pytest.mark.parametrize(
        ("field", "value"),
        [(key, value) for key, value in RUN_ONLY_FIELDS.items() if key != "tier"],
    )
    def test_a_plain_step_that_sets_one_raises_naming_it(self, field: str, value: object) -> None:
        step = Step(lambda: None, **{field: value})  # ty: ignore[invalid-argument-type]

        class Plain(Recording):
            def _get_lazy_init_steps(self) -> Steps[LazyInitStep]:
                return super()._get_lazy_init_steps().add({"plain": step})  # ty: ignore[invalid-argument-type]

        with pytest.raises(StepsError, match=rf"Lazy-init step 'plain' cannot set {field}="):
            Plain().lazy_init()


class TestOldStyleOverride:
    def test_a_lazy_init_override_without_super_keeps_its_own_behaviour(self) -> None:
        class OldStyle(Heavy):
            def lazy_init(self) -> None:
                self._ran.append("own")

        bb = OldStyle()
        bb.lazy_init()
        bb.lazy_init()

        assert bb._ran == ["own"]

    def test_a_lazy_init_override_with_super_runs_the_steps_first(self) -> None:
        class Chained(Heavy):
            def lazy_init(self) -> None:
                super().lazy_init()
                self._ran.append("own")

        bb = Chained()
        bb.lazy_init()

        assert bb._ran == ["setup_logging", "heavy", "own"]
