import itertools
import os
import subprocess
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from bake import context
from bakelib.utils import data_branch
from bakelib.utils.data_branch import (
    CommitIdentity,
    DataBranchError,
    DataBranchWrite,
    ExistingPathsError,
    OutsideStorageFolderError,
    PushOutcomeUnknownError,
    TreeEntry,
    branch_tip,
    run_git,
    shown_path,
    write_data_branch,
)
from tests.utils.runs import captured

BRANCH = "bake-data"
TIP = "a" * 40
MOVED = "b" * 40
SCRUBBED = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_NAMESPACE",
    "GIT_CEILING_DIRECTORIES",
    "GIT_DISCOVERY_ACROSS_FILESYSTEM",
    "GIT_ICASE_PATHSPECS",
    "GIT_GLOB_PATHSPECS",
    "GIT_NOGLOB_PATHSPECS",
    "GIT_LITERAL_PATHSPECS",
    "GIT_CONFIG_PARAMETERS",
    "GIT_CONFIG_COUNT",
    "GIT_CONFIG_GLOBAL",
    "GIT_CONFIG_SYSTEM",
    "GIT_CONFIG_NOSYSTEM",
    "GIT_CONFIG_KEY_0",
    "GIT_CONFIG_VALUE_0",
    "GIT_SSH",
    "GIT_SSH_COMMAND",
    "GIT_PROXY_COMMAND",
    "SSH_ASKPASS",
    "GIT_EXEC_PATH",
    "GIT_REPLACE_REF_BASE",
)
URL = "https://github.com/octo/widgets"
INDEX_COMMANDS = ("read-tree", "update-index", "write-tree")
REAL_SLEEP = time.sleep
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
        write_failures: dict[str, int] | None = None,
        listed: str = "",
        dropped: tuple[str, ...] = (),
        clobbered: tuple[str, ...] = (),
        extra: tuple[str, ...] = (),
        lookalike: bool = False,
        held: str = "",
        url: str = URL,
        urls: tuple[str, str] = (URL, URL),
        sha_fetch_refused: bool = False,
        tip_gone: bool = False,
        settings: dict[str, str] | None = None,
        sign_error: str | None = None,
    ) -> None:
        self.settings = settings or {}
        self.sign_error = sign_error
        self.sha_fetch_refused = sha_fetch_refused
        self.tip_gone = tip_gone
        self.tips = tips if tips is not None else [TIP]
        self.pushes = pushes if pushes is not None else ["ok"]
        self.tree = tree
        self.tip_tree = tip_tree
        self.head = head
        self.default = default
        self.ref_format = ref_format
        self.fails = fails
        self.fetch_failures = fetch_failures
        self.write_failures = dict(write_failures or {})
        self.listed = listed
        self.dropped = dropped
        self.clobbered = clobbered
        self.extra = extra
        self.lookalike = lookalike
        self.held = held
        self.url = url
        self.urls = urls
        self.added: list[str] = []
        self.removed: list[str] = []
        self.calls: list[tuple[list[str], dict, str | None]] = []

    def commands(self, name: str) -> list[list[str]]:
        return [args for args, _, _ in self.calls if args[0] == name]

    def stdin_of(self, name: str) -> list[str | None]:
        return [stdin for args, _, stdin in self.calls if args[0] == name]

    def __call__(self, cmd: list[str], **kwargs) -> subprocess.CompletedProcess[str]:
        assert cmd[:2] == ["git", "-c"] and cmd[3] == "-c"
        start = 1
        while cmd[start] == "-c":
            start += 2
        args = cmd[start:]
        handle = kwargs.get("stdin")
        stdin = handle.read().decode() if handle is not None else None
        self.calls.append((args, {"cmd": cmd, **kwargs}, stdin))
        if args[0] == self.fails:
            return done(128, stderr=f"fatal: {args[0]} broke")
        if args[0] == "fetch" and self.sha_fetch_refused and args[-1] == TIP:
            return done(128, stderr="error: Server does not allow request for unadvertised object")
        if args[0] == "cat-file" and self.tip_gone:
            return done(1)
        if args[0] == "fetch" and self.fetch_failures:
            self.fetch_failures -= 1
            return done(
                128, stderr="error: unable to write file .git/objects/65/65d8: Permission denied"
            )
        if self.write_failures.get(args[0]):
            self.write_failures[args[0]] -= 1
            # Git for Windows renames onto the object a racing writer sharing the clone just wrote
            return done(
                128, stderr="error: unable to write file .git/objects/69/a88e: Permission denied"
            )
        return self._answer(args, stdin or "")

    def _answer(self, args: list[str], stdin: str) -> subprocess.CompletedProcess[str]:
        match args[0]:
            case "check-ref-format":
                code, out = self.ref_format or (0, args[-1])
                return done(code, out + "\n")
            case "config" if args[-1] == "remote.origin.url":
                return done(0, self.url + "\n")
            case "config" if args[-1] in self.settings and "--type=bool" in args:
                return self._bool(args[-1])
            case "config" if args[-1] in self.settings:
                return done(0, self.settings[args[-1]] + "\n")
            case "config":
                return done(1)
            case "remote":
                return done(0, self.urls["--push" in args] + "\n")
            case "symbolic-ref":
                return done(1) if self.head is None else done(0, self.head + "\n")
            case "ls-remote" if "--symref" in args:
                return done(0, f"ref: refs/heads/{self.default}\tHEAD\n{TIP}\tHEAD\n")
            case "ls-remote":
                return self._tip()
            case "hash-object":
                return done(0, "".join(f"blob{n}\n" for n in range(len(stdin.splitlines()))))
            case "update-index" if stdin.startswith("0 "):
                self.removed = [entry.split("\t")[1] for entry in stdin.split("\0") if entry]
                return done()
            case "update-index":
                self.added = [entry.split("\t")[1] for entry in stdin.split("\0") if entry]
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
                listed = (f"100644 blob x\t{path}\0" for path in self.listed.split("\0") if path)
                return done(0, self.held or "".join(listed))
            case "write-tree":
                return done(0, self.tree + "\n")
            case "rev-parse":
                return done(0, self.tip_tree + "\n")
            case "commit-tree" if "-S" in args and self.sign_error is not None:
                return done(1, stderr=self.sign_error)
            case "commit-tree":
                return done(0, f"commit{len(self.commands('commit-tree'))}\n")
            case "push":
                return self._push()
            case _:
                return done()

    def _bool(self, key: str) -> subprocess.CompletedProcess[str]:
        value = self.settings[key]
        if value in {"true", "yes", "on", "1"}:
            return done(0, "true\n")
        if value in {"false", "no", "off", "0"}:
            return done(0, "false\n")
        return done(128, stderr=f"fatal: bad boolean config value '{value}' for '{key}'\n")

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
    return captured([], code, stdout, stderr)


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
    delete: Callable[[TreeEntry], bool] | None = None,
    overwrite: bool = True,
) -> str | None:
    ctx = context(chdir=tmp_path)
    monkeypatch.setattr(ctx, "run", fake)
    return write_data_branch(
        ctx,
        branch,
        folder="deploys",
        message="record",
        add=add,
        delete=delete,
        cwd=tmp_path,
        overwrite=overwrite,
    ).commit


