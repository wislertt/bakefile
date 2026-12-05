from datetime import date
from pathlib import Path

from bake import Context, console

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

    def __init__(self, *, manages_content: bool) -> None:
        self.manages_content = manages_content

    def check(self, ctx: Context) -> bool:
        _ = ctx
        # with managed content off no oxfmt.config.ts replaces it, so the config stays
        return self.manages_content and bool(_prettier_config_files())

    def apply(self, ctx: Context) -> None:
        # a Python delete, not `rm`, so it works on Windows too
        for path in _prettier_config_files():
            console.cmd(f"rm {path}")
            if not ctx.dry_run:
                path.unlink()
