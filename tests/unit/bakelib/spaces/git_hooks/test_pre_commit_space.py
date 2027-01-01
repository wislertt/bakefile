import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest
import typer

from bake import Context
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.utils.settings import bake_settings
from bakelib import BaseSpace, GitHook, PreCommitSpace, PythonSpace
from tests.utils.runs import Run

RUN_HOOKS = "pre-commit run --all-files"


@pytest.fixture(autouse=True)
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


class PrePushSpace(PreCommitSpace):
    bake_manage_content = True

    def _get_git_hooks(self) -> dict[str, GitHook]:
        return {**super()._get_git_hooks(), "check-push": GitHook("bake check", ("pre-push",))}


class NoGitHooksSpace(PreCommitSpace):
    def _get_git_hooks(self) -> dict[str, GitHook]:
        return {}


def _ran(capsys: pytest.CaptureFixture, ctx: Context, space: BaseSpace, command: str) -> list[str]:
    with ctx:
        getattr(space, command)(fast=2)
    return [cmd for cmd in _commands(capsys) if "pre-commit" in cmd]


def _commands(capsys: pytest.CaptureFixture) -> list[str]:
    err = strip_ansi(capsys.readouterr().err)
    return [line.split(" ", 1)[1] for line in err.splitlines() if line.startswith(MARKS.cmd)]