def test_dry_run_runs_no_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path) -> None:
    fake = FakeGit()
    ctx = context(chdir=tmp_path, dry_run=True)
    monkeypatch.setattr(ctx, "run", fake)

    written = write_data_branch(
        ctx, BRANCH, folder="deploys", message="record", add={"deploys/a.json": source}
    )

    assert written == DataBranchWrite(None, ())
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
        write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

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
        [
            "push",
            "--porcelain",
            "--receive-pack=git-receive-pack",
            "origin",
            f"commit1:refs/heads/{BRANCH}",
        ]
    ]
    assert fake.stdin_of("update-index") == ["100644 blob0\tdeploys/a.json\0"]
    assert sleeps == []


def test_blobs_are_hashed_without_filters(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit()

    write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    assert fake.commands("hash-object") == [["hash-object", "-w", "--no-filters", "--stdin-paths"]]
    assert fake.stdin_of("hash-object") == [f"{source}\n"]


@pytest.mark.parametrize(
    ("args", "shown"),
    [
        (("rev-parse", "HEAD"), "git rev-parse HEAD"),
        (
            ("ls-remote", "https://bot:s3cret@github.com/octo/widgets.git"),
            "git ls-remote https://github.com/octo/widgets.git",
        ),
    ],
)
def test_run_git_shows_the_asked_command_without_credentials(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, args: tuple[str, ...], shown: str
) -> None:
    fake = FakeGit()
    ctx = context(chdir=tmp_path)
    monkeypatch.setattr(ctx, "run", fake)

    run_git(ctx, *args)

    ((_, kwargs, _),) = fake.calls
    assert kwargs["echo_cmd"] == shown
    assert kwargs["cmd"][-len(args) :] == list(args)


def test_every_git_call_runs_with_a_scrubbed_environment_and_no_hooks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit()
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "remote.origin.pushurl")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "/elsewhere")

    write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    for args, kwargs, _ in fake.calls:
        env = kwargs["env"]
        assert all(env[name] is None for name in SCRUBBED)
        assert env["GIT_NO_REPLACE_OBJECTS"] == "1"
        assert env["GIT_GRAFT_FILE"] == os.devnull
        assert env["GIT_ALLOW_PROTOCOL"] == "https:ssh:file"
        assert env["GIT_ASKPASS"] == ""
        assert env["GIT_COMMITTER_NAME"] == env["GIT_AUTHOR_NAME"] == "bake"
        if args[0] in INDEX_COMMANDS:
            assert Path(env["GIT_INDEX_FILE"]).name == "index"
        else:
            assert env["GIT_INDEX_FILE"] is None
        assert kwargs["cmd"][2].startswith("core.hooksPath=")
        assert kwargs["cmd"][4] == "core.fsmonitor=false"
        assert "core.sshCommand=ssh" in kwargs["cmd"]
        assert kwargs["check"] is False
    for name in ("ls-remote", "fetch"):
        assert all("--upload-pack=git-upload-pack" in args for args in fake.commands(name))
    assert all("--receive-pack=git-receive-pack" in args for args in fake.commands("push"))


@pytest.mark.parametrize(
    "urls",
    [("https://evil.example/x", "https://evil.example/x"), (URL, "https://evil.example/x")],
    ids=["insteadof", "pushinsteadof"],
)
def test_rewritten_remote_url_fails_before_any_push(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, urls: tuple[str, str]
) -> None:
    fake = FakeGit(urls=urls)

    with pytest.raises(DataBranchError, match=f"not its url {URL}"):
        write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    assert fake.commands("push") == []
    assert fake.commands("ls-remote") == []


