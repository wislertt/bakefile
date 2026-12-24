import importlib
import inspect
import pkgutil
import re
import shlex
from collections.abc import Generator
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
import typer
from typer.testing import CliRunner

import bakelib
from bake import Context
from bake.ui.logger import strip_ansi
from bake.utils.settings import bake_settings
from bakelib import (
    BaseSpace,
    GitHubActionsSpace,
    Migration,
    PythonSpace,
)
from bakelib.managed_content import EXIT_DRIFT
from bakelib.spaces.base._migrations import _defined_in_project


class UnuseToolMigration(Migration):
    expires = date(2099, 1, 1)
    description = "Remove old-tool from mise.toml"

    def __init__(self, *, applies: bool) -> None:
        self.applies = applies

    def check(self, ctx: Context) -> bool:
        _ = ctx
        return self.applies

    def apply(self, ctx: Context) -> None:
        ctx.run("mise unuse old-tool")


class DeleteFileMigration(Migration):
    expires = date(2099, 1, 1)
    description = "Delete old.cfg"

    def __init__(self, path: Path) -> None:
        self.path = path

    def check(self, ctx: Context) -> bool:
        _ = ctx
        return self.path.exists()

    def apply(self, ctx: Context) -> None:
        if ctx.dry_run:
            return
        self.path.unlink()


def dated(expires: date, description: str = "Remove old-tool from mise.toml") -> Migration:
    migration = UnuseToolMigration(applies=False)
    migration.expires = expires
    migration.description = description
    return migration


def space_with(migrations: dict[str, Migration], *, managed: bool = False) -> BaseSpace:
    class MigratingSpace(BaseSpace):
        def _get_migrations(self) -> dict[str, Migration]:
            return {**super()._get_migrations(), **migrations}

    class ManagedMigratingSpace(MigratingSpace):
        bake_manage_content = True

    return ManagedMigratingSpace() if managed else MigratingSpace()


class ParentSpace(BaseSpace):
    def _get_migrations(self) -> dict[str, Migration]:
        return {**super()._get_migrations(), "unuse-old-tool": UnuseToolMigration(applies=True)}


def _err(capsys: pytest.CaptureFixture) -> str:
    return strip_ansi(capsys.readouterr().err)


def _apply_step(space: BaseSpace) -> None:
    # the one step, so a run that is not dry starts no other step's commands
    space.setup_dev(no_tiers=True, include=["apply-migrations"])


class FailingMigration(UnuseToolMigration):
    description = "Fail on purpose"

    def __init__(self) -> None:
        super().__init__(applies=True)

    def apply(self, ctx: Context) -> None:
        _ = ctx
        raise RuntimeError("boom")


