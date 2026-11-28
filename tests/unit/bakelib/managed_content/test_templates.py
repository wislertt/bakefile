from pathlib import Path

import pytest

from bakelib.factories import BaseFactory, GlossaryContext
from bakelib.managed_content.testing import TemplateCase, TemplateSuite
from bakelib.spaces.dvc import DvcSpace
from bakelib.spaces.github_actions import ZervFlowGitHubActionsSpace
from bakelib.spaces.python import PythonLibSpace, PythonSpace
from bakelib.utils.gitignore import Upstream

SNAPSHOT_DIR = Path(__file__).parent / "github_gitignore"
# templates downloaded once from github/gitignore at this commit, so the expected .gitignore is real
SNAPSHOT_SHA = "5e329a286aeb62cf9f7ffa6cf8721c4c3caae5b4"
GITHUB_GITIGNORE_SNAPSHOT = Upstream(
    latest_sha=lambda: SNAPSHOT_SHA,
    template=lambda _sha, path: (SNAPSHOT_DIR / f"{path}.gitignore").read_bytes().decode(),
)


class ZervFlowPythonSpace(ZervFlowGitHubActionsSpace, PythonSpace): ...


class ZervFlowPythonLibSpace(ZervFlowPythonSpace, PythonLibSpace): ...


class TwoGlossaryContextsFactory(BaseFactory):
    def _get_glossary_contexts(self) -> dict[str, GlossaryContext]:
        topics = tuple(self._get_glossary_topics().values())
        return {
            "ordering": GlossaryContext(
                "Ordering", "src/ordering/GLOSSARY.md", "Receives and tracks orders.", topics
            ),
            "billing": GlossaryContext("Billing", "src/billing/GLOSSARY.md"),
        }


SUITE = TemplateSuite(
    packages=["bake", "bakelib"],
    expected_dir=Path(__file__).parent / "expected",
    gitignore_upstream=GITHUB_GITIGNORE_SNAPSHOT,
    space_attrs={
        DvcSpace: {"dvc_remote_name": "origin", "dvc_remote_url": "s3://bucket"},
        # fills the tracker slot, so BaseFactory renders its own templates alone
        BaseFactory: {"factory_slot": "tracker"},
    },
    # each set of flow jobs that renders differently, and a glossary with two contexts
    spaces=[ZervFlowPythonSpace, ZervFlowPythonLibSpace, TwoGlossaryContextsFactory],
)
CASES = SUITE.cases()
WORKFLOW_CASES = [case for case in CASES if case.path.startswith(".github/workflows/")]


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
