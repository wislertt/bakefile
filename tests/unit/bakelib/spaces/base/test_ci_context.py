import pytest

from bake.cli.common.context import context as bake_context
from bake.utils.settings import bake_settings
from bakelib.spaces.base import BaseSpace
from bakelib.spaces.base.ci_context import NO_CI_CONTEXT, CiContext, CiRun
from bakelib.spaces.github_actions.ci_context import GitHubActionsContext
from bakelib.spaces.github_actions.space import GitHubActionsSpace
from bakelib.utils.data_branch import DEFAULT_IDENTITY


def test_another_ci_s_context_needs_only_its_run() -> None:
    class Pipeline(CiContext):
        def run(self) -> CiRun:
            return CiRun(run_id="7")

    context = Pipeline()

    assert context.is_ci
    assert context.run().run_id == "7"
    assert context.summary_file() is None
    assert context.committer == DEFAULT_IDENTITY
    assert context.pull_request_ref is None
    assert not context.is_pull_request("merge_request_event")
    assert context.from_pull_request("push") is False
    assert context.from_pull_request("") is None
    assert context.pull_request_head_sha() is None
    assert context.pull_request_lookup(bake_context(), repo="g/w", ref="refs/heads/main") is None


def test_outside_ci_the_context_is_empty() -> None:
    assert not NO_CI_CONTEXT.is_ci
    assert NO_CI_CONTEXT.run() == CiRun()
    assert NO_CI_CONTEXT.summary_file() is None
    assert NO_CI_CONTEXT.committer == DEFAULT_IDENTITY


def test_a_space_has_no_ci_context_of_its_own(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", True)

    assert BaseSpace()._get_ci_context() is NO_CI_CONTEXT


@pytest.mark.parametrize("on_github", [True, False])
def test_a_github_actions_space_reads_github_actions_only_there(
    monkeypatch: pytest.MonkeyPatch, *, on_github: bool
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", on_github)

    context = GitHubActionsSpace()._get_ci_context()

    assert isinstance(context, GitHubActionsContext) is on_github
    assert context.is_ci is on_github
