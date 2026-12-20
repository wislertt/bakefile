import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from bake import context
from bakelib.utils import data_branch
from bakelib.utils.data_branch import (
    CommitIdentity,
    DataBranchError,
    ExistingPathsError,
    write_data_branch,
)

BRANCH = "bake-data"
TIP = "a" * 40
MOVED = "b" * 40
SCRUBBED = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_NAMESPACE",
    "GIT_CONFIG_PARAMETERS",
    "GIT_CONFIG_COUNT",
    "GIT_CONFIG_KEY_0",
    "GIT_CONFIG_VALUE_0",
    "GIT_SSH_COMMAND",
    "GIT_ASKPASS",
    "GIT_EXEC_PATH",
)
INDEX_COMMANDS = ("read-tree", "update-index", "write-tree")
FETCH_FIRST = f"To origin\n!\tc:refs/heads/{BRANCH}\t[rejected] (fetch first)\nDone"
GH013 = (
    f"To origin\n!\tc:refs/heads/{BRANCH}\t[remote rejected] "
    "(push declined due to repository rule violations)\nDone",
    f"remote: error: GH013: Repository rule violations found for refs/heads/{BRANCH}.",
)


class FakeGit:
    def __init__(
        self,
        *,
        tips: list[str | int | None] | None = None,
        pushes: list[str | tuple[str, str]] | None = None,
        tree: str = "new-tree",
        tip_tree: str = "old-tree",
        head: str | None = "main",
        default: str = "main",
        ref_format: tuple[int, str] | None = None,
        fails: str | None = None,
        fetch_failures: int = 0,
        listed: str = "",
        dropped: tuple[str, ...] = (),
        clobbered: tuple[str, ...] = (),
        extra: tuple[str, ...] = (),
        lookalike: bool = False,
        held: str = "",
    ) -> None:
        self.tips = tips if tips is not None else [TIP]
        self.pushes = pushes if pushes is not None else ["ok"]
        self.tree = tree
        self.tip_tree = tip_tree
        self.head = head
        self.default = default
        self.ref_format = ref_format
        self.fails = fails
        self.fetch_failures = fetch_failures
        self.listed = listed
        self.dropped = dropped
        self.clobbered = clobbered
        self.extra = extra
        self.lookalike = lookalike
        self.held = held
        self.added: list[str] = []
        self.removed: list[str] = []
        self.calls: list[tuple[list[str], dict, str | None]] = []

    def commands(self, name: str) -> list[list[str]]:
        return [args for args, _, _ in self.calls if args[0] == name]

    def stdin_of(self, name: str) -> list[str | None]:
        return [stdin for args, _, stdin in self.calls if args[0] == name]

    def __call__(self, cmd: list[str], **kwargs) -> subprocess.CompletedProcess[str]:
        assert cmd[:2] == ["git", "-c"] and cmd[3] == "-c"
        args = cmd[5:]
        handle = kwargs.get("stdin")
        stdin = handle.read().decode() if handle is not None else None
        self.calls.append((args, {"cmd": cmd, **kwargs}, stdin))
        if args[0] == self.fails:
            return done(128, stderr=f"fatal: {args[0]} broke")
        if args[0] == "fetch" and self.fetch_failures:
            self.fetch_failures -= 1
            return done(
                128, stderr="error: unable to write file .git/objects/65/65d8: Permission denied"
            )
        return self._answer(args, stdin or "")

    def _answer(self, args: list[str], stdin: str) -> subprocess.CompletedProcess[str]:
        match args[0]:
            case "check-ref-format":
                code, out = self.ref_format or (0, args[-1])
                return done(code, out + "\n")
            case "symbolic-ref":
                return done(1) if self.head is None else done(0, self.head + "\n")
            case "ls-remote" if "--symref" in args:
                return done(0, f"ref: refs/heads/{self.default}\tHEAD\n{TIP}\tHEAD\n")
            case "ls-remote":
                return self._tip()
            case "hash-object":
                return done(0, "".join(f"blob{n}\n" for n in range(len(stdin.splitlines()))))
            case "update-index" if "--index-info" in args:
                self.added = [entry.split("\t")[1] for entry in stdin.split("\0") if entry]
                return done()
            case "update-index" if "--force-remove" in args:
                self.removed = [path for path in stdin.split("\0") if path]
                return done()
            case "ls-tree" if self.tree in args:
                gone = {*self.removed, *self.dropped, *self.clobbered}
                paths = [*self.listed.split("\0"), *self.added, *self.extra]
                return done(
                    0,
                    "".join(
                        f"{path}\0" for path in dict.fromkeys(paths) if path and path not in gone
                    ),
                )
            case "ls-tree" if "--name-only" not in args:
                return done(0, self.held)
            case "ls-tree":
                return done(0, self.listed)
            case "write-tree":
                return done(0, self.tree + "\n")
            case "rev-parse":
                return done(0, self.tip_tree + "\n")
            case "commit-tree":
                return done(0, f"commit{len(self.commands('commit-tree'))}\n")
            case "push":
                return self._push()
            case _:
                return done()

    def _tip(self) -> subprocess.CompletedProcess[str]:
        tip = self.tips.pop(0) if len(self.tips) > 1 else self.tips[0]
        if isinstance(tip, int):
            return done(tip, stderr="fatal: could not read from remote")
        decoy = f"{MOVED}\trefs/heads/a/refs/heads/{BRANCH}\n" if self.lookalike else ""
        exact = f"{tip}\trefs/heads/{BRANCH}\n" if tip is not None else ""
        return done(0, decoy + exact) if decoy or exact else done(2)

    def _push(self) -> subprocess.CompletedProcess[str]:
        result = self.pushes.pop(0) if len(self.pushes) > 1 else self.pushes[0]
        if result == "ok":
            return done()
        stdout, stderr = result if isinstance(result, tuple) else (result, "")
        return done(1, stdout, stderr)


