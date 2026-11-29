from bakelib.managed_content import ManagedFile

from .space import GitHubActionsSpace


class ZervFlowGitHubActionsSpace(GitHubActionsSpace):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {
            **super()._get_managed_files(),
            ".releaserc.mjs": ManagedFile(__package__, "releaserc.mjs"),
            ".github/workflows/semantic-pull-request.yml": ManagedFile(
                __package__, "semantic-pull-request.yml"
            ),
            ".github/workflows/ci.yml": ManagedFile(__package__, "ci.yml"),
            ".github/workflows/cd.yml": ManagedFile(__package__, "cd.yml"),
        }