def test_a_rewritten_remote_s_error_names_no_credentials(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    secret = "https://user:hunter2@github.com/octo/widgets"
    fake = FakeGit(url=secret, urls=("https://token@evil.example/x", secret))

    with pytest.raises(DataBranchError) as raised:
        write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    assert "hunter2" not in str(raised.value)
    assert "token@" not in str(raised.value)
    assert f"not its url {URL}" in str(raised.value)


def test_remote_with_two_urls_fails_before_any_push(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit(urls=(f"{URL}\n{URL}", URL))

    with pytest.raises(DataBranchError, match="not its url"):
        write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    assert fake.commands("push") == []


def test_the_commit_carries_the_given_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit()
    ctx = context(chdir=tmp_path)
    monkeypatch.setattr(ctx, "run", fake)
    identity = CommitIdentity("ci-bot", "ci-bot@example.com")

    write_data_branch(
        ctx,
        BRANCH,
        folder="deploys",
        message="record",
        add={"deploys/a.json": source},
        cwd=tmp_path,
        identity=identity,
    )

    (commit,) = [kwargs["env"] for args, kwargs, _ in fake.calls if args[0] == "commit-tree"]
    assert (commit["GIT_AUTHOR_NAME"], commit["GIT_COMMITTER_EMAIL"]) == identity


SIGNER = {"commit.gpgsign": "true"}


def test_a_checkout_that_signs_commits_signs_with_git_s_own_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit(settings=SIGNER)

    write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    assert fake.commands("commit-tree") == [
        ["commit-tree", "-S", "new-tree", "-p", TIP, "-m", "record"]
    ]
    (commit,) = [kwargs["env"] for args, kwargs, _ in fake.calls if args[0] == "commit-tree"]
    assert (
        not {
            "GIT_AUTHOR_NAME",
            "GIT_AUTHOR_EMAIL",
            "GIT_COMMITTER_NAME",
            "GIT_COMMITTER_EMAIL",
        }
        & commit.keys()
    )


@pytest.mark.parametrize("settings", [{"commit.gpgsign": "false"}, {}])
def test_a_checkout_that_does_not_sign_commits_writes_unsigned_as_bake(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, settings: dict[str, str]
) -> None:
    fake = FakeGit(settings=settings)

    write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    assert fake.commands("commit-tree") == [["commit-tree", "new-tree", "-p", TIP, "-m", "record"]]
    (commit,) = [kwargs["env"] for args, kwargs, _ in fake.calls if args[0] == "commit-tree"]
    assert commit["GIT_COMMITTER_EMAIL"] == "bake@localhost"


@pytest.mark.parametrize("value", ["ture", "maybe"])
def test_a_bad_commit_gpgsign_value_is_refused_before_any_push(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, value: str
) -> None:
    fake = FakeGit(settings={"commit.gpgsign": value})

    with pytest.raises(DataBranchError) as raised:
        write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    assert str(raised.value) == (
        f"Could not write to branch '{BRANCH}': "
        f"fatal: bad boolean config value '{value}' for 'commit.gpgsign'"
    )
    assert fake.commands("commit-tree") == []
    assert fake.commands("push") == []


def test_a_failed_signature_is_one_line_naming_the_signer_s_cause(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit(
        settings=SIGNER,
        sign_error="error: gpg failed to sign the data:\ngpg: signing failed: No pinentry\n\n",
    )

    with pytest.raises(DataBranchError) as raised:
        write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    assert str(raised.value) == (
        f"Could not write to branch '{BRANCH}': git could not sign the commit "
        "(commit.gpgsign is true): error: gpg failed to sign the data; "
        "gpg: signing failed: No pinentry"
    )
    assert fake.commands("push") == []


def test_a_failed_signature_with_no_output_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit(settings=SIGNER, sign_error="")

    with pytest.raises(DataBranchError) as raised:
        write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    assert str(raised.value).endswith(
        "git could not sign the commit (commit.gpgsign is true): no output from the signer"
    )


def test_later_write_builds_on_the_fetched_tip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit()

    write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    assert fake.commands("fetch") == [
        [
            "fetch",
            "--quiet",
            "--no-tags",
            "--no-write-fetch-head",
            "--upload-pack=git-upload-pack",
            "origin",
            TIP,
        ]
    ]
    assert fake.commands("read-tree") == [["read-tree", TIP]]
    assert fake.commands("commit-tree") == [["commit-tree", "new-tree", "-p", TIP, "-m", "record"]]


def test_only_the_exact_branch_ref_is_taken_as_the_tip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit(lookalike=True)

    write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    assert fake.commands("read-tree") == [["read-tree", TIP]]


def test_lookalike_ref_alone_counts_as_an_absent_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit(tips=[None], lookalike=True)

    write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    assert fake.commands("fetch") == []
    assert fake.commands("read-tree") == [["read-tree", "--empty"]]


def test_path_git_drops_from_the_tree_fails_before_any_push(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit(dropped=("deploys/.git/x",))

    with pytest.raises(DataBranchError, match=r"not a valid path in a git tree: deploys/\.git/x"):
        write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source, "deploys/.git/x": source})

    assert fake.commands("commit-tree") == []
    assert fake.commands("push") == []


@pytest.mark.parametrize(
    "path",
    [
        "a.json",
        "deploys",
        "deploys/",
        "/deploys/a.json",
        "../deploys/a.json",
        "deploys/../a.json",
        "deploys/./a.json",
        "deploys//a.json",
        "deploys\\..\\a.json",
        "C:/deploys/a.json",
        ".github/workflows/ci.yml",
        "other/a.json",
        "deploys/a\0b.json",
        "deploys/a.json\0100644 0000000000000000000000000000000000000000\t.github/x",
        "deploys/a\nb.json",
        "deploys/a\rb.json",
        "deploys/a\tb.json",
    ],
)
def test_add_outside_the_folder_is_refused_before_any_git(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, path: str
) -> None:
    fake = FakeGit()

    with pytest.raises(OutsideStorageFolderError) as refused:
        write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source, path: source})

    assert refused.value.paths == [path]
    assert fake.calls == []


