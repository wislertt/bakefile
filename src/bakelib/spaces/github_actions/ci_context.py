import json
import os
import re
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
# record-deploy-events.yml sets these from the workflow_run payload of the run it records
TRIGGER_EVENT_ENV = "WORKFLOW_RUN_EVENT"
TRIGGER_BRANCH_ENV = "WORKFLOW_RUN_HEAD_BRANCH"
PULL_REQUEST_EVENT_PREFIX = "pull_request"
# runs the base branch's code on its ref, so a deploy from it is not from the pull request
# its events are expected to be refused (ref vs workflow_run.head_branch), unverified against GitHub
BASE_BRANCH_PULL_REQUEST_EVENT = "pull_request_target"
_PULL_REQUEST_REF = re.compile(r"refs/pull/\d{1,20}/(?:merge|head)", re.ASCII)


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

    def trigger_problem(self, event_name: str, ref: str) -> str | None:
        trigger = os.environ.get(TRIGGER_EVENT_ENV)
        branch = os.environ.get(TRIGGER_BRANCH_ENV)
        if not trigger or not branch:
            return f"{TRIGGER_EVENT_ENV} and {TRIGGER_BRANCH_ENV} must name the recorded run"
        if event_name != trigger:
            return f"its event_name {event_name!r} is not the run's {trigger!r}"
        if self.is_pull_request(trigger):
            if _PULL_REQUEST_REF.fullmatch(ref):
                return None
            return f"its ref {ref!r} is not a pull request's"
        if ref in (f"refs/heads/{branch}", f"refs/tags/{branch}"):
            return None
        return f"its ref {ref!r} is not the run's branch {branch!r}"
