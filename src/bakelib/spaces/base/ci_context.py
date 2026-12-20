from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import ClassVar

from bakelib.utils.data_branch import DEFAULT_IDENTITY, CommitIdentity


@dataclass(frozen=True)
class CiRun:
    repo: str = ""
    ref: str = ""
    event_name: str = ""
    run_id: str = ""
    run_attempt: str = ""
    run_url: str = ""
    # the scheme and host a run URL of this CI starts with, such as https://github.com
    server_url: str = ""
    # a field's name to why the CI gave no value for it
    unreadable: Mapping[str, str] = field(default_factory=dict)


class CiContext(ABC):
    is_ci: ClassVar[bool] = True
    committer: ClassVar[CommitIdentity] = DEFAULT_IDENTITY
    # where a change's commits are fetched from, with {number} for its pull request
    pull_request_ref: ClassVar[str | None] = None

    @abstractmethod
    def run(self) -> CiRun: ...

    def summary_file(self) -> Path | None:
        return None

    def is_pull_request(self, event_name: str) -> bool:
        _ = event_name
        return False

    # the commit a pull request run deployed under its version, when it is not the checkout's
    def pull_request_head_sha(self) -> str | None:
        return None

    # why a recorded event's event_name or ref is not the run's that the recording job reads
    def trigger_problem(self, event_name: str, ref: str) -> str | None:
        _ = event_name, ref
        return None


class NoCiContext(CiContext):
    is_ci = False

    def run(self) -> CiRun:
        return CiRun()


NO_CI_CONTEXT = NoCiContext()
