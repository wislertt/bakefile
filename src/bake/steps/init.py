from collections.abc import Callable
from dataclasses import dataclass, fields

from bake.steps.steps import Skip, Step, Steps, StepsError, Warn

INIT_PHASES = ("set", "resolve", "validate")
# what only a stepped command's run reads: an init step runs alone, untimed and unlisted
RUN_ONLY_FIELDS = ("tier", "parallel", "machine_lock", "interactive", "nested_rows")


def _run_only_fields_set(step: Step) -> list[str]:
    defaults = {field.name: field.default for field in fields(Step)}
    return [name for name in RUN_ONLY_FIELDS if getattr(step, name) != defaults[name]]


def _run_only_message(subject: str, set_fields: list[str]) -> str:
    named = ", ".join(f"{name}=" for name in set_fields)
    return (
        f"{subject} cannot set {named}: it runs alone, on no tier, "
        "and only a stepped command's step reads that."
    )


@dataclass(frozen=True)
class InitStep(Step):
    def __post_init__(self) -> None:
        super().__post_init__()
        if set_fields := _run_only_fields_set(self):
            raise StepsError(_run_only_message("An init step", set_fields))


@dataclass(frozen=True)
class LazyInitStep(Step):
    def __post_init__(self) -> None:
        super().__post_init__()
        if set_fields := _run_only_fields_set(self):
            raise StepsError(_run_only_message("A lazy-init step", set_fields))


def base_init_steps() -> Steps[InitStep]:
    return Steps(phases=INIT_PHASES)


def base_lazy_init_steps(setup_logging: Callable[[], None]) -> Steps[LazyInitStep]:
    return Steps({"lazy_setup_logging": LazyInitStep(setup_logging)})


def _check_run_only_fields(kind: str, steps: Steps[Step]) -> None:
    for name, step in steps.items():
        if set_fields := _run_only_fields_set(step):
            raise StepsError(_run_only_message(f"{kind} {name!r}", set_fields))


def run_lazy_init_steps(steps: Steps[Step]) -> None:
    from bake.ui import console  # pre-3.15-lazy

    _check_run_only_fields("Lazy-init step", steps)
    for batch in steps.run_order():
        for name in batch:
            outcome = steps[name].run()
            if isinstance(outcome, Warn):
                console.warning(f"Lazy-init step {name!r}: {outcome.message}", **console.VERBATIM)


def run_init_steps(steps: Steps[Step]) -> None:
    _check_run_only_fields("Init step", steps)
    for batch in steps.run_order():
        for name in batch:
            outcome = steps[name].run()
            if isinstance(outcome, Skip | Warn):
                raise StepsError(
                    f"Init step {name!r} returned {type(outcome).__name__}: an init step passes "
                    "or raises. Skip and Warn are allowed only in lazy-init steps."
                )
