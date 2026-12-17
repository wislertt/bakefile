import shlex
import shutil
import tomllib
from pathlib import Path
from unittest.mock import MagicMock, patch

import orjson
import pytest
import typer

from bake import Context
from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bakelib.managed_content import ManagedFile
from bakelib.spaces.base import BaseSpace
from bakelib.spaces.github_actions.space import GitHubActionsSpace
from bakelib.utils._mise import local_mise_tools
from tests.utils.cli import exit_code
from tests.utils.post_update import PostUpdateProcess

OLD_PIN = f"actions/checkout@{'a' * 40} # v1.0.0"
NEW_PIN = f"actions/checkout@{'b' * 40} # v1.1.0"
OLD_JOB = f"lint:\n    steps:\n        - uses: {OLD_PIN}\n"
NEW_JOB = f"lint:\n    steps:\n        - uses: {NEW_PIN}\n"


class CompanyPinSources(GitHubActionsSpace):
    def _get_action_pin_sources(self) -> list[Path]:
        return [*super()._get_action_pin_sources(), Path("jobs")]


class RepoPinSources(CompanyPinSources):
    def _get_action_pin_sources(self) -> list[Path]:
        return [*super()._get_action_pin_sources(), Path("bakefile.py")]


OUTGOING_CI = f"name: ci\njobs:\n    lint:\n        steps:\n            - uses: {OLD_PIN}\n"
NEW_JOB_IN_CI = f"    lint:\n        steps:\n            - uses: {NEW_PIN}\n"
UPGRADED_CI = (
    "name: ci\npermissions: {}\njobs:\n    lint:\n        steps:\n"
    f"            - uses: actions/checkout@{{% editable pin %}}{OLD_PIN.split('@')[1]}"
    "{% endeditable %}\n"
)


class OutgoingCi(GitHubActionsSpace):
    bake_manage_content = True

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {"ci.yml": ManagedFile.from_text(OUTGOING_CI)}


class UpgradedCi(OutgoingCi):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {"ci.yml": ManagedFile.from_text(UPGRADED_CI)}


def test_github_actions_space_is_base_space() -> None:
    assert issubclass(GitHubActionsSpace, BaseSpace)


def _mise_tools_run(tools: list[str], calls: list[tuple[str, dict[str, object]]]):
    def capture_run(cmd: str, **kwargs: object) -> object:
        calls.append((cmd, kwargs))
        result = MagicMock()
        result.stdout = orjson.dumps({tool: {} for tool in tools})
        return result

    return capture_run


