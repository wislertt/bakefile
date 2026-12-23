from datetime import date

from bake import Context
from bakelib.spaces.base import Migration
from bakelib.utils._mise import local_mise_tools, run_mise

MISE_RUSTUP = "aqua:rust-lang/rustup"


class RemoveMiseRustup(Migration):
    expires = date(2027, 3, 24)
    description = (
        f"Remove {MISE_RUSTUP} from the project's mise config, since mise's own rust tool "
        "installs the toolchain rust-toolchain.toml pins"
    )

    def check(self, ctx: Context) -> bool:
        return MISE_RUSTUP in local_mise_tools(ctx)

    def apply(self, ctx: Context) -> None:
        run_mise(ctx, f"unuse {MISE_RUSTUP}")
