import contextlib
import fnmatch
from dataclasses import replace
from pathlib import Path
from typing import Any, ClassVar

import pytest
import yaml

from bake import Context
from bake.cli.common.context import context
from bakelib import (
    GitHubLabel,
    GitHubRepositorySetting,
    GitHubRuleset,
    GitHubSettingsSpace,
    RootDeployEventsSpace,
    ZervFlowGitHubSettingsSpace,
)
from bakelib.managed_content import ManagedContentError
from bakelib.spaces.github_settings.space import RELEASE_TAGS_RULESET, _check_file
from tests.utils.cli import exit_code
from tests.utils.sync import sync_error

SETTINGS = ".github/settings.yml"
DELETE_BRANCH = {"delete_branch_on_merge": True}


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
    def test_writes_delete_branch_on_merge_and_null_labels_and_rulesets(
        self, ctx: Context, project: Path
    ) -> None:
        with ctx:
            ManagedSpace().managed_content_sync()

        # the app skips a null section; an empty list would delete every label or ruleset
        assert _settings(project) == {"repository": DELETE_BRANCH, "labels": None, "rulesets": None}

    @pytest.mark.parametrize("value", ["true", "false"])
    def test_delete_branch_on_merge_written_in_the_repository_block_says_how_to_keep_it(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture, value: str
    ) -> None:
        with ctx:
            ManagedSpace().managed_content_sync()
            _write_in_block(
                project,
                "    # your own repository settings go below\n",
                f"    delete_branch_on_merge: {value}\n",
            )
        err = sync_error(ManagedSpace, project, capsys, records_edits=True)

        assert "declared true by GitHubSettingsSpace; for true, delete the written line" in err
        assert "for false, keep it and override `_get_github_repository_settings()`" in err

    def test_following_the_delete_branch_on_merge_hint_keeps_false(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        class KeepBranches(ManagedSpace):
            def _get_github_repository_settings(self) -> list[GitHubRepositorySetting]:
                declared = super()._get_github_repository_settings()
                return [s for s in declared if s.key != "delete_branch_on_merge"]

        with ctx:
            ManagedSpace().managed_content_sync()
            _write_in_block(
                project,
                "    # your own repository settings go below\n",
                "    delete_branch_on_merge: false\n",
            )
        sync_error(ManagedSpace, project, capsys, records_edits=True)

        with context(chdir=project, dry_run=False):
            KeepBranches().managed_content_sync()

        assert _settings(project)["repository"] == {"delete_branch_on_merge": False}


class ManagedZervFlowSettingsSpace(ZervFlowGitHubSettingsSpace):
    bake_manage_content = True


class TestZervFlowSettingsSpace:
    def test_writes_the_squash_merge_settings_sorted(self, ctx: Context, project: Path) -> None:
        with ctx:
            ManagedZervFlowSettingsSpace().managed_content_sync()

        settings = _settings(project)
        assert settings == {
            "repository": {
                "allow_merge_commit": False,
                "allow_rebase_merge": False,
                "allow_squash_merge": True,
                "delete_branch_on_merge": True,
                "squash_merge_commit_message": "COMMIT_MESSAGES",
                "squash_merge_commit_title": "PR_TITLE",
            },
            "labels": None,
            "rulesets": None,
        }
        assert list(settings["repository"]) == sorted(settings["repository"])

    @pytest.mark.parametrize(
        "bases",
        [
            (ZervFlowGitHubSettingsSpace, RootDeployEventsSpace),
            (RootDeployEventsSpace, ZervFlowGitHubSettingsSpace),
        ],
        ids=["squash-first", "deploy-events-first"],
    )
    def test_with_deploy_events_the_squash_commit_takes_the_pr_body(
        self, ctx: Context, project: Path, bases: tuple[type, ...]
    ) -> None:
        bakebook = type("MyBakebook", bases, {"bake_manage_content": True})

        with ctx:
            bakebook().managed_content_sync()

        assert _settings(project)["repository"]["squash_merge_commit_message"] == "PR_BODY"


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
            "repository": {
                "allow_squash_merge": True,
                **DELETE_BRANCH,
                "squash_merge_commit_title": "PR_TITLE",
            },
            "labels": [
                {"name": "bug", "color": "d73a4a", "description": BUG.description},
                {"name": "deploy", "color": "0e8a16", "description": DEPLOY.description},
            ],
            "rulesets": None,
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
            "rulesets": None,
        }

    def test_text_is_always_quoted_and_other_values_never(
        self, ctx: Context, project: Path
    ) -> None:
        with ctx:
            NumberLookalikesSpace().managed_content_sync()

        lines = (project / SETTINGS).read_text(encoding="utf-8").splitlines()
        assert '    - name: "1e3"' in lines
        assert '      description: "Größe \\"XL\\""' in lines
        assert '    homepage: "0o17"' in lines
        assert "    allow_merge_commit: false" in lines
        assert "    number_setting: 3" in lines


