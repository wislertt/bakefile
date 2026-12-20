import json
from pathlib import Path

import pytest

from bakelib.spaces.base.ci_context import CiRun
from bakelib.spaces.github_actions.ci_context import (
    EVENT_PATH_ENV,
    GITHUB_ACTIONS_BOT,
    TRIGGER_BRANCH_ENV,
    TRIGGER_EVENT_ENV,
    GitHubActionsContext,
)

GITHUB_ENV = {
    "GITHUB_REPOSITORY": "octo/widgets",
    "GITHUB_REF": "refs/heads/main",
    "GITHUB_EVENT_NAME": "push",
    "GITHUB_RUN_ID": "4242",
    "GITHUB_RUN_ATTEMPT": "2",
    "GITHUB_SERVER_URL": "https://github.com",
}


@pytest.fixture
def github_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in GITHUB_ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)


@pytest.mark.usefixtures("github_env")
def test_github_actions_gives_the_run_from_its_variables() -> None:
    assert GitHubActionsContext().run() == CiRun(
        repo="octo/widgets",
        ref="refs/heads/main",
        event_name="push",
        run_id="4242",
        run_attempt="2",
        run_url="https://github.com/octo/widgets/actions/runs/4242",
        server_url="https://github.com",
    )


@pytest.mark.usefixtures("github_env")
def test_a_missing_variable_is_named_and_leaves_its_field_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GITHUB_SERVER_URL")
    monkeypatch.delenv("GITHUB_REF")

    run = GitHubActionsContext().run()

    assert (run.ref, run.run_url, run.server_url) == ("", "", "")
    assert run.unreadable == {
        "ref": "GITHUB_REF is not set",
        "run_url": "GITHUB_SERVER_URL is not set",
    }


@pytest.mark.usefixtures("github_env")
def test_github_actions_names_its_summary_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    context = GitHubActionsContext()
    assert context.summary_file() is None

    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))

    assert context.summary_file() == tmp_path / "summary.md"


def test_github_actions_commits_as_its_bot_and_fetches_pull_request_heads() -> None:
    assert GitHubActionsContext.committer == GITHUB_ACTIONS_BOT
    assert GitHubActionsContext.pull_request_ref == "refs/pull/{number}/head"


@pytest.mark.parametrize(
    ("event_name", "expected"),
    [
        ("pull_request", True),
        ("pull_request_review", True),
        ("pull_request_target", False),
        ("push", False),
        ("workflow_dispatch", False),
    ],
)
def test_a_pull_request_run_is_one_of_github_s_pull_request_events(
    event_name: str, *, expected: bool
) -> None:
    assert GitHubActionsContext().is_pull_request(event_name) is expected


@pytest.mark.parametrize(
    ("trigger", "branch", "event_name", "ref"),
    [
        ("push", "main", "push", "refs/heads/main"),
        ("workflow_dispatch", "feature", "workflow_dispatch", "refs/heads/feature"),
        ("workflow_dispatch", "v1.2.3", "workflow_dispatch", "refs/tags/v1.2.3"),
        ("pull_request", "feature", "pull_request", "refs/pull/7/merge"),
        ("pull_request_target", "main", "pull_request_target", "refs/heads/main"),
    ],
)
def test_an_event_of_the_recorded_run_has_no_trigger_problem(
    monkeypatch: pytest.MonkeyPatch, trigger: str, branch: str, event_name: str, ref: str
) -> None:
    monkeypatch.setenv(TRIGGER_EVENT_ENV, trigger)
    monkeypatch.setenv(TRIGGER_BRANCH_ENV, branch)

    assert GitHubActionsContext().trigger_problem(event_name, ref) is None


@pytest.mark.parametrize(
    ("trigger", "event_name", "ref", "problem"),
    [
        ("pull_request", "push", "refs/heads/main", "its event_name 'push' is not the run's"),
        ("push", "push", "refs/heads/feature", "is not the run's branch 'main'"),
        ("pull_request", "pull_request", "refs/heads/main", "is not a pull request's"),
        ("pull_request_target", "pull_request_target", "refs/pull/7/merge", "is not the run's"),
    ],
)
def test_an_event_another_run_claims_has_a_trigger_problem(
    monkeypatch: pytest.MonkeyPatch, trigger: str, event_name: str, ref: str, problem: str
) -> None:
    monkeypatch.setenv(TRIGGER_EVENT_ENV, trigger)
    monkeypatch.setenv(TRIGGER_BRANCH_ENV, "main")

    assert problem in (GitHubActionsContext().trigger_problem(event_name, ref) or "")


@pytest.mark.parametrize("unset", [TRIGGER_EVENT_ENV, TRIGGER_BRANCH_ENV])
def test_without_the_recorded_run_s_trigger_every_event_has_a_problem(
    monkeypatch: pytest.MonkeyPatch, unset: str
) -> None:
    monkeypatch.setenv(TRIGGER_EVENT_ENV, "push")
    monkeypatch.setenv(TRIGGER_BRANCH_ENV, "main")
    monkeypatch.delenv(unset)

    problem = GitHubActionsContext().trigger_problem("push", "refs/heads/main")

    assert problem == f"{TRIGGER_EVENT_ENV} and {TRIGGER_BRANCH_ENV} must name the recorded run"


HEAD_SHA = "f" * 40


@pytest.mark.usefixtures("github_env")
class TestPullRequestHeadSha:
    @pytest.fixture
    def event_file(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        path = tmp_path / "event.json"
        monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
        monkeypatch.setenv(EVENT_PATH_ENV, str(path))
        return path

    def test_a_pull_request_run_gives_its_head_from_the_event_payload(
        self, event_file: Path
    ) -> None:
        event_file.write_text(json.dumps({"pull_request": {"head": {"sha": HEAD_SHA}}}))

        assert GitHubActionsContext().pull_request_head_sha() == HEAD_SHA

    @pytest.mark.parametrize("event_name", ["push", "pull_request_target"])
    def test_a_run_that_checks_out_no_pull_request_has_no_head(
        self, event_file: Path, monkeypatch: pytest.MonkeyPatch, event_name: str
    ) -> None:
        event_file.write_text(json.dumps({"pull_request": {"head": {"sha": HEAD_SHA}}}))
        monkeypatch.setenv("GITHUB_EVENT_NAME", event_name)

        assert GitHubActionsContext().pull_request_head_sha() is None

    @pytest.mark.usefixtures("event_file")
    def test_with_no_event_path_there_is_no_head(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv(EVENT_PATH_ENV)

        assert GitHubActionsContext().pull_request_head_sha() is None

    @pytest.mark.parametrize(
        "content",
        [
            None,
            "not json",
            json.dumps({}),
            json.dumps([]),
            json.dumps({"pull_request": {"head": {"sha": 7}}}),
        ],
        ids=["missing", "not-json", "no-key", "not-an-object", "not-a-string"],
    )
    def test_an_unreadable_payload_has_no_head(self, event_file: Path, content: str | None) -> None:
        if content is not None:
            event_file.write_text(content)

        assert GitHubActionsContext().pull_request_head_sha() is None
