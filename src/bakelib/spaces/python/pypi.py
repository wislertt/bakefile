import subprocess
from typing import TYPE_CHECKING, ClassVar, Literal, get_args

from bakelib.spaces.base.steps import DIST_DOWNLOAD_DIRS
from bakelib.spaces.lib.publisher import Publisher

if TYPE_CHECKING:
    import zerv

DIST = DIST_DOWNLOAD_DIRS["merged"]
PyPIRegistry = Literal["test-pypi", "pypi"]
INDEX_URLS = {
    "test-pypi": ("https://test.pypi.org/legacy/", "https://test.pypi.org/simple/"),
    "pypi": ("https://upload.pypi.org/legacy/", "https://pypi.org/simple/"),
}


class PyPIPublisher(Publisher):
    """Publisher for PyPI (Python Package Index)."""

    valid_registries: tuple[str, ...] = get_args(PyPIRegistry)
    version_format: ClassVar["zerv.OutputFormat"] = "pep440"

    @property
    def publish_command(self) -> str:
        publish_url, check_url = INDEX_URLS[self.registry]
        return f"uv publish --publish-url {publish_url} --check-url {check_url}"

    def _upload_command(self, *, token: bool, check: bool) -> str:
        # with no token, uv tries trusted publishing by itself in GitHub Actions
        _ = token
        return f"{self.publish_command} --dry-run" if check else self.publish_command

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
