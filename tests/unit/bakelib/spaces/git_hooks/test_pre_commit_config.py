import contextlib
import tomllib
from pathlib import Path

import pytest
import yaml

from bake import Context
from bake.cli.common.context import context
from bakelib import GitHook, ManagedFile, PreCommitSpace
from bakelib.spaces.dvc import DvcSpace

CONFIG = ".pre-commit-config.yaml"


class ManagedSpace(PreCommitSpace):
    bake_manage_content = True


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def ctx(project: Path) -> Context:
    return context(chdir=project, dry_run=False)


def _hooks(project: Path) -> dict[str, list[str]]:
    config = yaml.safe_load((project / CONFIG).read_text())
    return {repo["repo"]: [hook["id"] for hook in repo["hooks"]] for repo in config["repos"]}


class TestDefaults:
    def test_sync_writes_the_shared_hooks(self, ctx: Context, project: Path) -> None:
        with ctx:
            ManagedSpace().managed_content_sync()

        assert _hooks(project) == {
            "https://github.com/pre-commit/pre-commit-hooks": [
                "trailing-whitespace",
                "end-of-file-fixer",
                "check-yaml",
                "check-added-large-files",
            ],
            "https://github.com/gitleaks/gitleaks": ["gitleaks"],
            "local": ["lint"],
        }


class TypecheckSpace(ManagedSpace):
    def _get_git_hooks(self) -> dict[str, GitHook]:
        return {**super()._get_git_hooks(), "typecheck": GitHook("bake typecheck", ("pre-commit",))}


class DocsSpace(ManagedSpace):
    def _get_git_hooks(self) -> dict[str, GitHook]:
        return {
            **super()._get_git_hooks(),
            "docs": GitHook("bake docs", ("pre-commit", "pre-push")),
        }


class TypecheckThenDocs(TypecheckSpace, DocsSpace):
    pass


class DocsThenTypecheck(DocsSpace, TypecheckSpace):
    pass


