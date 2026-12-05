from pathlib import Path

import pytest
import typer

from bake import Context, context
from bake.ui.logger import strip_ansi
from bakelib.spaces.base import BaseSpace
from bakelib.spaces.base._shipped_migrations import RemovePrettierConfig


class ManagedSpace(BaseSpace):
    bake_manage_content = True


class TestRemovePrettierConfigMigration:
    @pytest.fixture(autouse=True)
    def in_project(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        # bakelib reads the project from the process cwd, which context(chdir=) does not change
        monkeypatch.chdir(tmp_path)

    def test_declared_by_base_space(self) -> None:
        migrations = BaseSpace().collect_migrations()
        assert isinstance(migrations["remove-prettier-config"], RemovePrettierConfig)

    @pytest.mark.parametrize(
        "name", [".prettierrc", ".prettierrc.json", ".prettierrc.yaml", "prettier.config.mjs"]
    )
    def test_applies_while_a_prettier_config_exists(
        self, mock_ctx: Context, tmp_path: Path, name: str
    ) -> None:
        (tmp_path / name).write_text("{}\n")

        with mock_ctx:
            assert RemovePrettierConfig(manages_content=True).check(mock_ctx)

    def test_does_not_apply_to_prettierignore_alone(
        self, mock_ctx: Context, tmp_path: Path
    ) -> None:
        # oxfmt still reads .prettierignore, so it is not a leftover
        (tmp_path / ".prettierignore").write_text("dist/\n")

        with mock_ctx:
            assert not RemovePrettierConfig(manages_content=True).check(mock_ctx)

    def test_apply_removes_every_prettier_config_and_keeps_the_rest(self, tmp_path: Path) -> None:
        for name in (
            ".prettierrc.json",
            "prettier.config.js",
            ".prettierignore",
            "oxfmt.config.ts",
        ):
            (tmp_path / name).write_text("{}\n")
        migration = RemovePrettierConfig(manages_content=True)
        ctx = context(chdir=tmp_path)

        with ctx:
            migration.apply(ctx)
            assert not migration.check(ctx)

        assert sorted(p.name for p in tmp_path.iterdir()) == [".prettierignore", "oxfmt.config.ts"]

    def test_dry_run_prints_the_removal_and_keeps_the_file(
        self, mock_ctx: Context, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        (tmp_path / ".prettierrc.json").write_text("{}\n")

        with mock_ctx:
            RemovePrettierConfig(manages_content=True).apply(mock_ctx)

        assert "rm .prettierrc.json" in capsys.readouterr().err
        assert (tmp_path / ".prettierrc.json").is_file()


class TestRemovePrettierConfigFollowsManagedContent:
    @pytest.fixture(autouse=True)
    def prettier_config(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
        monkeypatch.chdir(tmp_path)
        path = tmp_path / ".prettierrc.json"
        path.write_text("{}\n")
        return path

    def test_lint_reports_no_pending_migration_with_managed_content_off(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        with mock_ctx:
            BaseSpace().lint(include=["pending-migrations"])

        assert "remove-prettier-config" not in strip_ansi(capsys.readouterr().err)

    def test_lint_reports_the_pending_migration_with_managed_content_on(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        with mock_ctx, pytest.raises(typer.Exit):
            ManagedSpace().lint(include=["pending-migrations"])

        assert "Migration remove-prettier-config applies" in strip_ansi(capsys.readouterr().err)

    @pytest.mark.parametrize(("space_cls", "kept"), [(BaseSpace, True), (ManagedSpace, False)])
    def test_setup_dev_removes_the_config_only_with_managed_content_on(
        self, mock_ctx: Context, prettier_config: Path, space_cls: type[BaseSpace], kept: bool
    ) -> None:
        mock_ctx.dry_run = False

        with mock_ctx:
            space_cls().setup_dev(include=["apply-migrations"])

        assert prettier_config.is_file() is kept
