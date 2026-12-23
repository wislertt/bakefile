import contextlib
import os
import random
import re
import subprocess
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path, PurePath, PurePosixPath, PureWindowsPath
from typing import NamedTuple, NoReturn
from urllib.parse import unquote, urlsplit

from bake import Context

BRANCH_SETTING = "bake_data_branch"
# a writer loses a race only to another writer's push, so 32 tries land 32 concurrent writers
MAX_ATTEMPTS = 32
BACKOFF_BASE_SECONDS = 0.1
BACKOFF_CAP_SECONDS = 4.0
OBJECT_WRITE_ATTEMPTS = 5
GIT_TIMEOUT_SECONDS = 60
RETRY_SECONDS = 300
# each stores a loose object, whose rename Git for Windows can lose to a writer sharing the clone
_OBJECT_WRITERS = frozenset({"hash-object", "write-tree", "commit-tree"})
_OBJECT_WRITE_RACE = re.compile(r"unable to write file .*: Permission denied")

# an inherited value of any of these would redirect the write or run a program with the token
_SCRUBBED_ENV = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_COMMON_DIR",
    "GIT_INDEX_FILE",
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
    # unset, not emptied: the user's own global and system config hold the credential helper
    "GIT_CONFIG_GLOBAL",
    "GIT_CONFIG_SYSTEM",
    "GIT_CONFIG_NOSYSTEM",
    "GIT_SSH",
    "GIT_SSH_COMMAND",
    "GIT_PROXY_COMMAND",
    "SSH_ASKPASS",
    "GIT_EXEC_PATH",
    "GIT_REPLACE_REF_BASE",
)
_SCRUBBED_ENV_PREFIXES = ("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_")
# set whatever the config says: git reads the real objects and runs no transport program
_FIXED_ENV = {
    "GIT_NO_REPLACE_OBJECTS": "1",
    "GIT_GRAFT_FILE": os.devnull,
    "GIT_ALLOW_PROTOCOL": "https:ssh:file",
    # an empty value stops git falling back to core.askPass and SSH_ASKPASS
    "GIT_ASKPASS": "",
}
# a config value of these is a program git runs, so the options name the default one
UPLOAD_PACK = "--upload-pack=git-upload-pack"
_RECEIVE_PACK = "--receive-pack=git-receive-pack"
# a tree path is bytes, so a name that is not UTF-8 survives the round trip back to git
_PATH_DECODING = "surrogateescape"
_SAFE_CONFIG = (
    "-c",
    "core.fsmonitor=false",
    "-c",
    "core.sshCommand=ssh",
    "-c",
    "advice.graftFileDeprecated=false",
)


def _scrubbed_git_env() -> dict[str, str | None]:
    inherited = [name for name in os.environ if name.startswith(_SCRUBBED_ENV_PREFIXES)]
    return dict.fromkeys([*_SCRUBBED_ENV, *inherited]) | _FIXED_ENV


def run_git(
    ctx: Context,
    *args: str,
    check: bool = False,
    paths: bool = False,
    timeout: float | None = None,
) -> subprocess.CompletedProcess[str]:
    # the fixed hardening flags would crowd the failing git subcommand out of the error line
    shown = " ".join(["git", *map(_without_credentials, args)])
    try:
        # hooksPath on no folder, so a git call that writes the index runs no hook
        return ctx.run(
            ["git", "-c", f"core.hooksPath={os.devnull}", *_SAFE_CONFIG, *args],
            capture_output=True,
            check=check,
            stream=False,
            echo=False,
            color=False,
            dry_run=False,
            env=_scrubbed_git_env(),
            decode_errors=_PATH_DECODING if paths else "replace",
            echo_cmd=shown,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise subprocess.TimeoutExpired(shown, exc.timeout) from None


class TreeEntry(NamedTuple):
    path: str
    object_type: str
    object_id: str


def tree_entries(listed: str) -> dict[str, TreeEntry]:
    entries = {}
    for line in filter(None, listed.split("\0")):
        info, _, path = line.partition("\t")
        _, object_type, object_id = info.split()
        entries[path] = TreeEntry(path, object_type, object_id)
    return entries


def shown_path(path: str) -> str:
    shown = path.encode(errors=_PATH_DECODING).decode(errors="backslashreplace")
    # a raw escape, newline or bidi control in a stored name could restyle, reorder or inject output
    return _CONTROL_CHARS.sub(lambda char: char[0].encode("unicode_escape").decode(), shown)


class CommitIdentity(NamedTuple):
    name: str
    email: str


class DataBranchWrite(NamedTuple):
    commit: str | None
    added: tuple[str, ...]
    removed: tuple[str, ...] = ()


DEFAULT_IDENTITY = CommitIdentity("bake", "bake@localhost")
NO_WRITE = DataBranchWrite(None, ())
_STALE_TIP_REASONS = ("[rejected] (non-fast-forward)", "[rejected] (fetch first)")
# a missing ref makes `git ls-remote --exit-code` exit 2
_NO_MATCHING_REF = 2
_UNSAFE_NAME_CHARS = re.compile(r"[\\\x00-\x1f\x7f]")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069]")
_SCP_LIKE = re.compile(r"(?:[^@/]+@)?(?P<host>[^:/]+):(?P<path>.*)")


