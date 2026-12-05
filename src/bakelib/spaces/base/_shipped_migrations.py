import json
import shutil
from datetime import date
from pathlib import Path

import typer

from bake import Context, console
from bakelib.managed_content import EXIT_ERROR
from bakelib.utils._mise import add_missing_mise_tools

from .migration import Migration

SCRIPT_EXTENSIONS = ("js", "mjs", "cjs", "ts", "mts", "cts")
UNCONVERTIBLE_EXTENSIONS = ("json5", "yaml", "yml", "toml")

PRETTIERRC = ".prettierrc"
PRETTIER_CONFIG_FILES = (
    PRETTIERRC,
    *(f"{PRETTIERRC}.{ext}" for ext in ("json", *UNCONVERTIBLE_EXTENSIONS)),
    *(f"{stem}.{ext}" for stem in (PRETTIERRC, "prettier.config") for ext in SCRIPT_EXTENSIONS),
)

OXFMTRC_FILES = (".oxfmtrc.json", ".oxfmtrc.jsonc")
OXFMT_CONFIG_FILES = (*OXFMTRC_FILES, *(f"oxfmt.config.{ext}" for ext in SCRIPT_EXTENSIONS))


def _prettier_config_files() -> list[Path]:
    return [Path(name) for name in PRETTIER_CONFIG_FILES if Path(name).is_file()]


def _unconvertible(path: Path) -> bool:
    if path.suffix.removeprefix(".") in UNCONVERTIBLE_EXTENSIONS:
        return True
    if path.name != PRETTIERRC:
        return False
    # an extensionless .prettierrc may hold YAML, which oxfmt --migrate cannot read
    try:
        json.loads(path.read_text())
    except ValueError:
        return True
    return False


def _oxfmtrc_files() -> list[Path]:
    return [Path(name) for name in OXFMTRC_FILES if Path(name).is_file()]


class _FormatterConfigMigration(Migration):
    expires = date(2027, 2, 25)

    def __init__(self, *, manages_content: bool) -> None:
        self.manages_content = manages_content


class RemoveReplacedFormatterConfig(_FormatterConfigMigration):
    description = (
        "Remove the prettier config and .oxfmtrc.json, replaced by the managed oxfmt.config.ts"
    )

    def check(self, ctx: Context) -> bool:
        _ = ctx
        # with managed content off no oxfmt.config.ts replaces them, so the configs stay
        return self.manages_content and bool(_prettier_config_files() + _oxfmtrc_files())

    def apply(self, ctx: Context) -> None:
        paths = [*_prettier_config_files(), *_oxfmtrc_files()]
        for path in paths:
            console.warning(
                f"{path} replaced by the managed oxfmt.config.ts; port any setting you keep "
                f"to its 'repo' editable block:\n{path.read_text()}"
            )
        # a Python delete, not `rm`, so it works on Windows too
        for path in paths:
            console.cmd(f"rm {path}")
            if not ctx.dry_run:
                path.unlink()


class MigratePrettierConfig(_FormatterConfigMigration):
    description = "Convert the prettier config to .oxfmtrc.json, since oxfmt does not read it"

    def check(self, ctx: Context) -> bool:
        _ = ctx
        # with managed content on, remove-replaced-formatter-config deletes it instead
        has_oxfmt_config = any(Path(name).is_file() for name in OXFMT_CONFIG_FILES)
        return not self.manages_content and not has_oxfmt_config and bool(_prettier_config_files())

    def apply(self, ctx: Context) -> None:
        for path in _prettier_config_files():
            if _unconvertible(path):
                console.error(
                    f"oxfmt --migrate=prettier cannot read {path}: convert it to "
                    ".prettierrc.json, then run `bake setup-dev --include apply-migrations`",
                    markup=False,
                )
                raise typer.Exit(EXIT_ERROR)
        if shutil.which("oxfmt") is not None:
            ctx.run("oxfmt --migrate=prettier")
            return
        # migrations run before setup-dev's tools tier, so oxfmt may not be installed yet
        add_missing_mise_tools(ctx, {"npm:oxfmt"})
        ctx.run("mise install npm:oxfmt")
        ctx.run("mise exec -- oxfmt --migrate=prettier")
