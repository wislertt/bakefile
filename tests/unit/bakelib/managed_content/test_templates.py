from pathlib import Path

import pytest

from bakelib.managed_content import ManagedFile
from bakelib.managed_content.testing import TemplateCase, TemplateSuite
from bakelib.spaces.dvc import DvcSpace
from bakelib.spaces.github_actions import GitHubActionsSpace
from bakelib.utils.gitignore import Upstream

SNAPSHOT_DIR = Path(__file__).parent / "github_gitignore"
# templates downloaded once from github/gitignore at this commit, so the expected .gitignore is real
SNAPSHOT_SHA = "5e329a286aeb62cf9f7ffa6cf8721c4c3caae5b4"
GITHUB_GITIGNORE_SNAPSHOT = Upstream(
    latest_sha=lambda: SNAPSHOT_SHA,
    template=lambda _sha, path: (SNAPSHOT_DIR / f"{path}.gitignore").read_bytes().decode(),
)


SUITE = TemplateSuite(
    packages=["bake", "bakelib"],
    expected_dir=Path(__file__).parent / "expected",
    gitignore_upstream=GITHUB_GITIGNORE_SNAPSHOT,
    # kept for the Space that will write the GitHub Actions workflows
    unused=[
        "bakelib/spaces/github_actions/managed/pre-commit.yml",
        "bakelib/spaces/github_actions/managed/publish.yml",
        "bakelib/spaces/github_actions/managed/test.yml",
    ],
    space_attrs={DvcSpace: {"dvc_remote_name": "origin", "dvc_remote_url": "s3://bucket"}},
)
CASES = SUITE.cases()
REUSABLE_WORKFLOWS = ["test.yml", "pre-commit.yml", "publish.yml"]


class ReusableWorkflowsSpace(GitHubActionsSpace):
    # no bakelib Space writes these yet, so this one renders them for the pedantic check
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {
            **super()._get_managed_files(),
            **{
                f".github/workflows/{name}": ManagedFile("bakelib.spaces.github_actions", name)
                for name in REUSABLE_WORKFLOWS
            },
        }


WORKFLOW_CASES = [case for case in CASES if case.path.startswith(".github/workflows/")] + [
    TemplateCase(
        template=f"bakelib/spaces/github_actions/managed/{name}",
        path=f".github/workflows/{name}",
        space=ReusableWorkflowsSpace,
        managed_file=ManagedFile("bakelib.spaces.github_actions", name),
    )
    for name in REUSABLE_WORKFLOWS
]


def test_templates_are_found() -> None:
    assert "bakelib/spaces/base/managed/oxfmt-config.ts" in {case.template for case in CASES}


def test_every_template_in_a_managed_folder_is_written_by_a_space() -> None:
    SUITE.assert_all_templates_declared()


def test_every_expected_file_belongs_to_a_template() -> None:
    SUITE.assert_no_stale_expected()


@pytest.mark.parametrize("case", CASES, ids=str)
def test_template_renders_to_its_expected_file(case: TemplateCase, tmp_path: Path) -> None:
    SUITE.assert_renders(case, tmp_path)


@pytest.mark.parametrize("case", CASES, ids=str)
def test_template_block_names_match_their_snapshot(case: TemplateCase, tmp_path: Path) -> None:
    SUITE.assert_block_names(case, tmp_path)


@pytest.mark.parametrize("case", CASES, ids=str)
def test_template_renders_clean_and_stable(case: TemplateCase, tmp_path: Path) -> None:
    SUITE.assert_clean_and_stable(case, tmp_path)


def test_every_workflow_template_has_a_pedantic_case() -> None:
    templates = {case.template.rsplit("/", 1)[-1] for case in WORKFLOW_CASES}

    assert templates == {
        "cd.yml",
        "ci.yml",
        "pre-commit.yml",
        "publish.yml",
        "security.yml",
        "semantic-pull-request.yml",
        "test.yml",
    }


@pytest.mark.parametrize("case", WORKFLOW_CASES, ids=str)
def test_workflow_template_passes_jactionlint_pedantic(case: TemplateCase, tmp_path: Path) -> None:
    SUITE.assert_passes_jactionlint(case, tmp_path)
