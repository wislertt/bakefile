import statistics
from collections.abc import Sequence
from typing import Any, NamedTuple, TypeVar

T = TypeVar("T")

_DETAIL = ("name", "purpose", "mode", "path")


def _label_for(line: dict[str, Any]) -> str:
    detail = next((line[key] for key in _DETAIL if key in line), None)
    # a phase or subprocess reads better by its name or purpose alone
    event = None if line["event"] in {"phase", "subprocess"} else line["event"]
    return " ".join(str(part) for part in (line["role"], event, detail) if part is not None)


def phase_durations(
    lines: list[dict[str, Any]], *, spawned: float, exited: float
) -> dict[str, float]:
    # each segment is named after the event that opens it; the first one is interpreter start
    events = sorted(lines, key=lambda line: line["time"])
    starts = [("start", spawned), *((_label_for(line), line["time"]) for line in events)]
    ends = [time for _, time in starts[1:]] + [exited]
    durations: dict[str, float] = {}
    for (label, begin), end in zip(starts, ends, strict=True):
        key, n = label, 1
        while key in durations:
            n += 1
            key = f"{label} #{n}"
        durations[key] = end - begin
    return durations


class Spread(NamedTuple):
    median: float
    p10: float
    p90: float


def spread(samples: Sequence[float]) -> Spread:
    if len(samples) == 1:
        return Spread(samples[0], samples[0], samples[0])
    # inclusive: percentiles stay within the observed samples
    deciles = statistics.quantiles(samples, n=10, method="inclusive")
    return Spread(statistics.median(samples), deciles[0], deciles[-1])


def interleave(variants: Sequence[T], *, rounds: int) -> list[T]:
    # flipping the order cancels the bias of always running first, or right after another
    order: list[T] = []
    for n in range(rounds):
        order.extend(variants if n % 2 == 0 else reversed(variants))
    return order


_IMPORTTIME_HEADER = "import time: self [us] | cumulative | imported package"


def split_importtime(stderr: str) -> list[str]:
    # each Python process prints its own header, and the re-invoked one starts after the first
    reports: list[list[str]] = []
    for line in stderr.splitlines():
        if line.startswith(_IMPORTTIME_HEADER):
            reports.append([])
        if reports and line.startswith("import time:"):
            reports[-1].append(line)
    return ["".join(f"{line}\n" for line in report) for report in reports]