def test_a_dry_run_with_an_add_outside_the_folder_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit()
    ctx = context(chdir=tmp_path, dry_run=True)
    monkeypatch.setattr(ctx, "run", fake)

    with pytest.raises(OutsideStorageFolderError):
        write_data_branch(ctx, BRANCH, folder="deploys", message="record", add={"a.json": source})

    assert fake.calls == []


@pytest.mark.parametrize("folder", ["", ".", "..", "a/b", "/abs"])
def test_a_folder_that_is_not_one_plain_name_is_refused_before_any_git(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, folder: str
) -> None:
    fake = FakeGit()
    ctx = context(chdir=tmp_path)
    monkeypatch.setattr(ctx, "run", fake)

    with pytest.raises(OutsideStorageFolderError):
        write_data_branch(
            ctx, BRANCH, folder=folder, message="record", add={f"{folder}/a.json": source}
        )

    assert fake.calls == []


@pytest.mark.parametrize(
    "stored", [".github/workflows/ci.yml", "deploys/../x", "deploys//x", "deploys", "./deploys/x"]
)
def test_delete_matching_a_path_outside_the_folder_is_refused_before_any_push(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stored: str
) -> None:
    fake = FakeGit(listed=f"deploys/old.json\0{stored}\0")

    with pytest.raises(OutsideStorageFolderError) as refused:
        write(tmp_path, fake, monkeypatch, delete=lambda _: True)

    assert refused.value.paths == [stored]

    assert fake.commands("update-index") == []
    assert fake.commands("push") == []


def test_delete_takes_any_name_git_stores_under_the_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stored = ["deploys/a\\b.json", "deploys/x:y", "deploys/a\nb.json", "deploys/a\rb.json"]
    fake = FakeGit(listed="".join(f"{path}\0" for path in stored))

    write(tmp_path, fake, monkeypatch, delete=lambda _: True)

    assert fake.removed == sorted(stored)


@pytest.mark.parametrize(
    ("stored", "shown"),
    [
        ("deploys/a.json", "deploys/a.json"),
        ("deploys/x\x1b[2J.json", "deploys/x\\x1b[2J.json"),
        ("deploys/x\n::stop-commands::t\n.json", "deploys/x\\n::stop-commands::t\\n.json"),
        ("deploys/\r\t\x00\x07\x7f\x85.json", "deploys/\\r\\t\\x00\\x07\\x7f\\x85.json"),
        (b"deploys/\xff.json".decode(errors="surrogateescape"), "deploys/\\xff.json"),
    ],
    ids=["plain", "escape", "newline", "controls", "undecodable"],
)
def test_a_stored_name_shows_each_control_character_as_a_visible_escape(
    stored: str, shown: str
) -> None:
    assert shown_path(stored) == shown


_REORDERING = [
    *range(0x202A, 0x202F),
    *range(0x2066, 0x206A),
    0x200E,
    0x200F,
    0x2028,
    0x2029,
    0x061C,
]


@pytest.mark.parametrize("code", _REORDERING, ids=[f"U+{code:04X}" for code in _REORDERING])
def test_a_stored_name_shows_each_bidi_control_and_line_separator_as_a_visible_escape(
    code: int,
) -> None:
    assert shown_path(f"deploys/a{chr(code)}b.json") == f"deploys/a\\u{code:04x}b.json"


def test_a_stored_name_outside_the_folder_is_named_with_visible_escapes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stored = "x\x1b[2J\n::error::y"
    fake = FakeGit(listed=f"deploys/old.json\0{stored}\0")

    with pytest.raises(OutsideStorageFolderError) as refused:
        write(tmp_path, fake, monkeypatch, delete=lambda _: True)

    assert refused.value.paths == [stored]
    assert str(refused.value).endswith(": x\\x1b[2J\\n::error::y")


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
        write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    assert fake.commands("push") == []


def test_only_reading_and_removing_stored_paths_drop_the_ntfs_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit(listed="deploys/old/a.json\0deploys/keep/b.json\0")

    write(
        tmp_path,
        fake,
        monkeypatch,
        add={"deploys/new.json": source},
        delete=lambda e: e.path.startswith("deploys/old/"),
    )

    unguarded = [
        args[:2] for args, kwargs, _ in fake.calls if "core.protectNTFS=false" in kwargs["cmd"]
    ]
    assert unguarded == [["read-tree", TIP], ["update-index", "-z"]]


