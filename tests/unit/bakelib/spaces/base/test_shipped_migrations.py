from pathlib import Path

import pytest
import typer

from bake import Context, context
from bake.ui.logger import strip_ansi
from bakelib.spaces.base import BaseSpace
from bakelib.spaces.base import _shipped_migrations as shipped_migrations
from bakelib.spaces.base._shipped_migrations import (
    MigratePrettierConfig,
    RemoveReplacedFormatterConfig,
)
from bakelib.utils import _mise as mise


class ManagedSpace(BaseSpace):
    bake_manage_content = True


class TestRemoveReplacedFormatterConfigMigration:
    @pytest.fixture(autouse=True)
    def in_project(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        # bakelib reads the project from the process cwd, which context(chdir=) does not change
        monkeypatch.chdir(tmp_path)

    def test_declared_by_base_space(self) -> None:
        migrations = BaseSpace().collect_migrations()
        assert isinstance(
            migrations["remove-replaced-formatter-config"], RemoveReplacedFormatterConfig
        )

    @pytest.mark.parametrize(
        "name", [".prettierrc", ".prettierrc.json", ".prettierrc.yaml", "prettier.config.mjs"]
    )
    def test_applies_while_a_prettier_config_exists(
        self, mock_ctx: Context, tmp_path: Path, name: str
    ) -> None:
        (tmp_path / name).write_text("{}\n")

        with mock_ctx:
            assert RemoveReplacedFormatterConfig(manages_content=True).check(mock_ctx)

    def test_does_not_apply_to_prettierignore_alone(
        self, mock_ctx: Context, tmp_path: Path
    ) -> None:
        # oxfmt still reads .prettierignore, so it is not a leftover
        (tmp_path / ".prettierignore").write_text("dist/\n")

        with mock_ctx:
            assert not RemoveReplacedFormatterConfig(manages_content=True).check(mock_ctx)

    def test_apply_removes_every_prettier_config_and_keeps_the_rest(self, tmp_path: Path) -> None:
        for name in (
            ".prettierrc.json",
            "prettier.config.js",
            ".prettierignore",
            "oxfmt.config.ts",
        ):
            (tmp_path / name).write_text("{}\n")
        migration = RemoveReplacedFormatterConfig(manages_content=True)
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
            RemoveReplacedFormatterConfig(manages_content=True).apply(mock_ctx)

        assert "rm .prettierrc.json" in capsys.readouterr().err
        assert (tmp_path / ".prettierrc.json").is_file()

    @pytest.mark.parametrize("name", [".oxfmtrc.json", ".oxfmtrc.jsonc"])
    def test_applies_while_an_oxfmtrc_exists(
        self, mock_ctx: Context, tmp_path: Path, name: str
    ) -> None:
        # oxfmt refuses to run with both it and the managed oxfmt.config.ts
        (tmp_path / name).write_text("{}\n")

        with mock_ctx:
            assert RemoveReplacedFormatterConfig(manages_content=True).check(mock_ctx)

    def test_does_not_apply_with_managed_content_off(
        self, mock_ctx: Context, tmp_path: Path
    ) -> None:
        (tmp_path / ".prettierrc.json").write_text("{}\n")
        (tmp_path / ".oxfmtrc.json").write_text("{}\n")

        with mock_ctx:
            assert not RemoveReplacedFormatterConfig(manages_content=False).check(mock_ctx)

    def test_apply_removes_the_oxfmtrc_and_prints_its_settings(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        (tmp_path / ".oxfmtrc.json").write_text('{"tabWidth": 4}\n')
        (tmp_path / "oxfmt.config.ts").write_text("export default {};\n")
        migration = RemoveReplacedFormatterConfig(manages_content=True)
        ctx = context(chdir=tmp_path)

        with ctx:
            migration.apply(ctx)
            assert not migration.check(ctx)

        err = strip_ansi(capsys.readouterr().err)
        assert '"tabWidth": 4' in err
        assert "'repo' editable block" in err
        assert sorted(p.name for p in tmp_path.iterdir()) == ["oxfmt.config.ts"]

    def test_apply_prints_the_prettier_config_before_removing_it(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        (tmp_path / ".prettierrc.json").write_text('{"printWidth": 120}\n')
        ctx = context(chdir=tmp_path)

        with ctx:
            RemoveReplacedFormatterConfig(manages_content=True).apply(ctx)

        err = strip_ansi(capsys.readouterr().err)
        assert '"printWidth": 120' in err
        assert "'repo' editable block" in err
        assert not (tmp_path / ".prettierrc.json").exists()


class TestRemoveReplacedFormatterConfigFollowsManagedContent:
    @pytest.fixture(autouse=True)
    def prettier_config(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
        monkeypatch.chdir(tmp_path)
        path = tmp_path / ".prettierrc.json"
        path.write_text("{}\n")
        return path

    def test_lint_reports_no_pending_removal_with_managed_content_off(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        with mock_ctx, pytest.raises(typer.Exit):
            BaseSpace().lint(include=["pending-migrations"])

        assert "remove-replaced-formatter-config" not in strip_ansi(capsys.readouterr().err)

    def test_lint_reports_the_pending_migration_with_managed_content_on(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        with mock_ctx, pytest.raises(typer.Exit):
            ManagedSpace().lint(include=["pending-migrations"])

        assert "Migration remove-replaced-formatter-config applies" in strip_ansi(
            capsys.readouterr().err
        )

    @pytest.mark.parametrize(("space_cls", "kept"), [(BaseSpace, True), (ManagedSpace, False)])
    def test_setup_dev_removes_the_config_only_with_managed_content_on(
        self, mock_ctx: Context, prettier_config: Path, space_cls: type[BaseSpace], kept: bool
    ) -> None:
        mock_ctx.dry_run = False

        with mock_ctx:
            space_cls().setup_dev(include=["apply-migrations"])

        assert prettier_config.is_file() is kept


class TestMigratePrettierConfig:
    @pytest.fixture(autouse=True)
    def in_project(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        monkeypatch.chdir(tmp_path)

    def test_declared_by_base_space(self) -> None:
        migrations = BaseSpace().collect_migrations()
        assert isinstance(migrations["migrate-prettier-config"], MigratePrettierConfig)

    def test_applies_with_managed_content_off_and_no_oxfmt_config(
        self, mock_ctx: Context, tmp_path: Path
    ) -> None:
        (tmp_path / ".prettierrc.json").write_text("{}\n")

        with mock_ctx:
            assert MigratePrettierConfig(manages_content=False).check(mock_ctx)

    def test_does_not_apply_with_managed_content_on(
        self, mock_ctx: Context, tmp_path: Path
    ) -> None:
        # remove-replaced-formatter-config handles it: the managed oxfmt.config.ts replaces it
        (tmp_path / ".prettierrc.json").write_text("{}\n")

        with mock_ctx:
            assert not MigratePrettierConfig(manages_content=True).check(mock_ctx)

    @pytest.mark.parametrize("name", [".oxfmtrc.json", ".oxfmtrc.jsonc", "oxfmt.config.ts"])
    def test_does_not_apply_once_an_oxfmt_config_exists(
        self, mock_ctx: Context, tmp_path: Path, name: str
    ) -> None:
        (tmp_path / ".prettierrc.json").write_text("{}\n")
        (tmp_path / name).write_text("{}\n")

        with mock_ctx:
            assert not MigratePrettierConfig(manages_content=False).check(mock_ctx)

    def test_does_not_apply_without_a_prettier_config(self, mock_ctx: Context) -> None:
        with mock_ctx:
            assert not MigratePrettierConfig(manages_content=False).check(mock_ctx)

    def test_apply_runs_oxfmt_migrate(
        self, mock_ctx: Context, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        (tmp_path / ".prettierrc.json").write_text("{}\n")

        with mock_ctx:
            MigratePrettierConfig(manages_content=False).apply(mock_ctx)

        assert "oxfmt --migrate=prettier" in capsys.readouterr().err

    def test_apply_installs_oxfmt_through_mise_when_it_is_missing(
        self,
        mock_ctx: Context,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
    ) -> None:
        # setup-dev applies Migrations before its tools tier installs oxfmt
        (tmp_path / ".prettierrc.json").write_text("{}\n")
        monkeypatch.setattr(shipped_migrations.shutil, "which", lambda _name: None)
        monkeypatch.setattr(mise, "local_mise_tools", lambda _ctx: set())

        with mock_ctx:
            MigratePrettierConfig(manages_content=False).apply(mock_ctx)

        err = strip_ansi(capsys.readouterr().err)
        assert err.index("mise install npm:oxfmt") < err.index(
            "mise exec -- oxfmt --migrate=prettier"
        )

    def test_lint_reports_the_pending_migration_with_managed_content_off(
        self, mock_ctx: Context, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        (tmp_path / ".prettierrc.json").write_text("{}\n")

        with mock_ctx, pytest.raises(typer.Exit):
            BaseSpace().lint(include=["pending-migrations"])

        assert "Migration migrate-prettier-config applies" in strip_ansi(capsys.readouterr().err)

    @pytest.mark.parametrize(
        ("name", "content"),
        [
            (".prettierrc.yaml", "printWidth: 120\n"),
            (".prettierrc.yml", "printWidth: 120\n"),
            (".prettierrc.toml", "printWidth = 120\n"),
            (".prettierrc.json5", "{printWidth: 120}\n"),
            (".prettierrc", "printWidth: 120\n"),
        ],
    )
    def test_apply_stops_with_a_hint_for_a_config_oxfmt_cannot_convert(
        self,
        mock_ctx: Context,
        tmp_path: Path,
        capsys: pytest.CaptureFixture,
        name: str,
        content: str,
    ) -> None:
        (tmp_path / name).write_text(content)

        with mock_ctx, pytest.raises(typer.Exit):
            MigratePrettierConfig(manages_content=False).apply(mock_ctx)

        err = strip_ansi(capsys.readouterr().err)
        assert "convert it to .prettierrc.json" in err
        assert "oxfmt --migrate=prettier cannot read" in err
        assert err.count("oxfmt --migrate=prettier") == 1  # the hint only, oxfmt never ran

    def test_apply_converts_an_extensionless_json_prettierrc(
        self, mock_ctx: Context, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        (tmp_path / ".prettierrc").write_text('{"printWidth": 120}\n')

        with mock_ctx:
            MigratePrettierConfig(manages_content=False).apply(mock_ctx)

        assert "cannot read" not in strip_ansi(capsys.readouterr().err)
