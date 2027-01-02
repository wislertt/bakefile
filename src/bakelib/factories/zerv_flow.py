from collections.abc import Collection
from pathlib import PurePosixPath

from bakelib.spaces.github_actions import ZervFlowGitHubActionsSpace
from bakelib.spaces.github_actions.zerv_flow import SEMANTIC_PULL_REQUEST

from .core import FactoryPart
from .steering import CHECKS_HOOK

CHECKS_SECTION = "checks"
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

    def _get_pull_request_checks(self, managed_paths: Collection[str]) -> list[str]:
        ci = self._declared_zerv_flow_jobs("ci")
        checks = [job for job, section in ci.items() if section == CHECKS_SECTION]
        if SEMANTIC_PULL_REQUEST in managed_paths:
            checks.append(PurePosixPath(SEMANTIC_PULL_REQUEST).stem)
        return [*super()._get_pull_request_checks(managed_paths), *checks]