class NumberLookalikesSpace(YamlLookalikesSpace):
    def _get_github_labels(self) -> list[GitHubLabel]:
        # js-yaml reads 1e3 and 0o17 as numbers, PyYAML as text
        return [GitHubLabel("1e3", "000000", 'Größe "XL"')]

    def _get_github_repository_settings(self) -> list[GitHubRepositorySetting]:
        return [
            *super()._get_github_repository_settings(),
            GitHubRepositorySetting("homepage", "0o17"),
        ]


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
        assert list(settings["repository"]) == [
            "allow_squash_merge",
            "delete_branch_on_merge",
            "squash_merge_commit_title",
        ]


class TestDropAndReplace:
    def test_a_dropped_declaration_disappears_from_the_file(
        self, ctx: Context, project: Path
    ) -> None:
        with ctx:
            DeployThenBug().managed_content_sync()
            DropDeploySpace().managed_content_sync()

        settings = _settings(project)
        assert [label["name"] for label in settings["labels"]] == ["bug"]
        assert settings["repository"] == {"allow_squash_merge": True, **DELETE_BRANCH}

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
                "    # your own repository settings go below\n    has_wiki: false\n",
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
        assert settings["repository"]["has_wiki"] is False
        assert [label["name"] for label in settings["labels"]] == ["deploy", "good first issue"]
        assert settings["branches"] == [{"name": "main", "protection": None}]


class OtherDeploySpace(ManagedSpace):
    def _get_github_labels(self) -> list[GitHubLabel]:
        return [*super()._get_github_labels(), GitHubLabel("Deploy", "ffffff", "Ship it")]


class DeployClash(DeploySpace, OtherDeploySpace): ...


