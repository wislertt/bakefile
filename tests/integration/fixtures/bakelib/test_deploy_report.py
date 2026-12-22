import json
import os
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from bake import context
from bakelib.spaces.deploy_events import RootDeployEventsSpace
from bakelib.spaces.deploy_events import space as space_module
from bakelib.spaces.deploy_events.event import DeployEvent
from bakelib.spaces.deploy_events.record import storage_path
from bakelib.spaces.deploy_events.report import MISPLACED, UNREADABLE, month_period
from bakelib.spaces.deploy_events.space import ReportFormat

BRANCH = "bake-data"


GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Test",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "Test",
    "GIT_COMMITTER_EMAIL": "test@example.com",
}


# a stray's age is when it was added, so most stores are committed long ago
LONG_AGO = {"GIT_COMMITTER_DATE": (datetime.now(UTC) - timedelta(days=400)).isoformat()}


def _git(cwd: Path, *args: str, env: dict[str, str] = LONG_AGO) -> str:
    done = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=os.environ | GIT_ENV | env,
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def _add_entry(data: Path, entry: bytes) -> None:
    subprocess.run(
        ["git", "update-index", "--add", "-z", "--index-info"],
        cwd=data,
        env=os.environ | GIT_ENV,
        input=entry + b"\0",
        check=True,
    )


def _tree_lines(data: Path, tree: str) -> list[str]:
    return _git(data, "ls-tree", tree).splitlines()


def _mktree(data: Path, lines: list[str]) -> str:
    done = subprocess.run(
        # -z and bytes: text-mode stdin on Windows turns every LF, even one inside a name, into CRLF
        ["git", "mktree", "-z"],
        cwd=data,
        env=os.environ | GIT_ENV,
        input="".join(f"{line}\0" for line in lines).encode(),
        check=True,
        capture_output=True,
    )
    return done.stdout.decode().strip()


@pytest.fixture(autouse=True)
def isolated_git(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)


@pytest.fixture
def origin(tmp_path: Path) -> Path:
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "--quiet", "--bare", "-b", "main", str(origin))
    return origin


