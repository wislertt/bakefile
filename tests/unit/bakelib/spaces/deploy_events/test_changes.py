import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from bake import Context
from bake.cli.common.context import context
from bakelib.spaces.base.ci_context import PullRequestLookupError
from bakelib.spaces.deploy_events.changes import (
    Git,
    ShippedChanges,
    fetch_storage_tip,
    shipped_changes,
)
from bakelib.spaces.deploy_events.event import Change, DeployEvent
from bakelib.spaces.github_actions.ci_context import GitHubActionsContext
from bakelib.utils.data_branch import UPLOAD_PACK
from tests.utils.deploy_events import older_format
from tests.utils.git import without_git_options
from tests.utils.runs import captured

HEAD = "1" * 40
PARENT = "2" * 40
TAG = "3" * 40
COMMIT = "4" * 40
DEPLOYED = "5" * 40
OLDER = "6" * 40
TIP = "7" * 40
BRANCH = "bake-data"
FOLDERS = ("deploys/default/pypi/",)
# 2026-12-01T00:00:00Z
DEC_1 = 1796083200


def _at(epoch: int) -> datetime:
    return datetime.fromtimestamp(epoch, UTC)


class FakeGit:
    def __init__(self) -> None:
        self.replies: dict[tuple[str, ...], tuple[int, str]] = {}
        self.trailers: dict[str, str] = {}
        self.parsed: list[str] = []
        self.commands: list[tuple[str, ...]] = []
        self.fetched: dict[tuple[str, ...], str] = {}
        self.fetch_head = ""
        self.stalled: set[tuple[str, ...]] = set()

    def on(self, *args: str, out: str = "", code: int = 0, fetches: str = "") -> None:
        self.replies[args] = (code, out)
        self.fetched[args] = fetches

    def run(self, cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        cmd = without_git_options(cmd)
        args = tuple(self.fetch_head if arg == "FETCH_HEAD" else arg for arg in cmd[1:])
        self.commands.append(args)
        if args in self.stalled:
            raise subprocess.TimeoutExpired(kwargs.get("echo_cmd") or cmd, 60)
        self.fetch_head = self.fetched.get(args) or self.fetch_head
        if args[0] == "interpret-trailers":
            body = Path(args[-1]).read_text(encoding="utf-8")
            self.parsed.append(body)
            return captured(cmd, 0, self.trailers.get(body, ""))
        code, out = self.replies[args]
        if code and kwargs.get("check", True):
            raise subprocess.CalledProcessError(code, cmd, out, "")
        return captured(cmd, code, out)

    def deep_clone(self) -> None:
        self.on("rev-parse", "--is-shallow-repository", out="false\n")

    def no_storage_branch(self) -> None:
        self.on(
            "ls-remote",
            "--exit-code",
            "--heads",
            UPLOAD_PACK,
            "origin",
            f"refs/heads/{BRANCH}",
            code=2,
        )

    def tag_before_head(self, tag: str = "v1.4.0", sha: str = TAG) -> None:
        self.on("log", "-1", "--format=%P", HEAD, out=f"{PARENT}\n")
        self.on("tag", "--list", "v*", "--merged", PARENT, out=f"{tag}\n")
        self.on("describe", "--tags", "--abbrev=0", "--match", "v*", PARENT, out=f"{tag}\n")
        self.on("rev-parse", f"{tag}^{{commit}}", out=f"{sha}\n")

    def first_parents(self, start: str, *commits: str) -> None:
        listed = "".join(f"{commit}\n" for commit in commits)
        self.on("rev-list", "--reverse", "--first-parent", f"{start}..{HEAD}", out=listed)

    def commit(self, sha: str, message: str, at: int = DEC_1, parents: str = PARENT) -> None:
        self.on("log", "-1", "--format=%at%n%P%n%B", sha, out=f"{at}\n{parents}\n{message}\n")


class FakePullRequests:
    pull_request_ref = "refs/pull/{number}/head"

    def __init__(
        self,
        links: dict[str, int | None],
        unavailable_at: str | None = None,
        *,
        finds_direct_pushes: bool = True,
    ) -> None:
        self.links = links
        self.finds_direct_pushes = finds_direct_pushes
        self.unavailable_at = unavailable_at
        self.asked: list[str] = []

    def pull_request_of(self, sha: str) -> int | None:
        self.asked.append(sha)
        if sha == self.unavailable_at:
            raise PullRequestLookupError("the token lacks the pull-requests: read permission")
        return self.links.get(sha)


def _event(sha: str, day: int, **fields: Any) -> str:
    return DeployEvent.model_validate(
        {
            "repo": "octo/widgets",
            "unit": "default",
            "env": "pypi",
            "version": "1.4.0",
            "sha": sha,
            "ref": "refs/heads/main",
            "event_name": "push",
            "kind": "deployed",
            "time": datetime(2026, 12, day, tzinfo=UTC),
            "run_id": "1",
            "run_attempt": "1",
            "run_url": "",
            "production": True,
            **fields,
        }
    ).to_json()


def _storage_branch(
    git: "FakeGit", files: dict[str, str], folders: tuple[str, ...] = FOLDERS
) -> None:
    git.on(
        "ls-remote",
        "--exit-code",
        "--heads",
        UPLOAD_PACK,
        "origin",
        f"refs/heads/{BRANCH}",
        out=f"{TIP}\trefs/heads/{BRANCH}\n",
    )
    git.on("fetch", "--quiet", "--no-tags", UPLOAD_PACK, "origin", TIP)
    listed = "".join(f"{path}\0" for path in files)
    git.on("ls-tree", "-r", "-z", "--full-tree", "--name-only", TIP, "--", *folders, out=listed)
    for path, text in files.items():
        git.on("show", f"{TIP}:{path}", out=text)


def _ancestors(git: "FakeGit", yes: tuple[str, ...] = (), no: tuple[str, ...] = ()) -> None:
    for sha in (*yes, *no):
        git.on("cat-file", "-e", f"{sha}^{{commit}}")
        git.on("merge-base", "--is-ancestor", sha, HEAD, code=0 if sha in yes else 1)


@pytest.fixture
def git(monkeypatch: pytest.MonkeyPatch) -> FakeGit:
    fake = FakeGit()
    monkeypatch.setattr(Context, "run", fake.run)
    fake.deep_clone()
    return fake


def _shipped(
    tmp_path: Path,
    env: str = "pypi",
    pull_request_ref: str | None = GitHubActionsContext.pull_request_ref,
    unit: str = "default",
    production: bool = True,
    pull_requests: FakePullRequests | None = None,
) -> ShippedChanges:
    return shipped_changes(
        context(chdir=tmp_path),
        head=HEAD,
        unit=unit,
        env=env,
        branch=BRANCH,
        pull_request_ref=pull_request_ref,
        production=production,
        pull_requests=pull_requests,
    )


def test_with_no_storage_branch_the_range_starts_at_the_previous_tag(
    tmp_path: Path, git: FakeGit
) -> None:
    git.no_storage_branch()
    git.tag_before_head()
    git.first_parents(TAG, COMMIT)
    git.commit(COMMIT, "fix: pushed straight to main", at=DEC_1)

    shipped = _shipped(tmp_path, pull_requests=FakePullRequests({COMMIT: None}))

    assert shipped == ShippedChanges(
        range_start=TAG,
        fixes=(),
        changes=(Change(pr=None, first_commit_time=_at(DEC_1), source="author-date"),),
    )


def test_a_squash_title_with_a_non_ascii_digit_names_no_pull_request(
    tmp_path: Path, git: FakeGit
) -> None:
    git.no_storage_branch()
    git.tag_before_head()
    git.first_parents(TAG, COMMIT)
    git.commit(COMMIT, "fix: parser (#\u0667)", at=DEC_1)

    (change,) = _shipped(tmp_path).changes

    assert change == Change(pr=None, first_commit_time=_at(DEC_1), source="unlinked")


def test_with_no_tag_the_range_is_head_alone(tmp_path: Path, git: FakeGit) -> None:
    git.no_storage_branch()
    git.on("log", "-1", "--format=%P", HEAD, out=f"{PARENT}\n")
    git.on("tag", "--list", "v*", "--merged", PARENT, out="")
    git.commit(HEAD, "feat: first", at=DEC_1)

    shipped = _shipped(tmp_path)

    assert shipped.range_start == HEAD
    assert shipped.changes == (Change(pr=None, first_commit_time=_at(DEC_1), source="unlinked"),)


def test_a_root_head_is_the_range_alone(tmp_path: Path, git: FakeGit) -> None:
    git.no_storage_branch()
    git.on("log", "-1", "--format=%P", HEAD, out="\n")
    git.commit(HEAD, "feat: first", at=DEC_1, parents="")

    shipped = _shipped(tmp_path)

    assert (shipped.range_start, len(shipped.changes)) == (HEAD, 1)


def test_the_range_starts_at_the_newest_production_deploy_of_the_env_under_head(
    tmp_path: Path, git: FakeGit
) -> None:
    _storage_branch(
        git,
        {
            "deploys/default/pypi/20261205T000000Z-1.3.0-deployed-1.json": _event(OLDER, 5),
            "deploys/default/pypi/20261210T000000Z-1.4.0-deployed-2.json": _event(DEPLOYED, 10),
            "deploys/default/pypi/20261211T000000Z-1.4.0-check-passed-2.json": _event(
                TAG, 11, kind="check-passed"
            ),
            "deploys/default/pypi/20261212T000000Z-1.5.0b1-deployed-3.json": _event(
                TAG, 12, version="1.5.0b1", production=False
            ),
        },
    )
    _ancestors(git, yes=(DEPLOYED, OLDER))
    git.first_parents(DEPLOYED)

    shipped = _shipped(tmp_path)

    assert shipped == ShippedChanges(range_start=DEPLOYED, fixes=(), changes=())
    assert [args[1].rpartition("/")[2] for args in git.commands if args[0] == "show"] == [
        "20261212T000000Z-1.5.0b1-deployed-3.json",
        "20261210T000000Z-1.4.0-deployed-2.json",
    ]


def test_the_range_starts_at_the_newest_deploy_of_the_same_unit_and_env(
    tmp_path: Path, git: FakeGit
) -> None:
    _storage_branch(
        git,
        {
            "deploys/api/pypi/20261205T000000Z-1.3.0-deployed-1.json": _event(OLDER, 5, unit="api"),
            # a later deploy of another unit, and of another Env, in the folders it reads
            "deploys/api/pypi/20261210T000000Z-1.4.0-deployed-2.json": _event(
                DEPLOYED, 10, unit="web"
            ),
            "deploys/api/pypi/20261211T000000Z-1.4.0-deployed-3.json": _event(
                DEPLOYED, 11, unit="api", env="prod"
            ),
        },
        folders=("deploys/api/pypi/",),
    )
    _ancestors(git, yes=(OLDER,))
    git.first_parents(OLDER)

    assert _shipped(tmp_path, unit="api").range_start == OLDER


@pytest.mark.parametrize(
    ("readable", "start"), [(True, OLDER), (False, HEAD)], ids=["then-a-current-one", "only-older"]
)
def test_the_range_skips_events_of_an_older_format_in_one_warning(
    tmp_path: Path, git: FakeGit, readable: bool, start: str
) -> None:
    folder = "deploys/default/pypi"
    files = {
        f"{folder}/20261210T000000Z-1.4.0-deployed-2.json": older_format(_event(DEPLOYED, 10)),
        f"{folder}/20261211T000000Z-1.4.1-deployed-3.json": older_format(_event(DEPLOYED, 11)),
    }
    if readable:
        files[f"{folder}/20261205T000000Z-1.3.0-deployed-1.json"] = _event(OLDER, 5)
    _storage_branch(git, files)
    _ancestors(git, yes=(DEPLOYED, OLDER))
    git.first_parents(OLDER)
    git.on("log", "-1", "--format=%P", HEAD, out="\n")
    git.commit(HEAD, "feat: first", at=DEC_1, parents="")

    shipped = _shipped(tmp_path)

    assert shipped.range_start == start
    assert shipped.warnings == (
        "skipped 2 deploy events of an older format this bake no longer reads",
    )


def test_a_local_deploy_named_by_its_uuid_run_starts_the_range(
    tmp_path: Path, git: FakeGit
) -> None:
    run = "0f1e2d3c-4b5a-4968-8776-a5b4c3d2e1f0"
    _storage_branch(
        git,
        {
            "deploys/default/pypi/20261205T000000Z-1.3.0-deployed-1.json": _event(OLDER, 5),
            f"deploys/default/pypi/20261210T000000Z-1.4.0-deployed-{run}.json": _event(
                DEPLOYED, 10, run_id=run, source="local"
            ),
        },
    )
    _ancestors(git, yes=(DEPLOYED, OLDER))
    git.first_parents(DEPLOYED)

    assert _shipped(tmp_path).range_start == DEPLOYED


def test_a_non_production_range_starts_at_the_newest_non_production_deploy(
    tmp_path: Path, git: FakeGit
) -> None:
    _storage_branch(
        git,
        {
            "deploys/default/pypi/20261205T000000Z-1.4.0-rc.1-deployed-1.json": _event(
                OLDER, 5, version="1.4.0-rc.1", production=False
            ),
            "deploys/default/pypi/20261210T000000Z-1.4.0-deployed-2.json": _event(DEPLOYED, 10),
        },
    )
    _ancestors(git, yes=(OLDER,))
    git.first_parents(OLDER)

    assert _shipped(tmp_path, production=False).range_start == OLDER


@pytest.mark.parametrize(
    "fields",
    [
        {"from_pull_request": True},
        {"event_name": "pull_request", "ref": "refs/pull/7/merge"},
    ],
    ids=["from-pull-request", "recorded-before-the-field"],
)
def test_a_pull_request_s_deploy_never_starts_the_range(
    tmp_path: Path, git: FakeGit, fields: dict[str, Any]
) -> None:
    _storage_branch(
        git,
        {
            "deploys/default/pypi/20261205T000000Z-1.3.0-deployed-1.json": _event(OLDER, 5),
            "deploys/default/pypi/20261210T000000Z-1.4.0-deployed-2.json": _event(
                DEPLOYED, 10, **fields
            ),
        },
    )
    _ancestors(git, yes=(OLDER,))
    git.first_parents(OLDER)

    assert _shipped(tmp_path).range_start == OLDER


def test_a_deploy_not_under_head_is_passed_over(tmp_path: Path, git: FakeGit) -> None:
    _storage_branch(
        git,
        {
            "deploys/default/pypi/20261205T000000Z-1.3.0-deployed-1.json": _event(OLDER, 5),
            "deploys/default/pypi/20261210T000000Z-1.4.0-deployed-2.json": _event(DEPLOYED, 10),
        },
    )
    _ancestors(git, yes=(OLDER,), no=(DEPLOYED,))
    git.first_parents(OLDER)

    assert _shipped(tmp_path).range_start == OLDER


def test_a_deploy_of_a_commit_the_clone_lacks_is_passed_over(tmp_path: Path, git: FakeGit) -> None:
    _storage_branch(git, {"deploys/default/pypi/a-1.4.0-deployed-2.json": _event(DEPLOYED, 10)})
    git.on("cat-file", "-e", f"{DEPLOYED}^{{commit}}", code=128)
    git.tag_before_head()
    git.first_parents(TAG)

    assert _shipped(tmp_path).range_start == TAG


def test_a_deploy_with_an_empty_sha_is_passed_over(tmp_path: Path, git: FakeGit) -> None:
    _storage_branch(git, {"deploys/default/pypi/a-1.4.0-deployed-2.json": _event("", 10)})
    git.tag_before_head()
    git.first_parents(TAG)

    assert _shipped(tmp_path).range_start == TAG


def test_an_unreadable_event_file_is_skipped_with_a_warning(tmp_path: Path, git: FakeGit) -> None:
    broken = "deploys/default/pypi/20261210T000000Z-1.4.0-deployed-2.json"
    _storage_branch(
        git,
        {
            "deploys/default/pypi/20261205T000000Z-1.3.0-deployed-1.json": _event(OLDER, 5),
            broken: "{not json",
        },
    )
    _ancestors(git, yes=(OLDER,))
    git.first_parents(OLDER)

    shipped = _shipped(tmp_path)

    assert shipped.range_start == OLDER
    (warning,) = shipped.warnings
    assert warning.startswith(f"skipped the unreadable deploy event {broken}: ")


@pytest.mark.parametrize(
    "name",
    [
        "20261210T000000Z-1.4.0-deployed-x-check-passed-2.json",
        "20261210T000000Z-1.4.0-deployed-2.json.bak",
        "notes-deployed-.json",
        "20261210T000000Z-1.4.0-deployed-\u0663.json",
        "1.4.0-deployed-2.json",
        "-a-deployed-2.json",
    ],
)
def test_only_a_deployed_file_name_is_read(tmp_path: Path, git: FakeGit, name: str) -> None:
    _storage_branch(git, {f"deploys/default/pypi/{name}": _event(DEPLOYED, 10)})
    git.tag_before_head()
    git.first_parents(TAG)

    assert _shipped(tmp_path).range_start == TAG
    assert not [args for args in git.commands if args[0] == "show"]


def test_a_version_holding_deployed_is_still_read(tmp_path: Path, git: FakeGit) -> None:
    path = "deploys/default/pypi/20261210T000000Z-1.4.0-deployed-1-deployed-2.json"
    _storage_branch(git, {path: _event(DEPLOYED, 10)})
    git.on("cat-file", "-e", f"{DEPLOYED}^{{commit}}", code=128)
    git.tag_before_head()
    git.first_parents(TAG)

    _shipped(tmp_path)

    assert [args for args in git.commands if args[0] == "show"]


def test_a_failed_ancestry_check_raises(tmp_path: Path, git: FakeGit) -> None:
    _storage_branch(git, {"deploys/default/pypi/a-1.4.0-deployed-2.json": _event(DEPLOYED, 10)})
    git.on("cat-file", "-e", f"{DEPLOYED}^{{commit}}")
    git.on("merge-base", "--is-ancestor", DEPLOYED, HEAD, code=128)

    with pytest.raises(subprocess.CalledProcessError):
        _shipped(tmp_path)


def test_a_lookalike_ref_alone_counts_as_no_storage_branch(tmp_path: Path, git: FakeGit) -> None:
    lookalike = f"{DEPLOYED}\trefs/heads/a/refs/heads/{BRANCH}\n"
    git.on(
        "ls-remote",
        "--exit-code",
        "--heads",
        UPLOAD_PACK,
        "origin",
        f"refs/heads/{BRANCH}",
        out=lookalike,
    )
    git.tag_before_head()
    git.first_parents(TAG, COMMIT)
    git.commit(COMMIT, "fix: pushed straight to main", at=DEC_1)

    shipped = _shipped(tmp_path)

    assert shipped.range_start == TAG
    assert not [args for args in git.commands if args[0] == "fetch"]


def test_every_git_call_reads_the_real_objects_and_runs_no_inherited_program(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[list[str], dict[str, str | None]]] = []
    fake = FakeGit()
    fake.deep_clone()
    fake.no_storage_branch()
    fake.tag_before_head()
    fake.first_parents(TAG, COMMIT)
    fake.commit(COMMIT, "fix: pushed straight to main", at=DEC_1)
    monkeypatch.setenv("GIT_SSH_COMMAND", "touch /tmp/pwned")
    monkeypatch.setenv("GIT_DIR", "/elsewhere/.git")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/elsewhere/gitconfig")

    def run(_self: Context, cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append((cmd, kwargs["env"]))
        return fake.run(cmd, **kwargs)

    monkeypatch.setattr(Context, "run", run)

    _shipped(tmp_path)

    assert calls
    for cmd, env in calls:
        assert all(
            env[name] is None
            for name in ("GIT_SSH_COMMAND", "GIT_DIR", "GIT_REPLACE_REF_BASE", "GIT_CONFIG_GLOBAL")
        )
        assert env["GIT_NO_REPLACE_OBJECTS"] == "1"
        assert "core.sshCommand=ssh" in cmd


def test_a_failed_branch_lookup_raises(tmp_path: Path, git: FakeGit) -> None:
    git.on(
        "ls-remote",
        "--exit-code",
        "--heads",
        UPLOAD_PACK,
        "origin",
        f"refs/heads/{BRANCH}",
        code=128,
    )

    with pytest.raises(subprocess.CalledProcessError):
        _shipped(tmp_path)


def test_a_shallow_clone_raises_naming_the_fix(tmp_path: Path, git: FakeGit) -> None:
    git.on("rev-parse", "--is-shallow-repository", out="true\n")

    with pytest.raises(ValueError, match="fetch-depth: 0"):
        _shipped(tmp_path)

    assert git.commands == [("rev-parse", "--is-shallow-repository")]


def _range_of(git: FakeGit, *messages: str) -> list[str]:
    git.no_storage_branch()
    git.tag_before_head()
    commits = [f"{index + 8}" * 40 for index in range(len(messages))]
    git.first_parents(TAG, *commits)
    for sha, message in zip(commits, messages, strict=True):
        git.commit(sha, message)
    return commits


def test_fixes_are_the_regressed_in_trailers_of_every_commit_in_the_range(
    tmp_path: Path, git: FakeGit
) -> None:
    _range_of(git, "fix: a\n\nRegressed-in: v1.2.0", "feat: b", "fix: c\n\nRegressed-in: v1.3.0")
    git.trailers = {
        "fix: a\n\nRegressed-in: v1.2.0\n": "Regressed-in: v1.2.0\n",
        "fix: c\n\nRegressed-in: v1.3.0\n": "Signed-off-by: someone\nregressed-in: v1.3.0\n",
    }

    assert _shipped(tmp_path).fixes == ("v1.2.0", "v1.3.0")


SQUASHED_BODY = "fix: parser\n\nBody.\n\nRegressed-in: v1.2.3\n"


@pytest.mark.parametrize(
    ("message", "parsed"),
    [
        (
            f"{SQUASHED_BODY}\n---------\n\nCo-authored-by: A <a@example.com>\n"
            "Co-authored-by: B <b@example.com>",
            SQUASHED_BODY,
        ),
        (SQUASHED_BODY, SQUASHED_BODY),
        (
            f"{SQUASHED_BODY}\n---------\n\nThanks to A.",
            f"{SQUASHED_BODY}\n---------\n\nThanks to A.\n",
        ),
        (
            f"{SQUASHED_BODY}\n---------\nCo-authored-by: A <a@example.com>\n---------\nNotes.",
            f"{SQUASHED_BODY}\n---------\nCo-authored-by: A <a@example.com>\n---------\nNotes.\n",
        ),
    ],
    ids=["co-author-block", "no-block", "rule-then-text", "last-rule-then-text"],
)
def test_github_co_author_block_is_cut_before_git_reads_the_trailers(
    tmp_path: Path, git: FakeGit, message: str, parsed: str
) -> None:
    _range_of(git, message)
    git.trailers = {SQUASHED_BODY: "Regressed-in: v1.2.3\n"}

    _shipped(tmp_path)

    assert git.parsed == [parsed]
    assert git.commands[-1][:3] == ("interpret-trailers", "--parse", "--no-divider")


# the shape of wislertt/example-zerv-flow d5aa4e5c, squash-merged with PR_BODY
PR_BODY_SQUASH = (
    "fix: print deploy versions plainly\n\n## Merge Danger\n\n**Door:** two-way\n\n"
    "Merging releases v0.1.26 and deploys d, n, p and default.\n\n"
    "Regressed-in: default@v0.1.25\nRegressed-in: env@v0.1.25\n"
)


@pytest.mark.parametrize(
    "appended",
    [
        "\nCo-authored-by: Claude <noreply@anthropic.com>",
        "\nSigned-off-by: A <a@example.com>",
        "\nCo-authored-by: A <a@example.com>\n\nSigned-off-by: B <b@example.com>",
        "\n---------\nCo-authored-by: A <a@example.com>\n\nco-authored-by: B <b@example.com>\n",
        "\n \n\nCo-authored-by: A <a@example.com>",
    ],
    ids=["co-author", "sign-off", "two-paragraphs", "glued-rule-and-lower-case", "blank-lines"],
)
def test_trailer_paragraphs_github_appends_to_a_pr_body_are_cut(
    tmp_path: Path, git: FakeGit, appended: str
) -> None:
    _range_of(git, f"{PR_BODY_SQUASH}{appended}")
    git.trailers = {PR_BODY_SQUASH: "Regressed-in: default@v0.1.25\nRegressed-in: env@v0.1.25\n"}

    assert _shipped(tmp_path).fixes == ("default@v0.1.25", "env@v0.1.25")


SECOND = "a" * 40
PR_TIP = "b" * 40
SUB_TIP = "c" * 40
DAY = 86400


def _one_change(git: FakeGit, message: str, parents: str = PARENT) -> None:
    git.no_storage_branch()
    git.tag_before_head()
    git.first_parents(TAG, COMMIT)
    git.commit(COMMIT, message, at=DEC_1 + 30 * DAY, parents=parents)


def _pull_request(git: FakeGit, number: int, tip: str, base: str, *rows: str) -> None:
    git.on(
        "fetch",
        "--quiet",
        "--no-tags",
        UPLOAD_PACK,
        "origin",
        f"refs/pull/{number}/head",
        fetches=tip,
    )
    listed = "".join(f"{row}\n" for row in rows)
    git.on("log", "--format=%at%x00%P%x00%s", tip, f"^{base}", out=listed)


def test_a_merge_commit_takes_its_first_commit_from_the_second_parent(
    tmp_path: Path, git: FakeGit
) -> None:
    _one_change(git, "Merge pull request #12 from octo/topic", parents=f"{PARENT} {SECOND}")
    git.on("log", "--format=%at", f"{PARENT}..{SECOND}", out=f"{DEC_1 + 2 * DAY}\n{DEC_1}\n")

    (change,) = _shipped(tmp_path).changes

    assert change == Change(pr=12, first_commit_time=_at(DEC_1), source="merge")


@pytest.mark.parametrize(
    "subject", ["Merge branch 'topic'", "Merge pull request #1\u0662 from o/t"]
)
@pytest.mark.parametrize("links", [None, {COMMIT: None}], ids=["no-lookup", "lookup-found-none"])
def test_a_merge_commit_not_from_a_pull_request_is_unlinked(
    tmp_path: Path, git: FakeGit, subject: str, links: dict[str, int | None] | None
) -> None:
    _one_change(git, subject, parents=f"{PARENT} {SECOND}")
    lookup = None if links is None else FakePullRequests(links)

    (change,) = _shipped(tmp_path, pull_requests=lookup).changes

    assert change == Change(pr=None, first_commit_time=_at(DEC_1 + 30 * DAY), source="unlinked")


def test_a_squash_commit_takes_its_first_commit_from_the_pull_request_head(
    tmp_path: Path, git: FakeGit
) -> None:
    _one_change(git, "fix: parser (#7)\n\nBody.")
    _pull_request(
        git,
        7,
        PR_TIP,
        PARENT,
        f"{DEC_1 + DAY}\0{SECOND}\0fix: second try",
        f"{DEC_1}\0{PARENT}\0fix: first try",
    )

    (change,) = _shipped(tmp_path).changes

    assert change == Change(pr=7, first_commit_time=_at(DEC_1), source="pull-request")


def test_with_no_pull_request_ref_a_squash_commit_has_its_number_and_no_time(
    tmp_path: Path, git: FakeGit
) -> None:
    _one_change(git, "fix: parser (#7)")

    (change,) = _shipped(tmp_path, pull_request_ref=None).changes

    assert change == Change(pr=7, first_commit_time=None, source="pull-request")


def test_a_sub_pull_request_of_an_integration_branch_is_followed_one_level(
    tmp_path: Path, git: FakeGit
) -> None:
    _one_change(git, "feat: big thing (#20)")
    _pull_request(
        git,
        20,
        PR_TIP,
        PARENT,
        f"{DEC_1 + 5 * DAY}\0{SECOND}\0feat: part two (#22)",
        f"{DEC_1 + 4 * DAY}\0{PARENT}\0feat: part one (#21)",
    )
    _pull_request(git, 21, SUB_TIP, PARENT, f"{DEC_1 + DAY}\0{PARENT}\0feat: start (#30)")
    _pull_request(git, 22, SECOND, SECOND, f"{DEC_1 + 3 * DAY}\0{SECOND}\0feat: more")

    (change,) = _shipped(tmp_path).changes

    assert change == Change(pr=20, first_commit_time=_at(DEC_1 + DAY), source="pull-request")
    assert (
        "fetch",
        "--quiet",
        "--no-tags",
        UPLOAD_PACK,
        "origin",
        "refs/pull/30/head",
    ) not in git.commands


def test_a_pull_request_with_no_commits_of_its_own_has_no_time(
    tmp_path: Path, git: FakeGit
) -> None:
    _one_change(git, "fix: parser (#7)")
    _pull_request(git, 7, PR_TIP, PARENT)

    (change,) = _shipped(tmp_path).changes

    assert change == Change(pr=7, first_commit_time=None, source="pull-request")


def test_a_failed_pull_request_fetch_leaves_only_that_change_without_a_time(
    tmp_path: Path, git: FakeGit
) -> None:
    fixed = "fix: parser (#7)\n\nRegressed-in: v1.2.0"
    commits = _range_of(git, fixed, "feat: direct push")
    git.trailers = {f"{fixed}\n": "Regressed-in: v1.2.0\n"}
    git.on("fetch", "--quiet", "--no-tags", UPLOAD_PACK, "origin", "refs/pull/7/head", code=128)

    shipped = _shipped(tmp_path)

    assert shipped.fixes == ("v1.2.0",)
    assert shipped.changes == (
        Change(pr=7, first_commit_time=None, source="pull-request"),
        Change(pr=None, first_commit_time=_at(DEC_1), source="unlinked"),
    )
    assert shipped.warnings == (
        f"pull request #7 of {commits[0][:7]} could not be fetched, so its change has no time",
    )


def test_a_failed_sub_pull_request_fetch_leaves_the_change_without_a_time(
    tmp_path: Path, git: FakeGit
) -> None:
    _one_change(git, "feat: big thing (#20)")
    _pull_request(git, 20, PR_TIP, PARENT, f"{DEC_1 + 4 * DAY}\0{PARENT}\0feat: part one (#21)")
    git.on("fetch", "--quiet", "--no-tags", UPLOAD_PACK, "origin", "refs/pull/21/head", code=128)

    shipped = _shipped(tmp_path)

    assert shipped.changes == (Change(pr=20, first_commit_time=None, source="pull-request"),)
    assert shipped.warnings == (
        f"pull request #21 of {COMMIT[:7]} could not be fetched, so its change has no time",
    )


@pytest.mark.parametrize(
    "stalled",
    [
        ("fetch", "--quiet", "--no-tags", UPLOAD_PACK, "origin", "refs/pull/7/head"),
        ("log", "--format=%at%x00%P%x00%s", PR_TIP, f"^{PARENT}"),
    ],
    ids=["fetch", "log"],
)
def test_a_pull_request_that_times_out_keeps_the_fixes_and_skips_the_later_fetches(
    tmp_path: Path, git: FakeGit, stalled: tuple[str, ...]
) -> None:
    fixed = "fix: parser (#8)\n\nRegressed-in: v1.2.0"
    commits = _range_of(git, "feat: a (#7)", fixed)
    git.trailers = {f"{fixed}\n": "Regressed-in: v1.2.0\n"}
    _pull_request(git, 7, PR_TIP, PARENT)
    git.stalled = {stalled}

    shipped = _shipped(tmp_path)

    assert shipped.fixes == ("v1.2.0",)
    assert shipped.changes == (
        Change(pr=7, first_commit_time=None, source="pull-request"),
        Change(pr=8, first_commit_time=None, source="pull-request"),
    )
    assert shipped.warnings == (
        f"pull request #7 of {commits[0][:7]} could not be fetched within 60 seconds, "
        "so its change has no time",
        f"pull request #8 of {commits[1][:7]} was not fetched after an earlier timeout, "
        "so its change has no time",
    )
    assert [args[-1] for args in git.commands if args[0] == "fetch"] == ["refs/pull/7/head"]


def test_a_failed_git_log_of_a_pull_request_still_raises(tmp_path: Path, git: FakeGit) -> None:
    _one_change(git, "fix: parser (#7)")
    git.on(
        "fetch", "--quiet", "--no-tags", UPLOAD_PACK, "origin", "refs/pull/7/head", fetches=PR_TIP
    )
    git.on("log", "--format=%at%x00%P%x00%s", PR_TIP, f"^{PARENT}", code=128)

    with pytest.raises(subprocess.CalledProcessError):
        _shipped(tmp_path)


def test_a_regressed_in_value_that_is_not_a_release_tag_is_dropped_with_a_warning(
    tmp_path: Path, git: FakeGit
) -> None:
    values = ["1.2.0", "v1.3.0", "api@v1.2.3", "api@1.2.3", "a@b@v1.2.3"]
    message = "fix: pushed to main\n\n" + "\n".join(f"Regressed-in: {v}" for v in values)
    _range_of(git, message)
    git.trailers = {f"{message}\n": "".join(f"Regressed-in: {v}\n" for v in values)}

    shipped = _shipped(tmp_path)

    assert shipped.fixes == ("v1.3.0", "api@v1.2.3")
    assert shipped.warnings == tuple(
        f"Regressed-in: {value!r} is not a vX.Y.Z or <unit>@vX.Y.Z release tag: dropped"
        for value in ("1.2.0", "api@1.2.3", "a@b@v1.2.3")
    )


def test_a_server_refusing_the_tip_sha_is_read_by_branch_name(tmp_path: Path, git: FakeGit) -> None:
    moved = "8" * 40
    ref = f"refs/heads/{BRANCH}"
    git.on("ls-remote", "--exit-code", "--heads", UPLOAD_PACK, "origin", ref, out=f"{TIP}\t{ref}\n")
    git.on("fetch", "--quiet", "--no-tags", UPLOAD_PACK, "origin", TIP, code=128)
    git.on("fetch", "--quiet", "--no-tags", UPLOAD_PACK, "origin", ref, fetches=moved)
    git.on("rev-parse", moved, out=f"{moved}\n")

    assert fetch_storage_tip(Git(context(chdir=tmp_path)), BRANCH) == moved


def test_a_stalled_storage_read_stops_at_the_first_time_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = context(chdir=tmp_path)
    limits: list[float | None] = []

    def stalled(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        limits.append(kwargs.get("timeout"))
        raise subprocess.TimeoutExpired(kwargs.get("echo_cmd") or cmd, 60)

    monkeypatch.setattr(ctx, "run", stalled)

    with pytest.raises(subprocess.TimeoutExpired, match="git ls-remote"):
        fetch_storage_tip(Git(ctx), BRANCH)

    assert limits == [60]


def test_a_squash_commit_without_a_number_is_linked_by_the_lookup(
    tmp_path: Path, git: FakeGit
) -> None:
    _one_change(git, "feat(deploy-events)!: record deploy events")
    _pull_request(
        git, 259, PR_TIP, PARENT, f"{DEC_1 + DAY}\0{SECOND}\0feat: b", f"{DEC_1}\0{PARENT}\0feat: a"
    )

    shipped = _shipped(
        tmp_path, pull_request_ref=None, pull_requests=FakePullRequests({COMMIT: 259})
    )

    assert shipped.changes == (Change(pr=259, first_commit_time=_at(DEC_1), source="pull-request"),)
    assert shipped.warnings == ()


def test_the_lookup_wins_over_a_number_in_the_subject(tmp_path: Path, git: FakeGit) -> None:
    _one_change(git, "fix: parser (#7)")
    _pull_request(git, 8, PR_TIP, PARENT, f"{DEC_1}\0{PARENT}\0fix: first try")

    (change,) = _shipped(tmp_path, pull_requests=FakePullRequests({COMMIT: 8})).changes

    assert change == Change(pr=8, first_commit_time=_at(DEC_1), source="pull-request")


def test_a_commit_the_lookup_finds_no_pull_request_for_is_a_direct_push(
    tmp_path: Path, git: FakeGit
) -> None:
    _one_change(git, "fix: parser")

    (change,) = _shipped(tmp_path, pull_requests=FakePullRequests({COMMIT: None})).changes

    assert change == Change(pr=None, first_commit_time=_at(DEC_1 + 30 * DAY), source="author-date")


def test_consecutive_commits_of_a_rebase_merge_are_one_change(tmp_path: Path, git: FakeGit) -> None:
    commits = _range_of(git, "feat: a", "feat: b", "feat: c", "docs: typo")
    _pull_request(git, 31, PR_TIP, PARENT, f"{DEC_1 - DAY}\0{PARENT}\0feat: a")
    links = {commits[0]: 31, commits[1]: 31, commits[2]: 31, commits[3]: None}

    shipped = _shipped(tmp_path, pull_requests=FakePullRequests(links))

    assert shipped.changes == (
        Change(pr=31, first_commit_time=_at(DEC_1 - DAY), source="pull-request"),
        Change(pr=None, first_commit_time=_at(DEC_1), source="author-date"),
    )


def test_a_merge_commit_takes_its_number_from_the_lookup(tmp_path: Path, git: FakeGit) -> None:
    _one_change(git, "Merge branch 'topic'", parents=f"{PARENT} {SECOND}")
    git.on("log", "--format=%at", f"{PARENT}..{SECOND}", out=f"{DEC_1}\n")

    (change,) = _shipped(tmp_path, pull_requests=FakePullRequests({COMMIT: 12})).changes

    assert change == Change(pr=12, first_commit_time=_at(DEC_1), source="merge")


def test_two_merge_commits_of_one_pull_request_stay_two_changes(
    tmp_path: Path, git: FakeGit
) -> None:
    commits = _range_of(git, "Merge pull request #12 from o/t", "Merge pull request #12 from o/t")
    for sha in commits:
        git.commit(sha, "Merge pull request #12 from o/t", parents=f"{PARENT} {SECOND}")
    git.on("log", "--format=%at", f"{PARENT}..{SECOND}", out=f"{DEC_1}\n")

    shipped = _shipped(tmp_path, pull_requests=FakePullRequests(dict.fromkeys(commits, 12)))

    assert len(shipped.changes) == 2


def test_an_unavailable_lookup_falls_back_to_the_subject_with_one_warning(
    tmp_path: Path, git: FakeGit
) -> None:
    commits = _range_of(git, "fix: parser (#7)", "feat: squash with its number dropped", "docs: x")
    _pull_request(git, 7, PR_TIP, PARENT, f"{DEC_1 - DAY}\0{PARENT}\0fix: first try")
    lookup = FakePullRequests({}, unavailable_at=commits[0])

    shipped = _shipped(tmp_path, pull_requests=lookup)

    assert shipped.changes == (
        Change(pr=7, first_commit_time=_at(DEC_1 - DAY), source="pull-request"),
        Change(pr=None, first_commit_time=_at(DEC_1), source="unlinked"),
        Change(pr=None, first_commit_time=_at(DEC_1), source="unlinked"),
    )
    assert lookup.asked == [commits[0]]
    assert shipped.warnings == (
        "no pull request lookup (the token lacks the pull-requests: read permission), "
        "so a change is linked only by a (#N) or merge commit subject",
    )


def test_a_lookup_that_fails_midway_links_the_whole_range_by_subject(
    tmp_path: Path, git: FakeGit
) -> None:
    commits = _range_of(git, "feat: linked", "docs: after the failure")
    lookup = FakePullRequests({commits[0]: 5}, unavailable_at=commits[1])

    shipped = _shipped(tmp_path, pull_requests=lookup)

    assert [change.source for change in shipped.changes] == ["unlinked", "unlinked"]
    assert len(shipped.warnings) == 1


def test_a_subject_number_links_a_commit_the_lookup_found_nothing_for(
    tmp_path: Path, git: FakeGit
) -> None:
    _one_change(git, "fix: parser (#7)")
    _pull_request(git, 7, PR_TIP, PARENT, f"{DEC_1}\0{PARENT}\0fix: first try")

    (change,) = _shipped(tmp_path, pull_requests=FakePullRequests({COMMIT: None})).changes

    assert change == Change(pr=7, first_commit_time=_at(DEC_1), source="pull-request")


def test_interleaved_commits_of_rebase_merges_are_one_change_each(
    tmp_path: Path, git: FakeGit
) -> None:
    commits = _range_of(git, "feat: a1", "feat: b1", "feat: a2")
    _pull_request(git, 1, PR_TIP, PARENT, f"{DEC_1 - 2 * DAY}\0{PARENT}\0feat: a1")
    _pull_request(git, 2, SUB_TIP, PARENT, f"{DEC_1 - DAY}\0{PARENT}\0feat: b1")
    links: dict[str, int | None] = {commits[0]: 1, commits[1]: 2, commits[2]: 1}

    shipped = _shipped(tmp_path, pull_requests=FakePullRequests(links))

    assert shipped.changes == (
        Change(pr=1, first_commit_time=_at(DEC_1 - 2 * DAY), source="pull-request"),
        Change(pr=2, first_commit_time=_at(DEC_1 - DAY), source="pull-request"),
    )


def test_with_no_ref_from_the_ci_a_failed_lookup_fetches_no_pull_request(
    tmp_path: Path, git: FakeGit
) -> None:
    _one_change(git, "fix: parser (#7)")
    lookup = FakePullRequests({}, unavailable_at=COMMIT)

    (change,) = _shipped(tmp_path, pull_request_ref=None, pull_requests=lookup).changes

    assert change == Change(pr=7, first_commit_time=None, source="pull-request")


def test_a_lookup_on_a_guessed_branch_finding_nothing_proves_no_direct_push(
    tmp_path: Path, git: FakeGit
) -> None:
    commits = _range_of(git, "fix: parser (#7)", "feat: picked onto the release branch")
    _pull_request(git, 7, PR_TIP, PARENT, f"{DEC_1 - DAY}\0{PARENT}\0fix: first try")
    lookup = FakePullRequests(dict.fromkeys(commits), finds_direct_pushes=False)

    shipped = _shipped(tmp_path, pull_requests=lookup)

    assert shipped.changes == (
        Change(pr=7, first_commit_time=_at(DEC_1 - DAY), source="pull-request"),
        Change(pr=None, first_commit_time=_at(DEC_1), source="unlinked"),
    )