class DataBranchError(Exception):
    def __init__(
        self,
        branch: str,
        detail: str,
        *,
        hint: bool = True,
        outcome: str = "Could not write to",
    ) -> None:
        advice = (
            f"\nIf a ruleset or branch protection blocks it, set `{BRANCH_SETTING}` "
            "to a branch name they allow."
        )
        super().__init__(f"{outcome} branch '{branch}': {detail}{advice if hint else ''}")
        self.branch = branch


class _GitTimeoutError(DataBranchError):
    def __init__(self, branch: str, command: str) -> None:
        super().__init__(branch, _timed_out(command), hint=False)


# the remote may have taken the push before the time limit stopped git
class PushOutcomeUnknownError(DataBranchError):
    def __init__(self, branch: str, remote: str, commit: str) -> None:
        super().__init__(
            branch,
            f"{_timed_out('push')}. The write landed if `git fetch {remote} {branch}`, then "
            f"`git merge-base --is-ancestor {commit} FETCH_HEAD`, both exit 0.",
            hint=False,
            outcome="May have written to",
        )


def _timed_out(command: str) -> str:
    return f"git {command} timed out after {GIT_TIMEOUT_SECONDS} seconds"


class ExistingPathsError(Exception):
    def __init__(self, branch: str, paths: list[str]) -> None:
        super().__init__(f"Branch '{branch}' already holds other content at {', '.join(paths)}")
        self.paths = paths


class OutsideStorageFolderError(ValueError):
    def __init__(self, branch: str, folder: str, paths: list[str]) -> None:
        super().__init__(
            f"Refused to write to branch '{branch}' outside its folder '{folder}/': "
            + ", ".join(map(shown_path, paths))
        )
        self.paths = paths


