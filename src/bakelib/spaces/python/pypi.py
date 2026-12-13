import subprocess
from typing import TYPE_CHECKING, ClassVar, Literal, get_args

from bakelib.spaces.lib.publisher import Publisher

if TYPE_CHECKING:
    import zerv

DIST = "dist"
PyPIRegistry = Literal["test-pypi", "pypi"]


class PyPIPublisher(Publisher):
    """Publisher for PyPI (Python Package Index)."""

    valid_registries: tuple[str, ...] = get_args(PyPIRegistry)
    version_format: ClassVar["zerv.OutputFormat"] = "pep440"
    deploy_version_help: ClassVar[str] = (
        f"Version every file in {DIST}/ must have (not checked when not given)"
    )

    def _upload_command(self, *, token: bool, check: bool) -> str:
        if check:
            mode = "--dry-run "
        elif token:
            mode = ""
        else:
            mode = "--trusted-publishing always "
        index = f"--index {self.registry}" if self.registry == "test-pypi" else ""
        return f"uv publish {mode}{index}".strip()

    def _token_env(self, token: str) -> dict[str, str]:
        return {"UV_PUBLISH_TOKEN": token}

    def _is_already_exists_error(self, result: subprocess.CompletedProcess[str]) -> bool:
        # Collapse whitespace before matching: uv wraps its error output at
        # terminal width, which can split a message across lines
        # (live: "400 File\n       already exists (...)").
        stderr = " ".join(result.stderr.split())

        # Success case (returncode == 0)
        if result.returncode == 0 and "already exists, skipping" in stderr:
            return True

        # Error cases (returncode != 0)
        error_messages = [
            "Local file and index file do not match",
            "File already exists",
        ]
        return result.returncode != 0 and any(msg in stderr for msg in error_messages)

    def _is_auth_failure(self, result: subprocess.CompletedProcess[str]) -> bool:
        auth_error_message = "403 Invalid or non-existent authentication information"
        return result.returncode != 0 and auth_error_message in result.stderr