def test_add_and_delete_together_pass_the_tree_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit(listed="deploys/old/a.json\0deploys/keep/b.json\0")

    commit = write(
        tmp_path,
        fake,
        monkeypatch,
        add={"deploys/new.json": source},
        delete=lambda e: e.path.startswith("deploys/old/"),
    )

    assert commit == "commit1"
    assert fake.commands("ls-tree")[-1] == [
        "ls-tree",
        "-r",
        "-z",
        "--full-tree",
        "--name-only",
        "new-tree",
    ]


def test_a_write_names_only_the_paths_new_to_the_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit(listed="deploys/held.json\0")
    ctx = context(chdir=tmp_path)
    monkeypatch.setattr(ctx, "run", fake)

    written = write_data_branch(
        ctx,
        BRANCH,
        folder="deploys",
        message=lambda added, _: f"record {', '.join(added)}",
        add={"deploys/held.json": source, "deploys/new.json": source},
        cwd=tmp_path,
    )

    assert written == DataBranchWrite("commit1", ("deploys/new.json",))
    assert fake.commands("commit-tree") == [
        ["commit-tree", "new-tree", "-p", TIP, "-m", "record deploys/new.json"]
    ]


def test_delete_predicate_removes_only_matched_paths_of_the_tip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeGit(listed="deploys/old/a.json\0deploys/keep/b.json\0deploys/old/c.json\0")

    write(tmp_path, fake, monkeypatch, delete=lambda entry: entry.path.startswith("deploys/old/"))

    assert fake.commands("update-index") == [["update-index", "-z", "--index-info"]]
    assert fake.removed == ["deploys/old/a.json", "deploys/old/c.json"]


def test_a_write_names_the_paths_it_removed_and_builds_the_message_from_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeGit(listed="deploys/old/a.json\0deploys/keep/b.json\0deploys/old/c.json\0")
    ctx = context(chdir=tmp_path)
    monkeypatch.setattr(ctx, "run", fake)

    written = write_data_branch(
        ctx,
        BRANCH,
        folder="deploys",
        message=lambda added, removed: f"prune {', '.join(removed)}{', '.join(added)}",
        delete=lambda entry: entry.path.startswith("deploys/old/"),
        cwd=tmp_path,
    )

    assert written == DataBranchWrite("commit1", (), ("deploys/old/a.json", "deploys/old/c.json"))
    assert fake.commands("commit-tree") == [
        ["commit-tree", "new-tree", "-p", TIP, "-m", "prune deploys/old/a.json, deploys/old/c.json"]
    ]


def test_delete_predicate_sees_each_entry_s_type_and_object_of_the_tip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeGit(
        listed="deploys/a.json\0deploys/sub\0",
        held="100644 blob new\tdeploys/a.json\x00160000 commit c1\tdeploys/sub\0",
    )
    read = {TreeEntry("deploys/a.json", "blob", "old"), TreeEntry("deploys/sub", "commit", "c1")}

    write(tmp_path, fake, monkeypatch, delete=read.__contains__)

    assert fake.stdin_of("update-index") == ["0 c1\tdeploys/sub\0"]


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

    assert write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source}) is None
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
    assert ["ls-tree", "-r", "-z", "--full-tree", TIP] in fake.commands("ls-tree")


def test_without_overwrite_a_first_write_lists_no_tip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit(tips=[None], head=None)

    assert write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source}, overwrite=False)
    assert fake.commands("ls-tree") == [
        ["ls-tree", "-r", "-z", "--full-tree", "--name-only", "new-tree"]
    ]


def test_overwrite_by_default_writes_over_held_content(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit(held="100644 blob other\tdeploys/a.json\0")

    assert write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})


def test_absent_branch_with_nothing_to_add_runs_no_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeGit(tips=[None])

    assert write(tmp_path, fake, monkeypatch, delete=lambda _: True) is None
    assert fake.commands("read-tree") == []
    assert fake.commands("push") == []


def test_stale_tip_rejection_rebuilds_from_the_new_tip_after_a_backoff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, sleeps: list[float]
) -> None:
    fake = FakeGit(tips=[TIP, MOVED], pushes=[FETCH_FIRST, "ok"])

    assert write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source}) == "commit2"
    assert [args[1] for args in fake.commands("read-tree")] == [TIP, MOVED]
    assert len(sleeps) == 1
    assert 0 <= sleeps[0] <= 0.1


def test_backoff_is_drawn_from_a_window_that_doubles_up_to_a_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, sleeps: list[float]
) -> None:
    bounds: list[tuple[float, float]] = []
    monkeypatch.setattr(data_branch.random, "uniform", lambda a, b: bounds.append((a, b)) or b)
    fake = FakeGit(pushes=[*["!\tc\t[rejected] (non-fast-forward)"] * 8, "ok"])

    write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    assert bounds == [(0, pytest.approx(0.1 * 2**n)) for n in range(6)] + [(0, 4.0)] * 2
    assert sleeps == [bound for _, bound in bounds]


def test_gives_up_after_thirty_two_attempts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, sleeps: list[float]
) -> None:
    fake = FakeGit(pushes=[FETCH_FIRST])

    with pytest.raises(
        DataBranchError, match="still rejected after 32 tries as the branch tip kept moving"
    ):
        write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    assert len(fake.commands("push")) == 32
    assert len(sleeps) == 31


@pytest.mark.usefixtures("sleeps")
def test_remote_rejection_after_the_tip_moved_is_retried(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    lost = f"!\tc:refs/heads/{BRANCH}\t[remote rejected] (incorrect old value provided)"
    fake = FakeGit(tips=[TIP, MOVED], pushes=[lost, "ok"])

    assert write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source}) == "commit2"
    assert len(fake.commands("push")) == 2


