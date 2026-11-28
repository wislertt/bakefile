from bakelib.managed_content import ManagedContentError, ManagedFile

from .flow_jobs import FLOW_JOBS
from .space import GitHubActionsSpace

CI = ".github/workflows/ci.yml"
CD = ".github/workflows/cd.yml"


class ZervFlowGitHubActionsSpace(GitHubActionsSpace):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        files = {
            **super()._get_managed_files(),
            ".releaserc.mjs": ManagedFile(__package__, "releaserc.mjs"),
            ".github/workflows/semantic-pull-request.yml": ManagedFile(
                __package__, "semantic-pull-request.yml"
            ),
            CI: ManagedFile(__package__, "ci.yml"),
            CD: ManagedFile(__package__, "cd.yml"),
        }
        wanted = self._get_github_actions_jobs()
        if unknown := sorted(wanted - FLOW_JOBS.keys()):
            raise ManagedContentError(
                f"the zerv flow has no flow job {', '.join(map(repr, unknown))}; "
                f"it knows {', '.join(map(repr, FLOW_JOBS))}"
            )
        for name, job in FLOW_JOBS.items():
            if name not in wanted:
                continue
            if job.ci:
                files[CI] = files[CI].insert("space_jobs", job.ci)
            if job.cd:
                files[CD] = files[CD].insert("space_jobs", job.cd)
            for path, template in job.workflows.items():
                files[path] = ManagedFile(__package__, template)
        return files