class _Git:
    def __init__(
        self, ctx: Context, cwd: Path, scratch: Path, branch: str, identity: CommitIdentity
    ) -> None:
        self.ctx = ctx
        self.cwd = cwd
        self.branch = branch
        self.identity = {
            "GIT_AUTHOR_NAME": identity.name,
            "GIT_AUTHOR_EMAIL": identity.email,
            "GIT_COMMITTER_NAME": identity.name,
            "GIT_COMMITTER_EMAIL": identity.email,
        }
        self.signs = False
        self.index = scratch / "index"
        self.hooks = scratch / "hooks"
        self.hooks.mkdir()
        self.scratch = scratch
        self.retry_until = time.monotonic() + RETRY_SECONDS

    def run(
        self,
        *args: str,
        index: bool = False,
        stdin: Path | None = None,
        paths: bool = False,
        stored_paths: bool = False,
        as_user: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        env = _scrubbed_git_env() | ({} if as_user else self.identity)
        if index:
            env["GIT_INDEX_FILE"] = str(self.index)
        # Git for Windows' NTFS guard drops a stored backslash path; an add keeps the guard
        unguarded = ("-c", "core.protectNTFS=false") if stored_paths else ()
        command = [
            "git",
            "-c",
            f"core.hooksPath={self.hooks}",
            *_SAFE_CONFIG,
            *unguarded,
            *args,
        ]
        with contextlib.ExitStack() as stack:
            handle = stack.enter_context(stdin.open("rb")) if stdin is not None else None
            try:
                return self.ctx.run(
                    command,
                    capture_output=True,
                    check=False,
                    stream=False,
                    echo=False,
                    cwd=self.cwd,
                    env=env,
                    stdin=handle,
                    decode_errors=_PATH_DECODING if paths else "replace",
                    # a signer may wait for its user to type a passphrase or touch a key
                    timeout=None if as_user else GIT_TIMEOUT_SECONDS,
                )
            except subprocess.TimeoutExpired:
                raise _GitTimeoutError(self.branch, args[0]) from None

    def wait_to_retry(self, attempt: int, failure: str) -> None:
        if time.monotonic() >= self.retry_until:
            raise DataBranchError(
                self.branch, f"gave up retrying after {RETRY_SECONDS} seconds: {failure}"
            )
        _backoff(attempt)

    def retried(
        self,
        *args: str,
        index: bool = False,
        stdin: Path | None = None,
        paths: bool = False,
        stored_paths: bool = False,
        as_user: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        options = {
            "index": index,
            "stdin": stdin,
            "paths": paths,
            "stored_paths": stored_paths,
            "as_user": as_user,
        }
        attempts = OBJECT_WRITE_ATTEMPTS if args[0] in _OBJECT_WRITERS else 1
        attempt = 1
        result = self.run(*args, **options)
        while result.returncode != 0 and attempt < attempts and _lost_object_write(result):
            _backoff(attempt)
            attempt += 1
            result = self.run(*args, **options)
        return result

    def failed(self, command: str, result: subprocess.CompletedProcess[str]) -> NoReturn:
        raise DataBranchError(self.branch, f"git {command} failed: {result.stderr.strip()}")

    def out(
        self,
        *args: str,
        index: bool = False,
        stdin: Path | None = None,
        paths: bool = False,
        stored_paths: bool = False,
    ) -> str:
        result = self.retried(
            *args, index=index, stdin=stdin, paths=paths, stored_paths=stored_paths
        )
        if result.returncode != 0:
            self.failed(args[0], result)
        return result.stdout.strip()

    def stdin_file(self, name: str, items: list[str], end: str = "\0") -> Path:
        path = self.scratch / name
        path.write_bytes("".join(f"{item}{end}" for item in items).encode(errors=_PATH_DECODING))
        return path


def write_data_branch(
    ctx: Context,
    branch: str,
    *,
    folder: str,
    message: str | Callable[[Sequence[str], Sequence[str]], str],
    add: Mapping[str, Path] | None = None,
    delete: Callable[[TreeEntry], bool] | None = None,
    remote: str = "origin",
    cwd: Path | None = None,
    identity: CommitIdentity = DEFAULT_IDENTITY,
    overwrite: bool = True,
) -> DataBranchWrite:
    _refuse_outside(branch, folder, add)
    if ctx.dry_run:
        return NO_WRITE
    with tempfile.TemporaryDirectory(prefix="bake-data-branch-") as scratch:
        git = _Git(ctx, cwd or Path.cwd(), Path(scratch), branch, identity)
        _refuse_unsafe_branch(git, remote)
        _sign_if_configured(git)
        blobs = _hash_blobs(git, add or {})
        for attempt in range(1, MAX_ATTEMPTS + 1):
            tip = _fetch_tip(git, remote)
            if not overwrite and tip is not None:
                _refuse_changed_paths(git, tip, blobs)
            written = _commit(git, tip, blobs, _inside_only(git, folder, delete), message)
            if written.commit is None:
                return written
            rejection = _push(git, remote, written.commit)
            if rejection is None:
                return written
            if not _lost_race(git, remote, tip, rejection):
                raise DataBranchError(branch, rejection)
            if attempt < MAX_ATTEMPTS:
                git.wait_to_retry(attempt, rejection)
        raise DataBranchError(
            branch,
            f"the push was still rejected after {MAX_ATTEMPTS} tries as the branch tip kept moving",
        )


def _is_stored_inside(folder: str, path: str) -> bool:
    parts = path.split("/")
    return (
        len(parts) > 1
        and parts[0] == folder
        and "\0" not in path
        and all(part not in ("", ".", "..") for part in parts)
    )


def _is_inside(folder: str, path: str) -> bool:
    # stricter than a stored name: no backslash, and no control character to break a record
    return _is_stored_inside(folder, path) and not _UNSAFE_NAME_CHARS.search(path)


def _refuse_outside(branch: str, folder: str, add: Mapping[str, Path] | None) -> None:
    if not _is_inside(folder, f"{folder}/x"):
        raise OutsideStorageFolderError(branch, folder, [folder])
    if outside := sorted(path for path in add or {} if not _is_inside(folder, path)):
        raise OutsideStorageFolderError(branch, folder, outside)


def _inside_only(
    git: _Git, folder: str, delete: Callable[[TreeEntry], bool] | None
) -> Callable[[TreeEntry], bool] | None:
    if delete is None:
        return None

    def checked(entry: TreeEntry) -> bool:
        matched = delete(entry)
        # a stored name may hold any character git allows, or prune would fail on it forever
        if matched and not _is_stored_inside(folder, entry.path):
            raise OutsideStorageFolderError(git.branch, folder, [entry.path])
        return matched

    return checked


def _refuse_unsafe_branch(git: _Git, remote: str) -> None:
    branch = git.branch
    checked = git.run("check-ref-format", "--branch", branch)
    if checked.returncode != 0 or checked.stdout.strip() != branch:
        raise DataBranchError(branch, "git check-ref-format --branch rejects the name")
    head = git.run("symbolic-ref", "--quiet", "--short", "HEAD")
    if head.returncode == 0 and head.stdout.strip() == branch:
        raise DataBranchError(branch, "it is the branch this checkout has checked out")
    _refuse_rewritten_remote(git, remote)
    symref = git.out("ls-remote", "--symref", UPLOAD_PACK, remote, "HEAD")
    if f"ref: refs/heads/{branch}\tHEAD" in symref.splitlines():
        raise DataBranchError(branch, f"it is the default branch of {remote}")


def _drive_path(path: str) -> PureWindowsPath | None:
    windows = PureWindowsPath(path.removeprefix("/"))
    return windows if len(windows.drive) == 2 and windows.root else None


def _location(url: str) -> tuple[str, PurePath]:
    host, path = "", url
    if url[:7].lower() == "file://":
        # git reads the rest of a file url as the path, so file://C:\repo is C:\repo
        path = unquote(url[7:])
    elif "://" in url:
        parts = urlsplit(url)
        host, path = parts.hostname or "", parts.path
    elif (scp := _SCP_LIKE.fullmatch(url)) and not _drive_path(url):
        host, path = scp["host"], scp["path"]
    if windows := _drive_path(path):
        return host.lower(), PureWindowsPath(str(windows).removesuffix(".git"))
    return host.lower(), PurePosixPath(path.strip("/").removesuffix(".git"))


# the lowercased host, empty for a path on disk, and the repo's path without .git
def remote_location(url: str) -> tuple[str, str]:
    host, path = _location(url)
    return host, path.as_posix()


def _without_credentials(url: str) -> str:
    if "://" not in url:
        return url
    parts = urlsplit(url)
    return parts._replace(netloc=parts.netloc.rpartition("@")[2]).geturl()


def _refuse_rewritten_remote(git: _Git, remote: str) -> None:
    listed = git.run("config", "--get-all", f"remote.{remote}.url")
    if listed.returncode != 0:
        raise DataBranchError(
            git.branch, f"remote must be a configured remote name, not {remote!r}"
        )
    configured = listed.stdout.splitlines()
    for flags in ([], ["--push"]):
        resolved = git.out("remote", "get-url", *flags, "--all", remote).splitlines()
        # a rewrite that only changes the scheme, as from https to ssh, still reaches the same repo
        if len(configured) != 1 or [_location(url) for url in resolved] != [
            _location(configured[0])
        ]:
            shown = ", ".join(map(_without_credentials, resolved))
            held = ", ".join(map(_without_credentials, configured))
            raise DataBranchError(
                git.branch,
                f"git would {'push to' if flags else 'fetch from'} {shown}, "
                f"not its url {held}: a pushurl, url.<base>.insteadOf "
                f"or url.<base>.pushInsteadOf setting rewrites {remote}",
            )


def _sign_if_configured(git: _Git) -> None:
    # commit-tree ignores commit.gpgsign, so bake reads it and passes -S itself
    gpgsign = git.run("config", "--type=bool", "--get", "commit.gpgsign")
    if gpgsign.returncode == 1:
        return
    if gpgsign.returncode != 0:
        raise DataBranchError(git.branch, _last_line(gpgsign.stderr), hint=False)
    git.signs = gpgsign.stdout.strip() == "true"


def _last_line(stderr: str) -> str:
    lines = stderr.strip().splitlines()
    return lines[-1].strip() if lines else "no output from git"


def _hash_blobs(git: _Git, add: Mapping[str, Path]) -> dict[str, str]:
    if not add:
        return {}
    sources = git.stdin_file("sources", [str(source) for source in add.values()], end="\n")
    shas = git.out("hash-object", "-w", "--no-filters", "--stdin-paths", stdin=sources).split()
    return dict(zip(add, shas, strict=True))


def branch_tip(listed: subprocess.CompletedProcess[str], branch: str) -> str | None:
    if listed.returncode == _NO_MATCHING_REF:
        return None
    listed.check_returncode()
    ref = f"refs/heads/{branch}"
    # ls-remote matches by suffix, so refs/heads/a/refs/heads/<branch> is listed too
    for line in listed.stdout.splitlines():
        sha, _, name = line.partition("\t")
        if name == ref:
            return sha
    return None


def _remote_tip(git: _Git, remote: str) -> str | None:
    listed = git.run("ls-remote", "--exit-code", UPLOAD_PACK, remote, f"refs/heads/{git.branch}")
    try:
        return branch_tip(listed, git.branch)
    except subprocess.CalledProcessError:
        raise DataBranchError(
            git.branch, f"git ls-remote failed: {listed.stderr.strip()}"
        ) from None


def _lost_object_write(result: subprocess.CompletedProcess[str]) -> bool:
    return _OBJECT_WRITE_RACE.search(result.stderr) is not None


def _backoff(attempt: int) -> None:
    window = min(BACKOFF_CAP_SECONDS, BACKOFF_BASE_SECONDS * 2 ** (attempt - 1))
    time.sleep(random.uniform(0, window))


def _fetch(git: _Git, remote: str, tip: str) -> subprocess.CompletedProcess[str]:
    # fetched into no ref, so writers sharing a clone never race on a tracking ref
    fetch = ("fetch", "--quiet", "--no-tags", "--no-write-fetch-head", UPLOAD_PACK, remote)
    fetched = git.run(*fetch, tip)
    if fetched.returncode == 0:
        return fetched
    # a server may refuse a sha it no longer advertises; the branch holds it unless rewritten
    by_name = git.run(*fetch, f"refs/heads/{git.branch}")
    if by_name.returncode != 0:
        return by_name
    held = git.run("cat-file", "-e", f"{tip}^{{commit}}")
    return held if held.returncode == 0 else fetched


def _fetch_tip(git: _Git, remote: str) -> str | None:
    for attempt in range(1, MAX_ATTEMPTS + 1):
        tip = _remote_tip(git, remote)
        if tip is None:
            return None
        fetched = _fetch(git, remote, tip)
        if fetched.returncode == 0:
            return tip
        # Windows refuses a write of an object that another writer sharing the clone is writing
        if attempt < MAX_ATTEMPTS:
            git.wait_to_retry(attempt, f"git fetch failed: {fetched.stderr.strip()}")
    raise DataBranchError(git.branch, f"git fetch failed: {fetched.stderr.strip()}")


def _commit(
    git: _Git,
    tip: str | None,
    blobs: Mapping[str, str],
    delete: Callable[[TreeEntry], bool] | None,
    message: str | Callable[[Sequence[str], Sequence[str]], str],
) -> DataBranchWrite:
    if tip is None and not blobs:
        return NO_WRITE
    tree, added, removed = _build_tree(git, tip, blobs, delete)
    if tip is not None and tree == git.out("rev-parse", f"{tip}^{{tree}}"):
        return NO_WRITE
    parent = ["-p", tip] if tip is not None else []
    text = message if isinstance(message, str) else message(added, removed)
    if not git.signs:
        return DataBranchWrite(git.out("commit-tree", tree, *parent, "-m", text), added, removed)
    # no identity of bake's own: git picks the identity and key as `git commit -S` would
    signed = git.retried("commit-tree", "-S", tree, *parent, "-m", text, as_user=True)
    if signed.returncode != 0 and _lost_object_write(signed):
        git.failed("commit-tree", signed)
    if signed.returncode != 0:
        lines = (line.strip().rstrip(":") for line in signed.stderr.splitlines() if line.strip())
        cause = "; ".join(lines) or "no output from the signer"
        raise DataBranchError(
            git.branch,
            f"git could not sign the commit (commit.gpgsign is true): {cause}",
            hint=False,
        )
    return DataBranchWrite(signed.stdout.strip(), added, removed)


def _build_tree(
    git: _Git,
    tip: str | None,
    blobs: Mapping[str, str],
    delete: Callable[[TreeEntry], bool] | None,
) -> tuple[str, tuple[str, ...], tuple[str, ...]]:
    git.index.unlink(missing_ok=True)
    git.out("read-tree", tip if tip is not None else "--empty", index=True, stored_paths=True)
    held = _tree_entries(git, tip) if tip is not None else {}
    kept = set(held)
    removals = sorted(p for p, entry in held.items() if delete(entry)) if delete is not None else []
    if removals:
        # --stdin paths take the cwd's prefix below the git root; mode 0 --index-info paths do not
        stdin = git.stdin_file(
            "removals", [f"0 {held[path].object_id}\t{path}" for path in removals]
        )
        git.out("update-index", "-z", "--index-info", index=True, stdin=stdin, stored_paths=True)
    if blobs:
        entries = [f"100644 {sha}\t{path}" for path, sha in blobs.items()]
        stdin = git.stdin_file("additions", entries)
        git.out("update-index", "--add", "-z", "--index-info", index=True, stdin=stdin)
    tree = git.out("write-tree", index=True)
    _refuse_unasked_changes(git, tree, (kept - set(removals)) | set(blobs), blobs)
    return tree, tuple(path for path in blobs if path not in kept), tuple(removals)


def _refuse_changed_paths(git: _Git, tip: str, blobs: Mapping[str, str]) -> None:
    held = {path: entry.object_id for path, entry in _tree_entries(git, tip).items()}
    if changed := sorted(path for path, sha in blobs.items() if held.get(path, sha) != sha):
        raise ExistingPathsError(git.branch, changed)


def _tree_entries(git: _Git, tree: str) -> dict[str, TreeEntry]:
    return tree_entries(git.out("ls-tree", "-r", "-z", "--full-tree", tree, paths=True))


def _tree_paths(git: _Git, tree: str) -> set[str]:
    listed = git.out("ls-tree", "-r", "-z", "--full-tree", "--name-only", tree, paths=True)
    return {path for path in listed.split("\0") if path}


def _refuse_unasked_changes(
    git: _Git, tree: str, expected: set[str], blobs: Mapping[str, str]
) -> None:
    # update-index exits 0 after skipping a bad path (../x) or dropping one an add clashes with
    actual = _tree_paths(git, tree)
    problems = []
    if invalid := [path for path in blobs if path not in actual]:
        problems.append(f"not a valid path in a git tree: {', '.join(map(shown_path, invalid))}")
    if removed := sorted(expected - actual - set(blobs)):
        problems.append(f"git removed paths not asked for: {', '.join(map(shown_path, removed))}")
    if extra := sorted(actual - expected):
        problems.append(f"git added paths not asked for: {', '.join(map(shown_path, extra))}")
    if problems:
        raise DataBranchError(git.branch, "; ".join(problems))


def _lost_race(git: _Git, remote: str, tip: str | None, rejection: str) -> bool:
    if any(reason in rejection for reason in _STALE_TIP_REASONS):
        return True
    # a remote's own compare-and-swap failure has no fixed wording, so ask whether the tip moved
    return _remote_tip(git, remote) != tip


def _push(git: _Git, remote: str, commit: str) -> str | None:
    try:
        pushed = git.run(
            "push", "--porcelain", _RECEIVE_PACK, remote, f"{commit}:refs/heads/{git.branch}"
        )
    except _GitTimeoutError:
        raise PushOutcomeUnknownError(git.branch, remote, commit) from None
    if pushed.returncode == 0:
        return None
    return f"{pushed.stdout.strip()}\n{pushed.stderr.strip()}".strip()
