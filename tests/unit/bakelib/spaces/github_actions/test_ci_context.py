import json
from pathlib import Path

import pytest

from bake.cli.common.context import context
from bakelib.spaces.base.ci_context import CiRun
from bakelib.spaces.github_actions.ci_context import (
    EVENT_PATH_ENV,
    GITHUB_ACTIONS_BOT,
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


@pytest.mark.usefixtures("github_env")
class TestPullRequestLookup:
    def test_a_branch_deploy_looks_for_pull_requests_into_its_branch(self) -> None:
        lookup = GitHubActionsContext().pull_request_lookup(
            context(), repo="octo/widgets", ref="refs/heads/release"
        )

        assert (lookup.repo, lookup.host, lookup.branch) == (
            "octo/widgets",
            "github.com",
            "release",
        )

    def test_a_tag_deploy_takes_the_default_branch_from_the_event_payload(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = tmp_path / "event.json"
        path.write_text(json.dumps({"repository": {"default_branch": "trunk"}}))
        monkeypatch.setenv(EVENT_PATH_ENV, str(path))

        lookup = GitHubActionsContext().pull_request_lookup(
            context(), repo="octo/widgets", ref="refs/tags/v1.0.0"
        )

        assert (lookup.branch, lookup.unavailable) == ("trunk", None)

    def test_a_tag_deploy_with_no_payload_has_no_lookup(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv(EVENT_PATH_ENV, raising=False)

        lookup = GitHubActionsContext().pull_request_lookup(
            context(), repo="octo/widgets", ref="refs/tags/v1.0.0"
        )

        assert lookup.unavailable == (
            "refs/tags/v1.0.0 names no branch and the default branch is unknown"
        )
