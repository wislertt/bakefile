from pathlib import Path
from unittest.mock import patch

import pytest
import typer

from bake import Context, context
from bake.ui.logger import strip_ansi
from bakelib.managed_content import ManagedFile
from bakelib.spaces.base import BaseSpace
from bakelib.spaces.base import _shipped_migrations as shipped_migrations
from bakelib.spaces.base._shipped_migrations import (
    MigratePrettierConfig,
    RemoveReplacedFormatterConfig,
)
from bakelib.utils import _mise as mise

MANAGED_HERE = frozenset({"oxfmt.config.ts"})
CONFIG = "export default {}\n"


class ManagedSpace(BaseSpace):
    bake_manage_content = True


class DetachedOxfmtConfigSpace(ManagedSpace):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        files = super()._get_managed_files()
        files["oxfmt.config.ts"] = files["oxfmt.config.ts"].detach()
        return files


def write(folder: Path, names: list[str]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        (folder / name).write_text("{}\n" if "prettier" in name or ".json" in name else CONFIG)


def pending(folder: Path, *, managed: bool, managed_paths: frozenset[str]) -> tuple[bool, bool]:
    migrations = (
        RemoveReplacedFormatterConfig(manages_content=managed, managed_paths=managed_paths),
        MigratePrettierConfig(manages_content=managed, managed_paths=managed_paths),
    )
    ctx = context(chdir=folder, dry_run=True)
    with ctx:
        remove, migrate = (migration.check(ctx) for migration in migrations)
    return remove, migrate


# (managed, managed paths, root files, svc/ files or None) -> (remove pending, migrate pending)
WHICH_APPLIES = {
    "off: a prettier config is converted": (
        False, frozenset(), [".prettierrc.json"], None, (False, True)
    ),
    "off: an oxfmt.config.ts beside it": (
        False, frozenset(), [".prettierrc.json", "oxfmt.config.ts"], None, (False, False)
    ),
    "off: an .oxfmtrc.json beside it": (
        False, frozenset(), [".prettierrc.json", ".oxfmtrc.json"], None, (False, False)
    ),
    "off: a nested folder under the root's oxfmt.config.ts": (
        False, frozenset(), ["oxfmt.config.ts"], [".prettierrc.json"], (False, False)
    ),
    "off: a nested folder under the root's .oxfmtrc.json": (
        False, frozenset(), [".oxfmtrc.json"], [".prettierrc.json"], (False, False)
    ),
    "off: a nested folder nothing covers": (
        False, frozenset(), [], [".prettierrc.json"], (False, True)
    ),
    "off: a nested folder's own oxfmt config stays": (
        False, frozenset(), ["oxfmt.config.ts"], ["oxfmt.config.ts"], (False, False)
    ),
    "on: the managed config replaces a prettier config": (
        True, MANAGED_HERE, [".prettierrc.json"], None, (True, False)
    ),
    "on: the managed config alone": (
        True, MANAGED_HERE, ["oxfmt.config.ts"], None, (False, False)
    ),
    "on: a second script config beside the managed one": (
        True, MANAGED_HERE, ["oxfmt.config.ts", "oxfmt.config.mjs"], None, (True, False)
    ),
    "on: an .oxfmtrc.json the managed config replaces": (
        True, MANAGED_HERE, [".oxfmtrc.json"], None, (True, False)
    ),
    "on, oxfmt.config.ts not managed: the hand config stays": (
        True, frozenset(), [".prettierrc.json", "oxfmt.config.ts"], None, (False, False)
    ),
    "on, oxfmt.config.ts not managed: a prettier config is converted": (
        True, frozenset(), [".prettierrc.json"], None, (False, True)
    ),
    "on: a nested folder's configs shadow the root's": (
        True,
        frozenset(),
        ["oxfmt.config.ts"],
        [".prettierrc.json", "oxfmt.config.ts", ".oxfmtrc.json"],
        (True, False),
    ),
    "on: a nested folder nothing covers is converted": (
        True, frozenset(), [], [".prettierrc.json"], (False, True)
    ),
    "on: a nested folder nothing covers keeps its oxfmt config": (
        True, frozenset(), [], ["oxfmt.config.ts"], (False, False)
    ),
    "on: a nested folder's own managed oxfmt.config.ts stays": (
        True, MANAGED_HERE, ["oxfmt.config.ts"], ["oxfmt.config.ts"], (False, False)
    ),
    "on: .prettierignore alone, which oxfmt still reads": (
        True, MANAGED_HERE, [".prettierignore"], None, (False, False)
    ),
}  # fmt: skip


class TestWhichMigrationApplies:
    @pytest.mark.parametrize(
        ("managed", "managed_paths", "root_files", "sub_files", "expected"),
        list(WHICH_APPLIES.values()),
        ids=list(WHICH_APPLIES),
    )
    def test_check_reports_which_migration_is_pending(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        managed: bool,
        managed_paths: frozenset[str],
        root_files: list[str],
        sub_files: list[str] | None,
        expected: tuple[bool, bool],
    ) -> None:
        root = tmp_path / "repo"
        (root / ".git").mkdir(parents=True)
        write(root, root_files)
        folder = root if sub_files is None else root / "svc"
        write(folder, sub_files or [])
        # bakelib reads the project from the process cwd, which context(chdir=) does not change
        monkeypatch.chdir(folder)

        assert pending(folder, managed=managed, managed_paths=managed_paths) == expected

    def test_a_config_above_the_git_root_does_not_count(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # oxfmt would read it, but CI checks out the repo alone
        write(tmp_path, ["oxfmt.config.ts"])
        root = tmp_path / "repo"
        (root / ".git").mkdir(parents=True)
        write(root / "svc", [".prettierrc.json"])
        monkeypatch.chdir(root / "svc")

        assert pending(root / "svc", managed=False, managed_paths=frozenset()) == (False, True)

    def test_managed_paths_are_ignored_with_managed_content_off(self) -> None:
        migration = MigratePrettierConfig(manages_content=False, managed_paths=MANAGED_HERE)
        assert migration.managed_paths == frozenset()


class TestBaseSpaceDeclaresThem:
    def test_with_managed_content_off(self) -> None:
        migrations = BaseSpace().collect_migrations()
        remove = migrations["remove-replaced-formatter-config"]
        migrate = migrations["migrate-prettier-config"]
        assert isinstance(remove, RemoveReplacedFormatterConfig)
        assert isinstance(migrate, MigratePrettierConfig)
        assert not remove.manages_content
        assert remove.managed_paths == migrate.managed_paths == frozenset()

    def test_with_managed_content_on_passes_the_files_managed_here(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.chdir(tmp_path)
        migrations = ManagedSpace().collect_migrations()
        for key in ("remove-replaced-formatter-config", "migrate-prettier-config"):
            migration = migrations[key]
            assert isinstance(migration, RemoveReplacedFormatterConfig | MigratePrettierConfig)
            assert "oxfmt.config.ts" in migration.managed_paths


class TestDetachedOxfmtConfig:
    def test_base_space_passes_it_as_detached_not_managed(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.chdir(tmp_path)
        migration = DetachedOxfmtConfigSpace().collect_migrations()["migrate-prettier-config"]
        assert isinstance(migration, MigratePrettierConfig)
        assert "oxfmt.config.ts" not in migration.managed_paths
        assert migration.detached_paths == MANAGED_HERE

    def test_missing_does_not_cover_so_the_prettier_config_is_converted(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / ".git").mkdir()
        write(tmp_path, [".prettierrc.json"])
        monkeypatch.chdir(tmp_path)
        migrations = (
            RemoveReplacedFormatterConfig(manages_content=True, detached_paths=MANAGED_HERE),
            MigratePrettierConfig(manages_content=True, detached_paths=MANAGED_HERE),
        )
        ctx = context(chdir=tmp_path, dry_run=True)
        with ctx:
            assert [migration.check(ctx) for migration in migrations] == [False, True]

    def test_below_the_root_config_it_is_kept(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / ".git").mkdir()
        write(tmp_path, ["oxfmt.config.ts"])
        write(tmp_path / "svc", ["oxfmt.config.ts"])
        monkeypatch.chdir(tmp_path / "svc")
        migration = RemoveReplacedFormatterConfig(manages_content=True, detached_paths=MANAGED_HERE)
        ctx = context(chdir=tmp_path / "svc", dry_run=True)
        with ctx:
            assert not migration.check(ctx)


class TestRemoveReplacedFormatterConfigApply:
    @pytest.fixture(autouse=True)
    def in_project(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        monkeypatch.chdir(tmp_path)

    def test_prints_each_file_then_removes_all_but_the_managed_one(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        (tmp_path / ".prettierrc.json").write_text('{"printWidth": 120}\n')
        (tmp_path / ".oxfmtrc.json").write_text('{"tabWidth": 4}\n')
        (tmp_path / "oxfmt.config.mjs").write_text("export default { semi: true }\n")
        (tmp_path / "oxfmt.config.ts").write_text(CONFIG)
        (tmp_path / ".prettierignore").write_text("dist/\n")
        migration = RemoveReplacedFormatterConfig(manages_content=True, managed_paths=MANAGED_HERE)

        ctx = context(chdir=tmp_path)
        with ctx:
            migration.apply(ctx)
            assert not migration.check(ctx)

        err = strip_ansi(capsys.readouterr().err)
        for setting in ('"printWidth": 120', '"tabWidth": 4', "semi: true"):
            assert setting in err
        assert "'repo' editable block" in err
        assert sorted(p.name for p in tmp_path.iterdir()) == [".prettierignore", "oxfmt.config.ts"]

    def test_names_the_parent_config_that_covers_a_nested_folder(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        (tmp_path / ".git").mkdir()
        (tmp_path / "oxfmt.config.ts").write_text(CONFIG)
        write(tmp_path / "svc", ["oxfmt.config.ts"])
        monkeypatch.chdir(tmp_path / "svc")

        ctx = context(chdir=tmp_path / "svc")
        with ctx:
            RemoveReplacedFormatterConfig(manages_content=True).apply(ctx)

        err = strip_ansi(capsys.readouterr().err)
        assert f"{tmp_path / 'oxfmt.config.ts'}, which oxfmt reads for this folder too" in err
        assert not (tmp_path / "svc" / "oxfmt.config.ts").exists()

    def test_removes_nothing_when_no_config_covers_the_folder_any_more(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / ".git").mkdir()
        write(tmp_path / "svc", [".prettierrc.json"])
        monkeypatch.chdir(tmp_path / "svc")

        ctx = context(chdir=tmp_path / "svc")
        with ctx:
            RemoveReplacedFormatterConfig(manages_content=True).apply(ctx)

        assert (tmp_path / "svc" / ".prettierrc.json").is_file()

    def test_dry_run_prints_the_removal_and_keeps_the_file(
        self, mock_ctx: Context, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        (tmp_path / ".prettierrc.json").write_text("{}\n")

        with mock_ctx:
            RemoveReplacedFormatterConfig(manages_content=True, managed_paths=MANAGED_HERE).apply(
                mock_ctx
            )

        assert "rm .prettierrc.json" in capsys.readouterr().err
        assert (tmp_path / ".prettierrc.json").is_file()


class TestMigratePrettierConfigApply:
    @pytest.fixture(autouse=True)
    def in_project(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".prettierrc.json").write_text("{}\n")

    def test_dry_run_prints_migrate_remove_then_format(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        with mock_ctx:
            MigratePrettierConfig(manages_content=False).apply(mock_ctx)

        err = strip_ansi(capsys.readouterr().err)
        # the .oxfmtrc.json goes first, since oxfmt refuses to run with both
        assert (
            err.index("oxfmt --migrate=prettier")
            < err.index("rm .oxfmtrc.json")
            < err.index("oxfmt --no-error-on-unmatched-pattern oxfmt.config.ts")
        )

    def test_installs_oxfmt_through_mise_when_it_is_missing(
        self, mock_ctx: Context, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        # setup-dev applies Migrations before its tools tier installs oxfmt
        monkeypatch.setattr(shipped_migrations.shutil, "which", lambda _name: None)
        monkeypatch.setattr(mise, "local_mise_tools", lambda _ctx: set())

        with mock_ctx:
            MigratePrettierConfig(manages_content=False).apply(mock_ctx)

        err = strip_ansi(capsys.readouterr().err)
        assert (
            err.index("mise install npm:oxfmt")
            < err.index("mise exec -- oxfmt --migrate=prettier")
            < err.index("mise exec -- oxfmt --no-error-on-unmatched-pattern oxfmt.config.ts")
        )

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
    def test_stops_with_a_hint_for_a_config_oxfmt_cannot_convert(
        self,
        mock_ctx: Context,
        tmp_path: Path,
        capsys: pytest.CaptureFixture,
        name: str,
        content: str,
    ) -> None:
        (tmp_path / ".prettierrc.json").unlink()
        (tmp_path / name).write_text(content)

        with mock_ctx, pytest.raises(typer.Exit):
            MigratePrettierConfig(manages_content=False).apply(mock_ctx)

        err = strip_ansi(capsys.readouterr().err)
        assert "convert it to .prettierrc.json" in err
        assert err.count("oxfmt --migrate=prettier") == 1  # the hint only, oxfmt never ran

    @pytest.mark.parametrize("content", ['{"printWidth": 120}\n', '﻿{"printWidth": 120}\n'])
    def test_converts_an_extensionless_json_prettierrc(
        self, mock_ctx: Context, tmp_path: Path, capsys: pytest.CaptureFixture, content: str
    ) -> None:
        # a BOM, as some Windows editors save it, is still JSON
        (tmp_path / ".prettierrc.json").unlink()
        (tmp_path / ".prettierrc").write_text(content, encoding="utf-8")

        with mock_ctx:
            MigratePrettierConfig(manages_content=False).apply(mock_ctx)

        assert "cannot read" not in strip_ansi(capsys.readouterr().err)

    def test_dry_run_prints_the_bom_removal_and_keeps_the_file(
        self, mock_ctx: Context, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        # oxfmt --migrate=prettier rejects a BOM in an extensionless .prettierrc
        (tmp_path / ".prettierrc.json").unlink()
        path = tmp_path / ".prettierrc"
        path.write_text('﻿{"printWidth": 120}\n', encoding="utf-8")

        with mock_ctx:
            MigratePrettierConfig(manages_content=False).apply(mock_ctx)

        err = strip_ansi(capsys.readouterr().err)
        assert err.index("Removing the BOM from .prettierrc") < err.index(
            "oxfmt --migrate=prettier"
        )
        assert path.read_text(encoding="utf-8").startswith("﻿")


class TestMigratePrettierConfigApplyForReal:
    @pytest.fixture(autouse=True)
    def in_project(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(shipped_migrations.shutil, "which", lambda name: f"/bin/{name}")

    def apply(self, tmp_path: Path, *, oxfmt_writes: str | None) -> None:
        # stands in for the oxfmt binary, which only the integration tests run
        def fake_oxfmt(cmd: str, **_kwargs: object) -> None:
            if cmd.endswith("--migrate=prettier") and oxfmt_writes is not None:
                (tmp_path / ".oxfmtrc.json").write_text(oxfmt_writes, encoding="utf-8")

        ctx = context(chdir=tmp_path)
        with ctx, patch.object(ctx, "run", side_effect=fake_oxfmt):
            MigratePrettierConfig(manages_content=False).apply(ctx)

    def test_strips_the_bom_then_writes_oxfmt_config_ts(self, tmp_path: Path) -> None:
        path = tmp_path / ".prettierrc"
        path.write_text('﻿{"printWidth": 120}\n', encoding="utf-8")

        self.apply(tmp_path, oxfmt_writes='{"printWidth": 120}\n')

        assert path.read_text(encoding="utf-8") == '{"printWidth": 120}\n'
        assert (tmp_path / "oxfmt.config.ts").read_text(encoding="utf-8") == (
            'export default {\n    "printWidth": 120\n}\n'
        )
        assert not (tmp_path / ".oxfmtrc.json").exists()

    def test_stops_when_oxfmt_writes_no_config(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        (tmp_path / ".prettierrc.json").write_text("{}\n")

        with pytest.raises(typer.Exit):
            self.apply(tmp_path, oxfmt_writes=None)

        assert "wrote no .oxfmtrc.json" in strip_ansi(capsys.readouterr().err)
        assert not (tmp_path / "oxfmt.config.ts").exists()


class TestLintReportsThem:
    @pytest.fixture(autouse=True)
    def prettier_config(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
        monkeypatch.chdir(tmp_path)
        path = tmp_path / ".prettierrc.json"
        path.write_text("{}\n")
        return path

    @pytest.mark.parametrize(
        ("space_cls", "key"),
        [
            (BaseSpace, "migrate-prettier-config"),
            (ManagedSpace, "remove-replaced-formatter-config"),
        ],
    )
    def test_lint_reports_the_pending_migration(
        self,
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
        space_cls: type[BaseSpace],
        key: str,
    ) -> None:
        with mock_ctx, pytest.raises(typer.Exit):
            space_cls().lint(no_tiers=True, include=["pending-migrations"])

        err = strip_ansi(capsys.readouterr().err)
        assert f"Migration {key} applies" in err
