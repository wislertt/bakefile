import codecs
import json
import shutil
from datetime import date
from pathlib import Path

import typer

from bake import Context, console
from bakelib.managed_content import EXIT_ERROR
from bakelib.utils._mise import add_missing_mise_tools, run_mise
from bakelib.utils.repo_root import find_git_root

from .migration import Migration

SCRIPT_EXTENSIONS = ("js", "mjs", "cjs", "ts", "mts", "cts")
UNCONVERTIBLE_EXTENSIONS = ("json5", "yaml", "yml", "toml")

PRETTIERRC = ".prettierrc"
PRETTIER_CONFIG_FILES = (
    PRETTIERRC,
    *(f"{PRETTIERRC}.{ext}" for ext in ("json", *UNCONVERTIBLE_EXTENSIONS)),
    *(f"{stem}.{ext}" for stem in (PRETTIERRC, "prettier.config") for ext in SCRIPT_EXTENSIONS),
)

OXFMT_CONFIG = "oxfmt.config.ts"
# oxfmt --migrate can write only this, so the Migration converts it to OXFMT_CONFIG
MIGRATED_OXFMTRC = ".oxfmtrc.json"
OXFMTRC_FILES = (MIGRATED_OXFMTRC, ".oxfmtrc.jsonc")
OXFMT_SCRIPT_CONFIGS = tuple(f"oxfmt.config.{ext}" for ext in SCRIPT_EXTENSIONS)
OXFMT_CONFIG_FILES = (*OXFMTRC_FILES, *OXFMT_SCRIPT_CONFIGS)


def _prettier_config_files() -> list[Path]:
    return [Path(name) for name in PRETTIER_CONFIG_FILES if Path(name).is_file()]


def _read(path: Path) -> str:
    # utf-8-sig: a config saved with a BOM still parses
    return path.read_text(encoding="utf-8-sig")


def _unconvertible(path: Path) -> bool:
    if path.suffix.removeprefix(".") in UNCONVERTIBLE_EXTENSIONS:
        return True
    if path.name != PRETTIERRC:
        return False
    # an extensionless .prettierrc may hold YAML, which oxfmt --migrate cannot read
    try:
        json.loads(_read(path))
    except ValueError:
        return True
    return False


def _strip_prettierrc_bom(ctx: Context) -> None:
    # oxfmt --migrate=prettier skips the BOM in .prettierrc.json but rejects one in .prettierrc
    path = Path(PRETTIERRC)
    if not path.is_file() or not path.read_bytes().startswith(codecs.BOM_UTF8):
        return
    console.info(
        f"Removing the BOM from {path}, which oxfmt --migrate=prettier rejects", markup=False
    )
    if not ctx.dry_run:
        path.write_bytes(path.read_bytes().removeprefix(codecs.BOM_UTF8))


def _oxfmt_configs_in(folder: Path) -> list[Path]:
    return [folder / name for name in OXFMT_CONFIG_FILES if (folder / name).is_file()]


def _parent_oxfmt_config() -> Path | None:
    # oxfmt reads the nearest config up the tree; one past the git root is not in the repo or CI
    folder = Path.cwd()
    git_root = find_git_root(folder)
    if git_root is None or git_root == folder:
        return None
    for parent in folder.parents:
        if configs := _oxfmt_configs_in(parent):
            return configs[0]
        if parent == git_root:
            break
    return None


def _remove(ctx: Context, path: Path) -> None:
    # a Python delete, not `rm`, so it works on Windows too
    console.cmd(f"rm {path}")
    if not ctx.dry_run:
        path.unlink()


class _FormatterConfigMigration(Migration):
    expires = date(2027, 2, 25)

    def __init__(
        self,
        *,
        manages_content: bool,
        managed_paths: frozenset[str] = frozenset(),
        detached_paths: frozenset[str] = frozenset(),
    ) -> None:
        self.manages_content = manages_content
        # the files bake manages in this folder; below the root, oxfmt.config.ts is the root's
        self.managed_paths = managed_paths if manages_content else frozenset()
        # a detached file is the repo's own: it covers nothing for bake and is never removed
        self.detached_paths = detached_paths if manages_content else frozenset()

    def _manages_oxfmt_config_here(self) -> bool:
        return OXFMT_CONFIG in self.managed_paths