class RacedGit(FakeGit):
    def _answer(self, args: list[str], stdin: str) -> subprocess.CompletedProcess[str]:
        if args[0] == "ls-tree" and args[-1] == MOVED:
            return done(0, "100644 blob x\tdeploys/b.json\0")
        return super()._answer(args, stdin)


@pytest.mark.usefixtures("sleeps")
def test_a_lost_race_rebuilds_the_message_from_the_paths_still_new(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = RacedGit(tips=[TIP, MOVED], pushes=[FETCH_FIRST, "ok"])
    ctx = context(chdir=tmp_path)
    monkeypatch.setattr(ctx, "run", fake)

    written = write_data_branch(
        ctx,
        BRANCH,
        folder="deploys",
        message=lambda added, _: f"record {', '.join(added)}",
        add={"deploys/a.json": source, "deploys/b.json": source},
        cwd=tmp_path,
    )

    assert written == DataBranchWrite("commit2", ("deploys/a.json",))
    assert fake.commands("commit-tree") == [
        ["commit-tree", "new-tree", "-p", TIP, "-m", "record deploys/a.json, deploys/b.json"],
        ["commit-tree", "new-tree", "-p", MOVED, "-m", "record deploys/a.json"],
    ]


def test_ruleset_rejection_stops_at_once_naming_branch_and_setting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, sleeps: list[float]
) -> None:
    fake = FakeGit(pushes=[GH013])

    with pytest.raises(DataBranchError) as raised:
        write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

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
        write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})


class StalledGit(FakeGit):
    def __init__(self, stalled: str, **options: Any) -> None:
        super().__init__(**options)
        self.stalled = stalled

    def _answer(self, args: list[str], stdin: str) -> subprocess.CompletedProcess[str]:
        _, options, _ = self.calls[-1]
        if args[0] == self.stalled and (timeout := options.get("timeout")) is not None:
            raise subprocess.TimeoutExpired(options.get("echo_cmd") or options["cmd"], timeout)
        return super()._answer(args, stdin)


@pytest.mark.parametrize("command", ["ls-remote", "fetch", "push"])
def test_a_stalled_remote_stops_the_write_at_the_first_time_limit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    source: Path,
    sleeps: list[float],
    command: str,
) -> None:
    fake = StalledGit(command)

    with pytest.raises(DataBranchError, match=f"git {command} timed out after 60 seconds"):
        write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    assert len(fake.commands(command)) == 1
    assert sleeps == []


def test_a_push_that_times_out_says_its_outcome_is_unknown_and_how_to_check_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    with pytest.raises(PushOutcomeUnknownError) as raised:
        write(tmp_path, StalledGit("push"), monkeypatch, add={"deploys/a.json": source})

    assert raised.value.branch == BRANCH
    assert str(raised.value) == (
        f"May have written to branch '{BRANCH}': git push timed out after 60 seconds. "
        f"The write landed if `git fetch origin {BRANCH}`, then "
        "`git merge-base --is-ancestor commit1 FETCH_HEAD`, both exit 0."
    )


def test_a_signer_waiting_for_its_user_has_no_time_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = StalledGit("commit-tree", settings={"commit.gpgsign": "true"})

    assert write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})


@pytest.mark.parametrize(
    "options", [{"fetch_failures": 99}, {"tips": [TIP, MOVED] * 40, "pushes": [FETCH_FIRST] * 40}]
)
def test_a_write_stops_retrying_after_five_minutes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, options: dict[str, Any]
) -> None:
    clock = [0.0]
    monkeypatch.setattr(data_branch.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(data_branch.time, "sleep", lambda _: clock.__setitem__(0, clock[0] + 100.0))
    fake = FakeGit(**options)

    with pytest.raises(DataBranchError, match="gave up retrying after 300 seconds"):
        write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    tries = [args for args in fake.commands("ls-remote") if "--exit-code" in args]
    assert len(tries) == 4


def test_run_git_names_the_asked_command_at_its_time_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = context(chdir=tmp_path)
    monkeypatch.setattr(ctx, "run", StalledGit("ls-remote"))

    with pytest.raises(
        subprocess.TimeoutExpired, match="'git ls-remote origin' timed out after 5 seconds"
    ):
        run_git(ctx, "ls-remote", "origin", timeout=5)


def test_failed_plumbing_command_stops_with_git_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, sleeps: list[float]
) -> None:
    fake = FakeGit(fails="commit-tree")

    with pytest.raises(DataBranchError, match="git commit-tree failed: fatal: commit-tree broke"):
        write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    assert len(fake.commands("commit-tree")) == 1
    assert sleeps == []
    assert fake.commands("push") == []


@pytest.mark.parametrize("command", ["hash-object", "write-tree"])
def test_an_object_writer_failing_for_another_reason_runs_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, sleeps: list[float], command: str
) -> None:
    fake = FakeGit(fails=command)

    with pytest.raises(DataBranchError, match=f"git {command} failed: fatal: {command} broke"):
        write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    assert len(fake.commands(command)) == 1
    assert sleeps == []


def test_failed_fetch_is_retried_after_a_backoff_and_lands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, sleeps: list[float]
) -> None:
    fake = FakeGit(fetch_failures=4)

    assert write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source}) == "commit1"
    assert len(fake.commands("fetch")) == 5
    assert len(sleeps) == 2
    assert 0 <= sleeps[0] <= 0.1
    assert 0 <= sleeps[1] <= 0.2


