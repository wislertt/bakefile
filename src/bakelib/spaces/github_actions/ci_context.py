import json
import os
from pathlib import Path

from bakelib.spaces.base.ci_context import CiContext, CiRun
from bakelib.utils.data_branch import CommitIdentity

GITHUB_ACTIONS_BOT = CommitIdentity(
    "github-actions[bot]", "41898282+github-actions[bot]@users.noreply.github.com"
)
GITHUB_FIELDS = {
    "repo": "REPOSITORY",
    "ref": "REF",
    "event_name": "EVENT_NAME",
    "run_id": "RUN_ID",
    "run_attempt": "RUN_ATTEMPT",
}
STEP_SUMMARY_ENV = "GITHUB_STEP_SUMMARY"
EVENT_PATH_ENV = "GITHUB_EVENT_PATH"
PULL_REQUEST_EVENT_PREFIX = "pull_request"
# runs the base branch's code on its ref, so a deploy from it is not from the pull request
BASE_BRANCH_PULL_REQUEST_EVENT = "pull_request_target"


def is_github_pull_request(event_name: str) -> bool:
    return (
        event_name.startswith(PULL_REQUEST_EVENT_PREFIX)
        and event_name != BASE_BRANCH_PULL_REQUEST_EVENT
    )


class GitHubActionsContext(CiContext):
    committer = GITHUB_ACTIONS_BOT
    pull_request_ref = "refs/pull/{number}/head"

    def run(self) -> CiRun:
        values: dict[str, str] = {}
        unreadable: dict[str, str] = {}
        for name, variable in [*GITHUB_FIELDS.items(), ("run_url", "SERVER_URL")]:
            value = os.environ.get(f"GITHUB_{variable}")
            if value:
                values[name] = value
            else:
                unreadable[name] = f"GITHUB_{variable} is not set"
        server = values.pop("run_url", "")
        repo, run_id = values.get("repo"), values.get("run_id")
        if server and repo and run_id:
            values["run_url"] = f"{server}/{repo}/actions/runs/{run_id}"
        return CiRun(**values, server_url=server, unreadable=unreadable)

    def summary_file(self) -> Path | None:
        summary = os.environ.get(STEP_SUMMARY_ENV)
        return Path(summary) if summary else None

    def is_pull_request(self, event_name: str) -> bool:
        return is_github_pull_request(event_name)

    def pull_request_head_sha(self) -> str | None:
        # zerv versions a pull request run from its head, while it checks out the merge commit
        if not self.is_pull_request(os.environ.get("GITHUB_EVENT_NAME", "")):
            return None
        path = os.environ.get(EVENT_PATH_ENV)
        if not path:
            return None
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
            sha = payload["pull_request"]["head"]["sha"]
        except (OSError, ValueError, KeyError, TypeError):
            return None
        return sha if isinstance(sha, str) else None
