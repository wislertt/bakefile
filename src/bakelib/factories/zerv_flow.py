from bakelib.spaces.github_actions import ZervFlowGitHubActionsSpace

from .core import _FactoryPart

CHECKS_SECTION = "checks"
ZERV_VERSIONING_JOB = "zerv-versioning"
SEMANTIC_RELEASE_JOB = "semantic-release"


class ZervFlowFactory(ZervFlowGitHubActionsSpace, _FactoryPart):
    def _get_contributing_workflow(self) -> str | None:
        branch = self.release_branch
        ci = self._declared_zerv_flow_jobs("ci")
        cd = self._declared_zerv_flow_jobs("cd")
        checks = ", ".join(f"`{job}`" for job, section in ci.items() if section == CHECKS_SECTION)
        lines = [f"- Releases are cut from the `{branch}` branch."]
        if checks:
            lines.append(f"- CI runs these checks on a pull request: {checks}.")
        if ZERV_VERSIONING_JOB in ci:
            lines.append("- CI gives each pull request a version with zerv.")
        if SEMANTIC_RELEASE_JOB in cd:
            lines.append(
                f"- A push to `{branch}` runs CD: semantic-release cuts the next `vX.Y.Z` tag "
                "and a GitHub release when one is due."
            )
        return "\n".join(lines)
