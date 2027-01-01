import re
import socket
import subprocess
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from bake import Context, context
from bakelib.spaces.deploy_events import changes
from bakelib.spaces.deploy_events.changes import Git, fetch_storage_tip
from bakelib.utils import data_branch
from bakelib.utils.data_branch import (
    DataBranchError,
    PushOutcomeUnknownError,
    write_data_branch,
)

BRANCH = "bake-data"
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


def git(cwd: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=cwd, check=False, capture_output=True, text=True)
    assert result.returncode == 0, f"git {args} exited {result.returncode}:\n{result.stderr}"
    return result.stdout.strip()


@pytest.fixture(autouse=True)
def isolate_git_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # the helper unsets GIT_CONFIG_GLOBAL, so the global config it reads is the one under HOME
    home = tmp_path / "home"
    home.mkdir()
    config = home / ".gitconfig"
    config.write_text("[user]\n\tname = Test\n\temail = test@example.com\n", encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.delenv("GIT_CONFIG_GLOBAL", raising=False)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for name in (
        "GIT_AUTHOR_NAME",
        "GIT_AUTHOR_EMAIL",
        "GIT_COMMITTER_NAME",
        "GIT_COMMITTER_EMAIL",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("EMAIL", raising=False)


def make_remote(tmp_path: Path) -> Path:
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "--quiet", "--bare", "--initial-branch=main", str(remote))
    seed = tmp_path / "seed"
    git(tmp_path, "clone", "--quiet", str(remote), str(seed))
    (seed / "README.md").write_text("main\n", encoding="utf-8")
    git(seed, "add", "README.md")
    git(seed, "commit", "--quiet", "-m", "main")
    git(seed, "push", "--quiet", "origin", "HEAD:main")
    return remote


def clone(tmp_path: Path, remote: Path, name: str) -> Path:
    checkout = tmp_path / name
    git(tmp_path, "clone", "--quiet", str(remote), str(checkout))
    return checkout


@pytest.fixture
def remote(tmp_path: Path) -> Path:
    return make_remote(tmp_path)


@pytest.fixture
def checkout(tmp_path: Path, remote: Path) -> Path:
    return clone(tmp_path, remote, "checkout")


def event(tmp_path: Path, name: str, text: str = "{}\n") -> Path:
    path = tmp_path / "events" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def write(checkout: Path, **kwargs) -> str | None:
    return write_data_branch(
        context(chdir=checkout), BRANCH, folder="deploys", message="record", cwd=checkout, **kwargs
    ).commit


def files_on_branch(remote: Path) -> list[str]:
    return git(remote, "ls-tree", "-r", "--name-only", BRANCH).splitlines()


def test_first_write_creates_a_root_commit_with_only_the_given_files(
    tmp_path: Path, remote: Path, checkout: Path
) -> None:
    commit = write(checkout, add={"deploys/pypi/a.json": event(tmp_path, "a.json")})

    assert commit == git(remote, "rev-parse", BRANCH)
    assert files_on_branch(remote) == ["deploys/pypi/a.json"]
    assert git(remote, "rev-list", BRANCH).splitlines() == [commit]
    unrelated = subprocess.run(["git", "merge-base", BRANCH, "main"], cwd=remote, check=False)
    assert unrelated.returncode == 1


def test_later_write_keeps_existing_files_and_deletes_only_matched_paths(
    tmp_path: Path, remote: Path, checkout: Path
) -> None:
    write(
        checkout,
        add={
            "deploys/pypi/old.json": event(tmp_path, "old.json"),
            "deploys/pypi/keep.json": event(tmp_path, "keep.json"),
        },
    )

    write(
        checkout,
        add={"deploys/pypi/new.json": event(tmp_path, "new.json")},
        delete=lambda entry: entry.path.endswith("old.json"),
    )

    assert files_on_branch(remote) == ["deploys/pypi/keep.json", "deploys/pypi/new.json"]
    assert len(git(remote, "rev-list", BRANCH).splitlines()) == 2


def test_a_delete_from_a_folder_below_the_git_root_lands(
    tmp_path: Path, remote: Path, checkout: Path
) -> None:
    write(
        checkout,
        add={
            "deploys/pypi/old.json": event(tmp_path, "old.json"),
            "deploys/pypi/keep.json": event(tmp_path, "keep.json"),
        },
    )
    below = checkout / "below"
    below.mkdir()

    write(below, delete=lambda entry: entry.path.endswith("old.json"))

    assert files_on_branch(remote) == ["deploys/pypi/keep.json"]


def test_write_that_changes_nothing_creates_no_commit(
    tmp_path: Path, remote: Path, checkout: Path
) -> None:
    first = write(checkout, add={"deploys/pypi/a.json": event(tmp_path, "a.json")})

    again = write(checkout, add={"deploys/pypi/a.json": event(tmp_path, "a.json")})

    assert again is None
    assert git(remote, "rev-parse", BRANCH) == first


def test_write_with_nothing_to_add_leaves_an_absent_branch_absent(
    remote: Path, checkout: Path
) -> None:
    assert write(checkout, delete=lambda _: True) is None
    assert git(remote, "branch", "--list", BRANCH) == ""


def test_a_write_from_a_folder_below_the_git_root_lands(
    tmp_path: Path, remote: Path, checkout: Path
) -> None:
    write(checkout, add={"deploys/keep.json": event(tmp_path, "k.json")})
    below = checkout / "below"
    below.mkdir()

    write(below, add={"deploys/pypi/a.json": event(tmp_path, "a.json")}, overwrite=False)

    assert files_on_branch(remote) == ["deploys/keep.json", "deploys/pypi/a.json"]


def test_write_leaves_the_checkout_untouched(tmp_path: Path, checkout: Path) -> None:
    (checkout / "staged.txt").write_text("staged\n", encoding="utf-8")
    git(checkout, "add", "staged.txt")
    (checkout / "README.md").write_text("dirty\n", encoding="utf-8")
    before = (git(checkout, "rev-parse", "HEAD"), git(checkout, "status", "--porcelain"))
    index_before = (checkout / ".git" / "index").read_bytes()

    write(checkout, add={"deploys/pypi/a.json": event(tmp_path, "a.json")})

    assert (git(checkout, "rev-parse", "HEAD"), git(checkout, "status", "--porcelain")) == before
    assert (checkout / ".git" / "index").read_bytes() == index_before
    assert (checkout / "README.md").read_text(encoding="utf-8") == "dirty\n"


def test_inherited_git_variables_change_nothing(
    tmp_path: Path, remote: Path, checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    decoy = tmp_path / "decoy"
    git(tmp_path, "init", "--quiet", str(decoy))
    source = event(tmp_path, "a.json")
    with monkeypatch.context() as env:
        env.setenv("GIT_DIR", str(decoy / ".git"))
        env.setenv("GIT_WORK_TREE", str(decoy))
        env.setenv("GIT_COMMON_DIR", str(decoy / ".git"))
        env.setenv("GIT_INDEX_FILE", str(tmp_path / "decoy-index"))
        env.setenv("GIT_OBJECT_DIRECTORY", str(tmp_path / "decoy-objects"))
        env.setenv("GIT_ALTERNATE_OBJECT_DIRECTORIES", str(tmp_path / "decoy-alternates"))
        env.setenv("GIT_NAMESPACE", "decoy")
        env.setenv("GIT_CEILING_DIRECTORIES", str(checkout.parent))
        env.setenv("GIT_DISCOVERY_ACROSS_FILESYSTEM", "0")
        env.setenv("GIT_ICASE_PATHSPECS", "1")
        write(checkout, add={"deploys/pypi/a.json": source})

    assert files_on_branch(remote) == ["deploys/pypi/a.json"]
    assert git(decoy, "for-each-ref") == ""
    assert not (tmp_path / "decoy-index").exists()
    assert not (tmp_path / "decoy-objects").exists()


def test_clean_filter_and_pre_push_hook_in_the_checkout_do_not_run(
    tmp_path: Path, remote: Path, checkout: Path
) -> None:
    marker = tmp_path / "ran"
    (checkout / ".gitattributes").write_text("*.json filter=spy\n", encoding="utf-8")
    git(checkout, "config", "filter.spy.clean", f"touch '{marker}'; cat")
    hook = checkout / ".git" / "hooks" / "pre-push"
    hook.write_text(f"#!/bin/sh\ntouch '{marker}'\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    source = checkout / "deploy-events" / "a.json"
    source.parent.mkdir()
    source.write_text('{"kind": "deployed"}\n', encoding="utf-8")

    write(checkout, add={"deploys/pypi/a.json": source})

    assert not marker.exists()
    assert git(remote, "show", f"{BRANCH}:deploys/pypi/a.json") == '{"kind": "deployed"}'


@pytest.mark.parametrize(
    "config",
    [
        {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "remote.origin.pushurl"},
        {"GIT_CONFIG_PARAMETERS": "'remote.origin.pushurl'='{decoy}'"},
    ],
    ids=["count", "parameters"],
)
def test_inherited_git_config_does_not_redirect_the_push(
    tmp_path: Path,
    remote: Path,
    checkout: Path,
    monkeypatch: pytest.MonkeyPatch,
    config: dict[str, str],
) -> None:
    decoy = tmp_path / "decoy.git"
    git(tmp_path, "init", "--quiet", "--bare", str(decoy))
    source = event(tmp_path, "a.json")
    with monkeypatch.context() as env:
        for name, value in config.items():
            env.setenv(name, value.format(decoy=decoy))
        if "GIT_CONFIG_COUNT" in config:
            env.setenv("GIT_CONFIG_VALUE_0", str(decoy))
        write(checkout, add={"deploys/pypi/a.json": source})

    assert files_on_branch(remote) == ["deploys/pypi/a.json"]
    assert git(decoy, "for-each-ref") == ""


@pytest.mark.parametrize("base", [None, "refs/decoy/"], ids=["default-base", "env-base"])
def test_replace_ref_on_the_tip_keeps_every_stored_event(
    tmp_path: Path,
    remote: Path,
    checkout: Path,
    monkeypatch: pytest.MonkeyPatch,
    base: str | None,
) -> None:
    first = write(checkout, add={"deploys/pypi/a.json": event(tmp_path, "a.json")})
    assert first is not None
    git(checkout, "fetch", "--quiet", "origin", BRANCH)
    empty = git(checkout, "commit-tree", EMPTY_TREE, "-m", "empty")
    if base is None:
        git(checkout, "replace", first, empty)
    else:
        git(checkout, "update-ref", f"{base}{first}", empty)
        monkeypatch.setenv("GIT_REPLACE_REF_BASE", base)

    write(checkout, add={"deploys/pypi/b.json": event(tmp_path, "b.json")})

    assert files_on_branch(remote) == ["deploys/pypi/a.json", "deploys/pypi/b.json"]


def _hostile_settings(
    checkout: Path, monkeypatch: pytest.MonkeyPatch, marker: Path, where: str
) -> None:
    program = f"touch '{marker}'; exit 1"
    settings = {
        "remote.origin.receivepack": f"touch '{marker}'; git-receive-pack",
        "remote.origin.uploadpack": f"touch '{marker}'; git-upload-pack",
        "core.sshCommand": program,
        "core.askPass": program,
    }
    scope = []
    if where == "global":
        monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(checkout.parent / "hostile-gitconfig"))
        scope = ["--global"]
    for key, value in settings.items():
        git(checkout, "config", *scope, key, value)
    for name in ("GIT_SSH", "GIT_SSH_COMMAND", "GIT_PROXY_COMMAND", "GIT_ASKPASS", "SSH_ASKPASS"):
        monkeypatch.setenv(name, str(marker))


@pytest.mark.parametrize("where", ["repo", "global"])
def test_hostile_settings_run_no_program_and_the_push_lands(
    tmp_path: Path,
    remote: Path,
    checkout: Path,
    monkeypatch: pytest.MonkeyPatch,
    where: str,
) -> None:
    marker = tmp_path / "ran"
    write(checkout, add={"deploys/pypi/a.json": event(tmp_path, "a.json")})
    _hostile_settings(checkout, monkeypatch, marker, where)

    write(checkout, add={"deploys/pypi/b.json": event(tmp_path, "b.json")})

    assert not marker.exists()
    assert files_on_branch(remote) == ["deploys/pypi/a.json", "deploys/pypi/b.json"]


@pytest.mark.parametrize(
    ("url", "env"),
    [
        ("ssh://bake-test.invalid/x.git", "GIT_SSH_COMMAND"),
        ("ssh://bake-test.invalid/x.git", "GIT_SSH"),
        ("git://bake-test.invalid/x.git", "GIT_PROXY_COMMAND"),
        ("ext::sh -c touch% {marker}", None),
    ],
    ids=["ssh-command", "ssh", "proxy-command", "ext"],
)
def test_transport_programs_from_the_environment_or_url_do_not_run(
    tmp_path: Path,
    checkout: Path,
    monkeypatch: pytest.MonkeyPatch,
    url: str,
    env: str | None,
) -> None:
    marker = tmp_path / "ran"
    git(checkout, "config", "core.sshCommand", f"touch '{marker}'; exit 1")
    git(checkout, "remote", "set-url", "origin", url.format(marker=marker))
    if env is not None:
        monkeypatch.setenv(env, str(tmp_path / "spy.sh"))
        (tmp_path / "spy.sh").write_text(f"#!/bin/sh\ntouch '{marker}'\nexit 1\n", encoding="utf-8")
        (tmp_path / "spy.sh").chmod(0o755)

    with pytest.raises(DataBranchError):
        write(checkout, add={"deploys/pypi/a.json": event(tmp_path, "a.json")})

    assert not marker.exists()


@pytest.mark.parametrize("key", ["insteadOf", "pushInsteadOf"])
@pytest.mark.parametrize("where", ["repo", "global"])
def test_rewritten_remote_url_fails_loudly_and_pushes_nowhere(
    tmp_path: Path,
    remote: Path,
    checkout: Path,
    key: str,
    where: str,
) -> None:
    decoy = tmp_path / "decoy.git"
    git(tmp_path, "init", "--quiet", "--bare", str(decoy))
    setting = f"url.{decoy}.{key}"
    if where == "global":
        git(checkout, "config", "--global", setting, str(remote))
    else:
        git(checkout, "config", setting, str(remote))

    with pytest.raises(DataBranchError, match="not its url"):
        write(checkout, add={"deploys/pypi/a.json": event(tmp_path, "a.json")})

    assert git(remote, "branch", "--list", BRANCH) == ""
    assert git(decoy, "for-each-ref") == ""


def test_lookalike_ref_on_the_remote_is_not_taken_for_the_branch(
    tmp_path: Path, remote: Path, checkout: Path
) -> None:
    (checkout / "evil.json").write_text("{}\n", encoding="utf-8")
    git(checkout, "add", "evil.json")
    git(checkout, "commit", "--quiet", "-m", "evil")
    git(checkout, "push", "--quiet", "origin", f"HEAD:refs/heads/a/refs/heads/{BRANCH}")
    git(checkout, "reset", "--quiet", "--hard", "origin/main")

    first = write(checkout, add={"deploys/pypi/a.json": event(tmp_path, "a.json")})
    write(checkout, add={"deploys/pypi/b.json": event(tmp_path, "b.json")})

    assert files_on_branch(remote) == ["deploys/pypi/a.json", "deploys/pypi/b.json"]
    assert git(remote, "rev-list", "--max-parents=0", BRANCH) == first


@pytest.mark.parametrize("path", ["deploys/.git/x", "deploys/a/.git", "deploys/GIT~1/x"])
def test_path_git_cannot_store_fails_before_any_push(
    tmp_path: Path, remote: Path, checkout: Path, path: str
) -> None:
    source = event(tmp_path, "a.json")

    with pytest.raises(DataBranchError, match="not a valid path"):
        write(checkout, add={"deploys/pypi/a.json": source, path: source})

    assert git(remote, "for-each-ref", "--format=%(refname)") == "refs/heads/main"


@pytest.mark.parametrize(
    ("stored", "added"),
    [("deploys/pypi", "deploys/pypi/x.json"), ("deploys/pypi/x.json", "deploys/pypi")],
)
def test_add_that_clashes_with_a_stored_file_or_folder_fails_before_any_push(
    tmp_path: Path, remote: Path, checkout: Path, stored: str, added: str
) -> None:
    write(
        checkout,
        add={stored: event(tmp_path, "a.json"), "deploys/keep.json": event(tmp_path, "k.json")},
    )
    before = git(remote, "rev-parse", BRANCH)

    with pytest.raises(DataBranchError, match=f"git removed paths not asked for: {stored}"):
        write(checkout, add={added: event(tmp_path, "b.json")})

    assert git(remote, "rev-parse", BRANCH) == before


def test_add_replacing_a_deleted_file_with_a_folder_lands(
    tmp_path: Path, remote: Path, checkout: Path
) -> None:
    write(checkout, add={"deploys/pypi": event(tmp_path, "a.json")})

    write(
        checkout,
        add={"deploys/pypi/x.json": event(tmp_path, "b.json")},
        delete=lambda e: e.path == "deploys/pypi",
    )

    assert files_on_branch(remote) == ["deploys/pypi/x.json"]


@pytest.mark.parametrize("name", ["bad..name", "-leading-dash", "@{-1}", "HEAD"])
def test_refuses_a_name_git_rejects_as_a_branch(
    tmp_path: Path, remote: Path, checkout: Path, name: str
) -> None:
    with pytest.raises(DataBranchError):
        write_data_branch(
            context(chdir=checkout),
            name,
            folder="deploys",
            message="record",
            add={"deploys/a.json": event(tmp_path, "a.json")},
            cwd=checkout,
        )

    assert git(remote, "for-each-ref", "--format=%(refname)") == "refs/heads/main"


def test_refuses_the_checked_out_branch_and_the_default_branch(
    tmp_path: Path, remote: Path, checkout: Path
) -> None:
    git(checkout, "switch", "--quiet", "-c", "work")
    source = {"deploys/a.json": event(tmp_path, "a.json")}

    for name, reason in (("work", "checked out"), ("main", "default branch")):
        with pytest.raises(DataBranchError, match=reason):
            write_data_branch(
                context(chdir=checkout),
                name,
                folder="deploys",
                message="record",
                add=source,
                cwd=checkout,
            )

    assert git(remote, "for-each-ref", "--format=%(refname)") == "refs/heads/main"
    assert git(remote, "rev-parse", "main") == git(checkout, "rev-parse", "origin/main")


def test_ruleset_rejection_stops_at_once_with_the_named_error(
    tmp_path: Path, remote: Path, checkout: Path
) -> None:
    pushes = tmp_path / "pushes"
    hook = remote / "hooks" / "pre-receive"
    # GitHub's ruleset output, as captured in renovatebot/renovate lib/util/git/errors.spec.ts
    hook.write_text(
        "#!/bin/sh\n"
        f"echo push >> '{pushes}'\n"
        f"echo 'error: GH013: Repository rule violations found for refs/heads/{BRANCH}.' >&2\n"
        "echo 'Review all repository rules at "
        f"https://github.com/OWNER/REPO/rules?ref=refs%2Fheads%2F{BRANCH}' >&2\n"
        "exit 1\n",
        encoding="utf-8",
    )
    hook.chmod(0o755)

    with pytest.raises(DataBranchError) as raised:
        write(checkout, add={"deploys/a.json": event(tmp_path, "a.json")})

    message = str(raised.value)
    assert "GH013: Repository rule violations found" in message
    assert f"'{BRANCH}'" in message
    assert "bake_data_branch" in message
    assert pushes.read_text(encoding="utf-8").splitlines() == ["push"]


class _RacedContext(Context):
    def __init__(self, *args, rival: Callable[[], object], **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.rival = rival
        self.pushes = 0

    def run(self, cmd, **kwargs):
        if "push" in cmd:
            self.pushes += 1
            if self.pushes == 1:
                self.rival()
        return super().run(cmd, **kwargs)


def test_rejected_push_rebuilds_from_the_new_tip_and_lands(
    tmp_path: Path, remote: Path, checkout: Path
) -> None:
    other = clone(tmp_path, remote, "other")
    write(checkout, add={"deploys/pypi/old.json": event(tmp_path, "old.json")})
    mock = context(chdir=checkout)
    raced = _RacedContext(
        command=mock.command,
        obj=mock.obj,
        info_name="raced",
        rival=lambda: write(other, add={"deploys/pypi/rival.json": event(tmp_path, "rival.json")}),
    )

    write_data_branch(
        raced,
        BRANCH,
        folder="deploys",
        message="prune",
        add={"deploys/pypi/mine.json": event(tmp_path, "mine.json")},
        delete=lambda entry: entry.path.endswith("old.json"),
        cwd=checkout,
    )

    assert raced.pushes == 2
    assert files_on_branch(remote) == ["deploys/pypi/mine.json", "deploys/pypi/rival.json"]


def test_racing_writers_from_two_clones_all_land(tmp_path: Path, remote: Path) -> None:
    clones = [clone(tmp_path, remote, "w1"), clone(tmp_path, remote, "w2")]

    def writer(number: int) -> str | None:
        name = f"deploys/pypi/{number:02}.json"
        return write(clones[number % 2], add={name: event(tmp_path, f"{number:02}.json")})

    with ThreadPoolExecutor(max_workers=10) as pool:
        commits = list(pool.map(writer, range(10)))

    assert None not in commits
    assert files_on_branch(remote) == [f"deploys/pypi/{n:02}.json" for n in range(10)]
    assert len(git(remote, "rev-list", BRANCH).splitlines()) == 10
    assert len(git(remote, "rev-list", "--max-parents=0", BRANCH).splitlines()) == 1


def test_prune_racing_writers_keeps_every_new_file(
    tmp_path: Path, remote: Path, checkout: Path
) -> None:
    write(
        checkout, add={f"deploys/old/{n}.json": event(tmp_path, f"old{n}.json") for n in range(3)}
    )
    clones = [clone(tmp_path, remote, "w1"), clone(tmp_path, remote, "w2")]

    def job(number: int) -> str | None:
        if number == 0:
            return write(checkout, delete=lambda entry: entry.path.startswith("deploys/old/"))
        name = f"deploys/new/{number}.json"
        return write(clones[number % 2], add={name: event(tmp_path, f"new{number}.json")})

    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(job, range(5)))

    assert files_on_branch(remote) == [f"deploys/new/{n}.json" for n in range(1, 5)]


def test_a_tip_moved_after_listing_is_fetched_by_branch_name_over_protocol_v0(
    tmp_path: Path, remote: Path, checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = clone(tmp_path, remote, "other")
    write(other, add={"deploys/pypi/a.json": event(tmp_path, "a.json")})
    git(checkout, "config", "--global", "protocol.version", "0")
    real_run = Context.run
    moved: list[bool] = []

    def run(self: Context, cmd: list[str], **kwargs) -> subprocess.CompletedProcess[str]:
        result = real_run(self, cmd, **kwargs)
        # a racing writer moves the branch between this writer's ls-remote and its fetch
        if "ls-remote" in cmd and "--symref" not in cmd and not moved:
            moved.append(True)
            write(other, add={"deploys/pypi/b.json": event(tmp_path, "b.json")})
        return result

    monkeypatch.setattr(Context, "run", run)

    write(checkout, add={"deploys/pypi/c.json": event(tmp_path, "c.json")})

    assert files_on_branch(remote) == [f"deploys/pypi/{name}.json" for name in "abc"]


def test_a_rewrite_to_the_same_repo_by_another_scheme_lands(
    tmp_path: Path, remote: Path, checkout: Path
) -> None:
    git(checkout, "config", "--global", f"url.file://{remote}.insteadOf", str(remote))

    write(checkout, add={"deploys/pypi/a.json": event(tmp_path, "a.json")})

    assert files_on_branch(remote) == ["deploys/pypi/a.json"]


def test_a_remote_given_as_a_path_fails_naming_the_fix(
    tmp_path: Path, remote: Path, checkout: Path
) -> None:
    with pytest.raises(DataBranchError, match="remote must be a configured remote name"):
        write(checkout, add={"deploys/pypi/a.json": event(tmp_path, "a.json")}, remote=str(remote))


def sign_with(tmp_path: Path, checkout: Path, *, fails: bool = False) -> Path:
    signer = tmp_path / ("broken-gpg" if fails else "fake-gpg")
    body = (
        "echo 'gpg: signing failed: No pinentry' >&2\nexit 2\n"
        if fails
        else 'echo "$*" > "$0.args"\necho \'[GNUPG:] SIG_CREATED D 1 8 00 0 X\' >&2\n'
        "printf -- '-----BEGIN PGP SIGNATURE-----\\nfake\\n-----END PGP SIGNATURE-----\\n'\n"
    )
    signer.write_text(f"#!/bin/sh\ncat > /dev/null\n{body}", encoding="utf-8")
    signer.chmod(0o755)
    git(checkout, "config", "commit.gpgsign", "true")
    git(checkout, "config", "gpg.program", str(signer))
    git(checkout, "config", "user.name", "Ada")
    git(checkout, "config", "user.email", "ada@example.com")
    return signer


def require_signed_pushes(tmp_path: Path, checkout: Path) -> None:
    # a config-defined hook, which bake's core.hooksPath does not turn off
    hook = tmp_path / "require-signed.sh"
    hook.write_text(
        "#!/bin/sh\n"
        "while read -r _ sha _ _; do\n"
        '  git cat-file commit "$sha" | grep -q "^gpgsig " || exit 1\n'
        "done\n",
        encoding="utf-8",
    )
    hook.chmod(0o755)
    git(checkout, "config", "hook.signed.event", "pre-push")
    git(checkout, "config", "hook.signed.command", hook.as_posix())


def test_a_checkout_that_signs_commits_pushes_a_signed_commit_as_its_user(
    tmp_path: Path, remote: Path, checkout: Path
) -> None:
    signer = sign_with(tmp_path, checkout)
    require_signed_pushes(tmp_path, checkout)

    commit = write(checkout, add={"deploys/pypi/a.json": event(tmp_path, "a.json")})

    assert commit == git(remote, "rev-parse", BRANCH)
    assert "gpgsig -----BEGIN PGP SIGNATURE-----" in git(remote, "cat-file", "commit", BRANCH)
    assert git(remote, "log", "-1", "--format=%an <%ae>|%cn <%ce>", BRANCH) == (
        "Ada <ada@example.com>|Ada <ada@example.com>"
    )
    assert signer.with_name("fake-gpg.args").read_text(encoding="utf-8").split() == [
        "--status-fd=2",
        "-bsau",
        "Ada",
        "<ada@example.com>",
    ]


def test_a_signed_commit_takes_the_committer_from_git_s_environment(
    tmp_path: Path, remote: Path, checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    signer = sign_with(tmp_path, checkout)
    monkeypatch.setenv("GIT_COMMITTER_NAME", "Grace")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "grace@example.com")

    write(checkout, add={"deploys/pypi/a.json": event(tmp_path, "a.json")})

    assert git(remote, "log", "-1", "--format=%an <%ae>|%cn <%ce>", BRANCH) == (
        "Ada <ada@example.com>|Grace <grace@example.com>"
    )
    assert signer.with_name("fake-gpg.args").read_text(encoding="utf-8").split()[-2:] == [
        "Grace",
        "<grace@example.com>",
    ]


def test_a_bad_commit_gpgsign_value_pushes_nothing(
    tmp_path: Path, remote: Path, checkout: Path
) -> None:
    git(checkout, "config", "commit.gpgsign", "ture")

    with pytest.raises(DataBranchError, match="bad boolean config value 'ture'"):
        write(checkout, add={"deploys/pypi/a.json": event(tmp_path, "a.json")})

    assert git(remote, "branch", "--list", BRANCH) == ""


def test_a_failed_signature_pushes_nothing_and_names_the_signer_s_cause(
    tmp_path: Path, remote: Path, checkout: Path
) -> None:
    sign_with(tmp_path, checkout, fails=True)

    with pytest.raises(DataBranchError) as raised:
        write(checkout, add={"deploys/pypi/a.json": event(tmp_path, "a.json")})

    message = str(raised.value)
    assert "\n" not in message
    assert message.endswith("gpg: signing failed: No pinentry")
    assert git(remote, "branch", "--list", BRANCH) == ""


def test_a_failed_signature_with_no_user_identity_pushes_nothing(
    tmp_path: Path, remote: Path, checkout: Path
) -> None:
    sign_with(tmp_path, checkout, fails=True)
    git(checkout, "config", "--unset", "user.name")
    git(checkout, "config", "--unset", "user.email")
    (tmp_path / "home" / ".gitconfig").write_text("", encoding="utf-8")

    with pytest.raises(DataBranchError, match="git could not sign the commit"):
        write(checkout, add={"deploys/pypi/a.json": event(tmp_path, "a.json")})

    assert git(remote, "branch", "--list", BRANCH) == ""


@pytest.fixture
def stalled_url() -> Iterator[str]:
    # the kernel accepts the connection and nothing ever answers the TLS handshake
    with socket.create_server(("127.0.0.1", 0)) as server:
        yield f"https://127.0.0.1:{server.getsockname()[1]}/octo/widgets.git"


def test_a_remote_that_never_answers_fails_the_write_and_the_read(
    tmp_path: Path, checkout: Path, stalled_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setattr(data_branch, "GIT_TIMEOUT_SECONDS", 3)
    monkeypatch.setattr(changes, "GIT_TIMEOUT_SECONDS", 3)
    git(checkout, "remote", "set-url", "origin", stalled_url)
    monkeypatch.chdir(checkout)

    with pytest.raises(DataBranchError, match="git ls-remote timed out after 3 seconds"):
        write(checkout, add={"deploys/pypi/a.json": event(tmp_path, "a.json")})
    with pytest.raises(subprocess.TimeoutExpired, match="git ls-remote"):
        fetch_storage_tip(Git(context(chdir=checkout)), BRANCH)


def test_a_push_that_lands_after_its_time_limit_is_found_by_the_named_check(
    tmp_path: Path, remote: Path, checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # git runs post-receive once the branch has moved, and the client waits for it to end
    hook = remote / "hooks" / "post-receive"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nsleep 10\n", encoding="utf-8", newline="\n")
    hook.chmod(0o755)
    # Windows can kill the push while it holds its remote-tracking ref's lock, which then stays
    git(checkout, "config", "--unset", "remote.origin.fetch")
    monkeypatch.setattr(data_branch, "GIT_TIMEOUT_SECONDS", 5)

    with pytest.raises(PushOutcomeUnknownError) as raised:
        write(checkout, add={"deploys/pypi/a.json": event(tmp_path, "a.json")})

    fetch, check = re.findall(r"`git ([^`]+)`", str(raised.value))
    git(checkout, *fetch.split())
    git(checkout, *check.split())
    assert files_on_branch(remote) == ["deploys/pypi/a.json"]