def done(code: int = 0, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], code, stdout, stderr)


@pytest.fixture
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    slept: list[float] = []
    monkeypatch.setattr(data_branch.time, "sleep", slept.append)
    return slept


@pytest.fixture
def source(tmp_path: Path) -> Path:
    path = tmp_path / "a.json"
    path.write_text("{}\n", encoding="utf-8")
    return path


def write(
    tmp_path: Path,
    fake: FakeGit,
    monkeypatch: pytest.MonkeyPatch,
    *,
    branch: str = BRANCH,
    add: dict[str, Path] | None = None,
    delete: Callable[[str], bool] | None = None,
    overwrite: bool = True,
) -> str | None:
    ctx = context(chdir=tmp_path)
    monkeypatch.setattr(ctx, "run", fake)
    return write_data_branch(
        ctx, branch, message="record", add=add, delete=delete, cwd=tmp_path, overwrite=overwrite
    )


def test_dry_run_runs_no_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path) -> None:
    fake = FakeGit()
    ctx = context(chdir=tmp_path, dry_run=True)
    monkeypatch.setattr(ctx, "run", fake)

    assert write_data_branch(ctx, BRANCH, message="record", add={"a.json": source}) is None
    assert fake.calls == []


@pytest.mark.parametrize(
    ("fake", "reason"),
    [
        (FakeGit(ref_format=(128, "")), "check-ref-format"),
        (FakeGit(ref_format=(0, "previous-branch")), "check-ref-format"),
        (FakeGit(head=BRANCH), "checked out"),
        (FakeGit(default=BRANCH), "default branch of origin"),
    ],
    ids=["invalid", "expanded", "checked-out", "default"],
)
def test_unsafe_branch_is_refused_before_any_push(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, fake: FakeGit, reason: str
) -> None:
    with pytest.raises(DataBranchError, match=reason):
        write(tmp_path, fake, monkeypatch, add={"a.json": source})

    assert fake.commands("push") == []


def test_first_write_makes_a_root_commit_and_pushes_without_force(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, sleeps: list[float]
) -> None:
    fake = FakeGit(tips=[None], head=None)

    commit = write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    assert commit == "commit1"
    assert fake.commands("fetch") == []
    assert fake.commands("read-tree") == [["read-tree", "--empty"]]
    assert fake.commands("commit-tree") == [["commit-tree", "new-tree", "-m", "record"]]
    assert fake.commands("push") == [
        ["push", "--porcelain", "origin", f"commit1:refs/heads/{BRANCH}"]
    ]
    assert fake.stdin_of("update-index") == ["100644 blob0\tdeploys/a.json\0"]
    assert sleeps == []


def test_blobs_are_hashed_without_filters(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit()

    write(tmp_path, fake, monkeypatch, add={"a.json": source})

    assert fake.commands("hash-object") == [["hash-object", "-w", "--no-filters", "--stdin-paths"]]
    assert fake.stdin_of("hash-object") == [f"{source}\n"]


def test_every_git_call_runs_with_a_scrubbed_environment_and_no_hooks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit()
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "remote.origin.pushurl")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "/elsewhere")

    write(tmp_path, fake, monkeypatch, add={"a.json": source})

    for args, kwargs, _ in fake.calls:
        env = kwargs["env"]
        assert all(env[name] is None for name in SCRUBBED)
        assert env["GIT_COMMITTER_NAME"] == env["GIT_AUTHOR_NAME"] == "bake"
        if args[0] in INDEX_COMMANDS:
            assert Path(env["GIT_INDEX_FILE"]).name == "index"
        else:
            assert env["GIT_INDEX_FILE"] is None
        assert kwargs["cmd"][2].startswith("core.hooksPath=")
        assert kwargs["cmd"][4] == "core.fsmonitor=false"
        assert kwargs["check"] is False