class TestSpaceHooks:
    def test_each_declared_git_hook_runs_once_on_the_whole_repo_at_its_stages(
        self, ctx: Context, project: Path
    ) -> None:
        with ctx:
            DocsSpace().managed_content_sync()

        config = yaml.safe_load((project / CONFIG).read_text())
        (local,) = [repo for repo in config["repos"] if repo["repo"] == "local"]
        assert local["hooks"] == [
            {
                "id": "docs",
                "name": "docs",
                "entry": "bake docs",
                "language": "system",
                "pass_filenames": False,
                "stages": ["pre-commit", "pre-push"],
            },
            {
                "id": "lint",
                "name": "lint",
                "entry": "bake lint",
                "language": "system",
                "pass_filenames": False,
                "stages": ["pre-commit"],
            },
        ]

    def test_options_of_a_declared_git_hook_survive_a_sync(
        self, ctx: Context, project: Path
    ) -> None:
        config = project / CONFIG
        with ctx:
            TypecheckSpace().managed_content_sync()
            config.write_text(
                config.read_text().replace(
                    "# (editable) typecheck options\n",
                    "# (editable) typecheck options\n            verbose: true\n",
                )
            )
            TypecheckSpace().managed_content_sync()

        loaded = yaml.safe_load(config.read_text())
        hooks = {hook["id"]: hook for repo in loaded["repos"] for hook in repo["hooks"]}
        assert hooks["typecheck"]["verbose"] is True

    def test_hooks_from_two_spaces_do_not_depend_on_base_order(
        self, ctx: Context, project: Path, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        other = tmp_path_factory.mktemp("other")
        with ctx:
            TypecheckThenDocs().managed_content_sync()
        with contextlib.chdir(other), context(chdir=other, dry_run=False):
            DocsThenTypecheck().managed_content_sync()

        assert _hooks(project)["local"] == ["docs", "lint", "typecheck"]
        assert (project / CONFIG).read_text() == (other / CONFIG).read_text()


class ManagedDvcSpace(DvcSpace, PreCommitSpace):
    bake_manage_content = True
    dvc_remote_name = "origin"
    dvc_remote_url = "s3://test-bucket/path"


class TestDvcSpace:
    def test_adds_dvc_push_at_the_pre_push_stage(self, ctx: Context, project: Path) -> None:
        with ctx:
            ManagedDvcSpace().managed_content_sync()

        config = yaml.safe_load((project / CONFIG).read_text())
        (local,) = [repo for repo in config["repos"] if repo["repo"] == "local"]
        assert local["hooks"][0] == {
            "id": "dvc-push",
            "name": "dvc-push",
            "entry": "bake dvc push",
            "language": "system",
            "pass_filenames": False,
            "stages": ["pre-push"],
        }


BEFORE_THE_MOVE_LINT = """\
          - id: lint
            name: lint
            entry: bake lint
            language: system
            pass_filenames: false
            # (editable) lint options
{% editable lint_options %}
{% endeditable %}
          {% hook pre_commit_hooks %}
"""


class BeforeTheMoveSpace(ManagedSpace):
    # the template as BaseSpace shipped it: lint fixed in the text, under the base package
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        current = ManagedFile("bakelib.spaces.git_hooks", "pre-commit-config.yaml")
        text = current.read_template().replace(
            "          {% hook pre_commit_hooks %}\n", BEFORE_THE_MOVE_LINT
        )
        old = ManagedFile.from_text(
            text, package="bakelib.spaces.base", name="pre-commit-config.yaml"
        )
        return {**super()._get_managed_files(), CONFIG: old}


class TestTemplateMove:
    def test_a_config_bakelib_wrote_before_the_move_syncs_with_its_edits(
        self, ctx: Context, project: Path
    ) -> None:
        config = project / CONFIG
        with ctx:
            BeforeTheMoveSpace().managed_content_sync()
            text = config.read_text()
            for hook in ("check-yaml", "lint"):
                text = text.replace(
                    f"# (editable) {hook} options\n",
                    f"# (editable) {hook} options\n            exclude: ^fixtures/\n",
                )
            config.write_text(text)
            BeforeTheMoveSpace().managed_content_sync()
            ManagedSpace().managed_content_sync()

        hooks = {
            hook["id"]: hook
            for repo in yaml.safe_load(config.read_text())["repos"]
            for hook in repo["hooks"]
        }
        assert hooks["check-yaml"]["exclude"] == "^fixtures/"
        assert hooks["lint"]["exclude"] == "^fixtures/"
        assert hooks["lint"]["stages"] == ["pre-commit"]
        lock = tomllib.loads((project / "bake.lock").read_text())["managed-content"][CONFIG]
        assert lock["template"] == "bakelib.spaces.git_hooks:pre-commit-config.yaml"


class TestManagedContentOff:
    def test_the_project_owns_its_config(self, ctx: Context, project: Path) -> None:
        with ctx:
            PreCommitSpace().setup_dev(fast=2, exclude=["pre-commit-install", "clean"])

        assert not (project / CONFIG).exists()


class TestRepoEdits:
    def test_rev_bumps_and_repo_hooks_survive_a_sync(self, ctx: Context, project: Path) -> None:
        config = project / CONFIG
        with ctx:
            ManagedSpace().managed_content_sync()
            text = config.read_text().replace("rev: v8.30.0", "rev: v8.31.0")
            text = text.replace("rev: v6.0.0", "rev: v6.1.0")
            text += (
                "    - repo: https://github.com/astral-sh/ruff-pre-commit\n"
                "      rev: v0.9.0\n"
                "      hooks:\n"
                "          - id: ruff\n"
            )
            config.write_text(text)
            ManagedSpace().managed_content_sync()

        written = config.read_text()
        assert "    - repo: https://github.com/gitleaks/gitleaks\n      rev: v8.31.0\n" in written
        assert "pre-commit-hooks\n      rev: v6.1.0\n" in written
        assert _hooks(project)["https://github.com/astral-sh/ruff-pre-commit"] == ["ruff"]

    def test_a_repo_excludes_files_from_every_hook_or_from_one(
        self, ctx: Context, project: Path
    ) -> None:
        config = project / CONFIG
        with ctx:
            ManagedSpace().managed_content_sync()
            text = config.read_text().replace(
                "# (editable) files no hook checks\n",
                "# (editable) files no hook checks\nexclude: ^tests/snapshots/\n",
            )
            for hook in ("trailing-whitespace", "end-of-file-fixer", "lint"):
                text = text.replace(
                    f"# (editable) {hook} options\n",
                    f"# (editable) {hook} options\n            exclude: ^fixtures/\n",
                )
            text = text.replace('args: ["--maxkb=2000"]', 'args: ["--maxkb=500"]')
            config.write_text(text)
            ManagedSpace().managed_content_sync()

        loaded = yaml.safe_load(config.read_text())
        hooks = {hook["id"]: hook for repo in loaded["repos"] for hook in repo["hooks"]}
        assert config.read_text() == text
        assert loaded["exclude"] == "^tests/snapshots/"
        assert hooks["trailing-whitespace"]["exclude"] == "^fixtures/"
        assert hooks["lint"]["exclude"] == "^fixtures/"
        assert hooks["check-added-large-files"]["args"] == ["--maxkb=500"]
        assert "exclude" not in hooks["check-yaml"]
