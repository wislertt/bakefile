from typing import ClassVar

from bakelib.managed_content import ManagedFile
from bakelib.utils import Fetch
from bakelib.utils.data_branch import BRANCH_SETTING

from ._job_text import as_lines
from .space import GitHubActionsSpace


class SecurityGitHubActionsSpace(GitHubActionsSpace):
    files_only: ClassVar[bool] = True
    repo_root_only: ClassVar[bool] = True

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {
            **super()._get_managed_files(),
            ".github/workflows/security.yml": ManagedFile(__package__, "security.yml"),
        }

    def _get_managed_values(self, fetch: Fetch) -> dict[str, str]:
        filter_lines = ""
        # a local deploy pushes the storage branch with the user's credentials, which starts push
        if self._records_deploy_events():
            branch = getattr(self, BRANCH_SETTING)
            filter_lines = as_lines(["branches-ignore:", f"    - {branch}"])
        return {**super()._get_managed_values(fetch), "security_push_filter": filter_lines}
