import dataclasses
import subprocess
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import KW_ONLY, dataclass
from difflib import get_close_matches
from enum import Enum, auto
from graphlib import CycleError, TopologicalSorter
from types import MappingProxyType
from typing import Any, Literal, Self, TypeVar, get_args

CiHook = Literal["before_tools", "after_install", "after_test"]
CiWorkflow = Literal["test", "lint"]
LintTier = Literal["fast", "slow"]
SetupDevTier = Literal["project", "tools", "platform"]
UpdateTier = SetupDevTier
LINT_PHASES = ("pre-format", "format", "check")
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
    hook: CiHook
    text: str
    workflows: frozenset[CiWorkflow] = frozenset({"test", "lint"})
    secrets: frozenset[str] = frozenset()


def _one_line_help(kind: str, help: str | None) -> str | None:
    if help and help.splitlines() != [help]:
        raise ValueError(f"A {kind}'s help is one line, with no line break: {help!r}")
    return help or None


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
    help: str | None = None

    def __post_init__(self) -> None:
        if self.interactive and self.parallel:
            raise ValueError("An interactive step cannot be parallel: it needs the terminal alone")
        object.__setattr__(self, "help", _one_line_help("step", self.help))


@dataclass(frozen=True)
class LintStep(Step):
    _: KW_ONLY
    tier: str = "slow"


@dataclass(frozen=True)
class SetupDevStep(Step):
    _: KW_ONLY
    tier: str = "project"


PLATFORM_PHASE = "platform"
PROJECT_PHASE = "project"
SETUP_DEV_PHASES = ("pre", PLATFORM_PHASE, "tools", PROJECT_PHASE, "post")
# cheapest first: -f drops platform, -ff drops tools too
SETUP_DEV_TIERS: tuple[SetupDevTier, ...] = get_args(SetupDevTier)
SETUP_DEV_DEFAULT_TIER = PLATFORM_TIER


@dataclass(frozen=True)
class UpdateStep(Step):
    _: KW_ONLY
    tier: str = "project"


UPDATE_PHASES = SETUP_DEV_PHASES
UPDATE_TIERS = SETUP_DEV_TIERS
UPDATE_DEFAULT_TIER = SETUP_DEV_DEFAULT_TIER
# the process boundary: its steps run in `post-update`, on the upgraded code
UPDATE_POST_PHASE = "post"


class _Keep(Enum):
    KEEP = auto()


# returns a new context manager: called when the context opens, never while steps are built
CreateContext = Callable[[], AbstractContextManager[Any]]


@dataclass(frozen=True)
class PhaseContext:
    create_context: CreateContext
    _: KW_ONLY
    # the edges: it spans from the earliest named phase to the latest; empty is the whole command
    phases: tuple[str, ...] = ()
    help: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "help", _one_line_help("context", self.help))


@dataclass(frozen=True)
class ContextSpan:
    name: str
    context: PhaseContext
    # every phase it spans, in run order; (None,) for a command with no phases
    phases: tuple[str | None, ...]

    def describe(self) -> str:
        first, last = self.phases[0], self.phases[-1]
        return f"{first}" if first == last else f"{first} to {last}"


def _names(value: str | Sequence[str]) -> tuple[str, ...]:
    return (value,) if isinstance(value, str) else tuple(value)


def suggest(name: str, options: Iterable[str]) -> str:
    close = get_close_matches(name, list(options), n=1)
    return f" Did you mean {close[0]!r}?" if close else ""


def listing(label: str, names: Iterable[str]) -> str:
    return f"{label}: {', '.join(names) or '(none)'}."


def name_hint(name: str, names: Iterable[str], label: str) -> str:
    names = list(names)
    return f"{suggest(name, names)} {listing(label, names)}"


