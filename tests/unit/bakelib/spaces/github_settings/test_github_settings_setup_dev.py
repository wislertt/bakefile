import json
import os
import stat
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from bake import Context
from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bake.utils.settings import bake_settings
from bakelib import GitHubLabel, GitHubSettingsSpace
from bakelib.managed_content import ManagedFile
from bakelib.spaces.github_actions import (
    PRE_RELEASE_LABEL,
    ZervFlowGitHubActionsSpace,
    ZervFlowJob,
    ZervFlowJobs,
)
from tests.utils.cli import exit_code
from tests.utils.stepped import plain_text

SETTINGS = ".github/settings.yml"


class ManagedSpace(GitHubSettingsSpace):
    bake_manage_content = True


class LabelledSpace(ManagedSpace):
    def _get_github_labels(self) -> list[GitHubLabel]:
        return [
            *super()._get_github_labels(),
            GitHubLabel("deploy", "0e8a16", "Run the deploy jobs gated on this label"),
            GitHubLabel("pre-release", "fbca04", "Version this pull request as a pre-release"),
        ]


class DetachedSpace(ManagedSpace):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        files = super()._get_managed_files()
        return {**files, SETTINGS: files[SETTINGS].detach()}


@pytest.fixture(autouse=True)
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def no_gh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    empty = tmp_path / "empty-bin"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))


@pytest.fixture
def gh_on_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ("gh", "gh.exe"):
        gh = bin_dir / name
        gh.write_text("")
        gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")


def _stub_gh(
    monkeypatch: pytest.MonkeyPatch, *, labels: tuple[str, ...] = (), fail: str = ""
) -> list[str]:
    calls: list[str] = []
    real_run = Context.run

    def run(self: Context, cmd: Any, **kwargs: Any) -> Any:
        text = cmd if isinstance(cmd, str) else " ".join(map(str, cmd))
        if not text.startswith("gh "):
            return real_run(self, cmd, **kwargs)
        calls.append(text)
        if fail:
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr=fail)
        # gh prints nothing, not [], for a repo with no labels
        stdout = json.dumps([{"name": name} for name in labels]) if labels else ""
        # gh colours its JSON when colour is forced
        if stdout and "NO_COLOR" not in (kwargs.get("env") or {}):
            stdout = f"\033[1;37m{stdout}\033[m"
        return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")

    monkeypatch.setattr(Context, "run", run)
    return calls


def _setup_dev(
    space: type[ManagedSpace], project: Path, ctx: Context, capsys: pytest.CaptureFixture
) -> str:
    with context(chdir=project, dry_run=False):
        space().managed_content_sync()
    capsys.readouterr()
    with ctx:
        space().setup_dev(fast=2)
    return strip_ansi(capsys.readouterr().err)


def _warnings(ctx: Context) -> list[str]:
    return [plain_text(entry) for entry in ctx.summary.entries if entry.severity == "warning"]