class TestLintMigrations:
    @pytest.mark.parametrize("dry_run", [True, False])
    def test_lint_fails_listing_each_applying_migration(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture, dry_run: bool
    ) -> None:
        mock_ctx.dry_run = dry_run
        space = space_with(
            {
                "unuse-old-tool": UnuseToolMigration(applies=True),
                "unuse-other-tool": UnuseToolMigration(applies=False),
            }
        )

        # the one step, so a run that is not dry formats nothing in the repo
        with mock_ctx, pytest.raises(typer.Exit) as exc_info:
            space.lint(no_tiers=True, include=["pending-migrations"])

        assert exc_info.value.exit_code == 1
        err = _err(capsys)
        assert "unuse-old-tool" in err
        assert "Remove old-tool from mise.toml" in err
        assert "unuse-other-tool" not in err
        assert "bake setup-dev" in err
        assert "mise unuse" not in err

    def test_lint_passes_when_no_migration_applies(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        space = space_with({"unuse-old-tool": UnuseToolMigration(applies=False)})

        with mock_ctx:
            space.lint()

        err = _err(capsys)
        assert "unuse-old-tool" not in err
        assert "oxfmt" in err

    def test_lint_ignores_migration_removed_with_del(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        class OptOutSpace(ParentSpace):
            def _get_migrations(self) -> dict[str, Migration]:
                migrations = super()._get_migrations()
                del migrations["unuse-old-tool"]
                return migrations

        with mock_ctx:
            OptOutSpace().lint()

        assert "unuse-old-tool" not in _err(capsys)


class TestSetupDevMigrations:
    @pytest.mark.parametrize(
        ("level", "later"),
        [
            ({"slow": 1}, ["brew update", "mise install", "git ls-files --others"]),
            ({}, ["mise install", "git ls-files --others"]),
            ({"fast": 1}, ["git ls-files --others"]),
        ],
        ids=["-s", "default", "-f"],
    )
    def test_setup_dev_applies_migrations_first_at_every_level(
        self,
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
        level: dict[str, Any],
        later: list[str],
    ) -> None:
        space = space_with({"unuse-old-tool": UnuseToolMigration(applies=True)})

        with mock_ctx, patch.object(bake_settings, "platform", "macos"):
            space.setup_dev(**level)

        err = _err(capsys)
        description = err.index("Remove old-tool from mise.toml")
        applied = err.index("mise unuse old-tool")
        assert description < applied < min(err.index(text) for text in later)

    def test_setup_dev_skips_migrations_that_no_longer_apply(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        space = space_with({"unuse-old-tool": UnuseToolMigration(applies=False)})

        with mock_ctx:
            _apply_step(space)

        err = _err(capsys)
        assert "mise unuse old-tool" not in err
        assert "Remove old-tool from mise.toml" not in err

    def test_setup_dev_previews_file_migration_under_dry_run(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture, tmp_path: Path
    ) -> None:
        old_cfg = tmp_path / "old.cfg"
        old_cfg.write_text("")
        space = space_with({"delete-old-cfg": DeleteFileMigration(old_cfg)})

        with mock_ctx:
            _apply_step(space)

        assert "Delete old.cfg" in _err(capsys)
        assert old_cfg.exists()

    def test_setup_dev_applies_file_migration_without_dry_run(
        self, mock_ctx: Context, tmp_path: Path
    ) -> None:
        old_cfg = tmp_path / "old.cfg"
        old_cfg.write_text("")
        space = space_with({"delete-old-cfg": DeleteFileMigration(old_cfg)})
        mock_ctx.dry_run = False

        with mock_ctx:
            _apply_step(space)

        assert not old_cfg.exists()

    def test_failing_apply_fails_setup_dev_and_rerun_picks_up_the_rest(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture, tmp_path: Path
    ) -> None:
        old_cfg = tmp_path / "old.cfg"
        old_cfg.write_text("")
        mock_ctx.dry_run = False
        failing = space_with(
            {
                "delete-old-cfg": DeleteFileMigration(old_cfg),
                "fail": FailingMigration(),
                "unuse-old-tool": UnuseToolMigration(applies=True),
            }
        )

        with mock_ctx, pytest.raises(typer.Exit) as exc_info:
            _apply_step(failing)

        assert exc_info.value.exit_code == 1
        err = _err(capsys)
        assert "✗ Migration fail failed: boom\n" in err
        assert "│ boom" not in err
        assert "mise unuse old-tool" not in err
        assert not old_cfg.exists()

        rerun = space_with({"delete-old-cfg": DeleteFileMigration(old_cfg)})
        mock_ctx.dry_run = True
        with mock_ctx:
            _apply_step(rerun)
        assert "Delete old.cfg" not in _err(capsys)

    def test_failing_apply_with_no_text_names_the_exception_type(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        class SilentMigration(FailingMigration):
            def apply(self, ctx: Context) -> None:
                _ = ctx
                raise NotImplementedError

        mock_ctx.dry_run = False

        with mock_ctx, pytest.raises(typer.Exit):
            _apply_step(space_with({"silent": SilentMigration()}))

        assert "✗ Migration silent failed: NotImplementedError\n" in _err(capsys)

    def test_setup_dev_applies_parent_migrations_before_child(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        class ChildMigration(UnuseToolMigration):
            description = "Child step"

        class ChildSpace(ParentSpace):
            def _get_migrations(self) -> dict[str, Migration]:
                return {**super()._get_migrations(), "child-step": ChildMigration(applies=True)}

        space = ChildSpace()
        with mock_ctx:
            _apply_step(space)

        err = _err(capsys)
        assert err.index("Remove old-tool from mise.toml") < err.index("Child step")


class TestUpdateMigrations:
    @pytest.mark.parametrize("managed", [True, False])
    def test_update_ends_with_post_update_in_a_fresh_process_keeping_bakefile_options(
        self,
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        managed: bool,
    ) -> None:
        monkeypatch.chdir(tmp_path)
        mock_ctx.obj.bakebook_name = "bakebook2"
        mock_ctx.obj.file_name = "tasks.py"
        mock_ctx.obj.invocation_dir = tmp_path
        mock_ctx.obj.chdir = Path("sub dir")
        mock_ctx.obj.use_global = True
        space = space_with({"unuse-old-tool": UnuseToolMigration(applies=True)}, managed=managed)

        with mock_ctx:
            space.update(fast=2)

        err = _err(capsys)
        # bake has moved into the bakefile's folder, so a relative -C must be made absolute
        sub_dir = shlex.quote(str(tmp_path / "sub dir"))
        options = "--global --file-name tasks.py --book-name bakebook2"
        post_update = f"bake --chdir {sub_dir} {options} post-update -ff"
        assert err.rstrip().endswith(post_update)
        # the running process holds the outgoing version's Migrations
        assert "mise unuse old-tool" not in err
        assert "mc sync" not in err

    def test_post_update_applies_migrations_then_syncs_managed_content(
        self,
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        monkeypatch.chdir(tmp_path)
        space = space_with({"unuse-old-tool": UnuseToolMigration(applies=True)}, managed=True)

        with mock_ctx:
            space.post_update()

        err = _err(capsys)
        assert "● unuse-old-tool  Remove old-tool from mise.toml\n" in err
        assert err.index("Remove old-tool from mise.toml") < err.index("mise unuse old-tool")
        written = re.search(r"oxfmt\.config\.ts +would write", err)
        assert written is not None
        assert err.index("mise unuse old-tool") < written.start()
        assert list(tmp_path.iterdir()) == []

    def test_post_update_skips_sync_without_managed_content_space(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        space = space_with({"unuse-old-tool": UnuseToolMigration(applies=True)})

        with mock_ctx:
            space.post_update()

        err = _err(capsys)
        assert "mise unuse old-tool" in err
        assert "would write" not in err

    def test_post_update_failing_apply_exits_1_and_skips_the_sync(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        space = space_with({"fail": FailingMigration()}, managed=True)

        with mock_ctx, pytest.raises(typer.Exit) as exc_info:
            space.post_update()

        assert exc_info.value.exit_code == 1
        err = _err(capsys)
        assert "✗ Migration fail failed: boom\n" in err
        assert "│ boom" not in err
        assert "would write" not in err

    def test_post_update_is_hidden_from_help(self) -> None:
        result = CliRunner().invoke(BaseSpace()._app, ["--help"])

        assert result.exit_code == 0
        assert "update" in result.output
        assert "post-update" not in result.output


class DeadOptOutSpace(BaseSpace):
    def _get_migrations(self) -> dict[str, Migration]:
        migrations = super()._get_migrations()
        del migrations["removed-upstream"]
        return migrations


class TestDeadOptOut:
    # a stepped command exits 1 for any failed step, whatever the step's own exit code
    @pytest.mark.parametrize(
        ("run", "expected"),
        [
            (lambda s: s.lint(), 1),
            (_apply_step, 1),
            (lambda s: s.post_update(), 1),
        ],
    )
    def test_del_of_missing_migration_fails_naming_the_key(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture, run, expected: int
    ) -> None:
        space = DeadOptOutSpace()

        with mock_ctx, pytest.raises(typer.Exit) as exc_info:
            run(space)

        assert exc_info.value.exit_code == expected
        assert exc_info.value.__cause__ is None
        err = _err(capsys)
        assert "removed-upstream" in err
        assert "no longer exists upstream" in err
        assert "delete that line" in err

    def test_key_error_raised_below_get_migrations_shows_its_traceback(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        def tool_from(settings: dict[str, str]) -> str:
            return settings["old_tool"]

        class BuggySpace(BaseSpace):
            def _get_migrations(self) -> dict[str, Migration]:
                tool = tool_from({})
                return {
                    **super()._get_migrations(),
                    f"unuse-{tool}": UnuseToolMigration(applies=True),
                }

        with mock_ctx, pytest.raises(typer.Exit) as exc_info:
            BuggySpace().lint()

        assert exc_info.value.exit_code == 1
        err = _err(capsys)
        assert "Traceback (most recent call last)" in err
        assert "KeyError: 'old_tool'" in err
        assert "no longer exists upstream" not in err


@contextmanager
def _owned_by_project(owned: bool) -> Generator[None]:
    with patch("bakelib.spaces.base._migrations._defined_in_project", return_value=owned):
        yield


class TestLintExpiredMigrations:
    def test_passes_for_future_and_today(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        today = date.today()
        space = space_with({"future": dated(today + timedelta(days=90)), "today": dated(today)})

        with mock_ctx, _owned_by_project(True):
            space.lint()

        assert "expired on" not in _err(capsys)

    def test_fails_naming_every_expired_migration_of_the_project(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        space = space_with(
            {
                "drop-a": dated(date(2020, 1, 1), "Drop a"),
                "drop-b": dated(date(2021, 6, 30), "Drop b"),
                "future": dated(date.today() + timedelta(days=1)),
            }
        )

        with mock_ctx, _owned_by_project(True), pytest.raises(typer.Exit) as exc_info:
            space.lint()

        assert exc_info.value.exit_code == EXIT_DRIFT
        err = _err(capsys)
        line = inspect.getsourcelines(UnuseToolMigration)[1]
        location = f"UnuseToolMigration in tests/unit/bakelib/spaces/base/test_migration.py:{line}"
        assert f"Migration drop-a ({location}" in err
        assert ") expired on 2020-01-01: Drop a" in err
        assert f"Migration drop-b ({location}" in err
        assert ") expired on 2021-06-30: Drop b" in err
        assert "future" not in err
        assert "its class and its key in _get_migrations()" in err

    def test_skips_expired_migration_of_an_installed_space(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        space = space_with({"drop-a": dated(date(2020, 1, 1), "Drop a")})

        with mock_ctx, _owned_by_project(False):
            space.lint()

        err = _err(capsys)
        assert "expired on" not in err
        assert "oxfmt" in err

    def test_reports_expiry_before_a_pending_migration(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        migration = UnuseToolMigration(applies=True)
        migration.expires = date(2020, 1, 1)
        space = space_with({"unuse-old-tool": migration})

        with mock_ctx, _owned_by_project(True), pytest.raises(typer.Exit):
            space.lint()

        err = _err(capsys)
        assert "Migration unuse-old-tool (UnuseToolMigration in " in err
        assert err.index(") expired on 2020-01-01") < err.index("applies")


class TestDefinedInProject:
    def test_class_under_the_project_root_is_owned(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(Path(__file__).parent)

        assert _defined_in_project(UnuseToolMigration(applies=False))

    def test_class_outside_the_project_root_is_not_owned(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.chdir(tmp_path)

        assert not _defined_in_project(UnuseToolMigration(applies=False))

    def test_class_in_site_packages_under_the_project_root_is_not_owned(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.chdir(tmp_path)
        source = tmp_path / ".venv/lib/python3.15/site-packages/space/migrations.py"

        with patch(
            "bakelib.spaces.base._migrations.inspect.getsourcefile", return_value=str(source)
        ):
            assert not _defined_in_project(UnuseToolMigration(applies=False))

    def test_class_without_a_source_file_is_not_owned(self) -> None:
        with patch("bakelib.spaces.base._migrations.inspect.getsourcefile", return_value=None):
            assert not _defined_in_project(UnuseToolMigration(applies=False))


def _bakelib_spaces() -> list[type[BaseSpace]]:
    for module in pkgutil.walk_packages(bakelib.__path__, "bakelib."):
        if not module.name.endswith(".__main__"):
            importlib.import_module(module.name)
    found: list[type[BaseSpace]] = []
    pending: list[type[BaseSpace]] = [BaseSpace]
    while pending:
        space_cls = pending.pop()
        pending.extend(space_cls.__subclasses__())
        if space_cls.__module__.startswith("bakelib.") and space_cls not in found:
            found.append(space_cls)
    return found


def _bakebook_of(space_cls: type[BaseSpace]) -> BaseSpace:
    stubs = {name: lambda *_, **__: None for name in space_cls.__abstractmethods__}
    concrete = type(f"Concrete{space_cls.__name__}", (space_cls,), stubs)
    # skips construction, where some Spaces require project fields such as a DVC remote
    bakebook = concrete.__new__(concrete)
    defaults = {
        name: info.get_default(call_default_factory=True)
        for name, info in concrete.model_fields.items()
    }
    object.__setattr__(bakebook, "__dict__", defaults)
    return bakebook


BAKELIB_SPACES = _bakelib_spaces()


def test_bakelib_spaces_are_found() -> None:
    assert {BaseSpace, PythonSpace, GitHubActionsSpace} <= set(BAKELIB_SPACES)


@pytest.mark.parametrize("space_cls", BAKELIB_SPACES, ids=lambda cls: cls.__name__)
def test_bakelib_space_has_no_expired_migrations(space_cls: type[BaseSpace]) -> None:
    # bakefile's own lint sees only the Spaces its bakefile.py composes, so this covers the rest
    expired = {
        key: migration.expires
        for key, migration in _bakebook_of(space_cls).collect_migrations().items()
        if migration.expires < date.today()
    }
    assert not expired
