import subprocess
from typing import ClassVar, Literal, get_args

from bakelib.spaces.lib.publisher import Publisher

TARGET_PACKAGE = "target/package"
CratesRegistry = Literal["crates"]


class CratesPublisher(Publisher):
    """Publisher for crates.io."""

    valid_registries: tuple[str, ...] = get_args(CratesRegistry)
    # cargo packs from source at upload time, so the version files must hold the version
    needs_version: ClassVar[bool] = True
    deploy_version_help: ClassVar[str] = "Version to upload the crate at (zerv flow when not given)"

    def _upload_command(self, *, token: bool, check: bool) -> str:
        _ = token
        return "cargo publish --allow-dirty --dry-run" if check else "cargo publish --allow-dirty"

    def _token_env(self, token: str) -> dict[str, str]:
        return {"CARGO_REGISTRY_TOKEN": token}

    def _is_already_exists_error(self, result: subprocess.CompletedProcess[str]) -> bool:
        # Whitespace-collapsed stderr keeps the match stable against line wrapping
        stderr = " ".join(result.stderr.split())
        already_exists_msg = "already exists on crates.io"
        return result.returncode != 0 and already_exists_msg in stderr

    def _is_auth_failure(self, result: subprocess.CompletedProcess[str]) -> bool:
        auth_error_messages = ["status 403 Forbidden", "status 401 Unauthorized"]
        return result.returncode != 0 and any(msg in result.stderr for msg in auth_error_messages)
