import random
from dataclasses import dataclass

WAYS = (
    "plain",
    "captured",
    "shown",
    "collapsed",
    "interactive",
    "thread",
    "step",
    "batch",
    "script",
)
ENDS = ("ctrl-c", "two-ctrl-c", "sigterm", "timeout", "exception", "unread-terminal")
_NOT_ALLOWED = {
    # they reach the main thread alone, which does not stop a worker thread's command
    ("thread", "sigterm"),
    ("thread", "exception"),
    # it takes no timeout
    ("batch", "timeout"),
}


@dataclass(frozen=True)
class Plan:
    seed: str
    way: str
    # what stops the command, and whether anybody reads the terminal meanwhile
    cause: str
    unread: bool
    # what the command is like: sleep, no-sigint, no-signal, helper, raw, flood or endless
    kind: str
    # as the command starts, while it runs, or as it ends by itself
    moment: str
    delay: float
    second_delay: float
    seconds: float
    timeout: float | None
    size: int
    pipes: tuple[str, ...]
    names: tuple[str, ...]
    capture: bool
    fold: bool
    in_a_shell: bool
    in_bake: bool
    daemon: bool
    # the program between: none, a bake that runs it plain, captured or in a thread, or two bakes
    nest: str

    @property
    def only_floods(self) -> bool:
        return self.kind in ("flood", "endless")

    @property
    def stops_alone(self) -> bool:
        # the terminal gives a Ctrl-C to everyone; any other stop reaches the started process only
        return self.way == "interactive" and not self.cause.endswith("ctrl-c")

    @property
    def quiet(self) -> bool:
        return self.way == "batch" or (self.capture and self.way in ("captured", "thread"))

    @property
    def live(self) -> bool:
        shows = self.way in ("plain", "interactive", "shown")
        return shows or (self.way in ("thread", "script") and not self.capture)

    @property
    def excused_commands(self) -> int:
        # docs/site/usage/run.mdx refuses this one: the innermost program has no time to end them
        ignores = self.kind in ("no-sigint", "no-signal")
        if ignores and self.nest == "two" and self.cause == "two-ctrl-c":
            return len(self.names)
        return 0


def ends(way: str) -> list[str]:
    return [end for end in ENDS if (way, end) not in _NOT_ALLOWED]


def _kind(r: random.Random, moment: str) -> str:
    kinds = {"sleep": 5, "no-sigint": 2, "no-signal": 2, "helper": 2, "raw": 2, "endless": 1}
    if moment == "end":
        del kinds["endless"]
    return r.choices(list(kinds), list(kinds.values()))[0]


def _captures(r: random.Random, way: str) -> bool:
    either = way in ("collapsed", "thread", "step", "script")
    return way in ("captured", "shown") or (either and r.random() < 0.5)


def _seconds(r: random.Random, way: str, cause: str, kind: str, moment: str) -> float:
    if moment == "end":
        return r.uniform(0.1, 0.3)
    # run() waits for these: the terminal is the command's, and Python drops a Ctrl-C at times while
    # it starts; or the thread began after the Ctrl-C
    waits = (
        way == "interactive" and (moment == "start" or kind in ("no-sigint", "no-signal"))
    ) or (way == "thread" and moment == "start")
    return 1.5 if waits and cause.endswith("ctrl-c") else 30


def _delay(r: random.Random, moment: str, seconds: float, nest: str) -> float:
    if moment == "start":
        return r.uniform(0, 0.5 if nest else 0.09)
    return seconds + r.uniform(-0.03, 0.06) if moment == "end" else r.uniform(0, 0.3)


def _timeout(r: random.Random, moment: str, seconds: float, nest: str) -> float:
    if moment == "start":
        return r.uniform(0.001, 0.1)
    if moment == "end":
        return seconds + r.uniform(0, 0.15)
    return r.uniform(0.4, 0.9) + {"": 0, "two": 2}.get(nest, 1)


def _nest(r: random.Random, way: str, cause: str, kind: str, *, unread: bool) -> str:
    nests = {"": 15, "plain": 2, "captured": 2, "thread": 2, "two": 1}
    is_told_alone = way == "interactive" and not cause.endswith("ctrl-c")
    # a thread cannot record the SIGTERM that follows, so its program can end before the command
    ends_first = cause != "ctrl-c" or way == "thread"
    outlives = kind == "no-signal" or (kind == "no-sigint" and ends_first)
    # docs/site/usage/run.mdx refuses this one: it can hang
    hangs = way == "interactive" and unread
    if is_told_alone or outlives or hangs:
        del nests["thread"]
    return r.choices(list(nests), list(nests.values()))[0]


def make(seed: str) -> Plan:
    # such as 445531:step:sigterm:1
    _, way, end, _ = seed.split(":")
    r = random.Random(seed)
    unread = end == "unread-terminal"
    cause = r.choice([other for other in ends(way) if other != end]) if unread else end
    moment = "mid" if unread else r.choice(["start", "mid", "mid", "end"])
    kind = "endless" if unread else _kind(r, moment)
    if way == "thread" and moment == "start" and kind in ("helper", "endless"):
        kind = "sleep"
    if way == "interactive" and moment == "start" and kind == "endless":
        kind = "flood"
    if way == "step" and kind == "endless":
        # a step prints all it kept once run() is back, which takes a minute after an endless one
        kind = "flood"
    nest = _nest(r, way, cause, kind, unread=unread)
    seconds = _seconds(r, way, cause, kind, moment)
    return Plan(
        seed=seed,
        way=way,
        cause=cause,
        unread=unread,
        kind=kind,
        moment=moment,
        delay=r.uniform(0.3, 1) if unread else _delay(r, moment, seconds, nest),
        second_delay=r.uniform(0.02, 1.2),
        seconds=seconds,
        timeout=_timeout(r, moment, seconds, nest) if cause == "timeout" else None,
        size=r.choice([40, 3000, 150_000]),
        pipes=r.choices([(), ("out",), ("out", "err")], [6, 2, 2])[0],
        names=("a", "b", "c")[: r.choice([2, 3])] if way == "batch" else ("a",),
        capture=_captures(r, way),
        fold=r.random() < 0.75,
        in_a_shell=r.random() < 0.5,
        in_bake=r.random() < 0.4,
        daemon=r.random() < 0.5,
        nest=nest,
    )
