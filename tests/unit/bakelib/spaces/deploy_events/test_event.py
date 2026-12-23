import json
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from bakelib.spaces.deploy_events.event import (
    KNOWN_SCHEMA,
    MAX_EVENT_BYTES,
    Change,
    DeployEvent,
    OlderFormatError,
    is_pre_release,
)

SHA = "a" * 40


def _fields(**changes: Any) -> dict[str, Any]:
    return {
        "repo": "octo/widgets",
        "unit": "default",
        "env": "pypi",
        "version": "1.2.3",
        "sha": SHA,
        "ref": "refs/heads/main",
        "event_name": "push",
        "kind": "deployed",
        "time": datetime(2026, 12, 19, 10, 30, tzinfo=UTC),
        "run_id": "123456",
        "run_attempt": "1",
        "run_url": "https://github.com/octo/widgets/actions/runs/123456",
        "production": True,
        **changes,
    }


def test_json_round_trip() -> None:
    event = DeployEvent(**_fields())

    assert DeployEvent.from_json(event.to_json()) == event


def test_json_form_has_every_field_with_empty_lead_time() -> None:
    data = DeployEvent(**_fields()).model_dump(mode="json")

    assert data == {
        "schema": 1,
        "repo": "octo/widgets",
        "unit": "default",
        "env": "pypi",
        "version": "1.2.3",
        "sha": SHA,
        "ref": "refs/heads/main",
        "event_name": "push",
        "from_pull_request": None,
        "kind": "deployed",
        "time": "2026-12-19T10:30:00Z",
        "run_id": "123456",
        "run_attempt": "1",
        "run_url": "https://github.com/octo/widgets/actions/runs/123456",
        "production": True,
        "range_start": None,
        "fixes": [],
        "changes": [],
        "lead_time_source": "none",
        "source": None,
        "dirty": False,
        "checks": [],
        "failed_checks": [],
    }


EVENT_FIELDS = """
    schema repo unit env version sha ref event_name from_pull_request kind time run_id run_attempt
    run_url production range_start fixes changes lead_time_source source dirty checks failed_checks
"""
CHANGE_FIELDS = "pr first_commit_time source"
FIELDS_BY_SCHEMA = {1: (set(EVENT_FIELDS.split()), set(CHANGE_FIELDS.split()))}
VALUES_BY_SCHEMA = {
    1: {
        "kind": {"deployed", "check-passed", "check-failed"},
        "lead_time_source": {"none", "git"},
        "source": {"github-actions", "ci", "local"},
    }
}


def _json_names(model: type[BaseModel]) -> set[str]:
    return {field.alias or name for name, field in model.model_fields.items()}


def test_a_change_to_the_event_fields_raises_the_schema() -> None:
    fields = (_json_names(DeployEvent), _json_names(Change))

    assert {KNOWN_SCHEMA: fields} == FIELDS_BY_SCHEMA, (
        "The fields of DeployEvent or Change differ from those pinned for its schema. Raise "
        "`schema` in event.py, then pin the new number and fields in FIELDS_BY_SCHEMA. Without a "
        "new schema, an older bake reads the event as corrupt and `--prune` later deletes it."
    )


def _allowed_values(model: type[BaseModel]) -> dict[str, set[str]]:
    return {
        name: set(form["enum"])
        for name, field in model.model_json_schema()["properties"].items()
        for form in field.get("anyOf", [field])
        if "enum" in form
    }


def test_a_change_to_the_allowed_values_raises_the_schema() -> None:
    assert {KNOWN_SCHEMA: _allowed_values(DeployEvent)} == VALUES_BY_SCHEMA, (
        "The values DeployEvent allows differ from those pinned for its schema. Raise `schema` "
        "in event.py, then pin the new number and values in VALUES_BY_SCHEMA. Without a new "
        "schema, an older bake reads the event as corrupt and `--prune` later deletes it."
    )


def test_an_event_stored_before_the_check_names_reads_with_none() -> None:
    event = DeployEvent(**_fields(kind="check-failed")).model_dump(mode="json", by_alias=True)
    del event["checks"], event["failed_checks"]

    read = DeployEvent.model_validate(event)

    assert (read.checks, read.failed_checks) == ((), ())


def test_json_round_trip_keeps_the_check_names() -> None:
    event = DeployEvent(**_fields(kind="check-failed", checks=("a", "b"), failed_checks=("b",)))

    assert DeployEvent.from_json(event.to_json()) == event


@pytest.mark.parametrize("unit", ["api", "services/api", "a/b.c/d-e"])
def test_json_round_trip_keeps_the_unit(unit: str) -> None:
    event = DeployEvent(**_fields(unit=unit))

    assert DeployEvent.from_json(event.to_json()).unit == unit


