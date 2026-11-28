import inspect
from datetime import date
from pathlib import Path

import typer

from bake import Context, console
from bakelib.managed_content import EXIT_DRIFT, EXIT_ERROR

from ._versioning import _VersioningSpace
from .migration import Migration

PRETTIER_CONFIG_FILES = (
    ".prettierrc",
    ".prettierrc.json",
    ".prettierrc.json5",
    ".prettierrc.yaml",
    ".prettierrc.yml",
    ".prettierrc.toml",
    *(
        f"{stem}.{ext}"
        for stem in (".prettierrc", "prettier.config")
        for ext in ("js", "mjs", "cjs", "ts", "mts", "cts")
    ),
)


def _prettier_config_files() -> list[Path]:
    return [Path(name) for name in PRETTIER_CONFIG_FILES if Path(name).is_file()]


class RemovePrettierConfig(Migration):
    expires = date(2027, 2, 25)
    description = "Remove the prettier config, replaced by the managed oxfmt.config.ts"

    def check(self, ctx: Context) -> bool:
        _ = ctx
        return bool(_prettier_config_files())

    def apply(self, ctx: Context) -> None:
        # a Python delete, not `rm`, so it works on Windows too
        for path in _prettier_config_files():
            console.cmd(f"rm {path}")
            if not ctx.dry_run:
                path.unlink()


def _raised_in_get_migrations(error: KeyError) -> bool:
    # a dead `del` fails in C, so its innermost Python frame is the override itself
    tb = error.__traceback__
    while tb is not None and tb.tb_next is not None:
        tb = tb.tb_next
    return tb is not None and tb.tb_frame.f_code.co_name == "_get_migrations"


def _defined_in_project(migration: Migration) -> bool:
    # upstream Spaces live in site-packages; an editable install or bakefile.py lives in the repo
    source = inspect.getsourcefile(type(migration))
    if source is None:
        return False
    path = Path(source).resolve()
    return path.is_relative_to(Path.cwd().resolve()) and "site-packages" not in path.parts


def _class_location(migration: Migration) -> str:
    cls = type(migration)
    source = Path(inspect.getsourcefile(cls) or "").resolve()
    if source.is_relative_to(Path.cwd().resolve()):
        source = source.relative_to(Path.cwd().resolve())
    return f"{cls.__qualname__} in {source.as_posix()}:{inspect.getsourcelines(cls)[1]}"


class _MigrationsSpace(_VersioningSpace):
    def _get_migrations(self) -> dict[str, Migration]:
        return {"remove-prettier-config": RemovePrettierConfig()}

    def collect_migrations(self) -> dict[str, Migration]:
        try:
            return self._get_migrations()
        except KeyError as e:
            if not _raised_in_get_migrations(e):
                raise
            key = e.args[0] if e.args else ""
            console.error(
                f"_get_migrations() removes Migration {key!r}, which no longer exists upstream, "
                "so delete that line",
                markup=False,
            )
            raise typer.Exit(EXIT_ERROR) from None

    def _pending_migrations(self) -> dict[str, Migration]:
        migrations = self.collect_migrations()
        return {key: m for key, m in migrations.items() if m.check(self.ctx)}

    def _fail_on_expired_migrations(self) -> None:
        today = date.today()
        expired = {
            key: migration
            for key, migration in self.collect_migrations().items()
            if migration.expires < today and _defined_in_project(migration)
        }
        if not expired:
            return
        for key, migration in expired.items():
            console.error(
                f"Migration {key} ({_class_location(migration)}) expired on "
                f"{migration.expires.isoformat()}: {migration.description}",
                markup=False,
            )
        console.error(
            "remove each expired Migration: its class and its key in _get_migrations()",
            markup=False,
        )
        raise typer.Exit(EXIT_DRIFT)

    def _fail_on_pending_migrations(self) -> None:
        pending = self._pending_migrations()
        if not pending:
            return
        for key, migration in pending.items():
            console.error(f"Migration {key} applies: {migration.description}", markup=False)
        console.error(
            "run `bake setup-dev` (or `bake update`) to apply pending Migrations", markup=False
        )
        raise typer.Exit(EXIT_DRIFT)

    def _apply_migrations(self) -> None:
        pending = self._pending_migrations()
        if not pending:
            return
        console.start("Applying migrations")
        for key, migration in pending.items():
            console.info(f"{key}: {migration.description}", markup=False)
            try:
                migration.apply(self.ctx)
            except Exception as e:
                console.error(f"Migration {key} failed: {e}", markup=False)
                raise typer.Exit(EXIT_ERROR) from e
