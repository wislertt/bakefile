from datetime import date
from pathlib import Path

from bake import Context
from bakelib.spaces.base import Migration
from bakelib.utils._mise import mise_file_listing, remove_mise_tool

MISE_RUSTUP = "aqua:rust-lang/rustup"


class RemoveMiseRustup(Migration):
    expires = date(2027, 3, 24)
    description = (
        f"Remove {MISE_RUSTUP} from the project's mise config, since mise's own rust tool "
        "installs the toolchain rust-toolchain.toml pins"
    )

    def check(self, ctx: Context) -> bool:
        return mise_file_listing(ctx, MISE_RUSTUP) is not None

    def apply(self, ctx: Context) -> None:
        edited: set[Path] = set()
        # mise names one file at a time; a dry run keeps naming the first
        while (config := mise_file_listing(ctx, MISE_RUSTUP)) and config not in edited:
            remove_mise_tool(ctx, MISE_RUSTUP, config)
            edited.add(config)
