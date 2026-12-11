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


def base_init_steps() -> Steps[InitStep]:
    return Steps(phases=INIT_PHASES)


def run_init_steps(steps: Steps[Step]) -> None:
    for name, step in steps.items():
        if set_fields := _run_only_fields_set(step):
            raise StepsError(_run_only_message(f"Init step {name!r}", set_fields))
    for batch in steps.run_order():
        for name in batch:
            outcome = steps[name].run()
            if isinstance(outcome, Skip | Warn):
                raise StepsError(
                    f"Init step {name!r} returned {type(outcome).__name__}: an init step passes "
                    "or raises. Skip and Warn are allowed only in lazy-init steps."
                )