class RemoveReplacedFormatterConfig(_FormatterConfigMigration):
    description = (
        f"Remove formatter configs replaced by the managed {OXFMT_CONFIG} "
        "or shadowing the repo root's oxfmt config"
    )

    def _covering_config_note(self) -> str | None:
        if self._manages_oxfmt_config_here():
            return (
                f"the managed {OXFMT_CONFIG}; "
                "port any setting you keep to its 'repo' editable block"
            )
        if (parent := _parent_oxfmt_config()) is not None:
            return (
                f"{parent}, which oxfmt reads for this folder too; port any setting you keep "
                "to its overrides for this folder"
            )
        # nothing would cover this folder, so migrate-prettier-config converts it instead
        return None

    def _configs_to_remove(self) -> list[Path]:
        local_configs = [
            Path(path.name)
            for path in _oxfmt_configs_in(Path.cwd())
            if path.name not in self.managed_paths | self.detached_paths
        ]
        return [*_prettier_config_files(), *local_configs]

    def check(self, ctx: Context) -> bool:
        _ = ctx
        # with managed content off the repo owns its formatter configs
        if not self.manages_content or not self._configs_to_remove():
            return False
        return self._covering_config_note() is not None

    def apply(self, ctx: Context) -> None:
        replacement = self._covering_config_note()
        if replacement is None:
            # the cover check passed, but the covering config went away since
            return
        paths = self._configs_to_remove()
        for path in paths:
            console.warning(f"{path} replaced by {replacement}:\n{_read(path)}", markup=False)
        for path in paths:
            _remove(ctx, path)


class MigratePrettierConfig(_FormatterConfigMigration):
    description = f"Convert the prettier config to {OXFMT_CONFIG}, since oxfmt does not read it"

    def check(self, ctx: Context) -> bool:
        _ = ctx
        if not _prettier_config_files() or _oxfmt_configs_in(Path.cwd()):
            return False
        # covered already: remove-replaced-formatter-config handles it with managed content on
        return not self._manages_oxfmt_config_here() and _parent_oxfmt_config() is None

    def apply(self, ctx: Context) -> None:
        for path in _prettier_config_files():
            if _unconvertible(path):
                console.error(
                    f"oxfmt --migrate=prettier cannot read {path}: convert it to "
                    ".prettierrc.json, then run "
                    "`bake setup-dev --no-tiers --include apply-migrations`",
                    markup=False,
                )
                raise typer.Exit(EXIT_ERROR)
        _strip_prettierrc_bom(ctx)
        oxfmt = "oxfmt"
        if shutil.which("oxfmt") is None:
            # migrations run before setup-dev's tools tier, so oxfmt may not be installed yet
            add_missing_mise_tools(ctx, {"npm:oxfmt"})
            run_mise(ctx, "install npm:oxfmt")
            oxfmt = "mise exec -- oxfmt"
        ctx.run(f"{oxfmt} --migrate=prettier")
        migrated = Path(MIGRATED_OXFMTRC)
        if not ctx.dry_run:
            if not migrated.is_file():
                console.error(
                    f"oxfmt --migrate=prettier wrote no {MIGRATED_OXFMTRC}; see its output above",
                    markup=False,
                )
                raise typer.Exit(EXIT_ERROR)
            settings = json.loads(_read(migrated))
            Path(OXFMT_CONFIG).write_text(
                f"export default {json.dumps(settings, indent=4)}\n", encoding="utf-8"
            )
        # first, since oxfmt refuses to run with both
        _remove(ctx, migrated)
        # formatted with the settings it holds, which unquotes the keys; an ignore rule may skip it
        ctx.run(f"{oxfmt} --no-error-on-unmatched-pattern {OXFMT_CONFIG}")