@pytest.fixture
def repo(tmp_path: Path, origin: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    repo = tmp_path / "repo"
    _git(tmp_path, "init", "--quiet", "-b", "main", str(repo))
    _git(repo, "remote", "add", "origin", str(origin))
    _git(repo, "commit", "--quiet", "--allow-empty", "-m", "chore: init")
    _git(repo, "push", "--quiet", "origin", "main")
    monkeypatch.chdir(repo)
    return repo


def _event(version: str, time: datetime, **fields: object) -> str:
    return DeployEvent.model_validate(
        {
            "repo": "octo/widgets",
            "unit": "default",
            "env": "pypi",
            "version": version,
            "sha": "",
            "ref": "refs/heads/main",
            "event_name": "push",
            "kind": "deployed",
            "time": time,
            "run_id": "1",
            "run_attempt": "1",
            "run_url": "",
            "production": True,
        }
        | fields
    ).to_json()


def _older_format(event: str) -> str:
    return json.dumps({key: value for key, value in json.loads(event).items() if key != "unit"})


def _storage_branch(tmp_path: Path, origin: Path, files: dict[str, str]) -> None:
    data = tmp_path / "data"
    _git(tmp_path, "init", "--quiet", "-b", BRANCH, str(data))
    for path, text in files.items():
        (data / path).parent.mkdir(parents=True, exist_ok=True)
        (data / path).write_text(text)
    _git(data, "add", ".")
    _git(data, "commit", "--quiet", "-m", "events")
    _git(data, "push", "--quiet", str(origin), BRANCH)


def _stray_blob(tmp_path: Path) -> str:
    (tmp_path / "stray").write_text("not an event")
    return _git(tmp_path / "data", "hash-object", "-w", str(tmp_path / "stray"))


class PyPiEvents(RootDeployEventsSpace):
    def _get_production_envs(self) -> set[str]:
        return {"pypi"}


# Markdown keeps a metric and its value on one line to match; test_terminal.py covers the look
def _report(
    repo: Path,
    *,
    dry_run: bool = False,
    prune: bool = False,
    output_format: ReportFormat = "markdown",
) -> None:
    with context(chdir=repo, dry_run=dry_run):
        PyPiEvents().deploy_report(prune=prune, output_format=output_format)


def _stored(origin: Path) -> list[str]:
    return _git(origin, "ls-tree", "-r", "--name-only", BRANCH).splitlines()


def _canonical(text: str) -> str:
    return storage_path(DeployEvent.from_json(text))


def _push_data(tmp_path: Path, origin: Path, message: str, env: dict[str, str] = LONG_AGO) -> None:
    data = tmp_path / "data"
    _git(data, "commit", "--quiet", "-m", message, env=env)
    _git(data, "push", "--quiet", str(origin), BRANCH)


@pytest.fixture
def events(tmp_path: Path, origin: Path) -> dict[str, str]:
    now = datetime.now(UTC).replace(microsecond=0)
    last_month = month_period(None, now).start + timedelta(days=2)
    old = _event("0.9.0", now - timedelta(days=200))
    new = _event("1.0.0", last_month)
    fix = _event("1.0.1", last_month + timedelta(days=1), run_id="2", fixes=["v1.0.0"])
    # a release of last month, so it would count if the report read it
    unread = _event("1.0.2", last_month, run_id="4")
    missing_field = json.loads(_event("1.0.2", now - timedelta(days=200)))
    del missing_field["env"]
    files = {
        _canonical(old): old,
        _canonical(new): new,
        _canonical(fix): fix,
        "deploys/default/pypi/broken.json": "{",
        "deploys/default/pypi/no-env.json": json.dumps(missing_field),
        "deploys/api/pypi/" + _canonical(old).rpartition("/")[2]: old,
        "deploys/default/npm/" + _canonical(old).rpartition("/")[2]: old,
        "deploys/default/pypi/renamed.json": old,
        # misplaced and added long ago, so it goes however young its content
        "deploys/default/pypi/young.json": new,
        "deploys/pypi/" + _canonical(unread).rpartition("/")[2]: _older_format(unread),
        "deploys/default/pypi/newer.json": json.dumps({"schema": 99}),
        "notes/keep.txt": "other data on the branch",
        "notes/old.json": old,
        "deploys.json": "{",
    }
    _storage_branch(tmp_path, origin, files)
    return files


KEPT = [
    "deploys.json",
    "deploys/default/pypi/newer.json",
    "notes/keep.txt",
    "notes/old.json",
]


def test_without_prune_the_report_pushes_nothing(
    repo: Path, origin: Path, events: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    before = _git(origin, "rev-parse", BRANCH)

    _report(repo, output_format="pretty")

    assert f"  {'Deployment frequency':<40}  2 deploys\n" in capsys.readouterr().out
    assert _git(origin, "rev-parse", BRANCH) == before
    assert len(_stored(origin)) == len(events)


def test_prune_deletes_only_under_deploys_in_one_commit_and_lists_each_path(
    repo: Path, origin: Path, events: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    before = _git(origin, "rev-parse", BRANCH)
    kept = {path: events[path] for path in KEPT}
    old, new, fix = sorted(path for path in events if path.startswith("deploys/default/pypi/2"))
    (older,) = (path for path in events if path.startswith("deploys/pypi/"))

    _report(repo, prune=True)

    out, err = capsys.readouterr()
    assert "| Change fail rate | 50% (1 of 2) |" in out
    assert sorted(_stored(origin)) == sorted([*KEPT, new, fix])
    assert _git(origin, "rev-parse", f"{BRANCH}^") == before
    assert {path: _git(origin, "show", f"{BRANCH}:{path}") for path in KEPT} == {
        path: text.strip() for path, text in kept.items()
    }
    deleted = sorted(set(events) - {*KEPT, new, fix})
    assert len(deleted) == 8
    for path in deleted:
        assert f"- `{path}`: " in out
    assert f"- `{old}`: older than" in out
    assert f"- `{older}`: an event of an older format this bake no longer reads" in out
    assert "skipped deploys/default/pypi/newer.json, of schema 99" in " ".join(err.split())


def test_a_prune_from_a_folder_below_the_git_root_reads_and_deletes_from_the_root(
    repo: Path,
    origin: Path,
    events: dict[str, str],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    new, fix = sorted(path for path in events if path.startswith("deploys/default/pypi/2"))[1:]
    below = repo / "below"
    below.mkdir()
    monkeypatch.chdir(below)

    _report(below, prune=True)

    assert "| Change fail rate | 50% (1 of 2) |" in capsys.readouterr().out
    assert sorted(_stored(origin)) == sorted([*KEPT, new, fix])


def test_a_dry_run_prune_deletes_nothing(
    repo: Path, origin: Path, events: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    before = _git(origin, "rev-parse", BRANCH)

    _report(repo, dry_run=True, prune=True)

    assert "Would delete 8 files under `deploys/`" in capsys.readouterr().out
    assert _git(origin, "rev-parse", BRANCH) == before
    assert len(_stored(origin)) == len(events)


def test_an_absent_branch_reports_no_deploys_and_pushes_nothing(
    repo: Path, origin: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _report(repo)

    assert "No deploys in this month." in capsys.readouterr().out
    assert _git(origin, "branch", "--list", BRANCH) == ""


@pytest.mark.parametrize("prune", [False, True])
@pytest.mark.parametrize("kind", ["gitlink", "name-not-utf-8"])
def test_an_entry_git_cannot_read_by_its_name_is_left_out_and_pruned(
    tmp_path: Path,
    repo: Path,
    origin: Path,
    capsys: pytest.CaptureFixture[str],
    kind: str,
    prune: bool,
) -> None:
    deploy = _event("1.0.0", month_period(None, datetime.now(UTC)).start + timedelta(days=2))
    _storage_branch(tmp_path, origin, {_canonical(deploy): deploy})
    data = tmp_path / "data"
    if kind == "gitlink":
        head = _git(data, "rev-parse", "HEAD")
        _add_entry(data, f"160000 {head}\tdeploys/default/pypi/sub".encode())
    else:
        _add_entry(
            data,
            f"100644 {_stray_blob(tmp_path)}\tdeploys/default/pypi/bad".encode() + b"\xff.json",
        )
    _push_data(tmp_path, origin, kind)

    _report(repo, prune=prune)

    assert "| Deployment frequency | 1 deploy |" in capsys.readouterr().out
    assert len(_stored(origin)) == (1 if prune else 2)


def test_prune_keeps_a_stray_added_within_deploy_events_keep_days(
    tmp_path: Path, repo: Path, origin: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    deploy = _event("1.0.0", datetime.now(UTC).replace(microsecond=0))
    _storage_branch(tmp_path, origin, {_canonical(deploy): deploy})
    data = tmp_path / "data"
    (data / "deploys" / "notes.txt").write_text("not an event")
    _git(data, "add", "deploys/notes.txt")
    _push_data(tmp_path, origin, "a stray", env={})
    before = _git(origin, "rev-parse", BRANCH)

    _report(repo, prune=True)

    assert "### Pruned" not in capsys.readouterr().out
    assert _git(origin, "rev-parse", BRANCH) == before


# as actions/checkout leaves it: main cut at its tip, the storage branch not fetched
def _depth_1_clone(tmp_path: Path, repo: Path, origin: Path) -> Path:
    _git(repo, "commit", "--quiet", "--allow-empty", "-m", "chore: second")
    _git(repo, "push", "--quiet", "origin", "main")
    clone = tmp_path / "ci"
    _git(tmp_path, "clone", "--quiet", "--depth", "1", origin.as_uri(), str(clone))
    assert _git(clone, "rev-parse", "--is-shallow-repository") == "true"
    assert _git(clone, "rev-list", "--count", "HEAD") == "1"
    return clone


@pytest.fixture(params=["full", "depth-1"])
def checkout(
    request: pytest.FixtureRequest,
    tmp_path: Path,
    repo: Path,
    origin: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Path:
    if request.param == "full":
        return repo
    clone = _depth_1_clone(tmp_path, repo, origin)
    monkeypatch.chdir(clone)
    return clone


STRAY_1970 = "deploys/default/pypi/19700101T000000Z-moved.json"
STRAY_2999 = "deploys/default/pypi/29990101T000000Z-moved.json"
TODAY: dict[str, str] = {}


def _write_stray(tmp_path: Path, path: str, year: int) -> None:
    stray = tmp_path / "data" / path
    stray.parent.mkdir(parents=True, exist_ok=True)
    stray.write_text(_event("0.1.0", datetime(year, 1, 1, tzinfo=UTC)))
    _git(tmp_path / "data", "add", ".")


@pytest.mark.parametrize(
    ("path", "year", "added", "kept"),
    [
        (STRAY_1970, 1970, TODAY, True),
        (STRAY_1970, 1970, LONG_AGO, False),
        (STRAY_2999, 2999, LONG_AGO, False),
    ],
    ids=["1970-added-today", "1970-added-long-ago", "2999-added-long-ago"],
)
def test_prune_ages_a_stray_only_by_when_it_was_added(
    tmp_path: Path,
    checkout: Path,
    origin: Path,
    path: str,
    year: int,
    added: dict[str, str],
    kept: bool,
) -> None:
    deploy = _event("1.0.0", datetime.now(UTC).replace(microsecond=0))
    _storage_branch(tmp_path, origin, {_canonical(deploy): deploy})
    _write_stray(tmp_path, path, year)
    _push_data(tmp_path, origin, "a stray", env=added)

    _report(checkout, prune=True)

    assert (path in _stored(origin)) is kept
    assert _canonical(deploy) in _stored(origin)


@pytest.mark.parametrize("how", ["from-a-side-branch", "by-the-merge-itself"])
@pytest.mark.parametrize(("merged", "kept"), [(TODAY, True), (LONG_AGO, False)])
def test_prune_ages_a_stray_a_merge_added_by_the_merge(
    tmp_path: Path, checkout: Path, origin: Path, how: str, merged: dict[str, str], kept: bool
) -> None:
    deploy = _event("1.0.0", datetime.now(UTC).replace(microsecond=0))
    _storage_branch(tmp_path, origin, {_canonical(deploy): deploy})
    data = tmp_path / "data"
    if how == "by-the-merge-itself":
        # an earlier life of the same path, long ago, must not age it
        _write_stray(tmp_path, STRAY_1970, 1970)
        _git(data, "commit", "--quiet", "-m", "a stray")
        _git(data, "rm", "--quiet", STRAY_1970)
        _git(data, "commit", "--quiet", "-m", "no stray")
    _git(data, "checkout", "--quiet", "-b", "side")
    if how == "from-a-side-branch":
        _write_stray(tmp_path, STRAY_1970, 1970)
    _git(data, "commit", "--quiet", "--allow-empty", "-m", "side")
    _git(data, "checkout", "--quiet", BRANCH)
    _git(data, "merge", "--quiet", "--no-ff", "--no-commit", "side")
    if how == "by-the-merge-itself":
        _write_stray(tmp_path, STRAY_1970, 1970)
    _push_data(tmp_path, origin, "merge side", env=merged)
    assert len(_git(data, "rev-list", "--parents", "-1", "HEAD").split()) == 3

    _report(checkout, prune=True)

    assert (STRAY_1970 in _stored(origin)) is kept


NEW_STRAYS = {
    "deploys/pypi/truncated.json": _older_format(_event("1.0.0", datetime.now(UTC)))[:-1],
    "deploys/pypi/misplaced.json": _event("1.0.0", datetime.now(UTC)),
    "deploys/pypi/foreign.json": '{"schema": 1}',
    "deploys/pypi/newer.json": '{"schema": 2}',
}


def _mixed_folder(tmp_path: Path, origin: Path) -> tuple[str, list[str]]:
    now = datetime.now(UTC).replace(microsecond=0)
    deploy = _event("1.0.0", now)
    older = {
        f"deploys/{folder}/older-{days}.json": _older_format(_event("0.9.0", now - timedelta(days)))
        for folder in ("pypi", "default/pypi")
        for days in (0, 400)
    }
    _storage_branch(tmp_path, origin, {_canonical(deploy): deploy})
    data = tmp_path / "data"
    for path, text in (NEW_STRAYS | older).items():
        (data / path).parent.mkdir(parents=True, exist_ok=True)
        (data / path).write_text(text)
    _git(data, "add", ".")
    return _canonical(deploy), sorted(older)


def test_prune_deletes_events_of_an_older_format_at_any_age_and_keeps_young_strays(
    tmp_path: Path, checkout: Path, origin: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    deploy, older = _mixed_folder(tmp_path, origin)
    _push_data(tmp_path, origin, "a mixed folder", env=TODAY)

    _report(checkout, dry_run=True, prune=True)

    out, err = capsys.readouterr()
    assert "Would delete 4 files under `deploys/`" in out
    for path in older:
        assert f"- `{path}`: an event of an older format this bake no longer reads" in out
    assert " ".join(err.split()).count("of an older format this bake no longer reads") == 1
    assert "skipped 4 deploy events of an older format" in " ".join(err.split())

    _report(checkout, prune=True)

    assert _stored(origin) == sorted([deploy, *NEW_STRAYS])


def test_prune_gives_each_file_of_an_old_mixed_folder_its_own_reason(
    tmp_path: Path, checkout: Path, origin: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    deploy, older = _mixed_folder(tmp_path, origin)
    _push_data(tmp_path, origin, "a mixed folder")

    _report(checkout, prune=True)

    out = capsys.readouterr().out
    reasons = dict.fromkeys(older, "an event of an older format this bake no longer reads") | {
        "deploys/pypi/truncated.json": UNREADABLE,
        "deploys/pypi/foreign.json": UNREADABLE,
        "deploys/pypi/misplaced.json": MISPLACED,
    }
    listed = [line for line in out.splitlines() if line.startswith("- `deploys/")]
    assert listed == [f"- `{path}`: {reason}" for path, reason in sorted(reasons.items())]
    assert _stored(origin) == sorted([deploy, "deploys/pypi/newer.json"])


def test_a_cut_storage_branch_history_still_lets_events_of_an_older_format_go(
    tmp_path: Path, repo: Path, origin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deploy, _ = _mixed_folder(tmp_path, origin)
    _push_data(tmp_path, origin, "a mixed folder")
    clone = _depth_1_clone(tmp_path, repo, origin)
    _git(clone, "fetch", "--quiet", "--depth", "1", "origin", BRANCH)
    monkeypatch.chdir(clone)

    _report(clone, prune=True)

    assert _stored(origin) == sorted([deploy, *NEW_STRAYS])


def test_prune_keeps_every_stray_when_the_storage_branch_s_own_history_is_cut(
    tmp_path: Path, repo: Path, origin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = _event("0.9.0", datetime.now(UTC).replace(microsecond=0) - timedelta(days=400))
    _storage_branch(tmp_path, origin, {_canonical(old): old})
    _write_stray(tmp_path, STRAY_1970, 1970)
    _push_data(tmp_path, origin, "a stray")
    clone = _depth_1_clone(tmp_path, repo, origin)
    _git(clone, "fetch", "--quiet", "--depth", "1", "origin", BRANCH)
    monkeypatch.chdir(clone)

    _report(clone, prune=True)

    assert _stored(origin) == [STRAY_1970]


def test_prune_deletes_a_stray_whose_name_holds_a_backslash(
    tmp_path: Path, repo: Path, origin: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    deploy = _event("1.0.0", datetime.now(UTC).replace(microsecond=0))
    _storage_branch(tmp_path, origin, {_canonical(deploy): deploy})
    data = tmp_path / "data"
    blob = _stray_blob(tmp_path)
    # by plumbing: Git for Windows refuses a backslash path in an index
    deploys = _mktree(data, [*_tree_lines(data, "HEAD:deploys"), f"100644 blob {blob}\ta\\b.json"])
    root = [line for line in _tree_lines(data, "HEAD") if not line.endswith("\tdeploys")]
    commit = _git(
        data,
        "commit-tree",
        _mktree(data, [*root, f"040000 tree {deploys}\tdeploys"]),
        "-p",
        "HEAD",
        "-m",
        "backslash",
    )
    _git(data, "push", "--quiet", str(origin), f"{commit}:refs/heads/{BRANCH}")

    _report(repo, prune=True)

    assert "- `deploys/a\\b.json`: " in capsys.readouterr().out
    assert _stored(origin) == [_canonical(deploy)]


def test_prune_leaves_a_file_rewritten_after_its_read(
    tmp_path: Path,
    repo: Path,
    origin: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    deploy = _event("1.0.0", datetime.now(UTC).replace(microsecond=0) - timedelta(days=400))
    path = _canonical(deploy)
    _storage_branch(tmp_path, origin, {path: "{"})
    real_write = space_module.write_data_branch

    def rewritten_first(*args: Any, **kwargs: Any) -> Any:
        (tmp_path / "data" / path).write_text(deploy)
        _git(tmp_path / "data", "add", path)
        _push_data(tmp_path, origin, "a deploy writes its event")
        return real_write(*args, **kwargs)

    monkeypatch.setattr(space_module, "write_data_branch", rewritten_first)

    _report(repo, prune=True)

    assert _stored(origin) == [path]
    assert _git(origin, "show", f"{BRANCH}:{path}") == deploy.strip()


def test_prune_reports_only_what_it_deleted_when_a_file_is_rewritten_after_its_read(
    tmp_path: Path,
    repo: Path,
    origin: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    deploy = _event("1.0.0", datetime.now(UTC).replace(microsecond=0) - timedelta(days=400))
    path = _canonical(deploy)
    stray = "deploys/default/pypi/stray.json"
    _storage_branch(tmp_path, origin, {path: "{", stray: "{"})
    real_write = space_module.write_data_branch

    def rewritten_first(*args: Any, **kwargs: Any) -> Any:
        (tmp_path / "data" / path).write_text(deploy)
        _git(tmp_path / "data", "add", path)
        _push_data(tmp_path, origin, "a deploy writes its event")
        return real_write(*args, **kwargs)

    monkeypatch.setattr(space_module, "write_data_branch", rewritten_first)

    _report(repo, prune=True)

    pruned = capsys.readouterr().out.split("### Pruned")[1]
    assert "Deleted 1 file under `deploys/`" in pruned
    assert f"`{stray}`" in pruned
    assert f"`{path}`" not in pruned
    assert _stored(origin) == [path]
    subject = _git(origin, "log", "-1", "--format=%s", BRANCH)
    assert subject == "chore(deploy-events): prune 1 file from deploys/"


def test_a_stray_name_s_control_characters_reach_the_log_as_visible_escapes(
    tmp_path: Path,
    repo: Path,
    origin: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    deploy = _event("1.0.0", datetime.now(UTC).replace(microsecond=0))
    _storage_branch(tmp_path, origin, {_canonical(deploy): deploy})
    data = tmp_path / "data"
    blob = _stray_blob(tmp_path)
    name = "x\x1b[2J\n::stop-commands::t\n.json"
    deploys = _mktree(data, [*_tree_lines(data, "HEAD:deploys"), f"100644 blob {blob}\t{name}"])
    tree = _mktree(data, [f"040000 tree {deploys}\tdeploys"])
    commit = _git(data, "commit-tree", tree, "-p", "HEAD", "-m", "control characters")
    _git(data, "push", "--quiet", str(origin), f"{commit}:refs/heads/{BRANCH}")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))

    for output_format in ("pretty", "markdown"):
        _report(repo, dry_run=True, prune=True, output_format=output_format)

    out, err = capsys.readouterr()
    assert out.count("deploys/x\\x1b[2J\\n::stop-commands::t\\n.json") == 2
    assert "\x1b[2J" not in out + err
    assert "\n::stop-commands::" not in out + err


def test_a_rollback_compares_versions_rendered_by_zerv(
    tmp_path: Path, repo: Path, origin: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    last_month = month_period(None, datetime.now(UTC)).start + timedelta(days=2)
    deploys = ["v1.1.0", "1.1.0", "1.1.0a1", "1.1.0+build.2", "release-1"]
    events = [
        _event(version, last_month + timedelta(days=day), run_id=str(day))
        for day, version in enumerate(deploys)
    ]
    _storage_branch(tmp_path, origin, {_canonical(event): event for event in events})

    _report(repo)

    out = capsys.readouterr().out
    assert "| Rework rate | 20% (1 of 5) |" in out
    assert "- Left out of the rollback rule: release-1, which zerv cannot render as SemVer." in out


def test_reports_per_unit_and_env(
    tmp_path: Path, repo: Path, origin: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    last_month = month_period(None, datetime.now(UTC)).start + timedelta(days=2)
    events = [
        _event("1.2.3rc1", last_month, production=False),
        _event("1.2.3-rc.1", last_month + timedelta(hours=1), production=False),
        _event("1.2.3", last_month + timedelta(days=1)),
        _event("1.2.3", last_month + timedelta(days=1), unit="api"),
        _event(
            "1.2.4", last_month + timedelta(days=2), unit="api", run_id="2", fixes=["api@v1.2.3"]
        ),
    ]
    _storage_branch(tmp_path, origin, {_canonical(event): event for event in events})

    _report(repo)

    out = capsys.readouterr().out
    total = out.split("### Repo total (production)")[1].split("###")[0]
    assert "| Deployment frequency | 3 deploys |" in total
    assert "| Change fail rate | 33% (1 of 3) |" in total
    assert out.index("### api / pypi (production)") < out.index("### default / pypi (production)")
    assert "| default | pypi | 2 | 0 |" in out