class TestDeclarationClash:
    def test_one_label_declared_two_ways_fails_naming_both_spaces_and_values(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(DeployClash, project, capsys)

        assert "'deploy'" in err
        assert "DeploySpace" in err
        assert "OtherDeploySpace" in err
        assert "0e8a16" in err
        assert "ffffff" in err
        assert DEPLOY.description in err
        assert "Ship it" in err
        assert "_get_github_labels()" in err

    def test_one_setting_declared_two_ways_fails_naming_both_spaces_and_values(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(TitleClash, project, capsys)

        assert "'squash_merge_commit_title'" in err
        assert "DeploySpace" in err
        assert "CommitTitleSpace" in err
        assert "'PR_TITLE'" in err
        assert "'COMMIT_OR_PR_TITLE'" in err
        assert "_get_github_repository_settings()" in err

    def test_true_and_1_are_different_values(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(BoolAndIntClash, project, capsys)

        assert "'allow_squash_merge'" in err
        assert "BugSpace as True" in err
        assert "IntSquashSpace as 1" in err

    def test_setting_keys_compare_exactly(self, ctx: Context, project: Path) -> None:
        with ctx:
            UpperTitle().managed_content_sync()

        assert _settings(project)["repository"] == {
            "SQUASH_MERGE_COMMIT_TITLE": "COMMIT_OR_PR_TITLE",
            **DELETE_BRANCH,
            "squash_merge_commit_title": "PR_TITLE",
        }


class CommitTitleSpace(ManagedSpace):
    title: ClassVar[str] = "squash_merge_commit_title"

    def _get_github_repository_settings(self) -> list[GitHubRepositorySetting]:
        setting = GitHubRepositorySetting(self.title, "COMMIT_OR_PR_TITLE")
        return [*super()._get_github_repository_settings(), setting]


class TitleClash(DeploySpace, CommitTitleSpace): ...


class IntSquashSpace(ManagedSpace):
    def _get_github_repository_settings(self) -> list[GitHubRepositorySetting]:
        setting = GitHubRepositorySetting(SQUASH.key, 1)
        return [*super()._get_github_repository_settings(), setting]


class BoolAndIntClash(BugSpace, IntSquashSpace): ...


class UpperTitle(DeploySpace, CommitTitleSpace):
    title: ClassVar[str] = "SQUASH_MERGE_COMMIT_TITLE"


def _write_in_block(project: Path, marker: str, lines: str) -> None:
    path = project / SETTINGS
    path.write_text(path.read_text().replace(marker, marker + lines))


class TestBlockClash:
    def test_a_declared_label_written_in_the_labels_block_fails(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with ctx:
            DeploySpace().managed_content_sync()
            _write_in_block(
                project,
                "    # your own labels go below\n",
                '    - name: Deploy\n      color: "ffffff"\n      description: Mine\n',
            )
        err = sync_error(DeploySpace, project, capsys, records_edits=True)

        assert "'Deploy'" in err
        assert "'labels'" in err
        assert "DeploySpace" in err
        assert "_get_github_labels()" in err

    def test_a_declared_setting_written_in_the_repository_block_fails(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with ctx:
            DeploySpace().managed_content_sync()
            _write_in_block(
                project,
                "    # your own repository settings go below\n",
                "    squash_merge_commit_title: PR_TITLE\n",
            )
        err = sync_error(DeploySpace, project, capsys, records_edits=True)

        assert "'squash_merge_commit_title'" in err
        assert "'repository'" in err
        assert "DeploySpace" in err
        assert "_get_github_repository_settings()" in err

    def test_a_top_level_key_written_twice_fails_naming_both_lines(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with ctx:
            DeploySpace().managed_content_sync()
            (project / SETTINGS).write_text(
                (project / SETTINGS).read_text() + "labels:\n    - name: deploy\n"
            )
        err = sync_error(DeploySpace, project, capsys, records_edits=True)

        assert "the top-level key 'labels' would be in the file twice (lines 7 and 17)" in err

    def test_a_column_0_rulesets_key_in_the_labels_block_fails(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with ctx:
            DeploySpace().managed_content_sync()
            _write_in_block(
                project, "    # your own labels go below\n", "rulesets:\n" + OWN_RULESET
            )
        err = sync_error(DeploySpace, project, capsys, records_edits=True)

        assert "the top-level key 'rulesets' would be in the file twice" in err

    @pytest.mark.parametrize(
        ("marker", "lines"),
        [
            pytest.param("    # your own labels go below\n", "    - name: [deploy\n", id="labels"),
            pytest.param(
                "# your own settings go below, such as branches:\n",
                "rulesets:\n    - name: [docs\n",
                id="repo",
            ),
        ],
    )
    def test_a_block_that_breaks_the_yaml_fails(
        self,
        ctx: Context,
        project: Path,
        capsys: pytest.CaptureFixture,
        marker: str,
        lines: str,
    ) -> None:
        with ctx:
            DeploySpace().managed_content_sync()
            _write_in_block(project, marker, lines)
        err = sync_error(DeploySpace, project, capsys, records_edits=True)

        assert "the file would not be valid YAML (" in err
        assert " at line " in err

    def test_a_yaml_error_without_a_line_is_still_reported(self) -> None:
        with pytest.raises(ManagedContentError, match=r"valid YAML \(unacceptable character"):
            _check_file("\x00")


OWN_DEPLOY = '    - name: Deploy\n      color: "ffffff"\n      description: Mine\n'
OWN_TITLE = "    squash_merge_commit_title: PR_TITLE\n"
WRITTEN_ENTRIES = pytest.mark.parametrize(
    ("marker", "lines"),
    [
        pytest.param("    # your own labels go below\n", OWN_DEPLOY, id="label"),
        pytest.param("    # your own repository settings go below\n", OWN_TITLE, id="setting"),
    ],
)


class TestFollowingTheBlockClashError:
    @WRITTEN_ENTRIES
    def test_dropping_the_declared_entry_keeps_the_written_one(
        self,
        ctx: Context,
        project: Path,
        capsys: pytest.CaptureFixture,
        marker: str,
        lines: str,
    ) -> None:
        with ctx:
            DeployThenBug().managed_content_sync()
        _write_in_block(project, marker, lines)
        err = sync_error(DeployThenBug, project, capsys, records_edits=True)
        assert "only bake.lock written" in err

        with context(chdir=project, dry_run=False):
            DropDeploySpace().managed_content_sync()

        assert marker + lines in (project / SETTINGS).read_text()
        settings = _settings(project)
        assert "deploy" not in [label["name"] for label in settings["labels"]]

    def test_an_edit_outside_the_blocks_of_another_file_is_still_refused(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        config = project / "oxfmt.config.ts"
        with ctx:
            DeployThenBug().managed_content_sync()
        _write_in_block(project, "    # your own labels go below\n", OWN_DEPLOY)
        config.write_text(config.read_text().replace("semi: false", "semi: true"))
        sync_error(DeployThenBug, project, capsys, records_edits=True)

        err = sync_error(DropDeploySpace, project, capsys)

        assert "expected ' semi: false,'" in err
        assert SETTINGS not in err

    def test_a_dry_run_records_nothing(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with ctx:
            DeployThenBug().managed_content_sync()
            _write_in_block(project, "    # your own labels go below\n", OWN_DEPLOY)
            lock = (project / "bake.lock").read_text()
            capsys.readouterr()

            code = exit_code(lambda: DeployThenBug().managed_content_sync(dry_run=True))

        assert code == 2
        assert (project / "bake.lock").read_text() == lock
        assert "nothing written" in capsys.readouterr().err


class TestUpgradeDeclaresAWrittenEntry:
    @pytest.mark.parametrize("force", [False, True])
    @WRITTEN_ENTRIES
    def test_deleting_the_written_entry_lets_sync_write_the_declared_one(
        self,
        ctx: Context,
        project: Path,
        capsys: pytest.CaptureFixture,
        marker: str,
        lines: str,
        force: bool,
    ) -> None:
        path = project / SETTINGS
        own_label = "    - name: mine\n"
        with ctx:
            BugSpace().managed_content_sync()
            _write_in_block(project, "    # your own labels go below\n", own_label)
            _write_in_block(project, marker, lines)
            BugSpace().managed_content_sync()
        sync_error(DeployThenBug, project, capsys)

        path.write_text(path.read_text().replace(lines, ""))
        with context(chdir=project, dry_run=False):
            DeployThenBug().managed_content_sync(force=force)

        settings = _settings(project)
        assert [label["name"] for label in settings["labels"]] == ["bug", "deploy", "mine"]
        assert settings["repository"]["squash_merge_commit_title"] == "PR_TITLE"
        assert lines not in path.read_text()
        assert lines.strip() not in (project / "bake.lock").read_text()


class RecordingSpace(RootDeployEventsSpace, ManagedSpace): ...


OWN_RULESET = (
    "    - name: docs\n"
    "      target: branch\n"
    "      enforcement: active\n"
    "      conditions:\n"
    "          ref_name:\n"
    "              include: [refs/heads/docs]\n"
    "              exclude: []\n"
    "      rules:\n"
    "          - type: deletion\n"
)
ADMIN_BYPASS = [{"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "always"}]


class TestRulesets:
    def test_a_bakebook_recording_deploy_events_protects_main_and_release_tags(
        self, ctx: Context, project: Path
    ) -> None:
        with ctx:
            RecordingSpace().managed_content_sync()

        branch, tags = _settings(project)["rulesets"]
        assert branch["name"] == "bake-default-branch"
        assert (branch["target"], branch["enforcement"]) == ("branch", "active")
        assert branch["bypass_actors"] == ADMIN_BYPASS
        assert branch["conditions"] == {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}}
        assert [rule["type"] for rule in branch["rules"]] == [
            "deletion",
            "non_fast_forward",
            "pull_request",
        ]
        assert branch["rules"][2]["parameters"]["required_approving_review_count"] == 0
        assert tags["name"] == "bake-release-tags"
        assert (tags["target"], tags["bypass_actors"]) == ("tag", ADMIN_BYPASS)
        assert tags["conditions"]["ref_name"]["include"] == [
            "refs/tags/v*.*.*",
            "refs/tags/*@v*.*.*",
        ]
        assert tags["conditions"]["ref_name"]["exclude"] == [
            "refs/tags/v*.*.*-*",
            "refs/tags/*@v*.*.*-*",
        ]
        assert [rule["type"] for rule in tags["rules"]] == ["deletion", "update"]

    @pytest.mark.parametrize(
        ("tag", "protected"),
        [
            ("v1.2.3", True),
            ("api@v1.2.3", True),
            ("v1.2.3+build.5", True),
            ("v1.2.3-beta.2", False),
            ("v1.2.3-rc.1", False),
            ("api@v1.2.3-rc.1", False),
            ("v2", False),
        ],
    )
    def test_only_a_final_release_tag_is_protected(self, tag: str, protected: bool) -> None:
        ruleset = RELEASE_TAGS_RULESET
        ref = f"refs/tags/{tag}"

        def matches(patterns: tuple[str, ...]) -> bool:
            # a tag holds no /, so fnmatch reads these patterns as GitHub does
            return any(fnmatch.fnmatchcase(ref, pattern) for pattern in patterns)

        assert (matches(ruleset.include) and not matches(ruleset.exclude)) is protected

    def test_a_bakebook_recording_nothing_writes_null_rulesets(
        self, ctx: Context, project: Path
    ) -> None:
        with ctx:
            ManagedZervFlowSettingsSpace().managed_content_sync()

        text = (project / SETTINGS).read_text()
        assert "rulesets:\n    # your own rulesets go below\n" in text
        assert _settings(project)["rulesets"] is None

    def test_a_ruleset_the_bakebook_declares_is_written_beside_bake_s(
        self, ctx: Context, project: Path
    ) -> None:
        class Own(RecordingSpace):
            def _get_github_rulesets(self) -> list[GitHubRuleset]:
                own = GitHubRuleset("docs", "branch", ("refs/heads/docs",), ("deletion",))
                return [*super()._get_github_rulesets(), own]

        with ctx:
            Own().managed_content_sync()

        names = [ruleset["name"] for ruleset in _settings(project)["rulesets"]]
        assert names == ["bake-default-branch", "bake-release-tags", "docs"]

    @pytest.mark.parametrize("space", [ManagedSpace, RecordingSpace], ids=["none", "bake-s"])
    def test_a_ruleset_written_in_the_rulesets_block_survives_a_sync(
        self, ctx: Context, project: Path, space: type[ManagedSpace]
    ) -> None:
        path = project / SETTINGS
        with ctx:
            space().managed_content_sync()
            _write_in_block(project, "    # your own rulesets go below\n", OWN_RULESET)
            text = path.read_text()
            space().managed_content_sync()

        assert path.read_text() == text
        names = [ruleset["name"] for ruleset in _settings(project)["rulesets"]]
        bakes = ["bake-default-branch", "bake-release-tags"] if space is RecordingSpace else []
        assert names == [*bakes, "docs"]

    @pytest.mark.parametrize("space", [ManagedSpace, RecordingSpace], ids=["none", "bake-s"])
    def test_a_rulesets_key_written_in_the_repo_block_fails(
        self,
        ctx: Context,
        project: Path,
        capsys: pytest.CaptureFixture,
        space: type[ManagedSpace],
    ) -> None:
        with ctx:
            space().managed_content_sync()
            _write_in_block(
                project,
                "# your own settings go below, such as branches:\n",
                "rulesets:\n" + OWN_RULESET,
            )
        err = sync_error(space, project, capsys, records_edits=True)

        assert "`rulesets` is written in the editable block 'repo'" in err
        assert "cut the `rulesets:` line and its entries" in err

    @pytest.mark.parametrize("space", [ManagedSpace, RecordingSpace], ids=["none", "bake-s"])
    def test_following_the_repo_block_error_keeps_the_rulesets(
        self,
        ctx: Context,
        project: Path,
        capsys: pytest.CaptureFixture,
        space: type[ManagedSpace],
    ) -> None:
        path = project / SETTINGS
        written = "rulesets:\n" + OWN_RULESET.replace("\n    ", "\n")[4:]
        with ctx:
            space().managed_content_sync()
            path.write_text(path.read_text() + written)
        sync_error(space, project, capsys, records_edits=True)

        path.write_text(path.read_text().replace(written, ""))
        with context(chdir=project, dry_run=False):
            space().managed_content_sync()
            _write_in_block(project, "    # your own rulesets go below\n", OWN_RULESET)
            space().managed_content_sync()

        assert _settings(project)["rulesets"][-1]["name"] == "docs"

    @pytest.mark.parametrize("empty", ["    []\n", "    # none\n    []\n"])
    def test_an_empty_list_in_the_rulesets_block_fails(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture, empty: str
    ) -> None:
        with ctx:
            ManagedSpace().managed_content_sync()
            _write_in_block(project, "    # your own rulesets go below\n", empty)
        err = sync_error(ManagedSpace, project, capsys, records_edits=True)

        assert "`rulesets: []`" in err
        assert "delete every ruleset on the repo" in err
        assert "an empty editable block 'rulesets', which the file writes as null, leaves" in err

    def test_a_declared_ruleset_written_in_the_rulesets_block_fails(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with ctx:
            RecordingSpace().managed_content_sync()
            _write_in_block(
                project,
                "    # your own rulesets go below\n",
                '    - name: "bake-release-tags"\n      target: tag\n',
            )
        err = sync_error(RecordingSpace, project, capsys, records_edits=True)

        assert "ruleset 'bake-release-tags' is written in the editable block 'rulesets'" in err
        assert "declared by GitHubSettingsSpace" in err
        assert "_get_github_rulesets()" in err

    def test_two_spaces_declaring_one_ruleset_name_differently_fail(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        class Loose(RecordingSpace):
            def _get_github_rulesets(self) -> list[GitHubRuleset]:
                loose = GitHubRuleset("bake-release-tags", "tag", ("refs/tags/*",), ("deletion",))
                return [*super()._get_github_rulesets(), loose]

        err = sync_error(Loose, project, capsys)

        assert "ruleset 'bake-release-tags' is declared by both" in err

    def test_two_ruleset_names_differing_only_by_case_fail(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        class Upper(RecordingSpace):
            def _get_github_rulesets(self) -> list[GitHubRuleset]:
                upper = replace(RELEASE_TAGS_RULESET, name="Bake-Release-Tags")
                return [*super()._get_github_rulesets(), upper]

        err = sync_error(Upper, project, capsys)

        assert "ruleset 'bake-release-tags' is declared by both" in err
        assert "as 'bake-release-tags' on tag" in err
        assert "as 'Bake-Release-Tags' on tag" in err

    def test_a_declared_ruleset_written_in_another_case_fails(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with ctx:
            RecordingSpace().managed_content_sync()
            _write_in_block(
                project,
                "    # your own rulesets go below\n",
                '    - name: "Bake-Release-Tags"\n      target: tag\n',
            )
        err = sync_error(RecordingSpace, project, capsys, records_edits=True)

        assert "ruleset 'Bake-Release-Tags' is written in the editable block 'rulesets'" in err

    @pytest.mark.parametrize(
        ("args", "match"),
        [
            (("", "branch", ("refs/heads/x",), ("deletion",)), "give it a name"),
            (("x", "repo", ("refs/heads/x",), ("deletion",)), "is not branch or tag"),
            (("x", "branch", (), ("deletion",)), "a ref pattern"),
            (("x", "branch", ("refs/heads/x",), ("required_signatures",)), "unknown rules"),
            (("x", "branch", ("refs/heads/x",), ()), "give it a rule"),
        ],
    )
    def test_a_bad_ruleset_raises_where_it_is_declared(self, args: tuple, match: str) -> None:
        with pytest.raises(ValueError, match=match):
            GitHubRuleset(*args)
