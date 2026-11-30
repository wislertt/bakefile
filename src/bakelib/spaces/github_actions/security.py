from bakelib.managed_content import ManagedFile

from .space import GitHubActionsSpace


class SecurityGitHubActionsSpace(GitHubActionsSpace):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {
            **super()._get_managed_files(),
            ".github/workflows/security.yml": ManagedFile(__package__, "security.yml"),
        }
