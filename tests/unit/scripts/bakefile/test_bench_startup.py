import pytest

from scripts.bakefile.bench_startup.analysis import (
    Spread,
    interleave,
    phase_durations,
    split_importtime,
    spread,
)


def _line(event: str, time: float, role: str = "first", **fields: object) -> dict[str, object]:
    return {"event": event, "time": time, "role": role, "pid": 1, **fields}


def test_phase_durations_split_a_reinvoked_run_at_each_trace_event():
    lines = [
        _line("phase", 10.30, name="main"),
        _line("resolved", 10.32),
        _line("subprocess", 10.35, purpose="uv", argv=["uv", "python", "find"]),
        _line("handover", 10.45, mode="reinvoke"),
        _line("subprocess", 10.46, purpose="reinvoke", argv=["python"]),
        _line("phase", 10.90, role="reinvoked", name="main"),
        _line("resolved", 10.91, role="reinvoked"),
        _line("command_start", 11.50, role="reinvoked"),
    ]

    durations = phase_durations(lines, spawned=10.0, exited=11.60)

    assert list(durations) == [
        "start",
        "first main",
        "first resolved",
        "first uv",
        "first handover reinvoke",
        "first reinvoke",
        "reinvoked main",
        "reinvoked resolved",
        "reinvoked command_start",
    ]
    assert [round(d, 2) for d in durations.values()] == [
        0.30,
        0.02,
        0.03,
        0.10,
        0.01,
        0.44,
        0.01,
        0.59,
        0.10,
    ]


@pytest.mark.parametrize(
    ("samples", "expected"),
    [
        ([float(n) for n in range(10, 0, -1)], Spread(median=5.5, p10=1.9, p90=9.1)),
        ([0.25], Spread(median=0.25, p10=0.25, p90=0.25)),
    ],
)
def test_spread_reports_median_p10_p90_within_the_samples(samples, expected):
    assert spread(samples) == pytest.approx(expected)


def test_interleave_runs_every_variant_each_round_and_flips_the_order_every_other_round():
    assert interleave(["release", "checkout"], rounds=3) == [
        "release",
        "checkout",
        "checkout",
        "release",
        "release",
        "checkout",
    ]


def test_split_importtime_gives_each_process_its_own_report_without_other_output():
    header = "import time: self [us] | cumulative | imported package"
    stderr = "\n".join(
        [
            header,
            "import time:       100 |        100 | _io",
            "import time:      5000 |       5000 | bake",
            "some warning from the first process",
            header,
            "import time:       120 |        120 | _io",
            "import time:      7000 |       7000 | bakelib",
            "",
        ]
    )

    assert split_importtime(stderr) == [
        f"{header}\nimport time:       100 |        100 | _io\n"
        "import time:      5000 |       5000 | bake\n",
        f"{header}\nimport time:       120 |        120 | _io\n"
        "import time:      7000 |       7000 | bakelib\n",
    ]