def _stored(**fields: Any) -> dict[str, Any]:
    return DeployEvent(**_fields(**fields)).model_dump(mode="json", by_alias=True)


def _without(event: dict[str, Any], field: str) -> dict[str, Any]:
    return {name: value for name, value in event.items() if name != field}


def test_an_event_needs_a_unit() -> None:
    with pytest.raises(ValidationError, match="unit"):
        DeployEvent.model_validate(_without(_stored(), "unit"))


@pytest.mark.parametrize(
    "event",
    [
        _without(_stored(), "unit"),
        _stored() | {"schema": 0},
        _without(_stored(), "unit") | {"schema": 0},
    ],
    ids=["schema-1-without-unit", "lower-schema", "lower-schema-without-unit"],
)
def test_an_event_of_an_older_format_is_refused_as_one(event: dict[str, Any]) -> None:
    with pytest.raises(OlderFormatError, match=r"^of an older format this bake no longer reads$"):
        DeployEvent.from_json(json.dumps(event))


OLD_TEXT = json.dumps(_without(_stored(), "unit"), indent=2)


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(OLD_TEXT[:-2], id="truncated"),
        pytest.param(OLD_TEXT + " " * MAX_EVENT_BYTES, id="over-the-size-cap"),
        pytest.param(json.dumps([json.loads(OLD_TEXT)]), id="a-list"),
        pytest.param('{"schema": 1, "name": "x"}', id="foreign"),
        pytest.param("[" * 100_000, id="deeply-nested"),
        pytest.param(json.dumps(_without(json.loads(OLD_TEXT), "schema")), id="no-schema"),
        pytest.param(json.dumps(_without(json.loads(OLD_TEXT), "env")), id="no-env"),
        pytest.param(json.dumps(json.loads(OLD_TEXT) | {"kind": "x"}), id="bad-field"),
        pytest.param(json.dumps(json.loads(OLD_TEXT) | {"extra": 1}), id="unknown-field"),
        pytest.param(json.dumps(json.loads(OLD_TEXT) | {"repo": "o/x"}), id="run-of-another-repo"),
        pytest.param(json.dumps(json.loads(OLD_TEXT) | {"unit": None}), id="null-unit"),
        pytest.param(json.dumps(json.loads(OLD_TEXT) | {"schema": 2}), id="newer-schema"),
        pytest.param(json.dumps(json.loads(OLD_TEXT) | {"schema": True}), id="schema-true"),
        pytest.param(json.dumps(json.loads(OLD_TEXT) | {"schema": 0.0}), id="schema-0.0"),
    ],
)
def test_text_not_proven_an_event_of_an_older_format_is_only_refused(text: str) -> None:
    with pytest.raises(ValueError) as error:
        DeployEvent.from_json(text)

    assert not isinstance(error.value, OlderFormatError)


@pytest.mark.parametrize("source", ["github-actions", "ci", "local"])
def test_json_round_trip_keeps_the_source_and_dirty(source: str) -> None:
    event = DeployEvent(**_fields(source=source, dirty=True))

    read = DeployEvent.from_json(event.to_json())

    assert (read.source, read.dirty) == (source, True)


def test_an_event_stored_before_source_and_dirty_reads_with_neither() -> None:
    event = DeployEvent(**_fields()).model_dump(mode="json", by_alias=True)
    del event["source"], event["dirty"]

    read = DeployEvent.model_validate(event)

    assert (read.source, read.dirty) == (None, False)


def test_a_local_run_id_is_a_uuid() -> None:
    run_id = "3f2b8c1e-4d5a-4b6c-8d7e-9f0a1b2c3d4e"

    event = DeployEvent(**_fields(run_id=run_id, run_url="", run_attempt=""))

    assert DeployEvent.from_json(event.to_json()).run_id == run_id


@pytest.mark.parametrize("run_id", ["3F2B8C1E-4D5A-4B6C-8D7E-9F0A1B2C3D4E", "3f2b8c1e4d5a", "1-2"])
def test_refuses_a_run_id_that_is_neither_a_number_nor_a_uuid(run_id: str) -> None:
    with pytest.raises(ValidationError, match="run id"):
        DeployEvent(**_fields(run_id=run_id, run_url=""))


def test_refuses_an_unknown_source() -> None:
    with pytest.raises(ValidationError, match="source"):
        DeployEvent(**_fields(source="gitlab"))