class TestSetupDev:
    def test_installs_the_pre_commit_stage_lint_uses(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        ran = _ran(capsys, mock_ctx, PreCommitSpace(), "setup_dev")

        assert ran == ["pre-commit install --hook-type pre-commit"]

    def test_installs_every_stage_the_declared_git_hooks_use(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        ran = _ran(capsys, mock_ctx, PrePushSpace(), "setup_dev")

        assert ran == ["pre-commit install --hook-type pre-commit --hook-type pre-push"]

    def test_also_installs_the_default_hook_types_of_the_repos_config(
        self, project: Path, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        (project / ".pre-commit-config.yaml").write_text(
            "default_install_hook_types: [pre-push, commit-msg]\nrepos: []\n"
        )

        ran = _ran(capsys, mock_ctx, PreCommitSpace(), "setup_dev")

        assert ran == [
            "pre-commit install --hook-type commit-msg --hook-type pre-commit --hook-type pre-push"
        ]

    @pytest.mark.parametrize("text", ["repos: []\n", "repos: [\n", "- a list\n"])
    def test_installs_only_the_declared_stages_without_readable_default_hook_types(
        self, text: str, project: Path, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        (project / ".pre-commit-config.yaml").write_text(text)

        ran = _ran(capsys, mock_ctx, PreCommitSpace(), "setup_dev")

        assert ran == ["pre-commit install --hook-type pre-commit"]

    def test_installs_only_the_declared_stages_with_a_config_that_is_not_utf8(
        self, project: Path, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        (project / ".pre-commit-config.yaml").write_bytes(b"default_install_hook_types: [\xff]\n")

        ran = _ran(capsys, mock_ctx, PreCommitSpace(), "setup_dev")

        assert ran == ["pre-commit install --hook-type pre-commit"]

    def test_ignores_default_hook_types_that_are_not_names(
        self, project: Path, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        (project / ".pre-commit-config.yaml").write_text(
            "default_install_hook_types: [null, 1, pre-push]\n"
        )

        ran = _ran(capsys, mock_ctx, PreCommitSpace(), "setup_dev")

        assert ran == ["pre-commit install --hook-type pre-commit --hook-type pre-push"]

    def test_installs_the_configs_default_hook_types_without_a_declared_git_hook(
        self, project: Path, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        (project / ".pre-commit-config.yaml").write_text("default_install_hook_types: [pre-push]\n")

        ran = _ran(capsys, mock_ctx, NoGitHooksSpace(), "setup_dev")

        assert ran == ["pre-commit install --hook-type pre-push"]

    def test_installs_nothing_without_a_declared_git_hook(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        assert _ran(capsys, mock_ctx, NoGitHooksSpace(), "setup_dev") == []


class TestUpdate:
    def test_updates_the_pins(self, mock_ctx: Context, capsys: pytest.CaptureFixture) -> None:
        assert _ran(capsys, mock_ctx, PreCommitSpace(), "update") == ["pre-commit autoupdate"]


class PythonHooksSpace(PreCommitSpace, PythonSpace):
    pass


def _lint_hooks(ctx: Context) -> None:
    with ctx:
        PreCommitSpace().lint(no_tiers=True, include=["pre-commit"])


class TestLint:
    @pytest.fixture(autouse=True)
    def _no_skip(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("SKIP", raising=False)

    @pytest.mark.parametrize("tiers", [{"slow": 1}, {"all_tiers": True}])
    def test_a_full_lint_runs_the_hooks_on_every_file(
        self, tiers: dict, mock_ctx: Context, runs: list[Run]
    ) -> None:
        with mock_ctx:
            PreCommitSpace().lint(**tiers)

        assert [run.cmd for run in runs].count(RUN_HOOKS) == 1

    def test_a_plain_lint_leaves_the_hooks_to_the_commit(
        self, mock_ctx: Context, runs: list[Run]
    ) -> None:
        with mock_ctx:
            PreCommitSpace().lint()

        assert runs
        assert RUN_HOOKS not in [run.cmd for run in runs]

    def test_hooks_run_after_uv_lock_and_before_the_checks(
        self, project: Path, mock_ctx: Context, runs: list[Run]
    ) -> None:
        (project / "uv.lock").touch()
        (project / "pyproject.toml").touch()
        with mock_ctx:
            PythonHooksSpace().lint(slow=1)

        commands = [run.cmd for run in runs]
        hooks = commands.index(RUN_HOOKS)
        checks = [i for i, cmd in enumerate(commands) if "deptry" in cmd or " ty " in cmd]
        assert commands.index("uv lock --check") < hooks
        assert checks
        assert hooks < min(checks)

    @pytest.mark.parametrize(
        ("skip", "passed"),
        [
            (None, "lint"),
            ("", "lint"),
            ("gitleaks, check-yaml", "gitleaks,check-yaml,lint"),
            ("lint,gitleaks", "lint,gitleaks"),
        ],
    )
    def test_hooks_skip_lint_beside_the_users_own_skip(
        self,
        skip: str | None,
        passed: str,
        mock_ctx: Context,
        runs: list[Run],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        if skip is not None:
            monkeypatch.setenv("SKIP", skip)

        _lint_hooks(mock_ctx)

        [run] = runs
        assert run.env is not None
        assert run.env["SKIP"] == passed

    def test_hooks_do_not_inherit_the_github_token(
        self, mock_ctx: Context, runs: list[Run]
    ) -> None:
        _lint_hooks(mock_ctx)

        [run] = runs
        assert run.env is not None
        # None takes the variable out of the command's environment
        assert run.env["GITHUB_TOKEN"] is None

    def test_hooks_are_skipped_inside_a_hook(
        self,
        mock_ctx: Context,
        runs: list[Run],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
    ) -> None:
        monkeypatch.setattr(bake_settings, "pre_commit", True)

        _lint_hooks(mock_ctx)

        assert runs == []
        assert "already inside a pre-commit hook" in strip_ansi(capsys.readouterr().err)

    def test_a_failing_hook_fails_lint_and_says_to_run_it_again(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        failed = subprocess.CompletedProcess(args="", returncode=3)
        with patch.object(Context, "run", return_value=failed), pytest.raises(typer.Exit):
            _lint_hooks(mock_ctx)

        err = " ".join(strip_ansi(capsys.readouterr().err).split())
        assert "If files changed, run the same command again." in err
        assert "pre-commit exit 3" in err

    def test_a_dry_run_prints_the_line_with_its_skip_and_runs_nothing(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SKIP", "gitleaks")
        with patch("subprocess.Popen", side_effect=AssertionError("a dry run ran a command")):
            _lint_hooks(mock_ctx)

        assert _commands(capsys) == [f"SKIP=gitleaks,lint {RUN_HOOKS}"]


class TestBareBaseSpace:
    @pytest.mark.parametrize("command", ["setup_dev", "update"])
    def test_runs_no_hook_tool_step(
        self, command: str, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        assert _ran(capsys, mock_ctx, BaseSpace(), command) == []

    def test_lint_runs_every_tier_without_hooks(self, mock_ctx: Context, runs: list[Run]) -> None:
        with mock_ctx:
            BaseSpace().lint(all_tiers=True)

        assert runs
        assert not [run for run in runs if "pre-commit" in run.cmd]

    def test_requires_no_pre_commit(self, mock_ctx: Context, capsys: pytest.CaptureFixture) -> None:
        with mock_ctx:
            BaseSpace().tools()

        assert "pre-commit" not in capsys.readouterr().out.split()

    def test_declares_lint_at_the_pre_commit_stage(self) -> None:
        assert BaseSpace()._get_git_hooks() == {"lint": GitHook("bake lint", ("pre-commit",))}


class TestTools:
    def test_requires_pre_commit(self, mock_ctx: Context, capsys: pytest.CaptureFixture) -> None:
        with mock_ctx:
            PreCommitSpace().tools()

        assert "pre-commit" in capsys.readouterr().out.split()

    def test_installs_pre_commit_through_mise(self) -> None:
        assert "pipx:pre-commit" in PreCommitSpace()._get_mise_tools()


def test_a_git_hook_needs_a_stage() -> None:
    with pytest.raises(ValueError, match="at least one git stage"):
        GitHook("bake lint", ())