class TestSkips:
    @pytest.mark.usefixtures("no_gh")
    def test_skips_without_gh_on_the_path(
        self, project: Path, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        err = _setup_dev(LabelledSpace, project, mock_ctx, capsys)

        assert "gh is not on the path" in err
        assert _warnings(mock_ctx) == []

    @pytest.mark.usefixtures("gh_on_path")
    def test_skips_under_github_actions_without_calling_gh(
        self,
        project: Path,
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        calls = _stub_gh(monkeypatch, labels=("bug",))
        monkeypatch.setattr(bake_settings, "github_actions", True)

        _setup_dev(LabelledSpace, project, mock_ctx, capsys)

        assert calls == []
        assert _warnings(mock_ctx) == []

    @pytest.mark.usefixtures("gh_on_path")
    def test_skips_with_gh_first_error_line_when_the_call_fails(
        self,
        project: Path,
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _stub_gh(
            monkeypatch,
            fail="To get started with GitHub CLI, please run:  gh auth login\nsecond line\n",
        )

        err = _setup_dev(LabelledSpace, project, mock_ctx, capsys)

        assert "To get started with GitHub CLI, please run:  gh auth login" in err
        assert "second line" not in err
        assert _warnings(mock_ctx) == []

    @pytest.mark.usefixtures("gh_on_path")
    @pytest.mark.parametrize(
        ("content", "reason"),
        [
            pytest.param(None, "does not exist", id="absent"),
            pytest.param(b"labels:\n    - name: caf\xe9\n", "cannot be read", id="not-utf-8"),
            pytest.param(b"labels: [deploy\n", "is not valid YAML", id="invalid-yaml"),
            pytest.param(b"labels: deploy\n", "holds no list of labels", id="not-a-list"),
        ],
    )
    def test_skips_with_a_reason_when_the_file_gives_no_labels_to_compare(
        self,
        project: Path,
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
        content: bytes | None,
        reason: str,
    ) -> None:
        calls = _stub_gh(monkeypatch, labels=("bug",))
        if content is not None:
            (project / SETTINGS).parent.mkdir()
            (project / SETTINGS).write_bytes(content)

        err = _setup_dev(DetachedSpace, project, mock_ctx, capsys)

        assert f"{SETTINGS} {reason}" in err
        assert calls == []
        assert _warnings(mock_ctx) == []


@pytest.mark.usefixtures("gh_on_path")
class TestComparison:
    def test_warns_about_labels_on_github_the_file_would_delete(
        self,
        project: Path,
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        calls = _stub_gh(monkeypatch, labels=("deploy", "pre-release", "bug", "wontfix"))

        _setup_dev(LabelledSpace, project, mock_ctx, capsys)

        assert calls == ["gh label list --json name --limit 1000"]
        [warning] = _warnings(mock_ctx)
        assert "bug, wontfix" in warning
        assert f"next push that changes {SETTINGS} on the default branch" in warning
        assert "`labels` block" in warning

    def test_warns_about_listed_labels_missing_on_github_with_the_install_link(
        self,
        project: Path,
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _stub_gh(monkeypatch, labels=("deploy",))

        _setup_dev(LabelledSpace, project, mock_ctx, capsys)

        [warning] = _warnings(mock_ctx)
        assert "missing on GitHub: pre-release" in warning
        assert "default branch" in warning
        assert "https://github.com/apps/settings" in warning
        assert "installed after the file was merged" in warning

    def test_warns_about_every_listed_label_when_the_repo_has_none(
        self,
        project: Path,
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _stub_gh(monkeypatch)

        _setup_dev(LabelledSpace, project, mock_ctx, capsys)

        [warning] = _warnings(mock_ctx)
        assert "missing on GitHub: deploy, pre-release." in warning

    def test_no_warning_when_github_holds_exactly_the_listed_labels(
        self,
        project: Path,
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        calls = _stub_gh(monkeypatch, labels=("pre-release", "deploy"))

        _setup_dev(LabelledSpace, project, mock_ctx, capsys)

        assert len(calls) == 1
        assert _warnings(mock_ctx) == []

    def test_a_label_that_differs_only_by_case_is_to_be_renamed_not_added(
        self,
        project: Path,
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _stub_gh(monkeypatch, labels=("Deploy", "pre-release"))

        _setup_dev(LabelledSpace, project, mock_ctx, capsys)

        [warning] = _warnings(mock_ctx)
        assert "rename it on GitHub: Deploy to deploy." in warning
        assert "next push that changes the file on the default branch" in warning
        assert "missing on GitHub" not in warning
        assert "`labels` block" not in warning

    def test_a_case_difference_leaves_the_advice_for_other_labels(
        self,
        project: Path,
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _stub_gh(monkeypatch, labels=("Deploy", "bug"))

        _setup_dev(LabelledSpace, project, mock_ctx, capsys)

        [warning] = _warnings(mock_ctx)
        assert "rename it on GitHub: Deploy to deploy." in warning
        assert "missing on GitHub: pre-release." in warning
        assert "default branch: bug." in warning

    def test_null_labels_make_no_comparison(
        self,
        project: Path,
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _stub_gh(monkeypatch, labels=("bug", "wontfix"))

        _setup_dev(ManagedSpace, project, mock_ctx, capsys)

        assert yaml.safe_load((project / SETTINGS).read_text())["labels"] is None
        assert _warnings(mock_ctx) == []


class ShipLabelSpace(ManagedSpace):
    def _get_github_labels(self) -> list[GitHubLabel]:
        return [*super()._get_github_labels(), GitHubLabel("Deploy", "ffffff", "Ship it")]


class SpacesClash(LabelledSpace, ShipLabelSpace): ...


class JobsClash(ManagedSpace, ZervFlowGitHubActionsSpace):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        ours = GitHubLabel(PRE_RELEASE_LABEL.name, "000000", "Ours")
        jobs.ci.extra.jobs.append(ZervFlowJob("mine", "uses: company/mine.yml@v1\n", (ours,)))
        return jobs


class TestDeclarationClash:
    @pytest.mark.parametrize("space", [SpacesClash, JobsClash])
    def test_fails_on_the_managed_content_sync_row_only(
        self, space: type[ManagedSpace], mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        with mock_ctx:
            code = exit_code(lambda: space().setup_dev(fast=2))

        err = strip_ansi(capsys.readouterr().err)
        assert code == 1
        assert "✗ managed-content-sync" in err
        assert "✗ apply-migrations" not in err
