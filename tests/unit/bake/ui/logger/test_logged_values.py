import enum
import functools
import io
import json
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from pathlib import PurePosixPath
from typing import Any, NamedTuple
from uuid import UUID

import loguru
import pytest

from bake.ui.logger.utils import JsonSink, PrettyLogFormatter

ROOT = PurePosixPath("/srv")


class Color(enum.Enum):
    RED = "red"
    WAIT = timedelta(days=1)


class Level(enum.IntEnum):
    HIGH = 3


class Mode(enum.StrEnum):
    FAST = "fast"


class Ratio(float):
    pass


class Shouting(str):
    def __str__(self) -> str:
        return self.upper()


@dataclass
class Job:
    name: str
    root: PurePosixPath = ROOT
    _token: str = "hidden"
    tags: list[Any] = field(default_factory=list)

    @functools.cached_property
    def slug(self) -> str:
        return f"job-{self.name}"


@dataclass(slots=True)
class SlottedJob:
    name: str
    _token: str = "hidden"


class Unslotted:
    pass


@dataclass(slots=True)
class SlottedJobOnUnslottedBase(Unslotted):
    name: str
    _token: str = "hidden"


@dataclass
class Build:
    name: str


@dataclass(slots=True)
class SlottedBuildOnDataclass(Build):
    tag: str


class UndecoratedBuild(Build):
    pass


class Point(NamedTuple):
    x: int
    y: int


def job_with_cached_slug() -> Job:
    job = Job("a")
    assert job.slug == "job-a"
    return job


LOGGED_VALUES = [
    pytest.param({"a": [1, True, None]}, '{"a":[1,true,null]}', id="compact"),
    pytest.param("café 🌍 \u2028", '"café 🌍 \u2028"', id="non-ascii"),
    pytest.param('q" b\\ n\n \x00\x1f\x7f', '"q\\" b\\\\ n\\n \\u0000\\u001f\x7f"', id="escapes"),
    pytest.param([math.nan, math.inf, -math.inf], "[null,null,null]", id="non-finite"),
    pytest.param(
        [1e-5, 1e-7, 0.1, -0.0, 1e15],
        "[0.00001,1e-7,0.1,-0.0,1000000000000000.0]",
        id="finite-floats",
    ),
    pytest.param(2**64 - 1, "18446744073709551615", id="unsigned-64-bit"),
    pytest.param(datetime(2026, 1, 2, 3, 4, 5), '"2026-01-02T03:04:05"', id="naive-datetime"),
    pytest.param(
        datetime(2026, 1, 2, 3, 4, 5, 6, tzinfo=UTC),
        '"2026-01-02T03:04:05.000006+00:00"',
        id="utc-datetime",
    ),
    pytest.param(date(2026, 1, 2), '"2026-01-02"', id="date"),
    pytest.param(time(1, 2, 3), '"01:02:03"', id="time"),
    pytest.param(timedelta(days=1), '"1 day, 0:00:00"', id="timedelta"),
    pytest.param(UUID(int=5), '"00000000-0000-0000-0000-000000000005"', id="uuid"),
    pytest.param(Decimal("1.0"), '"1.0"', id="decimal"),
    pytest.param(PurePosixPath("/x"), '"/x"', id="path"),
    pytest.param(b"x", "\"b'x'\"", id="bytes"),
    pytest.param({1}, '"{1}"', id="set"),
    pytest.param(ValueError("bad"), '"bad"', id="exception"),
    pytest.param([Color.RED, Color.WAIT], '["red","1 day, 0:00:00"]', id="enum"),
    pytest.param([Level.HIGH, Mode.FAST], '[3,"fast"]', id="int-and-str-enum"),
    pytest.param(Ratio(1.5), '"1.5"', id="float-subclass"),
    pytest.param(Shouting("low"), '"low"', id="str-subclass"),
    pytest.param((1, (2,)), "[1,[2]]", id="tuple"),
    pytest.param(Point(1, 2), '"Point(x=1, y=2)"', id="namedtuple"),
    pytest.param(
        Job("a", tags=[Color.RED]), '{"name":"a","root":"/srv","tags":["red"]}', id="dataclass"
    ),
    pytest.param(
        job_with_cached_slug(),
        '{"name":"a","root":"/srv","tags":[],"slug":"job-a"}',
        id="dataclass-cached-property",
    ),
    pytest.param(SlottedJob("a"), '{"name":"a"}', id="slotted-dataclass"),
    pytest.param(
        SlottedJobOnUnslottedBase("a"), '{"name":"a"}', id="slotted-dataclass-on-unslotted-base"
    ),
    pytest.param(
        SlottedBuildOnDataclass("a", "b"),
        '{"name":"a","tag":"b"}',
        id="slotted-dataclass-on-dataclass",
    ),
    pytest.param(
        UndecoratedBuild("a"),
        "\"UndecoratedBuild(name='a')\"",
        id="undecorated-dataclass-subclass",
    ),
    pytest.param(Job, f'"{Job}"', id="dataclass-type"),
]


def logged_line(add_sink: Callable[[Any, io.StringIO], int], value: object) -> str:
    logger = loguru.logger
    stream = io.StringIO()
    sink_id = add_sink(logger, stream)
    try:
        logger.bind(value=value).info("hello")
    finally:
        logger.remove(sink_id)
    return stream.getvalue()


def json_line(value: object) -> str:
    return logged_line(lambda logger, stream: logger.add(JsonSink(stream=stream)), value)


def pretty_line(value: object) -> str:
    formatter: Any = PrettyLogFormatter(thread_local_context={})
    return logged_line(
        lambda logger, stream: logger.add(stream, format=formatter, colorize=False), value
    )


@pytest.mark.parametrize(("value", "expected"), LOGGED_VALUES)
def test_json_log_line_writes_extra_value(value: object, expected: str) -> None:
    assert json_line(value).endswith(f',"value":{expected}}}\n')


@pytest.mark.parametrize(("value", "expected"), LOGGED_VALUES)
def test_pretty_log_line_writes_extra_value(value: object, expected: str) -> None:
    assert f' - {{"value":{expected}}} - {{"process_name":' in pretty_line(value)


def test_json_log_line_writes_timestamp_with_a_space() -> None:
    timestamp = json.loads(json_line(None))["timestamp"]

    assert timestamp == str(datetime.fromisoformat(timestamp))
