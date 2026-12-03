import dataclasses
import subprocess
from collections.abc import Callable, Iterator, Mapping
from dataclasses import KW_ONLY, dataclass
from enum import IntEnum
from types import MappingProxyType
from typing import Any, ClassVar, Literal, Self, TypeVar, get_args

CiPhase = Literal["before_tools", "after_install", "after_test"]
CiWorkflow = Literal["test", "pre-commit"]
LintTier = Literal["fast", "slow"]
# widest first: each -s adds the next lint tier, each -f drops the next setup-dev or update tier
SetupDevTier = Literal["platform", "tools", "project"]
UpdateTier = SetupDevTier
LINT_TIERS: tuple[LintTier, ...] = get_args(LintTier)
MACHINE_TIERS: tuple[SetupDevTier, ...] = get_args(SetupDevTier)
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
    workflows: frozenset[CiWorkflow] = frozenset({"test", "pre-commit"})
    secrets: frozenset[str] = frozenset()


class LintStage(IntEnum):
    PRE_FORMAT = 10
    FORMAT = 20
    CHECK = 30


class SetupDevStage(IntEnum):
    PRE = 10
    PLATFORM = 20
    TOOLS = 30
    PROJECT = 40
    POST = 50


class UpdateStage(IntEnum):
    PRE = 10
    PLATFORM = 20
    TOOLS = 30
    PROJECT = 40
    # the process boundary: steps from here on run in `post-update`, on the upgraded code
    POST = 50


def _stage_of_each_tier(stages: type[IntEnum]) -> Mapping[str, int]:
    return MappingProxyType({tier: stages[tier.upper()] for tier in MACHINE_TIERS})


@dataclass(frozen=True)
class Step:
    _default_priorities: ClassVar[Mapping[str, int]] = MappingProxyType({})

    run: StepFunction
    _: KW_ONLY
    tier: str
    priority: int | None = None
    # alone unless it says otherwise: a forgotten flag costs speed, not a race
    parallel: bool = False
    machine_lock: str | None = None
    interactive: bool = False
    # the rows it prints under its own, e.g. a foreach's: the plan pads every row to fit them
    nested_rows: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.interactive and self.parallel:
            raise ValueError("An interactive step cannot be parallel: it needs the terminal alone")

    @property
    def resolved_priority(self) -> int:
        # resolved on read, so a step whose tier is replaced moves to that tier's stage
        if self.priority is not None:
            return self.priority
        return self._default_priorities[self.tier]


@dataclass(frozen=True)
class LintStep(Step):
    _default_priorities: ClassVar[Mapping[str, int]] = MappingProxyType(
        dict.fromkeys(LINT_TIERS, LintStage.CHECK)
    )

    _: KW_ONLY
    tier: LintTier = "slow"


@dataclass(frozen=True)
class SetupDevStep(Step):
    _default_priorities: ClassVar[Mapping[str, int]] = _stage_of_each_tier(SetupDevStage)

    _: KW_ONLY
    tier: SetupDevTier = "project"


@dataclass(frozen=True)
class UpdateStep(Step):
    _default_priorities: ClassVar[Mapping[str, int]] = _stage_of_each_tier(UpdateStage)

    _: KW_ONLY
    tier: UpdateTier = "project"


class Steps(Mapping[str, StepT]):
    def __init__(self, steps: Mapping[str, StepT] | None = None) -> None:
        self._steps: dict[str, StepT] = dict(steps or {})

    def __getitem__(self, name: str) -> StepT:
        return self._steps[name]

    def __iter__(self) -> Iterator[str]:
        return iter(self._steps)

    def __len__(self) -> int:
        return len(self._steps)

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self._steps!r})"

    def add(
        self,
        steps: Mapping[str, StepT],
        *,
        after: str | None = None,
        before: str | None = None,
    ) -> Self:
        if after is not None and before is not None:
            raise self._error("Pass after or before, not both.")
        for name in steps:
            if name in self._steps:
                raise self._error(f"Step {name!r} already exists.")
        anchor = after if after is not None else before
        if anchor is None:
            self._steps.update(steps)
            return self
        anchor_priority = self._require(anchor).resolved_priority
        for name, step in steps.items():
            if step.resolved_priority != anchor_priority:
                # priority sorts before order, so the position would not hold
                raise self._error(
                    f"Step {name!r} has priority {step.resolved_priority} but {anchor!r} has "
                    f"priority {anchor_priority}, so its position would be ignored."
                )
        names = list(self._steps)
        split = names.index(anchor) + (1 if after is not None else 0)
        ordered = {name: self._steps[name] for name in names[:split]}
        ordered.update(steps)
        ordered.update({name: self._steps[name] for name in names[split:]})
        self._steps = ordered
        return self

    def replace(self, name: str, step: StepT | None = None, /, **changes: Any) -> Self:
        current = self._require(name)
        if step is not None and changes:
            raise self._error("Pass a whole step or changes, not both.")
        if step is None and not changes:
            raise self._error("Pass a whole step or changes.")
        self._steps[name] = step if step is not None else dataclasses.replace(current, **changes)
        return self

    def remove(self, *names: str) -> Self:
        for name in names:
            self._require(name)
        for name in names:
            self._steps.pop(name, None)
        return self

    def _require(self, name: str) -> StepT:
        if name not in self._steps:
            raise self._error(f"No step named {name!r}.")
        return self._steps[name]

    def _error(self, message: str) -> StepsError:
        return StepsError(f"{message} Existing steps: {', '.join(self._steps) or '(none)'}.")


LintSteps = Steps[LintStep]
SetupDevSteps = Steps[SetupDevStep]
UpdateSteps = Steps[UpdateStep]
