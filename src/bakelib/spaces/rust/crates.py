import shutil
import subprocess
import tarfile
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, Literal, get_args

import typer

from bakelib.spaces.base.steps import DIST_DOWNLOAD_DIRS
from bakelib.spaces.lib.publisher import Publisher
from bakelib.utils.dry_run import remove_tree

if TYPE_CHECKING:
    from bake.cli.common.context import Context

CRATE_DIR = f"{DIST_DOWNLOAD_DIRS['merged']}/crate"
CRATE_TOML = f"{CRATE_DIR}/Cargo.toml"
# cargo writes these two into every crate, and refuses to pack a folder that holds them
CARGO_OWN_FILES = (".cargo_vcs_info.json", "Cargo.toml.orig")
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
        return f"cargo publish --no-verify --locked --allow-dirty --manifest-path {CRATE_TOML}"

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
    with tarfile.open(crate) as archive:
        _reject_dotfiles(archive.getnames())
        archive.extractall(packages, filter="data")
    left_out = shutil.ignore_patterns(*CARGO_OWN_FILES)
    shutil.copytree(packages / crate.stem, CRATE_DIR, ignore=left_out)
    # else cargo takes the folder for a member the repo's workspace does not list
    with Path(CRATE_TOML).open("a", encoding="utf-8") as staged:
        staged.write("\n[workspace]\n")


# upload-artifact drops hidden files, so the upload would lose them with no error
def _reject_dotfiles(names: list[str]) -> None:
    from bake import console

    files = (name.partition("/")[2] for name in names)
    dotfiles = sorted(
        file
        for file in files
        if file not in CARGO_OWN_FILES and any(part.startswith(".") for part in file.split("/"))
    )
    if dotfiles:
        console.error(
            f"The crate holds dotfiles, which the upload would lose: {', '.join(dotfiles)}. Add "
            "them to `exclude` in Cargo.toml, and rename one the crate needs.",
            markup=False,
        )
        raise typer.Exit(1)


def verify_crate(ctx: "Context", target_dir: Path) -> None:
    ctx.run(
        f"cargo package --locked --allow-dirty --manifest-path {CRATE_TOML} "
        f"--target-dir {target_dir.as_posix()}"
    )
