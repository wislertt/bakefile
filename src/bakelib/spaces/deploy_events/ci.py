import os
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import ClassVar

from bakelib.utils.data_branch import DEFAULT_IDENTITY, CommitIdentity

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


@dataclass(frozen=True)
class CiRun:
    repo: str = ""
    ref: str = ""
    event_name: str = ""
    run_id: str = ""
    run_attempt: str = ""
    run_url: str = ""
    # a field's name to why the CI gave no value for it
    unreadable: Mapping[str, str] = field(default_factory=dict)


class CiContext(ABC):
    committer: ClassVar[CommitIdentity] = DEFAULT_IDENTITY
    # where a change's commits are fetched from, with {number} for its pull request
    pull_request_ref: ClassVar[str | None] = None

    @abstractmethod
    def run(self) -> CiRun: ...

    def summary_file(self) -> Path | None:
        return None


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
        return CiRun(**values, unreadable=unreadable)

    def summary_file(self) -> Path | None:
        summary = os.environ.get(STEP_SUMMARY_ENV)
        return Path(summary) if summary else None
