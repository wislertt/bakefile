from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, Protocol

from bakelib.utils.data_branch import DEFAULT_IDENTITY, CommitIdentity

if TYPE_CHECKING:
    from bake import Context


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


class PullRequestLookupError(Exception):
    pass


class PullRequestLookup(Protocol):
    # where a pull request's head is fetched from, with {number} for its number
    @property
    def pull_request_ref(self) -> str: ...

    # whether a None from pull_request_of proves a direct push, not just no pull request found
    @property
    def finds_direct_pushes(self) -> bool: ...

    # the merged pull request that brought the commit, None when it found none
    def pull_request_of(self, sha: str) -> int | None: ...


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

    # links a shipped commit to its pull request for lead time; None leaves only its subject
    def pull_request_lookup(
        self, ctx: "Context", *, repo: str, ref: str
    ) -> PullRequestLookup | None:
        _ = ctx, repo, ref
        return None

    # None when the CI gave no event name to tell
    def from_pull_request(self, event_name: str) -> bool | None:
        return self.is_pull_request(event_name) if event_name else None


class NoCiContext(CiContext):
    is_ci = False

    def run(self) -> CiRun:
        return CiRun()


NO_CI_CONTEXT = NoCiContext()
