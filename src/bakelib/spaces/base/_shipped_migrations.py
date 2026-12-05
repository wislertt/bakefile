import json
from datetime import date
from pathlib import Path

import typer

from bake import Context, console
from bakelib.managed_content import EXIT_ERROR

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

OXFMTRC_FILES = (".oxfmtrc.json", ".oxfmtrc.jsonc")
OXFMT_CONFIG_FILES = (
    *OXFMTRC_FILES,
    *(f"oxfmt.config.{ext}" for ext in ("js", "mjs", "cjs", "ts", "mts", "cts")),
)


def _prettier_config_files() -> list[Path]:
    return [Path(name) for name in PRETTIER_CONFIG_FILES if Path(name).is_file()]


def _unconvertible(path: Path) -> bool:
    if path.suffix in (".json5", ".yaml", ".yml", ".toml"):
        return True
    if path.name != ".prettierrc":
        return False
    # an extensionless .prettierrc may hold YAML, which oxfmt --migrate cannot read
    try:
        json.loads(path.read_text())
    except ValueError:
        return True
    return False


def _oxfmtrc_files() -> list[Path]:
    return [Path(name) for name in OXFMTRC_FILES if Path(name).is_file()]


class RemoveReplacedFormatterConfig(Migration):
    expires = date(2027, 2, 25)
    description = (
        "Remove the prettier config and .oxfmtrc.json, replaced by the managed oxfmt.config.ts"
    )

    def __init__(self, *, manages_content: bool) -> None:
        self.manages_content = manages_content

    def check(self, ctx: Context) -> bool:
        _ = ctx
        # with managed content off no oxfmt.config.ts replaces them, so the configs stay
        return self.manages_content and bool(_prettier_config_files() + _oxfmtrc_files())

    def apply(self, ctx: Context) -> None:
        for path in [*_prettier_config_files(), *_oxfmtrc_files()]:
            console.warning(
                f"{path} replaced by the managed oxfmt.config.ts; port any setting you keep "
                f"to its 'repo' editable block:\n{path.read_text()}"
            )
        # a Python delete, not `rm`, so it works on Windows too
        for path in [*_prettier_config_files(), *_oxfmtrc_files()]:
            console.cmd(f"rm {path}")
            if not ctx.dry_run:
                path.unlink()


class MigratePrettierConfig(Migration):
    expires = date(2027, 2, 25)
    description = "Convert the prettier config to .oxfmtrc.json, since oxfmt does not read it"

    def __init__(self, *, manages_content: bool) -> None:
        self.manages_content = manages_content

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
        ctx.run("oxfmt --migrate=prettier")
