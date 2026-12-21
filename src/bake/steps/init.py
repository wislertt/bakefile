from collections.abc import Callable
from dataclasses import dataclass, fields

from bake.steps.steps import Skip, Step, Steps, StepsError, Warn

INIT_PHASES = ("set", "resolve", "validate")
RUN_ONLY_FIELDS = (
    "tier",
    "parallel",
    "machine_lock",
    "interactive",
    "fold",
    "nested_rows",
    "companion",
)


def _check_run_only_fields(subject: str, step: Step) -> None:
    defaults = {field.name: field.default for field in fields(Step)}
    if set_fields := [name for name in RUN_ONLY_FIELDS if getattr(step, name) != defaults[name]]:
        named = ", ".join(f"{name}=" for name in set_fields)
        raise StepsError(
            f"{subject} cannot set {named}: it runs alone, on no tier, "
            "and only a stepped command's step reads that."
        )


@dataclass(frozen=True)
class InitStep(Step):
    def __post_init__(self) -> None:
        super().__post_init__()
        _check_run_only_fields("An InitStep", self)


def base_init_steps() -> Steps[InitStep]:
    return Steps(phases=INIT_PHASES)


def base_lazy_init_steps(setup_logging: Callable[[], None]) -> Steps[InitStep]:
    return Steps({"lazy_setup_logging": InitStep(setup_logging)})


def _run(kind: str, steps: Steps[InitStep], on_outcome: Callable[[str, object], None]) -> None:
    for name, step in steps.items():
        _check_run_only_fields(f"{kind} {name!r}", step)
    for batch in steps.run_order():
        for name in batch:
            on_outcome(name, steps[name].run())


def _refuse_skip_and_warn(name: str, outcome: object) -> None:
    if isinstance(outcome, Skip | Warn):
        raise StepsError(
            f"Init step {name!r} returned {type(outcome).__name__}: an init step passes "
            "or raises. Skip and Warn are allowed only in lazy-init steps."
        )


def _show_warn(name: str, outcome: object) -> None:
    if not isinstance(outcome, Warn):
        return
    from bake._typer_compat import get_current_context  # pre-3.15-lazy
    from bake.cli.common.context import Context  # pre-3.15-lazy
    from bake.steps.runner import warning_output  # pre-3.15-lazy
    from bake.ui import console  # pre-3.15-lazy

    message = f"Lazy-init step {name!r}: {outcome.message}"
    ctx = get_current_context(silent=True)
    # without the CLI there is no run summary to print it at the end
    if not isinstance(ctx, Context):
        console.warning(message, **console.VERBATIM)
        return
    ctx.summary.warning(
        "\n".join([message, *([outcome.hint] if outcome.hint else [])]),
        markup=False,
        output=tuple(warning_output(outcome.output)),
    )


def run_init_steps(steps: Steps[InitStep]) -> None:
    _run("Init step", steps, _refuse_skip_and_warn)


def run_lazy_init_steps(steps: Steps[InitStep]) -> None:
    _run("Lazy-init step", steps, _show_warn)
