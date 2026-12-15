import contextlib
from pathlib import Path
from typing import Any

import pytest
import yaml

from bake import Context
from bake.cli.common.context import context
from bakelib import (
    BaseSpace,
    GitHubLabel,
    GitHubRepositorySetting,
    GitHubSettingsSpace,
    SquashMergeGitHubSettingsSpace,
)

SETTINGS = ".github/settings.yml"


class ManagedSpace(GitHubSettingsSpace):
    bake_manage_content = True


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def ctx(project: Path) -> Context:
    return context(chdir=project, dry_run=False)


def _settings(project: Path) -> Any:
    return yaml.safe_load((project / SETTINGS).read_text())


class TestBareSpace:
    def test_writes_null_repository_and_labels(self, ctx: Context, project: Path) -> None:
        with ctx:
            ManagedSpace().managed_content_sync()

        assert _settings(project) == {"repository": None, "labels": None}


class ManagedSquashMergeSpace(SquashMergeGitHubSettingsSpace):
    bake_manage_content = True


class TestSquashMergeSpace:
    def test_writes_the_five_squash_merge_settings_sorted(
        self, ctx: Context, project: Path
    ) -> None:
        with ctx:
            ManagedSquashMergeSpace().managed_content_sync()

        settings = _settings(project)
        assert settings == {
            "repository": {
                "allow_merge_commit": False,
                "allow_rebase_merge": False,
                "allow_squash_merge": True,
                "squash_merge_commit_message": "COMMIT_MESSAGES",
                "squash_merge_commit_title": "PR_TITLE",
            },
            "labels": None,
        }
        assert list(settings["repository"]) == sorted(settings["repository"])


DEPLOY = GitHubLabel("deploy", "0e8a16", "Run the deploy jobs gated on this label")
BUG = GitHubLabel("bug", "d73a4a", "Something isn't working: a fix is needed")
SQUASH = GitHubRepositorySetting("allow_squash_merge", True)
TITLE = GitHubRepositorySetting("squash_merge_commit_title", "PR_TITLE")


class DeploySpace(ManagedSpace):
    def _get_github_labels(self) -> list[GitHubLabel]:
        return [*super()._get_github_labels(), DEPLOY]

    def _get_github_repository_settings(self) -> list[GitHubRepositorySetting]:
        return [*super()._get_github_repository_settings(), TITLE]


class BugSpace(ManagedSpace):
    def _get_github_labels(self) -> list[GitHubLabel]:
        return [*super()._get_github_labels(), BUG]

    def _get_github_repository_settings(self) -> list[GitHubRepositorySetting]:
        return [*super()._get_github_repository_settings(), SQUASH]


class DeployThenBug(DeploySpace, BugSpace): ...


class BugThenDeploy(BugSpace, DeploySpace): ...


