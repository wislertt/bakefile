from pathlib import Path

import pytest

from bake import Context
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bakelib import BaseSpace, GitHook, PreCommitSpace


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


class TestBareBaseSpace:
    @pytest.mark.parametrize("command", ["setup_dev", "update"])
    def test_runs_no_hook_tool_step(
        self, command: str, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        assert _ran(capsys, mock_ctx, BaseSpace(), command) == []

    def test_lint_runs(self, mock_ctx: Context, capsys: pytest.CaptureFixture) -> None:
        with mock_ctx:
            BaseSpace().lint()

        assert _commands(capsys)

    def test_requires_no_pre_commit(self, mock_ctx: Context, capsys: pytest.CaptureFixture) -> None:
        with mock_ctx:
            BaseSpace().tools()

        assert "pre-commit" not in capsys.readouterr().out.split()

    def test_declares_lint_at_the_pre_commit_stage(self) -> None:
        assert BaseSpace()._get_git_hooks() == {"lint": GitHook("bake lint", ("pre-commit",))}

    def test_has_no_hook_tool_ci_command(self) -> None:
        assert BaseSpace()._get_hook_tool_ci_command() is None


class TestTools:
    def test_requires_pre_commit(self, mock_ctx: Context, capsys: pytest.CaptureFixture) -> None:
        with mock_ctx:
            PreCommitSpace().tools()

        assert "pre-commit" in capsys.readouterr().out.split()

    def test_installs_pre_commit_through_mise(self) -> None:
        assert "pipx:pre-commit" in PreCommitSpace()._get_mise_tools()

    def test_ci_runs_every_hook_but_lint_on_the_whole_repo(self) -> None:
        assert (
            PreCommitSpace()._get_hook_tool_ci_command() == "SKIP=lint pre-commit run --all-files"
        )


def test_a_git_hook_needs_a_stage() -> None:
    with pytest.raises(ValueError, match="at least one git stage"):
        GitHook("bake lint", ())
