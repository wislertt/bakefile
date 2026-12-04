import contextlib
from pathlib import Path

import pytest
import yaml

from bake import Context
from bake.cli.common.context import context
from bakelib.spaces.base import BaseSpace
from bakelib.spaces.dvc import DvcSpace

CONFIG = ".pre-commit-config.yaml"


class ManagedSpace(BaseSpace):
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


TYPECHECK_HOOK = """- id: typecheck
  name: typecheck
  entry: bake typecheck
  language: system
  pass_filenames: false
"""
DOCS_HOOK = """- id: docs
  name: docs
  entry: bake docs
  language: system
  pass_filenames: false
"""


class TypecheckSpace(ManagedSpace):
    def _get_pre_commit_hooks(self) -> dict[str, str]:
        return {**super()._get_pre_commit_hooks(), "typecheck": TYPECHECK_HOOK}


class DocsSpace(ManagedSpace):
    def _get_pre_commit_hooks(self) -> dict[str, str]:
        return {**super()._get_pre_commit_hooks(), "docs": DOCS_HOOK}


class TypecheckThenDocs(TypecheckSpace, DocsSpace):
    pass


class DocsThenTypecheck(DocsSpace, TypecheckSpace):
    pass


class TestSpaceHooks:
    def test_space_adds_a_local_hook_after_lint(self, ctx: Context, project: Path) -> None:
        with ctx:
            TypecheckSpace().managed_content_sync()

        assert _hooks(project)["local"] == ["lint", "typecheck"]

    def test_hooks_from_two_spaces_do_not_depend_on_base_order(
        self, ctx: Context, project: Path, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        other = tmp_path_factory.mktemp("other")
        with ctx:
            TypecheckThenDocs().managed_content_sync()
        with contextlib.chdir(other), context(chdir=other, dry_run=False):
            DocsThenTypecheck().managed_content_sync()

        assert _hooks(project)["local"] == ["lint", "docs", "typecheck"]
        assert (project / CONFIG).read_text() == (other / CONFIG).read_text()

    def test_edit_to_a_space_hook_survives_a_sync(self, ctx: Context, project: Path) -> None:
        config = project / CONFIG
        with ctx:
            TypecheckSpace().managed_content_sync()
            config.write_text(config.read_text().replace("bake typecheck", "bake typecheck -v"))
            TypecheckSpace().managed_content_sync()

        assert "entry: bake typecheck -v" in config.read_text()


class ManagedDvcSpace(DvcSpace):
    bake_manage_content = True
    dvc_remote_name = "origin"
    dvc_remote_url = "s3://test-bucket/path"


class TestDvcSpace:
    def test_adds_dvc_push_at_the_pre_push_stage(self, ctx: Context, project: Path) -> None:
        with ctx:
            ManagedDvcSpace().managed_content_sync()

        config = yaml.safe_load((project / CONFIG).read_text())
        (local,) = [repo for repo in config["repos"] if repo["repo"] == "local"]
        assert local["hooks"][1] == {
            "id": "dvc-push",
            "name": "bake dvc push",
            "entry": "bake dvc push",
            "language": "system",
            "pass_filenames": False,
            "stages": ["pre-push"],
        }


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
        assert "      # (editable) pin\n      rev: v8.31.0\n" in written
        assert "      # (editable) pin\n      rev: v6.1.0\n" in written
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