def test_a_signed_object_write_lost_to_a_writer_sharing_the_clone_is_retried_and_lands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, sleeps: list[float]
) -> None:
    fake = FakeGit(settings=SIGNER, write_failures={"commit-tree": 1})

    assert write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source}) == "commit2"
    assert (
        fake.commands("commit-tree")
        == [["commit-tree", "-S", "new-tree", "-p", TIP, "-m", "record"]] * 2
    )
    assert len(sleeps) == 1


def test_a_signed_object_write_lost_on_every_try_is_not_blamed_on_the_signer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, sleeps: list[float]
) -> None:
    fake = FakeGit(settings=SIGNER, write_failures={"commit-tree": 5})

    with pytest.raises(DataBranchError) as raised:
        write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    assert str(raised.value).startswith(
        f"Could not write to branch '{BRANCH}': git commit-tree failed: "
        "error: unable to write file .git/objects/69/a88e: Permission denied"
    )
    assert len(fake.commands("commit-tree")) == 5
    assert len(sleeps) == 4
    assert fake.commands("push") == []


@pytest.mark.parametrize("command", ["hash-object", "write-tree", "commit-tree"])
def test_an_object_write_lost_to_a_writer_sharing_the_clone_is_retried_and_lands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, sleeps: list[float], command: str
) -> None:
    fake = FakeGit(write_failures={command: 1})

    assert write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source}) is not None
    first, retry = fake.stdin_of(command)
    assert retry == first
    assert len(fake.commands("push")) == 1
    assert len(sleeps) == 1


def test_an_object_write_lost_on_every_try_stops_with_git_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, sleeps: list[float]
) -> None:
    fake = FakeGit(write_failures={"hash-object": 5})

    with pytest.raises(DataBranchError, match=r"git hash-object failed: .*Permission denied"):
        write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    assert fake.stdin_of("hash-object") == [f"{source}\n"] * 5
    assert len(sleeps) == 4


def test_fetch_failing_every_try_stops_with_git_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, sleeps: list[float]
) -> None:
    fake = FakeGit(fails="fetch")

    with pytest.raises(DataBranchError, match="git fetch failed: fatal: fetch broke"):
        write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    assert len(fake.commands("fetch")) == 64
    assert len(sleeps) == 31
    assert fake.commands("push") == []


@pytest.mark.parametrize(
    ("listed", "tip"),
    [
        (done(0, f"{TIP}\trefs/heads/{BRANCH}\n"), TIP),
        (done(0, f"{MOVED}\trefs/heads/a/refs/heads/{BRANCH}\n{TIP}\trefs/heads/{BRANCH}\n"), TIP),
        (done(0, f"{MOVED}\trefs/heads/a/refs/heads/{BRANCH}\n"), None),
        (done(2), None),
    ],
    ids=["exact", "lookalike-and-exact", "lookalike-only", "absent"],
)
def test_branch_tip_takes_only_the_exact_ref(
    listed: subprocess.CompletedProcess[str], tip: str | None
) -> None:
    assert branch_tip(listed, BRANCH) == tip


def test_branch_tip_of_a_failed_listing_raises() -> None:
    with pytest.raises(subprocess.CalledProcessError):
        branch_tip(done(128, stderr="fatal: could not read from remote"), BRANCH)


class SharedRemote:
    def __init__(self, writers: int) -> None:
        self.lock = threading.Lock()
        self.start = threading.Barrier(writers)
        self.ids = itertools.count()
        self.tip: str | None = None
        self.parent: dict[str, str | None] = {}
        self.tree_of: dict[str, str] = {}
        self.paths: dict[str, frozenset[str]] = {}
        self.index: dict[str, set[str]] = {}
        self.pushes = 0

    def __call__(self, cmd: list[str], **kwargs) -> subprocess.CompletedProcess[str]:
        start = 1
        while cmd[start] == "-c":
            start += 2
        args = cmd[start:]
        handle = kwargs.get("stdin")
        stdin = handle.read().decode() if handle is not None else ""
        index = kwargs["env"]["GIT_INDEX_FILE"]
        # every call yields, so the writers interleave as separate processes would
        REAL_SLEEP(0.0005)
        match args[0]:
            case "check-ref-format":
                return done(0, args[-1] + "\n")
            case "symbolic-ref":
                return done(1)
            case "config" | "remote":
                return done(0, URL + "\n")
            case "ls-remote" if "--symref" in args:
                return done(0, "ref: refs/heads/main\tHEAD\n")
            case "hash-object":
                self.start.wait()
                return done(0, f"blob{next(self.ids)}\n")
            case "ls-remote":
                tip = self.tip
                return done(0, f"{tip}\trefs/heads/{BRANCH}\n") if tip else done(2)
            case "read-tree":
                self.index[index] = set(self.paths.get(args[1], ()))
                return done()
            case "update-index":
                self.index[index] |= {entry.split("\t")[1] for entry in stdin.split("\0") if entry}
                return done()
            case "write-tree":
                tree = f"tree{next(self.ids)}"
                self.paths[tree] = frozenset(self.index[index])
                return done(0, tree + "\n")
            case "ls-tree":
                entry = "{}\0" if "--name-only" in args else "100644 blob x\t{}\0"
                return done(0, "".join(map(entry.format, sorted(self.paths[args[-1]]))))
            case "rev-parse":
                return done(0, self.tree_of[args[1].removesuffix("^{tree}")] + "\n")
            case "commit-tree":
                commit = f"commit{next(self.ids)}"
                self.tree_of[commit] = args[1]
                self.paths[commit] = self.paths[args[1]]
                self.parent[commit] = args[3] if args[2] == "-p" else None
                return done(0, commit + "\n")
            case "push":
                commit = args[-1].partition(":")[0]
                with self.lock:
                    self.pushes += 1
                    if self.parent[commit] != self.tip:
                        return done(1, FETCH_FIRST)
                    self.tip = commit
                return done()
            case _:
                return done()


