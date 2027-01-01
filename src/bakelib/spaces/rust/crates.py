import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, Literal, get_args

from bakelib.spaces.base.steps import DIST_DOWNLOAD_DIRS
from bakelib.spaces.lib.publisher import Publisher
from bakelib.utils.dry_run import remove_tree

if TYPE_CHECKING:
    from bake.cli.common.context import Context

CRATE_DIR = f"{DIST_DOWNLOAD_DIRS['merged']}/crate"
# one file, since upload-artifact drops dotfiles and file modes
CRATE_TAR = f"{CRATE_DIR}/crate.tar.gz"
UNPACK_CRATE = f"""\
set -e
# a dependency that ran in build may have made this crate, and cargo uploads any file it points at
if tar -tvzf {CRATE_TAR} | grep -iE '^[^d-]|[/ ]\\.git(/|$)|//' >&2; then
    echo "error: a crate may hold no link, no .git and no // in a name" >&2
    exit 1
fi
unpacked=$(mktemp -d)
trap 'rm -rf "$unpacked"' EXIT
# no --strip-components: GNU tar would turn `demo//etc/x` into the absolute path /etc/x
tar -xzf {CRATE_TAR} -C "$unpacked"
crate="$unpacked/$(ls -A "$unpacked")"
if [ ! -d "$crate" ]; then
    echo "error: a crate must hold one top folder and nothing beside it" >&2
    exit 1
fi
manifest=$(cargo metadata --no-deps --format-version 1 --manifest-path "$crate/Cargo.toml")
if printf '%s' "$manifest" |
    grep -oE '"(readme|license_file)":"(/|([^"\\\\]|\\\\.)*\\.\\.)' >&2; then
    echo "error: readme and license-file must name a file inside the crate" >&2
    exit 1
fi
# cargo writes these two into every crate, and refuses to pack a folder that holds them
rm -f "$crate/.cargo_vcs_info.json" "$crate/Cargo.toml.orig"
# cargo leaves out the dotfiles of a folder git does not track
git init -q "$crate"
git -C "$crate" add -Af"""
ALREADY_EXISTS = "already exists on crates.io"
CratesRegistry = Literal["crates"]


class CratesPublisher(Publisher):
    """Publisher for crates.io."""

    valid_registries: tuple[str, ...] = get_args(CratesRegistry)
    # the version files hold the version while pre-deploy packs the crate
    needs_version: ClassVar[bool] = True
    already_exists_message: ClassVar[str | None] = ALREADY_EXISTS

    # cargo and rustup read config from the folder they run in, so it never runs in the crate's
    @property
    def publish_command(self) -> str:
        return (
            f"{UNPACK_CRATE}\n"
            'cargo publish --no-verify --locked --allow-dirty --manifest-path "$crate/Cargo.toml"'
        )

    def _upload_command(self, *, check: bool) -> str:
        return f"{self.publish_command} --dry-run" if check else self.publish_command

    def _token_env(self, token: str) -> dict[str, str]:
        return {"CARGO_REGISTRY_TOKEN": token}

    def _is_already_exists_error(self, result: subprocess.CompletedProcess[str]) -> bool:
        # Whitespace-collapsed stderr keeps the match stable against line wrapping
        stderr = " ".join(result.stderr.split())
        return result.returncode != 0 and ALREADY_EXISTS in stderr

    def _is_auth_failure(self, result: subprocess.CompletedProcess[str]) -> bool:
        auth_error_messages = ["status 403 Forbidden", "status 401 Unauthorized"]
        return result.returncode != 0 and any(msg in result.stderr for msg in auth_error_messages)


def stage_crate(ctx: "Context", cargo_toml: Path, target_dir: Path) -> None:
    packages = target_dir / "package"
    remove_tree(packages, dry_run=ctx.dry_run)
    remove_tree(CRATE_DIR, dry_run=ctx.dry_run)
    ctx.run(
        f"cargo package --no-verify --allow-dirty --manifest-path {cargo_toml.as_posix()} "
        f"--target-dir {target_dir.as_posix()}"
    )
    if ctx.dry_run:
        return
    (crate,) = packages.glob("*.crate")
    Path(CRATE_DIR).mkdir(parents=True)
    shutil.copy2(crate, CRATE_TAR)


def verify_crate(ctx: "Context", target_dir: Path) -> None:
    ctx.run(
        f"{UNPACK_CRATE}\n"
        'cargo package --locked --allow-dirty --manifest-path "$crate/Cargo.toml" '
        f"--target-dir {target_dir.as_posix()}"
    )
