from collections import defaultdict
from pathlib import Path

from bake import console

MAX_NAMED = 20


def _node_id(classname: str, function: str, root: Path) -> str:
    # the report has dots where the path has slashes, and only the disk tells a file from a class
    parts = classname.split(".")
    for end in range(len(parts), 0, -1):
        file = "/".join(parts[:end]) + ".py"
        if (root / file).is_file():
            return "::".join([file, *parts[end:], function])
    return f"{classname}.{function}"


def _times_over_limit(report: Path, limit: float) -> dict[tuple[str, str], list[float]]:
    from xml.etree import ElementTree  # pre-3.15-lazy

    try:
        root = ElementTree.parse(report).getroot()
    except (OSError, ElementTree.ParseError):
        # a dry run, a pytest that was stopped, or a report the repo's own options put elsewhere
        return {}
    cases: defaultdict[tuple[str, str], list[float]] = defaultdict(list)
    for case in root.iter("testcase"):
        function = case.get("name", "").partition("[")[0]
        cases[case.get("classname", ""), function].append(float(case.get("time", 0)))
    # a sum of floats can land just over the limit
    return {test: times for test, times in cases.items() if round(sum(times), 3) > limit}


def warn_over_limit(report: Path, limit: float, *, step: str, root: Path) -> None:
    over = _times_over_limit(report, limit)
    if not over:
        return
    slowest = sorted(over.items(), key=lambda test: -sum(test[1]))
    rows = [
        (
            f"{sum(times):.2f}s",
            f"{len(times)} case{'' if len(times) == 1 else 's'}",
            _node_id(classname, function, root),
        )
        for (classname, function), times in slowest[:MAX_NAMED]
    ]
    seconds_width, count_width = (max(len(row[column]) for row in rows) for column in (0, 1))
    tests, them = ("1 test", "it") if len(over) == 1 else (f"{len(over)} tests", "them")
    lines = [
        f"{step} has {tests} over the quick limit of {limit:g}s."
        f" Make {them} faster or mark {them} slow:",
        *(
            f"  {time:>{seconds_width}}  {count:<{count_width}}  {name}"
            for time, count, name in rows
        ),
    ]
    if len(over) > MAX_NAMED:
        lines.append(f"  and {len(over) - MAX_NAMED} more")
    console.warning("\n".join(lines), soft_wrap=True, **console.VERBATIM)
