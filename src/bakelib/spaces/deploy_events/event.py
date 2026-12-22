import json
import re
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    ValidationError,
    model_validator,
)

from bakelib.utils.deploy_units import DEPLOY_UNIT

EventKind = Literal["deployed", "check-passed", "check-failed"]
LeadTimeSource = Literal["none", "git"]
# where the command that recorded the event ran
EventSource = Literal["github-actions", "ci", "local"]
MAX_EVENT_BYTES = 64 * 1024
NO_LEAD_TIME: LeadTimeSource = "none"
GIT_LEAD_TIME: LeadTimeSource = "git"

_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
_UNIT = DEPLOY_UNIT
_VERSION = re.compile(r"[0-9A-Za-z][0-9A-Za-z.+_-]{0,127}")
_SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
# a GitLab project may sit in nested groups
_REPO = re.compile(r"[A-Za-z0-9._-]{1,100}(?:/[A-Za-z0-9._-]{1,100}){1,20}")
_REF = re.compile(r"refs/[a-z-]{1,50}/[A-Za-z0-9._/+-]{1,200}")
_EVENT_NAME = re.compile(r"[a-z_]{1,50}")
_NUMBER = re.compile(r"\d{1,20}", re.ASCII)
# a run with no CI run id, such as a local one, takes a generated UUID
_RUN_ID = re.compile(
    rf"{_NUMBER.pattern}|[0-9a-f]{{8}}(?:-[0-9a-f]{{4}}){{3}}-[0-9a-f]{{12}}", re.ASCII
)
_SERVER = re.compile(r"https://[A-Za-z0-9.-]{1,253}(?::\d{1,5})?", re.ASCII)
_URL_PATH = re.compile(r"[A-Za-z0-9._~-]{1,100}(?:/[A-Za-z0-9._~-]{1,100}){0,30}", re.ASCII)
_RUN_URL = re.compile(rf"{_SERVER.pattern}/{_URL_PATH.pattern}", re.ASCII)
_TAG = re.compile(r"v\d+\.\d+\.\d+", re.ASCII)
_FIX = re.compile(rf"(?:{_UNIT.pattern}@)?{_TAG.pattern}", re.ASCII)


def _matching(pattern: re.Pattern[str], what: str) -> Callable[[str], str]:
    def check(value: str) -> str:
        if not pattern.fullmatch(value) or ".." in value:
            raise ValueError(f"not a valid {what}: {value!r}")
        return value

    return check


# a value the CI context or HEAD cannot give leaves its field empty rather than dropping the event
def _empty_or(check: Callable[[str], str]) -> AfterValidator:
    return AfterValidator(lambda value: value and check(value))


def _utc(value: datetime) -> datetime:
    if value.utcoffset() != timedelta(0):
        raise ValueError(f"time must be in UTC: {value!r}")
    return value


check_sha = _matching(_SHA, "commit sha")
check_repo = _matching(_REPO, "repository")
check_ref = _matching(_REF, "git ref")
check_event_name = _matching(_EVENT_NAME, "CI event name")
check_number = _matching(_NUMBER, "number")
check_run_id = _matching(_RUN_ID, "run id")
check_run_url = _matching(_RUN_URL, "CI run URL")
check_fix = _matching(_FIX, "release tag")
check_unit = _matching(_UNIT, "Deploy unit")

Name = Annotated[str, AfterValidator(_matching(_NAME, "name"))]
Unit = Annotated[str, AfterValidator(check_unit)]
Version = Annotated[str, AfterValidator(_matching(_VERSION, "version"))]
Sha = Annotated[str, AfterValidator(check_sha)]
UtcTime = Annotated[
    datetime,
    AfterValidator(_utc),
    PlainSerializer(lambda value: value.strftime("%Y-%m-%dT%H:%M:%SZ"), return_type=str),
]


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    pr: int | None
    first_commit_time: UtcTime | None
    source: Name


class OlderFormatError(ValueError):
    pass