class TestGitHubActionsSpace:
    def test_get_mise_tools_includes_github_tools(self) -> None:
        github_actions_space = GitHubActionsSpace()
        tools = github_actions_space._get_mise_tools()
        assert {"jactionlint", "npm:actions-up", "shellcheck"} <= tools
        assert "actionlint" not in tools

    def test_get_required_cli_tools_includes_github_tools(
        self,
    ) -> None:
        github_actions_space = GitHubActionsSpace()
        tools = github_actions_space._get_required_cli_tools()
        assert tools["jactionlint"] is None
        assert tools["actions-up"] is None
        assert tools["shellcheck"] is None
        assert "actionlint" not in tools

    def test_lint_runs_jactionlint_offline(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        github_actions_space = GitHubActionsSpace()
        with mock_ctx:
            github_actions_space.lint()
        captured = capsys.readouterr()
        assert "jactionlint --profile pedantic\n" in captured.err
        assert "--online" not in captured.err

    def test_lint_slow_runs_jactionlint_online(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        github_actions_space = GitHubActionsSpace()
        with mock_ctx:
            github_actions_space.lint(slow=1)
        captured = capsys.readouterr()
        assert "jactionlint --profile pedantic --online" in captured.err

    def test_lint_leaves_profile_to_config_when_unset(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        class ConfigProfileSpace(GitHubActionsSpace):
            jactionlint_profile = None

        with mock_ctx:
            ConfigProfileSpace().lint()
        captured = capsys.readouterr()
        assert "jactionlint\n" in captured.err
        assert "--profile" not in captured.err

    def test_post_update_runs_actions_up(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        with mock_ctx:
            GitHubActionsSpace().post_update()
        captured = capsys.readouterr()
        assert "actions-up --yes" in captured.err

    def test_update_without_pin_sources_runs_the_same_commands(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        with mock_ctx:
            GitHubActionsSpace().update(fast=2)
            update_err = strip_ansi(capsys.readouterr().err)
            GitHubActionsSpace().post_update(fast=2)
        post_update_err = strip_ansi(capsys.readouterr().err)

        def commands(err: str) -> list[str]:
            return [
                line.split(" ", 1)[1] for line in err.splitlines() if line.startswith(MARKS.cmd)
            ]

        assert len(commands(update_err)) == 1
        assert commands(update_err)[0].endswith(" post-update -ff")
        assert commands(post_update_err) == ["actions-up --yes --min-age 3"]

    def test_pin_sources_are_listed_through_super(self) -> None:
        assert GitHubActionsSpace()._get_action_pin_sources() == []
        assert RepoPinSources()._get_action_pin_sources() == [
            Path("jobs"),
            Path("bakefile.py"),
        ]

    def test_update_dry_run_only_says_which_sources_it_would_bump(
        self,
        mock_ctx: Context,
        tmp_path: Path,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(
            "bakelib.spaces.github_actions.action_pins.subprocess.run",
            lambda *_args, **_kwargs: pytest.fail("actions-up ran in a dry run"),
        )
        monkeypatch.chdir(tmp_path)
        Path("bakefile.py").write_text(OLD_JOB)

        with mock_ctx:
            RepoPinSources().update(fast=2)

        err = strip_ansi(capsys.readouterr().err)
        assert "Would bump action pins in jobs, bakefile.py (dry run)" in err
        assert Path("bakefile.py").read_text() == OLD_JOB

    def test_update_bumps_pin_sources_before_the_workflows(
        self, tmp_path: Path, capsys: pytest.CaptureFixture, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        steps: list[str] = []

        def record(cmd: str, **_kwargs: object) -> None:
            args = shlex.split(cmd)
            if "--dir" not in args:
                steps.append(cmd)
                return
            # the scratch copy of the pin sources, in a folder named anew each run
            steps.append(" ".join(args[:1] + args[-2:]))
            workflow = next(Path(args[args.index("--dir") + 1]).rglob("*.yml"))
            workflow.write_text(workflow.read_text().replace(OLD_PIN, NEW_PIN))

        monkeypatch.chdir(tmp_path)
        Path("jobs").mkdir()
        Path("jobs/lint.yml").write_text(OLD_JOB)
        Path("jobs/plain.yml").write_text("uses: ./local.yml\n")
        Path("bakefile.py").write_text(f'JOB = """{OLD_JOB}"""\n')

        with (
            context(chdir=tmp_path, dry_run=False) as ctx,
            patch.object(
                ctx,
                "run",
                side_effect=PostUpdateProcess(also=record).run,
            ),
        ):
            RepoPinSources().update(fast=2)
            RepoPinSources().post_update(fast=2)

        assert steps[0] == "actions-up --min-age 3"
        assert steps[1].endswith(" post-update -ff")
        assert steps[2:] == ["actions-up --yes --min-age 3"]
        assert Path("jobs/lint.yml").read_text() == NEW_JOB
        assert Path("bakefile.py").read_text() == f'JOB = """{NEW_JOB}"""\n'
        err = strip_ansi(capsys.readouterr().err)
        assert f"Updated {Path('jobs/lint.yml')}" in err
        assert "Updated bakefile.py" in err
        assert "plain.yml" not in err

    @pytest.mark.parametrize("dry_run", [True, False], ids=["dry-run", "real"])
    @pytest.mark.parametrize(
        ("source", "reason"),
        [
            ("../library/jobs", "is outside the project"),
            (".venv/lib/python3.14/site-packages/company/jobs", "is in an installed package"),
        ],
        ids=["outside", "installed"],
    )
    def test_update_refuses_a_pin_source_the_project_does_not_hold(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
        source: str,
        reason: str,
        dry_run: bool,
    ) -> None:
        class ForeignPinSources(CompanyPinSources):
            def _get_action_pin_sources(self) -> list[Path]:
                return [*super()._get_action_pin_sources(), Path(source)]

        monkeypatch.setattr(
            "bakelib.spaces.github_actions.action_pins.subprocess.run",
            lambda *_args, **_kwargs: pytest.fail("actions-up ran on a refused source"),
        )
        project = tmp_path / "project"
        project.mkdir()
        monkeypatch.chdir(project)
        for folder in (Path("jobs"), Path(source)):
            folder.mkdir(parents=True)
            (folder / "lint.yml").write_text(OLD_JOB)

        steps: list[str] = []
        with (
            context(chdir=project, dry_run=dry_run) as ctx,
            patch.object(ctx, "run", side_effect=lambda cmd, **_kwargs: steps.append(cmd)),
        ):
            code = exit_code(lambda: ForeignPinSources().update(fast=2))

        assert code == 1
        # the sources come first and update fails fast, so no upgrade and no post-update ran
        assert steps == []
        err = strip_ansi(capsys.readouterr().err)
        assert f"action pin source {Path(source)} {reason}" in err
        assert "list a source in the bakebook of the repo that holds it" in err
        assert Path("jobs/lint.yml").read_text() == OLD_JOB
        assert (Path(source) / "lint.yml").read_text() == OLD_JOB


class TestRemoveActionlintMigration:
    @pytest.fixture(autouse=True)
    def real_local_mise_tools(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            "bakelib.spaces.github_actions.space.local_mise_tools", local_mise_tools
        )

    def test_declared_by_github_actions_space(self) -> None:
        migrations = GitHubActionsSpace().collect_migrations()
        assert "remove-actionlint" in migrations

    @pytest.mark.skipif(shutil.which("mise") is None, reason="mise not installed")
    def test_lint_fails_naming_the_mise_error_when_mise_config_is_untrusted(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        # mise trusts every config in CI, and MISE_YES would record the trust
        for name in ("CI", "GITHUB_ACTIONS", "CONTINUOUS_INTEGRATION", "MISE_YES"):
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setenv("MISE_TRUSTED_CONFIG_PATHS", str(tmp_path / "elsewhere"))
        repo = tmp_path / "repo"
        repo.mkdir()
        # mise asks for trust only for a config that sets env, hooks or templates
        (repo / "mise.toml").write_text('[env]\nFOO = "bar"\n\n[tools]\nactionlint = "1.7.12"\n')
        monkeypatch.chdir(repo)

        with context(chdir=repo, dry_run=True), pytest.raises(typer.Exit) as exc_info:
            GitHubActionsSpace().lint(no_tiers=True, include=["pending-migrations"])

        assert exc_info.value.exit_code != 0
        assert "not trusted" in strip_ansi(capsys.readouterr().err)

    def test_no_mise_installed_lists_no_tools(
        self, mock_ctx: Context, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("bakelib.utils._mise.shutil.which", lambda _name: None)
        with mock_ctx, patch.object(mock_ctx, "run") as run:
            assert local_mise_tools(mock_ctx) == set()
        run.assert_not_called()

    def test_applies_while_actionlint_is_a_local_mise_tool(self, mock_ctx: Context) -> None:
        migration = GitHubActionsSpace().collect_migrations()["remove-actionlint"]
        calls: list[tuple[str, dict[str, object]]] = []
        with (
            mock_ctx,
            patch.object(
                mock_ctx, "run", side_effect=_mise_tools_run(["actionlint", "shellcheck"], calls)
            ),
        ):
            assert migration.check(mock_ctx)

        assert calls == [
            (
                "mise list --local --current --json",
                {
                    "stream": False,
                    "echo": False,
                    "capture_output": True,
                    "clean_capture_output": False,
                    "dry_run": False,
                },
            )
        ]

    def test_does_not_apply_without_actionlint(self, mock_ctx: Context) -> None:
        migration = GitHubActionsSpace().collect_migrations()["remove-actionlint"]
        calls: list[tuple[str, dict[str, object]]] = []
        with (
            mock_ctx,
            patch.object(
                mock_ctx, "run", side_effect=_mise_tools_run(["jactionlint", "shellcheck"], calls)
            ),
        ):
            assert not migration.check(mock_ctx)

    @pytest.mark.parametrize(
        ("listed", "expected"),
        [
            (
                {"actionlint"},
                ["mise unuse actionlint", "mise use 'jactionlint'", "mise use 'shellcheck'"],
            ),
            ({"actionlint", "jactionlint", "shellcheck"}, ["mise unuse actionlint"]),
        ],
    )
    def test_apply_replaces_actionlint_with_the_missing_replacements(
        self,
        listed: set[str],
        expected: list[str],
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # mise list reads the real machine even in dry-run
        monkeypatch.setattr("bakelib.utils._mise.local_mise_tools", lambda _ctx: listed)
        migration = GitHubActionsSpace().collect_migrations()["remove-actionlint"]

        with mock_ctx:
            migration.apply(mock_ctx)

        err = strip_ansi(capsys.readouterr().err)
        ran = [line.split(" ", 1)[1] for line in err.splitlines() if line.startswith(MARKS.cmd)]
        assert ran == expected

    def test_setup_dev_removes_actionlint_before_adding_jactionlint(
        self, mock_ctx: Context
    ) -> None:
        calls: list[tuple[str, dict[str, object]]] = []
        with (
            mock_ctx,
            patch.object(
                mock_ctx, "run", side_effect=_mise_tools_run(["actionlint", "shellcheck"], calls)
            ),
            patch("bakelib.spaces.base._tools.install_mise_tools"),
        ):
            GitHubActionsSpace().setup_dev(
                no_tiers=True, include=["apply-migrations", "mise-tools"]
            )

        cmds = [cmd for cmd, _ in calls]
        assert cmds.index("mise unuse actionlint") < cmds.index("mise use 'jactionlint'")


def test_update_bumps_pins_in_a_managed_workflow_whose_template_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ci = tmp_path / "ci.yml"

    def actions_up(cmd: str, **_kwargs: object) -> None:
        if cmd.startswith("actions-up "):
            ci.write_text(ci.read_text().replace(OLD_PIN, NEW_PIN))

    monkeypatch.chdir(tmp_path)
    with (
        context(chdir=tmp_path, dry_run=False) as ctx,
        patch.object(ctx, "run", side_effect=PostUpdateProcess(also=actions_up).run),
    ):
        OutgoingCi().managed_content_sync()
        OutgoingCi().update(fast=2)
        code = exit_code(lambda: UpgradedCi().post_update(fast=2))

    assert code == 0
    assert ci.read_text().endswith(f"permissions: {{}}\njobs:\n{NEW_JOB_IN_CI}")
    lock = tomllib.loads((tmp_path / "bake.lock").read_text())["managed-content"]["ci.yml"]
    assert lock["editable"] == {"pin": NEW_PIN.split("@")[1]}


def test_actions_up_leaves_the_lock_alone_when_the_refresh_is_excluded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ci = tmp_path / "ci.yml"

    def actions_up(cmd: str, **_kwargs: object) -> None:
        if cmd.startswith("actions-up "):
            ci.write_text(ci.read_text().replace(OLD_PIN, NEW_PIN))

    monkeypatch.chdir(tmp_path)
    with (
        context(chdir=tmp_path, dry_run=False) as ctx,
        patch.object(ctx, "run", side_effect=PostUpdateProcess(also=actions_up).run),
    ):
        UpgradedCi().managed_content_sync()
        UpgradedCi().update(fast=2)
        lock = (tmp_path / "bake.lock").read_text()
        code = exit_code(
            lambda: UpgradedCi().post_update(fast=2, exclude=["managed-content-refresh"])
        )

    assert code == 0
    assert NEW_PIN in ci.read_text()
    assert (tmp_path / "bake.lock").read_text() == lock