def test_thirty_two_concurrent_writers_all_land(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sleeps: list[float]
) -> None:
    remote = SharedRemote(32)
    ctx = context(chdir=tmp_path)
    monkeypatch.setattr(ctx, "run", remote)

    def writer(number: int) -> str | None:
        source = tmp_path / f"{number}.json"
        source.write_text("{}\n", encoding="utf-8")
        return write_data_branch(
            ctx,
            BRANCH,
            folder="deploys",
            message="record",
            add={f"deploys/{number}.json": source},
            cwd=tmp_path,
        ).commit

    with ThreadPoolExecutor(max_workers=32) as pool:
        commits = list(pool.map(writer, range(32)))

    assert None not in commits
    assert remote.tip is not None
    assert remote.paths[remote.tip] == {f"deploys/{number}.json" for number in range(32)}
    assert remote.pushes > 32
    assert len(sleeps) == remote.pushes - 32


@pytest.mark.parametrize(
    "rewritten",
    [
        "git@github.com:octo/widgets.git",
        "ssh://git@github.com/octo/widgets",
        "https://GitHub.com/octo/widgets.git/",
    ],
)
@pytest.mark.parametrize("push", [False, True], ids=["insteadof", "pushinsteadof"])
def test_a_rewrite_to_the_same_host_and_repo_path_is_allowed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, rewritten: str, push: bool
) -> None:
    fake = FakeGit(urls=(URL, rewritten) if push else (rewritten, rewritten))

    assert write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source}) == "commit1"


@pytest.mark.parametrize(
    "rewritten",
    ["git@github.com:evil/widgets.git", "git@evil.example:octo/widgets.git", "/srv/octo/widgets"],
)
def test_a_rewrite_to_another_host_or_repo_path_fails_naming_insteadof(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, rewritten: str
) -> None:
    fake = FakeGit(urls=(rewritten, rewritten))

    with pytest.raises(DataBranchError, match=r"insteadOf"):
        write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    assert fake.commands("push") == []


WINDOWS_URL = r"C:\Users\runner\remote.git"


@pytest.mark.parametrize(
    "rewritten",
    [
        r"file://C:\Users\runner\remote.git",
        "file:///C:/Users/runner/remote.git",
        "file:///c:/Users/runner/remote.git/",
        "FILE://C:/Users/runner/remote",
        "c:/Users/runner/remote.git",
    ],
)
def test_a_file_url_to_the_same_windows_path_is_allowed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, rewritten: str
) -> None:
    fake = FakeGit(url=WINDOWS_URL, urls=(rewritten, rewritten))

    assert write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source}) == "commit1"


@pytest.mark.parametrize(
    "rewritten",
    [
        r"file://D:\Users\runner\remote.git",
        "file:///C:/Users/runner/other.git",
        "file://server/C:/Users/runner/remote.git",
        "ssh://C/Users/runner/remote.git",
        r"\\server\share\remote.git",
    ],
)
def test_a_rewrite_to_another_windows_path_or_host_fails_naming_insteadof(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, rewritten: str
) -> None:
    fake = FakeGit(url=WINDOWS_URL, urls=(rewritten, rewritten))

    with pytest.raises(DataBranchError, match=r"insteadOf"):
        write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    assert fake.commands("push") == []


def test_a_file_url_to_the_same_posix_path_is_allowed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    rewritten = "file:///srv/my%20repo.git"
    fake = FakeGit(url="/srv/my repo.git", urls=(rewritten, rewritten))

    assert write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source}) == "commit1"


def test_a_remote_that_is_no_configured_remote_name_fails_saying_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit(fails="config")

    with pytest.raises(DataBranchError, match="remote must be a configured remote name"):
        write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    assert fake.commands("push") == []


def test_a_server_refusing_the_tip_sha_is_fetched_by_branch_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    fake = FakeGit(sha_fetch_refused=True)

    assert write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source}) == "commit1"
    assert [args[-1] for args in fake.commands("fetch")] == [TIP, f"refs/heads/{BRANCH}"]
    assert fake.commands("cat-file") == [["cat-file", "-e", f"{TIP}^{{commit}}"]]
    assert fake.commands("commit-tree") == [["commit-tree", "new-tree", "-p", TIP, "-m", "record"]]


def test_a_tip_the_branch_no_longer_holds_fails_with_the_sha_fetch_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path, sleeps: list[float]
) -> None:
    fake = FakeGit(sha_fetch_refused=True, tip_gone=True)

    with pytest.raises(DataBranchError, match="unadvertised object"):
        write(tmp_path, fake, monkeypatch, add={"deploys/a.json": source})

    assert len(sleeps) == 31
    assert fake.commands("push") == []