class DeployEvent(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, serialize_by_alias=True, validate_by_name=True
    )

    # any change to an event's meaning or its path raises it; no reader guesses at an older format
    schema_: Literal[1] = Field(1, alias="schema")
    repo: Annotated[str, _empty_or(check_repo)]
    unit: Unit
    env: Name
    version: Version | None
    sha: Annotated[str, _empty_or(check_sha)]
    ref: Annotated[str, _empty_or(check_ref)]
    event_name: Annotated[str, _empty_or(check_event_name)]
    # set by the CI context from event_name; None in events recorded before it existed
    from_pull_request: bool | None = None
    kind: EventKind
    time: UtcTime
    run_id: Annotated[str, _empty_or(check_run_id)]
    run_attempt: Annotated[str, _empty_or(check_number)]
    run_url: str
    production: bool
    range_start: Sha | None = None
    fixes: tuple[Annotated[str, AfterValidator(check_fix)], ...] = ()
    changes: tuple[Change, ...] = ()
    lead_time_source: LeadTimeSource = NO_LEAD_TIME
    # None and False in events recorded before they existed
    source: EventSource | None = None
    # its sha is the base commit of a tree with uncommitted changes to tracked files
    dirty: bool = False
    # the check steps a check event's run ran and those that failed; empty in older events
    checks: tuple[Name, ...] = ()
    failed_checks: tuple[Name, ...] = ()

    @model_validator(mode="after")
    def _run_url_names_the_run(self) -> Self:
        if not self.run_url:
            return self
        # the CI's own path to the run, such as GitHub's actions/runs/<id>, ends in the run id
        server, found, path = self.run_url.partition(f"/{self.repo}/")
        if not found:
            raise ValueError(f"run_url {self.run_url} is not a run of repo {self.repo!r}")
        if (
            not _SERVER.fullmatch(server)
            or not _URL_PATH.fullmatch(path)
            or ".." in path
            or path.rpartition("/")[2] != self.run_id
        ):
            raise ValueError(f"run_url is not this repository's run {self.run_id}: {self.run_url}")
        return self

    @classmethod
    def from_json(cls, text: str | bytes) -> Self:
        size = len(text.encode() if isinstance(text, str) else text)
        if size > MAX_EVENT_BYTES:
            raise ValueError(f"a deploy event is at most {MAX_EVENT_BYTES} bytes, not {size}")
        try:
            return cls.model_validate_json(text)
        except ValidationError as exc:
            if cls._is_older_format(text):
                raise OlderFormatError("of an older format this bake no longer reads") from None
            raise ValueError(_one_line(exc)) from None

    # --prune deletes such a file at any age, so all but its schema and missing unit must validate
    @classmethod
    def _is_older_format(cls, text: str | bytes) -> bool:
        try:
            held = json.loads(text)
            if not isinstance(held, dict) or type(held.get("schema")) is not int:
                return False
            if held["schema"] > KNOWN_SCHEMA or (held["schema"] == KNOWN_SCHEMA and "unit" in held):
                return False
            cls.model_validate_json(json.dumps({"unit": "any"} | held | {"schema": KNOWN_SCHEMA}))
        except (ValueError, RecursionError):
            return False
        return True

    def to_json(self) -> str:
        return self.model_dump_json(indent=2) + "\n"


KNOWN_SCHEMA: int = DeployEvent.model_fields["schema_"].default


def _one_line(error: ValidationError) -> str:
    problems = []
    for detail in error.errors(include_url=False):
        message = detail["msg"].removeprefix("Value error, ")
        field = ".".join(str(part) for part in detail["loc"])
        problems.append(f"{field}: {message}" if field else message)
    return "; ".join(problems)


def is_fix(value: str) -> bool:
    return bool(_FIX.fullmatch(value)) and ".." not in value


def is_pre_release(version: str | None) -> bool:
    return version is not None and "-" in version.split("+", 1)[0]
