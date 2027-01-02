from bakelib.managed_content import ManagedFile
from bakelib.spaces.github_actions import ZervFlowGitHubActionsSpace

from .core import FactoryPart
from .steering import CONTRIBUTING_MD

CHECKS_SECTION = "checks"
CHECKS_HOOK = "{% hook pull_request_checks %}"
SEMANTIC_PULL_REQUEST = "semantic-pull-request"
ZERV_VERSIONING_JOB = "zerv-versioning"
TAG_PRE_RELEASE_JOB = "tag-pre-release"
SEMANTIC_RELEASE_JOB = "semantic-release"


class ZervFlowFactory(ZervFlowGitHubActionsSpace, FactoryPart):
    def _get_contributing_workflow(self) -> str | None:
        branch = self.release_branch
        ci = self._declared_zerv_flow_jobs("ci")
        cd = self._declared_zerv_flow_jobs("cd")
        lines = [f"- Releases are cut from the `{branch}` branch.", CHECKS_HOOK]
        if ZERV_VERSIONING_JOB in ci:
            lines.append("- CI gives each pull request a version with zerv.")
        if TAG_PRE_RELEASE_JOB in ci:
            lines.append(
                "- On a pull request from a fork, CI skips the generated jobs that deploy or "
                f"write, such as `{TAG_PRE_RELEASE_JOB}`. A skipped job there is not a failure."
            )
        if SEMANTIC_RELEASE_JOB in cd:
            lines.append(
                f"- A push to `{branch}` runs CD: semantic-release cuts the next `vX.Y.Z` tag "
                "and a GitHub release when one is due."
            )
        return "\n".join(lines)

    def _assembled_managed_files(self) -> dict[str, ManagedFile]:
        # only the assembled files show whether the bakebook dropped the title check's workflow
        files = super()._assembled_managed_files()
        contributing = files.get(CONTRIBUTING_MD)
        if contributing is None or contributing.detached:
            return files
        # a bakebook's own workflow text has no hook
        if CHECKS_HOOK not in contributing.read_template():
            return files
        ci = self._declared_zerv_flow_jobs("ci")
        checks = [job for job, section in ci.items() if section == CHECKS_SECTION]
        if f".github/workflows/{SEMANTIC_PULL_REQUEST}.yml" in files:
            checks.append(SEMANTIC_PULL_REQUEST)
        if not checks:
            return files
        names = ", ".join(f"`{check}`" for check in checks)
        line = f"- CI runs these checks on a pull request: {names}.\n"
        return {**files, CONTRIBUTING_MD: contributing.insert("pull_request_checks", line)}