def _placed_next_to(
    kind: Literal["tier", "phase"],
    name: str,
    names: Sequence[str],
    *,
    before: str | None,
    after: str | None,
) -> list[str]:
    label = f"{kind.capitalize()}s"
    listed = listing(label, names)
    if before is not None and after is not None:
        raise StepsError(f"Place {kind} {name!r} with before= or after=, not both. {listed}")
    neighbour = after if before is None else before
    if neighbour is None:
        raise StepsError(f"Place {kind} {name!r} with before= or after=. {listed}")
    if name in names:
        raise StepsError(f"{kind.capitalize()} {name!r} already exists. {listed}")
    if neighbour not in names:
        raise StepsError(f"No {kind} named {neighbour!r}.{name_hint(neighbour, names, label)}")
    index = names.index(neighbour) + (before is None)
    return [*names[:index], name, *names[index:]]


def _check_setting(
    kind: Literal["tier", "phase"],
    step: str,
    value: str | None,
    names: Sequence[str],
    *,
    option: str,
    phrase: str,
) -> None:
    label = f"{kind.capitalize()}s"
    if not names:
        if value is not None:
            raise StepsError(f"This command has no {kind}s, so {step!r} cannot use {option}=.")
    elif value is None:
        raise StepsError(f"Step {step!r} has no {kind}: give it {option}=. {listing(label, names)}")
    elif value not in names:
        raise StepsError(
            f"Step {step!r} {phrase} {value!r}, which is no {kind}.{name_hint(value, names, label)}"
        )


def _check_not_waiting_for_itself(name: str, waits: Sequence[str]) -> None:
    if name in waits:
        raise StepsError(
            f"Step {name!r} waits for itself. Name only other steps in after=, "
            f"or drop {name!r} from it."
        )


def _phases_at_join(name: str, member: "Steps[Any]") -> dict[str | None, str]:
    # build's prepare becomes build:prepare; a member with no phases becomes one, named after it
    if not member.phases:
        return {None: name}
    return {phase: f"{name}:{phase}" for phase in member.phases}


def _command_names(members: Sequence[object]) -> list[str]:
    joined = "Steps.join takes what a stepped command returns"
    seen: list[str] = []
    came_from: dict[str, str] = {}
    context_from: dict[str, str] = {}
    for member in members:
        if not isinstance(member, Steps):
            raise StepsError(
                f"{joined}, and got {type(member).__name__}: a plain command is no member "
                "command, use its method as a step: Step(self.plan)."
            )
        name = member.command
        if name is None:
            raise StepsError(
                f"{joined}, and got steps that no stepped command returned ({', '.join(member)}): "
                "call the command, as in self.build(...), "
                "not its builder, as in self._get_build_steps(...)."
            )
        if name in seen:
            raise StepsError(f"{name!r} is a member command twice.")
        seen.append(name)
        for step_name in member:
            if step_name in came_from:
                raise StepsError(
                    f"Step {step_name!r} is in both {came_from[step_name]!r} and {name!r}, "
                    "so they cannot be joined. Rename one of the two after what it serves."
                )
            came_from[step_name] = name
        for context_name in member.contexts:
            if context_name in context_from:
                raise StepsError(
                    f"Context {context_name!r} is in both {context_from[context_name]!r} and "
                    f"{name!r}, so they cannot be joined. Rename one of the two after what it "
                    "serves."
                )
            context_from[context_name] = name
    return seen


def _joined_tiers(
    members: Sequence["Steps[Any]"], tiers: Sequence[str] | None, default_tier: str | None
) -> tuple[tuple[str, ...], str | None]:
    if tiers is not None:
        return tuple(tiers), default_tier
    if default_tier is not None:
        raise StepsError("Steps.join takes default_tier= only with tiers=.")
    tiered = [member for member in members if member.tiers]
    # lists are never merged: when they differ, the author states the joined command's own
    if len({(member.tiers, member.default_tier) for member in tiered}) > 1:
        each = "; ".join(
            f"{member.command!r} has {', '.join(member.tiers)} (default {member.default_tier})"
            for member in tiered
        )
        raise StepsError(
            f"The member commands' tiers differ: {each}. Give Steps.join tiers= and default_tier=."
        )
    if tiered:
        return tiered[0].tiers, tiered[0].default_tier
    return (), None


