from collections.abc import Mapping
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import ClassVar

from bakelib.managed_content import (
    ManagedContent,
    ManagedContentError,
    ManagedFile,
    exit_on_error,
)
from bakelib.spaces.base import BaseSpace, CiStep, TokenPermission
from bakelib.spaces.base.steps import COVERAGE_DOWNLOADS
from bakelib.utils import Fetch

from ._ci_tests import check_ci_tests_are_written

CODECOV_YML = ".codecov.yml"
CODECOV_COUNT = "codecov_after_n_builds"
# every path where Codecov looks for its one config
CONFIG_PATHS = tuple(
    f"{folder}{dot}codecov.{suffix}"
    for folder in ("", ".github/", "dev/")
    for dot in ("", ".")
    for suffix in ("yml", "yaml")
)
KEEP_SETTINGS = (
    f"copy its settings, delete it and sync again, then put them in the editable block 'repo' of "
    f"{CODECOV_YML}"
)
UPLOAD = f"""\
- name: upload-coverage-reports-to-codecov
  if: ${{{{ inputs.upload_coverage }}}}
  uses: codecov/codecov-action@84b928902c8a96b3233d9019a0c1384c2a593d32 # v7.2.0
  with:
      directory: {COVERAGE_DOWNLOADS}
      fail_ci_if_error: true
      plugins: noop
      use_oidc: true
      # the default, latest, would run any new release beside the token
      version: {{% editable report_codecov_version %}}v11.4.0{{% endeditable %}}
      verbose: true
"""
UPLOAD_INPUT = """\
type: boolean
default: true
description: "Whether to upload coverage reports"
"""


class CodecovSpace(BaseSpace):
    files_only: ClassVar[bool] = True
    repo_root_only: ClassVar[bool] = True

    def _check_bakebook(self) -> None:
        super()._check_bakebook()
        check_ci_tests_are_written(self, CodecovSpace)

    def _get_ci_steps(self) -> dict[str, CiStep]:
        id_token = TokenPermission("write", "upload coverage to Codecov by OIDC")
        return {
            **super()._get_ci_steps(),
            "upload-coverage-reports-to-codecov": CiStep(
                "after_test",
                UPLOAD,
                frozenset({"report"}),
                permissions={"id-token": id_token},
            ),
        }

    def _get_ci_test_inputs(self) -> dict[str, str]:
        return {**super()._get_ci_test_inputs(), "upload_coverage": UPLOAD_INPUT}

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        files = super()._get_managed_files()
        if CODECOV_YML in files:
            raise ManagedContentError(
                f"CodecovSpace: writes {CODECOV_YML!r}, which a Space already manages; to keep "
                f"that Space's file, put the Space first in the bakebook's bases"
            )
        config = ManagedFile(__package__, "codecov.yml", hand_file_hint=KEEP_SETTINGS)
        return {**files, CODECOV_YML: config}

    def _managed_content(self, fetch: Fetch) -> ManagedContent:
        content = super()._managed_content(fetch)
        with exit_on_error():
            if not self._get_ci_report_files():
                raise ManagedContentError(
                    "CodecovSpace: no Space names a coverage file, so there is nothing to upload; "
                    "return each one from `_get_ci_report_files()`"
                )
            values = {**content.values, **self._upload_count(content)}
        checks = {**content.checks, CODECOV_YML: partial(_check_one_config, content.root)}
        return replace(content, values=values, checks=checks)

    def _upload_count(self, content: ManagedContent) -> dict[str, str]:
        config = content.managed_files.get(CODECOV_YML)
        if config is None or config.detached:
            return {}
        # a Space ahead of this one in the bases may manage a file of its own, with no count
        if CODECOV_COUNT not in config.read_template():
            return {}
        uploads = self._get_ci_uploads_waited(content)
        if uploads is None:
            raise ManagedContentError(
                f"{CODECOV_YML} counts the coverage uploads of the test workflow, and no Space "
                f"here knows their number; return it from `_get_ci_uploads_waited()`, or call "
                f"`.detach()` on the entry {CODECOV_YML!r} in `_get_managed_files()`"
            )
        return {CODECOV_COUNT: str(uploads)}


def _check_one_config(root: Path, _blocks: Mapping[str, str], _text: str) -> None:
    for path in CONFIG_PATHS:
        if path != CODECOV_YML and (root / path).is_file():
            raise ManagedContentError(
                f"Codecov reads one config, and the repo has its own Codecov config {path}; "
                f"{KEEP_SETTINGS}"
            )
