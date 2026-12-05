import dataclasses
import subprocess
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import KW_ONLY, dataclass
from difflib import get_close_matches
from graphlib import CycleError, TopologicalSorter
from typing import Any, Literal, Self, TypeVar, get_args

CiPhase = Literal["before_tools", "after_install", "after_test"]
CiWorkflow = Literal["test", "lint"]
LintTier = Literal["fast", "slow"]
SetupDevTier = Literal["project", "tools", "platform"]
UpdateTier = SetupDevTier
LINT_CHECKPOINTS = ("pre-format", "format", "check")
LINT_TIERS: tuple[LintTier, ...] = get_args(LintTier)
LINT_DEFAULT_TIER: LintTier = "fast"
PLATFORM_TIER: SetupDevTier = "platform"
TOOLS_TIER: SetupDevTier = "tools"

StepT = TypeVar("StepT", bound="Step")


class StepsError(ValueError):
    pass


@dataclass(frozen=True)
class Skip:
    reason: str


@dataclass(frozen=True)
class Warn:
    message: str
    # what the step's commands printed: cleaned and cut down for the summary
    output: str = ""
    hint: str = ""


# what a step's function returns; any other value, None included, reads as a pass
StepOutcome = Skip | Warn
# a lambda around ctx.run returns its CompletedProcess, which reads as a pass
StepFunction = Callable[[], StepOutcome | subprocess.CompletedProcess[Any] | None]


@dataclass(frozen=True)
class CiStep:
    phase: CiPhase
    text: str
    workflows: frozenset[CiWorkflow] = frozenset({"test", "lint"})
    secrets: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Step:
    run: StepFunction
    _: KW_ONLY
    tier: str | None = None
    at: str | None = None
    after: str | tuple[str, ...] = ()
    # alone unless it says otherwise: a forgotten flag costs speed, not a race
    parallel: bool = False
    machine_lock: str | None = None
    interactive: bool = False
    # the rows it prints under its own, e.g. a foreach's: the plan pads every row to fit them
    nested_rows: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.interactive and self.parallel:
            raise ValueError("An interactive step cannot be parallel: it needs the terminal alone")


@dataclass(frozen=True)
class LintStep(Step):
    _: KW_ONLY
    tier: str = "slow"


@dataclass(frozen=True)
class SetupDevStep(Step):
    _: KW_ONLY
    tier: str = "project"


SETUP_DEV_CHECKPOINTS = ("pre", "platform", "tools", "project", "post")
PROJECT_CHECKPOINT = "project"
# cheapest first: -f drops platform, -ff drops tools too
SETUP_DEV_TIERS: tuple[SetupDevTier, ...] = get_args(SetupDevTier)
SETUP_DEV_DEFAULT_TIER = PLATFORM_TIER


@dataclass(frozen=True)
class UpdateStep(Step):
    _: KW_ONLY
    tier: str = "project"


UPDATE_CHECKPOINTS = SETUP_DEV_CHECKPOINTS
UPDATE_TIERS = SETUP_DEV_TIERS
UPDATE_DEFAULT_TIER = SETUP_DEV_DEFAULT_TIER
# the process boundary: its steps run in `post-update`, on the upgraded code
UPDATE_POST_CHECKPOINT = "post"


def _names(value: str | Sequence[str]) -> tuple[str, ...]:
    return (value,) if isinstance(value, str) else tuple(value)


def _suggest(name: str, options: Iterable[str]) -> str:
    close = get_close_matches(name, list(options), n=1)
    return f" Did you mean {close[0]!r}?" if close else ""


def _placed_next_to(
    kind: Literal["tier", "checkpoint"],
    name: str,
    names: Sequence[str],
    *,
    before: str | None,
    after: str | None,
) -> list[str]:
    listed = f"{kind.capitalize()}s: {', '.join(names) or '(none)'}."
    if before is not None and after is not None:
        raise StepsError(f"Place {kind} {name!r} with before= or after=, not both. {listed}")
    neighbour = after if before is None else before
    if neighbour is None:
        raise StepsError(f"Place {kind} {name!r} with before= or after=. {listed}")
    if name in names:
        raise StepsError(f"{kind.capitalize()} {name!r} already exists. {listed}")
    if neighbour not in names:
        raise StepsError(f"No {kind} named {neighbour!r}.{_suggest(neighbour, names)} {listed}")
    index = names.index(neighbour) + (before is None)
    return [*names[:index], name, *names[index:]]


def _check_not_waiting_for_itself(name: str, waits: Sequence[str]) -> None:
    if name in waits:
        raise StepsError(
            f"Step {name!r} waits for itself. Name only other steps in after=, "
            f"or drop {name!r} from it."
        )