class Steps(Mapping[str, StepT]):
    def __init__(
        self,
        steps: Mapping[str, StepT] | None = None,
        *,
        phases: Sequence[str] = (),
        tiers: Sequence[str] = (),
        default_tier: str | None = None,
    ) -> None:
        for kind, names in (("Phases", phases), ("Tiers", tiers)):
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
        # the stepped command that returned this collection, None for one a builder made
        self.command: str | None = None
        self._steps: dict[str, StepT] = {}
        self._phases: list[str] = list(phases)
        self._contexts: dict[str, PhaseContext] = {}
        if steps:
            self.add(steps)
        # a rebuild keeps the parent's contexts, so a child never loses one silently
        for name, context in (steps.contexts if isinstance(steps, Steps) else {}).items():
            self._check_context(name, context)
            self._contexts[name] = context

    @property
    def phases(self) -> tuple[str, ...]:
        return tuple(self._phases)

    @property
    def contexts(self) -> Mapping[str, PhaseContext]:
        return MappingProxyType(self._contexts)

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

    @classmethod
    def join(
        cls,
        *members: "Steps[Any]",
        tiers: Sequence[str] | None = None,
        default_tier: str | None = None,
    ) -> "Steps[Any]":
        names = _command_names(members)
        joined_tiers, joined_default = _joined_tiers(members, tiers, default_tier)
        joined: Steps[Any] = cls(tiers=joined_tiers, default_tier=joined_default)
        # a member with no tiers runs on the first tier, which -f never drops
        fallback = joined_tiers[0] if joined_tiers else None
        for name, member in zip(names, members, strict=True):
            phase_of = _phases_at_join(name, member)
            joined._phases += phase_of.values()
            joined.add(
                {
                    step_name: dataclasses.replace(
                        step,
                        at=phase_of[step.at],
                        tier=step.tier if member.tiers else fallback,
                    )
                    for step_name, step in member.items()
                }
            )
            for context_name, context in member.contexts.items():
                # a whole-command context keeps to its member's phases at the join
                phases = [phase_of[phase] for phase in context.phases] or phase_of.values()
                joined._contexts[context_name] = dataclasses.replace(context, phases=tuple(phases))
        return joined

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

    def add_phase(self, name: str, *, before: str | None = None, after: str | None = None) -> Self:
        self._phases = _placed_next_to("phase", name, self._phases, before=before, after=after)
        return self

    def add_context(
        self,
        name: str,
        create_context: CreateContext,
        *,
        phases: Sequence[str] = (),
        help: str | None = None,
    ) -> Self:
        if name in self._contexts:
            raise StepsError(f"Context {name!r} already exists. {self._listed_contexts()}")
        context = PhaseContext(create_context, phases=tuple(phases), help=help)
        self._check_context(name, context)
        self._contexts[name] = context
        return self

    def replace_context(
        self,
        name: str,
        create_context: CreateContext | None = None,
        *,
        phases: Sequence[str] | None = None,
        help: str | _Keep | None = _Keep.KEEP,
    ) -> Self:
        current = self._require_context(name)
        context = PhaseContext(
            create_context or current.create_context,
            phases=current.phases if phases is None else tuple(phases),
            help=current.help if help is _Keep.KEEP else help,
        )
        self._check_context(name, context)
        self._contexts[name] = context
        return self

    def remove_context(self, name: str) -> Self:
        self._require_context(name)
        del self._contexts[name]
        return self

    def add_tier(self, name: str, *, before: str | None = None, after: str | None = None) -> Self:
        self._tiers = _placed_next_to("tier", name, self._tiers, before=before, after=after)
        return self

    def waits_for(self, name: str) -> tuple[str, ...]:
        return tuple(dict.fromkeys(_names(self._require(name).after)))

    def run_order(self) -> list[tuple[str, ...]]:
        batches: list[tuple[str, ...]] = []
        for phase in self._phases or [None]:
            members = [name for name, step in self._steps.items() if step.at == phase]
            for ready in self._rounds(members):
                together = tuple(name for name in ready if self._steps[name].parallel)
                if together:
                    batches.append(together)
                batches += [(name,) for name in ready if not self._steps[name].parallel]
        return batches

    def context_spans(self) -> list[ContextSpan]:
        phases: list[str | None] = [*self._phases] or [None]
        spans: list[ContextSpan] = []
        for name, context in self._contexts.items():
            # read here, not when declared: a phase a child adds between the edges is inside
            edges = [phases.index(phase) for phase in context.phases] or [0, len(phases) - 1]
            spans.append(ContextSpan(name, context, tuple(phases[min(edges) : max(edges) + 1])))
        for index, span in enumerate(spans):
            for other in spans[index + 1 :]:
                shared = set(span.phases) & set(other.phases)
                if shared and shared != set(span.phases) and shared != set(other.phases):
                    raise StepsError(
                        f"Contexts {span.name!r} ({span.describe()}) and "
                        f"{other.name!r} ({other.describe()}) overlap, and neither holds the "
                        "other. One must close before the other opens, or span all of it."
                    )
        # the wider opens first; of two over the same phases, the first declared
        return sorted(spans, key=lambda span: (phases.index(span.phases[0]), -len(span.phases)))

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
            elif self._phases.index(other_at) > self._phases.index(step.at):  # ty: ignore[invalid-argument-type]
                raise StepsError(
                    f"Step {name!r} is in {step.at!r} but waits for {other!r}, "
                    f"which is in the later phase {other_at!r}."
                )
            # a step in an earlier phase has already finished: nothing to wait for
        return tuple(inside)

    def require_tier(self, name: str) -> None:
        if name not in self._tiers:
            raise StepsError(f"No tier named {name!r}.{self._tier_hint(name)}")

    def _tier_hint(self, name: str) -> str:
        return name_hint(name, self._tiers, "Tiers")

    def _listed_tiers(self) -> str:
        return listing("Tiers", self._tiers)

    def _check_place(self, name: str, step: Step) -> None:
        _check_setting("tier", name, step.tier, self._tiers, option="tier", phrase="has tier")
        _check_not_waiting_for_itself(name, _names(step.after))
        _check_setting("phase", name, step.at, self._phases, option="at", phrase="is in")

    def _listed_contexts(self) -> str:
        return listing("Contexts", self._contexts)

    def _require_context(self, name: str) -> PhaseContext:
        if name not in self._contexts:
            raise StepsError(
                f"No context named {name!r}.{name_hint(name, self._contexts, 'Contexts')}"
            )
        return self._contexts[name]

    def _check_context(self, name: str, context: PhaseContext) -> None:
        if context.phases and not self._phases:
            raise StepsError(f"This command has no phases, so context {name!r} cannot use phases=.")
        for phase in context.phases:
            if phase not in self._phases:
                raise StepsError(
                    f"Context {name!r} spans {phase!r}, which is no phase."
                    f"{name_hint(phase, self._phases, 'Phases')}"
                )

    def _missing_wait(self, name: str, other: str, existing: Iterable[str]) -> StepsError:
        return StepsError(
            f"Step {name!r} waits for {other!r}, which does not exist."
            f"{name_hint(other, existing, 'Existing steps')}"
        )

    def _require(self, name: str) -> StepT:
        if name not in self._steps:
            raise StepsError(
                f"No step named {name!r}.{name_hint(name, self._steps, 'Existing steps')}"
            )
        return self._steps[name]

    def _error(self, message: str) -> StepsError:
        return StepsError(f"{message} {listing('Existing steps', self._steps)}")


LintSteps = Steps[LintStep]
SetupDevSteps = Steps[SetupDevStep]
UpdateSteps = Steps[UpdateStep]
