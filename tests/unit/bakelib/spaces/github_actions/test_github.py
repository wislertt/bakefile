import json
import shlex
import tomllib
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from bake import Context
from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.utils.settings import bake_settings
from bakelib.managed_content import ManagedFile
from bakelib.spaces.base import BaseSpace
from bakelib.spaces.github_actions.space import GitHubActionsSpace
from bakelib.utils._mise import local_mise_tools, mise_file_listing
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
        result.stdout = json.dumps(
            {tool: [{"source": {"path": str(Path.cwd() / "mise.toml")}}] for tool in tools}
        )
        return result

    return capture_run


class OutageSpace(GitHubActionsSpace):
    arbitre_online_strict = False


class TestGitHubActionsSpace:
    def test_get_mise_tools_includes_github_tools(self) -> None:
        github_actions_space = GitHubActionsSpace()
        tools = github_actions_space._get_mise_tools()
        assert {"arbitre", "npm:actions-up", "shellcheck"} <= tools
        assert {"actionlint", "jactionlint"}.isdisjoint(tools)

    def test_get_required_cli_tools_includes_github_tools(
        self,
    ) -> None:
        github_actions_space = GitHubActionsSpace()
        tools = github_actions_space._get_required_cli_tools()
        assert tools["arbitre"] is None
        assert tools["actions-up"] is None
        assert tools["shellcheck"] is None
        assert {"actionlint", "jactionlint"}.isdisjoint(tools)

    def test_lint_runs_arbitre_offline(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        github_actions_space = GitHubActionsSpace()
        with mock_ctx:
            github_actions_space.lint()
        captured = capsys.readouterr()
        assert "arbitre --profile pedantic\n" in captured.err
        assert "--online" not in captured.err

    @pytest.mark.parametrize(
        ("space", "ci", "flag"),
        [
            pytest.param(GitHubActionsSpace, False, "--online", id="local"),
            pytest.param(GitHubActionsSpace, True, "--online=strict", id="ci"),
            pytest.param(OutageSpace, True, "--online", id="ci-strict-off"),
        ],
    )
    def test_lint_slow_fails_on_skipped_lookups_only_in_ci(
        self,
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
        space: type[GitHubActionsSpace],
        ci: bool,
        flag: str,
    ) -> None:
        monkeypatch.setattr(bake_settings, "ci", ci)
        with mock_ctx:
            space().lint(slow=1)
        assert f"arbitre --profile pedantic {flag}\n" in capsys.readouterr().err

    def test_lint_leaves_profile_to_config_when_unset(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        class ConfigProfileSpace(GitHubActionsSpace):
            arbitre_profile = None

        with mock_ctx:
            ConfigProfileSpace().lint()
        captured = capsys.readouterr()
        assert "arbitre\n" in captured.err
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
        assert "● Would bump action pins in jobs, bakefile.py (dry run)" in err
        assert Path("bakefile.py").read_text() == OLD_JOB

    @pytest.mark.parametrize(("release_age_days", "min_age"), [(None, 3), (0, 0), (1, 1), (7, 7)])
    def test_update_bumps_pin_sources_before_the_workflows(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
        release_age_days: int | None,
        min_age: int,
    ) -> None:
        monkeypatch.setattr(RepoPinSources, "release_age_days", release_age_days)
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

        assert steps[0] == f"actions-up --min-age {min_age}"
        assert steps[1].endswith(" post-update -ff")
        assert steps[2:] == [f"actions-up --yes --min-age {min_age}"]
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


class TestMoveToArbitreMigration:
    @pytest.fixture
    def real_mise_file_listing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            "bakelib.spaces.github_actions.space.mise_file_listing", mise_file_listing
        )
        monkeypatch.setattr("bakelib.utils._mise.shutil.which", lambda name: f"/bin/{name}")

    def test_declared_by_github_actions_space(self) -> None:
        migrations = GitHubActionsSpace().collect_migrations()
        assert "move-to-arbitre" in migrations

    def test_no_mise_installed_lists_no_tools(
        self, mock_ctx: Context, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("bakelib.utils._mise.shutil.which", lambda _name: None)
        with mock_ctx, patch.object(mock_ctx, "run") as run:
            assert local_mise_tools(mock_ctx) == set()
        run.assert_not_called()

    @pytest.mark.usefixtures("real_mise_file_listing")
    @pytest.mark.parametrize(("old_tool", "lookups"), [("actionlint", 1), ("jactionlint", 2)])
    def test_applies_while_an_old_linter_is_a_local_mise_tool(
        self, old_tool: str, lookups: int, mock_ctx: Context
    ) -> None:
        migration = GitHubActionsSpace().collect_migrations()["move-to-arbitre"]
        calls: list[tuple[str, dict[str, object]]] = []
        with (
            mock_ctx,
            patch.object(
                mock_ctx, "run", side_effect=_mise_tools_run([old_tool, "shellcheck"], calls)
            ),
        ):
            assert migration.check(mock_ctx)

        assert (
            calls
            == [
                (
                    "mise list --local --current --json",
                    {
                        "stream": False,
                        "echo": False,
                        "capture_output": True,
                        "clean_capture_output": False,
                        "dry_run": False,
                        "cwd": None,
                        "env": None,
                    },
                )
            ]
            * lookups
        )

    @pytest.mark.usefixtures("real_mise_file_listing")
    def test_does_not_apply_once_moved_to_arbitre(self, mock_ctx: Context) -> None:
        migration = GitHubActionsSpace().collect_migrations()["move-to-arbitre"]
        calls: list[tuple[str, dict[str, object]]] = []
        with (
            mock_ctx,
            patch.object(
                mock_ctx, "run", side_effect=_mise_tools_run(["arbitre", "shellcheck"], calls)
            ),
        ):
            assert not migration.check(mock_ctx)

    @pytest.mark.parametrize(
        ("listed", "expected"),
        [
            (
                {"actionlint"},
                [
                    "mise unuse --path mise.toml actionlint",
                    "mise use 'arbitre'",
                    "mise use 'shellcheck'",
                ],
            ),
            (
                {"actionlint", "jactionlint", "shellcheck"},
                [
                    "mise unuse --path mise.toml actionlint",
                    "mise unuse --path mise.toml jactionlint",
                    "mise use 'arbitre'",
                ],
            ),
            ({"arbitre", "shellcheck"}, []),
        ],
    )
    def test_apply_replaces_old_linters_with_the_missing_replacements(
        self,
        listed: set[str],
        expected: list[str],
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # mise list reads the real machine even in dry-run
        monkeypatch.setattr("bakelib.utils._mise.local_mise_tools", lambda _ctx: listed)
        monkeypatch.setattr(
            "bakelib.spaces.github_actions.space.mise_file_listing",
            lambda _ctx, tool: Path("mise.toml") if tool in listed else None,
        )
        migration = GitHubActionsSpace().collect_migrations()["move-to-arbitre"]

        with mock_ctx:
            migration.apply(mock_ctx)

        err = strip_ansi(capsys.readouterr().err)
        ran = [line.split(" ", 1)[1] for line in err.splitlines() if line.startswith(MARKS.cmd)]
        assert ran == expected

    @pytest.mark.usefixtures("real_mise_file_listing")
    def test_only_the_repo_s_own_configs_lose_an_old_linter(
        self, mock_ctx: Context, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        repo = tmp_path / "repo"
        repo.mkdir()
        monkeypatch.chdir(repo)
        files = [repo / "mise.local.toml", repo / ".mise.toml", tmp_path / "mise.toml"]
        changes: list[str] = []

        def run(cmd: str, **_: object) -> MagicMock:
            if cmd.startswith("mise unuse"):
                changes.append(cmd)
                files.pop(0)
            # mise names only the file that wins
            listed = {"actionlint": [{"source": {"path": str(files[0])}}]}
            return MagicMock(stdout=json.dumps(listed))

        migration = GitHubActionsSpace().collect_migrations()["move-to-arbitre"]
        with mock_ctx, patch.object(mock_ctx, "run", side_effect=run):
            assert migration.check(mock_ctx)
            migration.apply(mock_ctx)
            assert not migration.check(mock_ctx)

        assert changes == [
            "mise unuse --path mise.local.toml actionlint",
            "mise unuse --path .mise.toml actionlint",
        ]

    @pytest.mark.usefixtures("real_mise_file_listing")
    def test_setup_dev_removes_actionlint_before_adding_arbitre(self, mock_ctx: Context) -> None:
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
        assert cmds.index("mise unuse --path mise.toml actionlint") < cmds.index(
            "mise use 'arbitre'"
        )

    @pytest.mark.parametrize(
        "old_file", [".github/jactionlint.yaml", ".github/jactionlint-baseline.json"]
    )
    def test_applies_while_an_old_file_is_in_place(
        self, old_file: str, mock_ctx: Context, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        migration = GitHubActionsSpace().collect_migrations()["move-to-arbitre"]
        with mock_ctx:
            Path(".github").mkdir()
            Path(old_file).write_text("{}\n")
            assert migration.check(mock_ctx)

    def test_apply_renames_the_baseline_and_ignore_comments(
        self, real_ctx: Context, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(
            "bakelib.utils._mise.local_mise_tools", lambda _ctx: {"arbitre", "shellcheck"}
        )
        migration = GitHubActionsSpace().collect_migrations()["move-to-arbitre"]
        with real_ctx:
            Path(".github/workflows").mkdir(parents=True)
            Path(".github/jactionlint-baseline.json").write_text("[]\n")
            Path(".github/workflows/ci.yml").write_text(
                "jobs:\n    a:\n        #  jactionlint ignore=continue-on-error\n"
            )
            Path(".github/workflows/notes.md").write_text("# jactionlint ignore=x\n")
            assert migration.check(real_ctx)

            migration.apply(real_ctx)

            assert Path(".github/arbitre-baseline.json").read_text() == "[]\n"
            assert not Path(".github/jactionlint-baseline.json").exists()
            assert Path(".github/workflows/ci.yml").read_text() == (
                "jobs:\n    a:\n        #  arbitre ignore=continue-on-error\n"
            )
            assert Path(".github/workflows/notes.md").read_text() == "# jactionlint ignore=x\n"
            assert not migration.check(real_ctx)

    @pytest.fixture
    def moved_tools(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(
            "bakelib.utils._mise.local_mise_tools", lambda _ctx: {"arbitre", "shellcheck"}
        )
        Path(".github/workflows").mkdir(parents=True)

    @pytest.mark.usefixtures("moved_tools")
    def test_apply_keeps_crlf_line_endings(self, real_ctx: Context) -> None:
        workflow = Path(".github/workflows/ci.yml")
        workflow.write_bytes(b"jobs:\r\n    a:\r\n        # jactionlint ignore=x\r\n")
        with real_ctx:
            GitHubActionsSpace().collect_migrations()["move-to-arbitre"].apply(real_ctx)

        assert workflow.read_bytes() == b"jobs:\r\n    a:\r\n        # arbitre ignore=x\r\n"

    @pytest.mark.usefixtures("moved_tools")
    @pytest.mark.parametrize(
        "old_configs",
        [
            [".github/jactionlint.yaml"],
            [".github/jactionlint.yml"],
            [".github/jactionlint.yaml", ".github/jactionlint.yml"],
        ],
    )
    def test_an_old_config_stops_the_run_and_stays_as_it_is(
        self, old_configs: list[str], real_ctx: Context
    ) -> None:
        for config in old_configs:
            Path(config).write_text("profile: default\n")
        Path(".github/workflows/ci.yml").write_text("# jactionlint ignore=x\n")
        migration = GitHubActionsSpace().collect_migrations()["move-to-arbitre"]
        with real_ctx:
            assert migration.check(real_ctx)
            with pytest.raises(RuntimeError) as raised:
                migration.apply(real_ctx)
            assert migration.check(real_ctx)

        named = " and ".join(str(Path(config)) for config in old_configs)
        assert str(raised.value).startswith(f"rename {named} to {Path('.github/arbitre.yaml')} ")
        assert all(Path(config).read_text() == "profile: default\n" for config in old_configs)
        assert not Path(".github/arbitre.yaml").exists()
        assert Path(".github/workflows/ci.yml").read_text() == "# arbitre ignore=x\n"

    @pytest.mark.usefixtures("moved_tools")
    def test_an_existing_arbitre_baseline_keeps_the_old_one_and_warns(
        self, real_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        Path(".github/jactionlint-baseline.json").write_text("[1]\n")
        Path(".github/arbitre-baseline.json").write_text("[2]\n")
        migration = GitHubActionsSpace().collect_migrations()["move-to-arbitre"]
        with real_ctx:
            assert not migration.check(real_ctx)
            migration.apply(real_ctx)

        assert Path(".github/jactionlint-baseline.json").read_text() == "[1]\n"
        assert Path(".github/arbitre-baseline.json").read_text() == "[2]\n"
        err = " ".join(strip_ansi(capsys.readouterr().err).split())
        old, new = Path(".github/jactionlint-baseline.json"), Path(".github/arbitre-baseline.json")
        assert f"Kept {old}: {new} exists" in err

    @pytest.mark.usefixtures("moved_tools")
    def test_apply_points_arbitre_s_config_at_its_schema(self, real_ctx: Context) -> None:
        Path(".github/arbitre.yaml").write_text(
            "# yaml-language-server: $schema=https://raw.githubusercontent.com"
            "/jdx/jactionlint/main/schema/jactionlint-config.json\n"
        )
        with real_ctx:
            GitHubActionsSpace().collect_migrations()["move-to-arbitre"].apply(real_ctx)

        assert Path(".github/arbitre.yaml").read_text() == (
            "# yaml-language-server: $schema=https://raw.githubusercontent.com"
            "/jdx/arbitre/main/schema/arbitre-config.json\n"
        )

    @pytest.mark.usefixtures("moved_tools")
    def test_apply_leaves_a_managed_file_to_the_refresh(self, real_ctx: Context) -> None:
        managed = Path(".github/workflows/cd.yml")
        managed.write_text("# jactionlint ignore=x\n")
        Path("bake.lock").write_text(
            'version = 1\nrevision = 1\n\n[managed-content.".github/workflows/cd.yml"]\n'
            'template = "t:cd.yml"\nhash = "sha256:0"\n'
        )
        migration = GitHubActionsSpace().collect_migrations()["move-to-arbitre"]
        with real_ctx:
            assert not migration.check(real_ctx)

        assert managed.read_text() == "# jactionlint ignore=x\n"

    def test_dry_run_apply_changes_no_file(
        self, mock_ctx: Context, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(
            "bakelib.utils._mise.local_mise_tools", lambda _ctx: {"arbitre", "shellcheck"}
        )
        migration = GitHubActionsSpace().collect_migrations()["move-to-arbitre"]
        with mock_ctx:
            Path(".github").mkdir()
            Path(".github/jactionlint-baseline.json").write_text("{}\n")
            Path(".github/ci.yml").write_text("# jactionlint ignore=x\n")

            migration.apply(mock_ctx)

            assert Path(".github/jactionlint-baseline.json").is_file()
            assert Path(".github/ci.yml").read_text() == "# jactionlint ignore=x\n"

    def test_check_without_a_github_folder_reads_no_file(
        self, mock_ctx: Context, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        migration = GitHubActionsSpace().collect_migrations()["move-to-arbitre"]
        with mock_ctx:
            assert not migration.check(mock_ctx)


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