def test_the_commit_carries_the_given_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit()
    ctx = context(chdir=tmp_path)
    monkeypatch.setattr(ctx, "run", fake)
    identity = CommitIdentity("ci-bot", "ci-bot@example.com")

    write_data_branch(
        ctx, BRANCH, message="record", add={"a.json": source}, cwd=tmp_path, identity=identity
    )

    (commit,) = [kwargs["env"] for args, kwargs, _ in fake.calls if args[0] == "commit-tree"]
    assert (commit["GIT_AUTHOR_NAME"], commit["GIT_COMMITTER_EMAIL"]) == identity


def test_later_write_builds_on_the_fetched_tip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit()

    write(tmp_path, fake, monkeypatch, add={"a.json": source})

    assert fake.commands("fetch") == [
        ["fetch", "--quiet", "--no-tags", "--no-write-fetch-head", "origin", TIP]
    ]
    assert fake.commands("read-tree") == [["read-tree", TIP]]
    assert fake.commands("commit-tree") == [["commit-tree", "new-tree", "-p", TIP, "-m", "record"]]


def test_only_the_exact_branch_ref_is_taken_as_the_tip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit(lookalike=True)

    write(tmp_path, fake, monkeypatch, add={"a.json": source})

    assert fake.commands("read-tree") == [["read-tree", TIP]]


def test_lookalike_ref_alone_counts_as_an_absent_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit(tips=[None], lookalike=True)

    write(tmp_path, fake, monkeypatch, add={"a.json": source})

    assert fake.commands("fetch") == []
    assert fake.commands("read-tree") == [["read-tree", "--empty"]]


def test_path_git_drops_from_the_tree_fails_before_any_push(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit(dropped=("../x",))

    with pytest.raises(DataBranchError, match=r"not a valid path in a git tree: \.\./x"):
        write(tmp_path, fake, monkeypatch, add={"a.json": source, "../x": source})

    assert fake.commands("commit-tree") == []
    assert fake.commands("push") == []


def test_tip_path_git_drops_from_the_tree_fails_before_any_push(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit(listed="deploys\0keep.json\0", clobbered=("deploys",))

    with pytest.raises(DataBranchError, match=r"git removed paths not asked for: deploys\n"):
        write(tmp_path, fake, monkeypatch, add={"deploys/x.json": source})

    assert fake.commands("commit-tree") == []
    assert fake.commands("push") == []


def test_path_git_adds_to_the_tree_unasked_fails_before_any_push(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit(extra=("stray",))

    with pytest.raises(DataBranchError, match=r"git added paths not asked for: stray\n"):
        write(tmp_path, fake, monkeypatch, add={"a.json": source})

    assert fake.commands("push") == []


def test_add_and_delete_together_pass_the_tree_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit(listed="old/a.json\0keep/b.json\0")

    commit = write(
        tmp_path, fake, monkeypatch, add={"new.json": source}, delete=lambda p: p.startswith("old/")
    )

    assert commit == "commit1"
    assert fake.commands("ls-tree")[-1] == ["ls-tree", "-r", "-z", "--name-only", "new-tree"]


def test_delete_predicate_removes_only_matched_paths_of_the_tip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeGit(listed="old/a.json\0keep/b.json\0old/c.json\0")

    write(tmp_path, fake, monkeypatch, delete=lambda path: path.startswith("old/"))

    assert fake.commands("update-index") == [["update-index", "--force-remove", "-z", "--stdin"]]
    assert fake.stdin_of("update-index") == ["old/a.json\0old/c.json\0"]


def test_delete_predicate_matching_nothing_updates_no_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeGit(listed="keep/b.json\0", tree="old-tree")

    assert write(tmp_path, fake, monkeypatch, delete=lambda _: False) is None
    assert fake.commands("update-index") == []


def test_unchanged_tree_creates_no_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit(tree="same", tip_tree="same")

    assert write(tmp_path, fake, monkeypatch, add={"a.json": source}) is None
    assert fake.commands("commit-tree") == []
    assert fake.commands("push") == []


def test_without_overwrite_a_path_the_tip_holds_with_other_content_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit(held="100644 blob other\tdeploys/a.json\x00100644 blob x\tdeploys/b.json\0")

    with pytest.raises(ExistingPathsError, match=r"deploys/a\.json") as refused:
        write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source}, overwrite=False)

    assert refused.value.paths == ["deploys/a.json"]
    assert fake.commands("push") == []


def test_without_overwrite_a_path_the_tip_holds_with_the_same_content_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit(held="100644 blob blob0\tdeploys/a.json\0")

    assert write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source}, overwrite=False)
    assert ["ls-tree", "-r", "-z", TIP] in fake.commands("ls-tree")