class TestDeclared:
    def test_declared_labels_and_settings_are_written_sorted(
        self, ctx: Context, project: Path
    ) -> None:
        with ctx:
            DeployThenBug().managed_content_sync()

        assert _settings(project) == {
            "repository": {"allow_squash_merge": True, "squash_merge_commit_title": "PR_TITLE"},
            "labels": [
                {"name": "bug", "color": "d73a4a", "description": BUG.description},
                {"name": "deploy", "color": "0e8a16", "description": DEPLOY.description},
            ],
        }

    def test_the_file_does_not_depend_on_base_order(
        self, ctx: Context, project: Path, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        other = tmp_path_factory.mktemp("other")
        with ctx:
            DeployThenBug().managed_content_sync()
        with contextlib.chdir(other), context(chdir=other, dry_run=False):
            BugThenDeploy().managed_content_sync()

        assert (project / SETTINGS).read_text() == (other / SETTINGS).read_text()

    def test_a_label_is_written_with_a_quoted_colour(self, ctx: Context, project: Path) -> None:
        with ctx:
            DeploySpace().managed_content_sync()

        assert '      color: "0e8a16"\n' in (project / SETTINGS).read_text()


class YamlLookalikesSpace(ManagedSpace):
    def _get_github_labels(self) -> list[GitHubLabel]:
        return [
            GitHubLabel("on", "000000", "true"),
            GitHubLabel("@team", "ffffff", "# not a comment"),
        ]

    def _get_github_repository_settings(self) -> list[GitHubRepositorySetting]:
        return [
            GitHubRepositorySetting("allow_merge_commit", False),
            GitHubRepositorySetting("description", "123"),
            GitHubRepositorySetting("number_setting", 3),
        ]


class TestValuesYamlWouldMisread:
    def test_every_value_reads_back_as_declared(self, ctx: Context, project: Path) -> None:
        with ctx:
            YamlLookalikesSpace().managed_content_sync()

        assert _settings(project) == {
            "repository": {"allow_merge_commit": False, "description": "123", "number_setting": 3},
            "labels": [
                {"name": "@team", "color": "ffffff", "description": "# not a comment"},
                {"name": "on", "color": "000000", "description": "true"},
            ],
        }


class SameDeclarationsTwiceSpace(DeployThenBug):
    def _get_github_labels(self) -> list[GitHubLabel]:
        upper = GitHubLabel("Deploy", DEPLOY.color, DEPLOY.description)
        return [*super()._get_github_labels(), DEPLOY, upper, BUG]

    def _get_github_repository_settings(self) -> list[GitHubRepositorySetting]:
        return [*super()._get_github_repository_settings(), SQUASH]


class DropDeploySpace(DeployThenBug):
    def _get_github_labels(self) -> list[GitHubLabel]:
        return [label for label in super()._get_github_labels() if label.name != "deploy"]

    def _get_github_repository_settings(self) -> list[GitHubRepositorySetting]:
        return [s for s in super()._get_github_repository_settings() if s.key != TITLE.key]


class ReplaceDeploySpace(DeploySpace):
    def _get_github_labels(self) -> list[GitHubLabel]:
        labels = [label for label in super()._get_github_labels() if label.name != "deploy"]
        return [*labels, GitHubLabel("deploy", "ffffff", "Deploy this pull request")]


class TestSameDeclarationsTwice:
    def test_identical_declarations_are_written_once(self, ctx: Context, project: Path) -> None:
        with ctx:
            SameDeclarationsTwiceSpace().managed_content_sync()

        settings = _settings(project)
        assert [label["name"].casefold() for label in settings["labels"]] == ["bug", "deploy"]
        assert list(settings["repository"]) == ["allow_squash_merge", "squash_merge_commit_title"]


class TestDropAndReplace:
    def test_a_dropped_declaration_disappears_from_the_file(
        self, ctx: Context, project: Path
    ) -> None:
        with ctx:
            DeployThenBug().managed_content_sync()
            DropDeploySpace().managed_content_sync()

        settings = _settings(project)
        assert [label["name"] for label in settings["labels"]] == ["bug"]
        assert settings["repository"] == {"allow_squash_merge": True}

    def test_a_bakebook_replaces_a_declared_label(self, ctx: Context, project: Path) -> None:
        with ctx:
            ReplaceDeploySpace().managed_content_sync()

        assert _settings(project)["labels"] == [
            {"name": "deploy", "color": "ffffff", "description": "Deploy this pull request"}
        ]


class TestRepoEdits:
    def test_edits_in_the_three_blocks_survive_a_sync(self, ctx: Context, project: Path) -> None:
        path = project / SETTINGS
        with ctx:
            DeploySpace().managed_content_sync()
            text = path.read_text()
            text = text.replace(
                "    # your own repository settings go below\n",
                "    # your own repository settings go below\n    delete_branch_on_merge: true\n",
            )
            text = text.replace(
                "    # your own labels go below\n",
                "    # your own labels go below\n"
                "    - name: good first issue\n"
                '      color: "7057ff"\n'
                "      description: Good for newcomers\n",
            )
            text += "branches:\n    - name: main\n      protection: null\n"
            path.write_text(text)
            DeploySpace().managed_content_sync()

        assert path.read_text() == text
        settings = _settings(project)
        assert settings["repository"]["delete_branch_on_merge"] is True
        assert [label["name"] for label in settings["labels"]] == ["deploy", "good first issue"]
        assert settings["branches"] == [{"name": "main", "protection": None}]


class WithoutTheSpace(BaseSpace):
    bake_manage_content = True

    def _get_github_labels(self) -> list[GitHubLabel]:
        return [*super()._get_github_labels(), DEPLOY]

    def _get_github_repository_settings(self) -> list[GitHubRepositorySetting]:
        return [*super()._get_github_repository_settings(), SQUASH]


class TestWithoutTheSpace:
    def test_declarations_change_nothing(self, ctx: Context, project: Path) -> None:
        with ctx:
            WithoutTheSpace().managed_content_sync()

        assert not (project / SETTINGS).exists()

    def test_declarations_load_with_managed_content_off(self) -> None:
        class MyBakebook(WithoutTheSpace):
            bake_manage_content = False

        assert MyBakebook().bake_manage_content is False