class Steps(Mapping[str, StepT]):
    def __init__(
        self,
        steps: Mapping[str, StepT] | None = None,
        *,
        checkpoints: Sequence[str] = (),
        tiers: Sequence[str] = (),
        default_tier: str | None = None,
    ) -> None:
        for kind, names in (("Checkpoints", checkpoints), ("Tiers", tiers)):
            if repeated := [name for name, count in Counter(names).items() if count > 1]:
                raise StepsError(f"{kind} repeat a name: {', '.join(map(repr, repeated))}.")
        self._tiers: list[str] = list(tiers)
        if not tiers and default_tier is not None:
            raise StepsError(
                f"This command has no tiers, so its default tier cannot be {default_tier!r}."
            )
        if tiers and default_tier is None:
            raise StepsError(
                f"A command with tiers needs a default: give it default_tier=. "
                f"{self._listed_tiers()}"
            )
        if default_tier is not None and default_tier not in tiers:
            raise StepsError(
                f"Default tier {default_tier!r} is no tier.{self._tier_hint(default_tier)}"
            )
        self._default_tier = default_tier
        self._steps: dict[str, StepT] = {}
        self._checkpoints: list[str] = list(checkpoints)
        if steps:
            self.add(steps)

    @property
    def checkpoints(self) -> tuple[str, ...]:
        return tuple(self._checkpoints)

    @property
    def tiers(self) -> tuple[str, ...]:
        return tuple(self._tiers)

    @property
    def default_tier(self) -> str | None:
        return self._default_tier

    def set_default_tier(self, name: str) -> Self:
        self.require_tier(name)
        self._default_tier = name
        return self

    def __getitem__(self, name: str) -> StepT:
        return self._steps[name]

    def __iter__(self) -> Iterator[str]:
        return iter(self._steps)

    def __len__(self) -> int:
        return len(self._steps)

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self._steps!r})"

    def add(self, steps: Mapping[str, StepT]) -> Self:
        for name, step in steps.items():
            if name in self._steps:
                raise self._error(f"Step {name!r} already exists.")
            self._check_place(name, step)
            for other in _names(step.after):
                # steps of one add call may name each other
                if other not in self._steps and other not in steps:
                    others = [step_name for step_name in steps if step_name != name]
                    raise self._missing_wait(name, other, [*self._steps, *others])
        self._steps.update(steps)
        return self

    def replace(self, name: str, step: StepT | None = None, /, **changes: Any) -> Self:
        current = self._require(name)
        if step is not None and changes:
            raise self._error("Pass a whole step or changes, not both.")
        if step is None and not changes:
            raise self._error("Pass a whole step or changes.")
        new = step if step is not None else dataclasses.replace(current, **changes)
        self._check_place(name, new)
        kept = _names(current.after)
        for other in _names(new.after):
            # only new names: a kept wait for a removed step is reported at planning
            if other not in kept and other not in self._steps:
                raise self._missing_wait(name, other, self._steps)
        self._steps[name] = new
        return self

    def remove(self, *names: str) -> Self:
        for name in names:
            self._require(name)
        for name in names:
            self._steps.pop(name, None)
        return self

    def extend(self, name: str, *, after: str | Sequence[str]) -> Self:
        step = self._require(name)
        added = _names(after)
        _check_not_waiting_for_itself(name, added)
        for other in added:
            # checked here, so a misspelt name fails on the line that wrote it
            if other not in self._steps:
                raise self._missing_wait(name, other, self._steps)
        waits = tuple(dict.fromkeys((*_names(step.after), *added)))
        self._steps[name] = dataclasses.replace(step, after=waits)
        return self

    def add_checkpoint(
        self, name: str, *, before: str | None = None, after: str | None = None
    ) -> Self:
        self._checkpoints = _placed_next_to(
            "checkpoint", name, self._checkpoints, before=before, after=after
        )
        return self

    def add_tier(self, name: str, *, before: str | None = None, after: str | None = None) -> Self:
        self._tiers = _placed_next_to("tier", name, self._tiers, before=before, after=after)
        return self

    def waits_for(self, name: str) -> tuple[str, ...]:
        return tuple(dict.fromkeys(_names(self._require(name).after)))

    def run_order(self) -> list[tuple[str, ...]]:
        batches: list[tuple[str, ...]] = []
        for checkpoint in self._checkpoints or [None]:
            members = [name for name, step in self._steps.items() if step.at == checkpoint]
            for ready in self._rounds(members):
                together = tuple(name for name in ready if self._steps[name].parallel)
                if together:
                    batches.append(together)
                batches += [(name,) for name in ready if not self._steps[name].parallel]
        return batches

    def _rounds(self, members: Sequence[str]) -> list[list[str]]:
        written = {name: self._waits_inside(name) for name in members}
        sequence: list[str] = []
        seen: set[str] = set()

        def place(name: str) -> None:
            if name in seen:
                return
            seen.add(name)
            # a step declared after one that waits for it moves up to run just before
            for other in written[name]:
                place(other)
            sequence.append(name)

        for name in members:
            place(name)
        waits = dict(written)
        group: list[str] = []
        group_waits: tuple[str, ...] = ()
        for name in sequence:
            if not (group and self._steps[name].parallel and self._steps[group[-1]].parallel):
                # the step after a group waits for all of it
                group_waits, group = tuple(group), []
            group.append(name)
            waits[name] = (*group_waits, *written[name])
        position = {name: index for index, name in enumerate(sequence)}
        sorter = TopologicalSorter(waits)
        try:
            sorter.prepare()
        except CycleError as exc:
            loop = " -> ".join(reversed(exc.args[1]))
            raise StepsError(f"Steps wait for each other in a loop: {loop}.") from None
        rounds: list[list[str]] = []
        while sorter.is_active():
            ready = sorter.get_ready()
            # parallel steps lead their round, so they share one batch
            rounds.append(
                sorted(
                    ready,
                    key=lambda name: (not self._steps[name].parallel, position[name]),
                )
            )
            sorter.done(*ready)
        return rounds

    def _waits_inside(self, name: str) -> tuple[str, ...]:
        step = self._steps[name]
        # checked again here: replace can change at=, and a removed step leaves its waiters behind
        self._check_place(name, step)
        inside: list[str] = []
        for other in self.waits_for(name):
            if other not in self._steps:
                raise StepsError(f"Step {name!r} waits for {other!r}, which was removed.")
            other_at = self._steps[other].at
            if other_at == step.at:
                inside.append(other)
            elif self._checkpoints.index(other_at) > self._checkpoints.index(step.at):  # ty: ignore[invalid-argument-type]
                raise StepsError(
                    f"Step {name!r} is at {step.at!r} but waits for {other!r}, "
                    f"which is at the later checkpoint {other_at!r}."
                )
            # a step at an earlier checkpoint has already finished: nothing to wait for
        return tuple(inside)

    def _check_tier(self, name: str, step: Step) -> None:
        if not self._tiers:
            if step.tier is not None:
                raise StepsError(f"This command has no tiers, so {name!r} cannot use tier=.")
        elif step.tier is None:
            raise StepsError(f"Step {name!r} has no tier: give it tier=. {self._listed_tiers()}")
        elif step.tier not in self._tiers:
            raise StepsError(
                f"Step {name!r} has tier {step.tier!r}, which is no tier."
                f"{self._tier_hint(step.tier)}"
            )

    def require_tier(self, name: str) -> None:
        if name not in self._tiers:
            raise StepsError(f"No tier named {name!r}.{self._tier_hint(name)}")

    def _tier_hint(self, name: str) -> str:
        return f"{_suggest(name, self._tiers)} {self._listed_tiers()}"

    def _listed_tiers(self) -> str:
        return f"Tiers: {', '.join(self._tiers) or '(none)'}."

    def _check_place(self, name: str, step: Step) -> None:
        self._check_tier(name, step)
        _check_not_waiting_for_itself(name, _names(step.after))
        if not self._checkpoints:
            if step.at is not None:
                raise StepsError(f"This command has no checkpoints, so {name!r} cannot use at=.")
        elif step.at is None:
            raise StepsError(
                f"Step {name!r} has no checkpoint: give it at=. {self._listed_checkpoints()}"
            )
        elif step.at not in self._checkpoints:
            raise StepsError(
                f"Step {name!r} is at {step.at!r}, which is no checkpoint."
                f"{_suggest(step.at, self._checkpoints)} {self._listed_checkpoints()}"
            )

    def _listed_checkpoints(self) -> str:
        return f"Checkpoints: {', '.join(self._checkpoints) or '(none)'}."

    def _missing_wait(self, name: str, other: str, existing: Iterable[str]) -> StepsError:
        existing = list(existing)
        return StepsError(
            f"Step {name!r} waits for {other!r}, which does not exist.{_suggest(other, existing)} "
            f"Existing steps: {', '.join(existing) or '(none)'}."
        )

    def _require(self, name: str) -> StepT:
        if name not in self._steps:
            raise self._error(f"No step named {name!r}.{_suggest(name, self._steps)}")
        return self._steps[name]

    def _error(self, message: str) -> StepsError:
        return StepsError(f"{message} Existing steps: {', '.join(self._steps) or '(none)'}.")


LintSteps = Steps[LintStep]
SetupDevSteps = Steps[SetupDevStep]
UpdateSteps = Steps[UpdateStep]