def test_a_version_may_be_absent() -> None:
    assert DeployEvent(**_fields(version=None)).version is None


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("env", "../prod"),
        ("env", "a/b"),
        ("env", ""),
        ("env", "a..b"),
        ("unit", "api@v1"),
        ("unit", "a..b"),
        ("unit", ""),
        ("unit", "/a"),
        ("unit", "a/"),
        ("unit", "a//b"),
        ("unit", "a/../b"),
        ("unit", "a/.b"),
        ("unit", "a~b"),
        ("unit", "a\\b"),
        ("version", "1.2/3"),
        ("version", "1..2"),
        ("version", ""),
        ("kind", "exploded"),
        ("kind", ""),
        ("sha", "xyz"),
        ("sha", "A" * 40),
        ("repo", "octo"),
        ("repo", "octo/../x"),
        ("ref", "refs/heads/main\nx"),
        ("ref", "main"),
        ("event_name", "Push Event"),
        ("run_id", "12a"),
        ("run_attempt", "\u0663"),
        ("run_attempt", "-1"),
        ("run_url", "javascript:alert(1)"),
        ("run_url", "https://github.com/octo/widgets/actions/runs/9"),
        ("run_url", "https://github.com:44\u0663/octo/widgets/actions/runs/123456"),
        ("run_url", "https://github.com/octo/widgets/actions/../runs/123456"),
        ("run_url", "https://github.com/other/repo/actions/runs/123456"),
        ("run_url", "https://github.com/octo/widgets/actions/runs/123456?x=1"),
        ("time", datetime(2026, 12, 19, 10, 30)),
        ("time", datetime(2026, 12, 19, 10, 30, tzinfo=timezone(timedelta(hours=7)))),
        ("range_start", "nope"),
        ("fixes", ["1.2.3"]),
        ("fixes", ["v1.2.\u0663"]),
        ("fixes", ["api@1.2.3"]),
        ("fixes", ["a@b@v1.2.3"]),
        ("fixes", ["a..b@v1.2.3"]),
        ("fixes", ["/api@v1.2.3"]),
        ("fixes", ["a//b@v1.2.3"]),
        ("lead_time_source", "Bad Source"),
        ("schema", 2),
    ],
)
def test_refuses_a_bad_field(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        DeployEvent(**_fields(**{field: value}))


@pytest.mark.parametrize("field", ["repo", "sha", "ref", "event_name", "run_id", "run_attempt"])
def test_an_unreadable_body_field_may_be_empty(field: str) -> None:
    event = DeployEvent(**_fields(**{field: "", "run_url": ""}))

    assert getattr(event, field) == ""


def test_takes_another_ci_s_repo_ref_and_run_url() -> None:
    event = DeployEvent(
        **_fields(
            repo="group/sub/widgets",
            ref="refs/merge-requests/7/head",
            event_name="merge_request_event",
            run_url="https://gitlab.example.com:8443/group/sub/widgets/-/pipelines/123456",
        )
    )

    assert event.repo == "group/sub/widgets"


def test_fixes_keep_a_bare_tag_and_a_unit_s_tag_as_written() -> None:
    event = DeployEvent(**_fields(fixes=["v1.2.3", "api@v1.2.3", "services/api@v1.2.3"]))

    assert event.fixes == ("v1.2.3", "api@v1.2.3", "services/api@v1.2.3")


def test_refuses_an_unknown_field() -> None:
    with pytest.raises(ValidationError):
        DeployEvent(**_fields(extra="x"))


def test_refuses_json_over_the_size_cap() -> None:
    text = DeployEvent(**_fields()).to_json() + " " * MAX_EVENT_BYTES

    with pytest.raises(ValueError, match="bytes"):
        DeployEvent.from_json(text)


def test_refuses_json_that_is_not_an_event_naming_each_field_on_one_line() -> None:
    with pytest.raises(ValueError, match=r"^repo: Field required; unit: Field required; ") as error:
        DeployEvent.from_json('{"schema": 1}')

    assert "\n" not in str(error.value)


def test_refuses_a_run_url_of_another_repo_naming_the_repo() -> None:
    text = DeployEvent(**_fields()).to_json().replace('octo/widgets"', 'other/x"', 1)

    with pytest.raises(ValueError) as error:
        DeployEvent.from_json(text)

    assert str(error.value) == (
        "run_url https://github.com/octo/widgets/actions/runs/123456 is not a run of repo 'other/x'"
    )


@pytest.mark.parametrize(
    ("version", "expected"),
    [
        ("1.2.3", False),
        ("1.2.3+local.1", False),
        ("1.2.3-beta.2.post.3", True),
        ("0.0.131-beta.2.post.19", True),
        ("1.2.3-rc.1", True),
        ("1.2.3-alpha.1+build.5", True),
        ("1.2.3+build-5", False),
        (None, False),
    ],
)
def test_is_pre_release(version: str | None, expected: bool) -> None:
    assert is_pre_release(version) is expected