def test_without_overwrite_a_first_write_lists_no_tip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit(tips=[None], head=None)

    assert write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source}, overwrite=False)
    assert fake.commands("ls-tree") == [["ls-tree", "-r", "-z", "--name-only", "new-tree"]]


def test_overwrite_by_default_lists_no_held_content(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit(held="100644 blob other\tdeploys/a.json\0")

    assert write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})
    assert ["ls-tree", "-r", "-z", TIP] not in fake.commands("ls-tree")


def test_absent_branch_with_nothing_to_add_runs_no_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeGit(tips=[None])

    assert write(tmp_path, fake, monkeypatch, delete=lambda _: True) is None
    assert fake.commands("read-tree") == []
    assert fake.commands("push") == []


def test_stale_tip_rejection_rebuilds_from_the_new_tip_with_jitter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, sleeps: list[float]
) -> None:
    fake = FakeGit(tips=[TIP, MOVED], pushes=[FETCH_FIRST, "ok"])

    assert write(tmp_path, fake, monkeypatch, add={"a.json": source}) == "commit2"
    assert [args[1] for args in fake.commands("read-tree")] == [TIP, MOVED]
    assert len(sleeps) == 1
    assert 0 <= sleeps[0] <= 0.5


def test_jitter_is_drawn_between_zero_and_half_a_second(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, sleeps: list[float]
) -> None:
    bounds: list[tuple[float, float]] = []
    monkeypatch.setattr(data_branch.random, "uniform", lambda a, b: bounds.append((a, b)) or b)
    fake = FakeGit(pushes=["!\tc\t[rejected] (non-fast-forward)", "ok"])

    write(tmp_path, fake, monkeypatch, add={"a.json": source})

    assert bounds == [(0, 0.5)]
    assert sleeps == [0.5]


def test_gives_up_after_ten_attempts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, sleeps: list[float]
) -> None:
    fake = FakeGit(pushes=[FETCH_FIRST])

    with pytest.raises(
        DataBranchError, match="still rejected after 10 tries as the branch tip kept moving"
    ):
        write(tmp_path, fake, monkeypatch, add={"a.json": source})

    assert len(fake.commands("push")) == 10
    assert len(sleeps) == 9


@pytest.mark.usefixtures("sleeps")
def test_remote_rejection_after_the_tip_moved_is_retried(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    lost = f"!\tc:refs/heads/{BRANCH}\t[remote rejected] (incorrect old value provided)"
    fake = FakeGit(tips=[TIP, MOVED], pushes=[lost, "ok"])

    assert write(tmp_path, fake, monkeypatch, add={"a.json": source}) == "commit2"
    assert len(fake.commands("push")) == 2


def test_ruleset_rejection_stops_at_once_naming_branch_and_setting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, sleeps: list[float]
) -> None:
    fake = FakeGit(pushes=[GH013])

    with pytest.raises(DataBranchError) as raised:
        write(tmp_path, fake, monkeypatch, add={"a.json": source})

    message = str(raised.value)
    assert f"branch '{BRANCH}'" in message
    assert "`bake_data_branch`" in message
    assert "push declined due to repository rule violations" in message
    assert "GH013: Repository rule violations found" in message
    assert raised.value.branch == BRANCH
    assert len(fake.commands("push")) == 1
    assert sleeps == []


def test_unreachable_remote_stops_with_git_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit(tips=[128])

    with pytest.raises(DataBranchError, match="could not read from remote"):
        write(tmp_path, fake, monkeypatch, add={"a.json": source})


def test_failed_plumbing_command_stops_with_git_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit(fails="commit-tree")

    with pytest.raises(DataBranchError, match="git commit-tree failed: fatal: commit-tree broke"):
        write(tmp_path, fake, monkeypatch, add={"a.json": source})


def test_failed_fetch_is_retried_with_jitter_and_lands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, sleeps: list[float]
) -> None:
    fake = FakeGit(fetch_failures=2)

    assert write(tmp_path, fake, monkeypatch, add={"a.json": source}) == "commit1"
    assert len(fake.commands("fetch")) == 3
    assert len(sleeps) == 2
    assert all(0 <= slept <= 0.5 for slept in sleeps)


def test_fetch_failing_every_try_stops_with_git_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, sleeps: list[float]
) -> None:
    fake = FakeGit(fails="fetch")

    with pytest.raises(DataBranchError, match="git fetch failed: fatal: fetch broke"):
        write(tmp_path, fake, monkeypatch, add={"a.json": source})

    assert len(fake.commands("fetch")) == 10
    assert len(sleeps) == 9
    assert fake.commands("push") == []
