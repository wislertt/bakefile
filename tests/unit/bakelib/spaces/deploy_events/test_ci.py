from pathlib import Path

import pytest

from bakelib.spaces.deploy_events.ci import (
    GITHUB_ACTIONS_BOT,
    CiContext,
    CiRun,
    GitHubActionsContext,
)
from bakelib.utils.data_branch import DEFAULT_IDENTITY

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
    )


@pytest.mark.usefixtures("github_env")
def test_a_missing_variable_is_named_and_leaves_its_field_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GITHUB_SERVER_URL")
    monkeypatch.delenv("GITHUB_REF")

    run = GitHubActionsContext().run()

    assert (run.ref, run.run_url) == ("", "")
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


def test_another_ci_s_context_needs_only_its_run() -> None:
    class Pipeline(CiContext):
        def run(self) -> CiRun:
            return CiRun(run_id="7")

    context = Pipeline()

    assert context.run().run_id == "7"
    assert context.summary_file() is None
    assert context.committer == DEFAULT_IDENTITY
    assert context.pull_request_ref is None
