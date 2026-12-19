import re
from datetime import datetime, timedelta
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    model_validator,
)

EventKind = Literal["deployed", "check-passed", "check-failed"]
LeadTimeSource = Literal["none"]
MAX_EVENT_BYTES = 64 * 1024
# ticket 04 fills range_start, fixes and changes; until then every event has no lead time
NO_LEAD_TIME: LeadTimeSource = "none"

_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
_VERSION = re.compile(r"[0-9A-Za-z][0-9A-Za-z.+_-]{0,127}")
_SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_REPO = re.compile(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}")
_REF = re.compile(r"refs/(?:heads|tags|pull)/[A-Za-z0-9._/+-]{1,200}")
_EVENT_NAME = re.compile(r"[a-z_]{1,50}")
_NUMBER = re.compile(r"[0-9]{1,20}")
_SERVER = re.compile(r"https://[A-Za-z0-9.-]{1,253}(?::[0-9]{1,5})?")
_TAG = re.compile(r"v[0-9]+\.[0-9]+\.[0-9]+")
# normalized PEP 440: a, b or rc before an optional .postN, or .devN; semver: anything after "-"
_PEP440_PRE = re.compile(r"[0-9](?:a|b|rc)[0-9]+|\.dev[0-9]+")


def _matching(pattern: re.Pattern[str], what: str) -> AfterValidator:
    def check(value: str) -> str:
        if not pattern.fullmatch(value) or ".." in value:
            raise ValueError(f"not a valid {what}: {value!r}")
        return value

    return AfterValidator(check)


def _utc(value: datetime) -> datetime:
    if value.utcoffset() != timedelta(0):
        raise ValueError(f"time must be in UTC: {value!r}")
    return value


Name = Annotated[str, _matching(_NAME, "name")]
Version = Annotated[str, _matching(_VERSION, "version")]
Sha = Annotated[str, _matching(_SHA, "commit sha")]
Number = Annotated[str, _matching(_NUMBER, "number")]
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


class DeployEvent(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, serialize_by_alias=True, validate_by_name=True
    )

    schema_: Literal[1] = Field(1, alias="schema")
    repo: Annotated[str, _matching(_REPO, "repository")]
    env: Name
    version: Version | None
    sha: Sha
    ref: Annotated[str, _matching(_REF, "git ref")]
    event_name: Annotated[str, _matching(_EVENT_NAME, "GitHub event name")]
    kind: EventKind
    time: UtcTime
    run_id: Number
    run_attempt: Number
    run_url: str
    production: bool
    range_start: Sha | None = None
    fixes: tuple[Annotated[str, _matching(_TAG, "release tag")], ...] = ()
    changes: tuple[Change, ...] = ()
    lead_time_source: LeadTimeSource = NO_LEAD_TIME

    @model_validator(mode="after")
    def _run_url_names_the_run(self) -> Self:
        server, _, rest = self.run_url.partition(f"/{self.repo}/actions/runs/")
        if not _SERVER.fullmatch(server) or rest != self.run_id:
            raise ValueError(f"run_url is not this repository's run {self.run_id}: {self.run_url}")
        return self

    @classmethod
    def from_json(cls, text: str | bytes) -> Self:
        size = len(text.encode() if isinstance(text, str) else text)
        if size > MAX_EVENT_BYTES:
            raise ValueError(f"a deploy event is at most {MAX_EVENT_BYTES} bytes, not {size}")
        return cls.model_validate_json(text)

    def to_json(self) -> str:
        return self.model_dump_json(indent=2) + "\n"


def is_pre_release(version: str | None) -> bool:
    if version is None:
        return False
    public = version.split("+", 1)[0]
    return "-" in public or bool(_PEP440_PRE.search(public))
