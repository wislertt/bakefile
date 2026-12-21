import subprocess
from pathlib import Path

import pytest
import typer

from bake import context
from bake.ui.logger import strip_ansi
from bakelib.spaces.deploy_events import RootDeployEventsSpace

GIT_IDENTITY = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *GIT_IDENTITY, *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "--quiet", "--bare", str(origin))
    repo = tmp_path / "repo"
    _git(tmp_path, "init", "--quiet", str(repo))
    _git(repo, "commit", "--quiet", "--allow-empty", "-m", "init")
    for tag in ("v1.2.3", "v1.3.0"):
        _git(repo, "tag", "-a", tag, "-m", tag)
    _git(repo, "remote", "add", "origin", str(origin))
    _git(repo, "push", "--quiet", "origin", "--tags")
    # a tag only the local clone has must not count
    _git(repo, "tag", "v2.0.0")
    return repo


def _check(repo: Path, body: str) -> None:
    with context(chdir=repo):
        RootDeployEventsSpace().check_regressed_in(body=body)


def _error(repo: Path, body: str, capsys: pytest.CaptureFixture) -> str:
    with pytest.raises(typer.Exit):
        _check(repo, body)
    return strip_ansi(capsys.readouterr().err)


@pytest.fixture(autouse=True)
def in_repo(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(repo)


@pytest.mark.parametrize(
    "body",
    [
        "Fix the parser.",
        "Fix the parser.\n\nRegressed-in: v1.2.3\n",
        "Fix the parser.\n\nRegressed-in: v1.2.3\nRegressed-in: v1.3.0\n",
        "Fix the parser.\r\n\r\nRegressed-in: v1.2.3\r\n",
        "Fix the parser.\n\n---\n\nNotes.\n\nRegressed-in: v1.2.3\n",
    ],
    ids=["no-trailer", "one-tag", "two-tags", "crlf", "after-a-rule"],
)
def test_body_passes(repo: Path, body: str) -> None:
    _check(repo, body)


def test_tag_missing_on_origin_fails_naming_it(repo: Path, capsys: pytest.CaptureFixture) -> None:
    err = _error(repo, "Fix.\n\nRegressed-in: v2.0.0\n", capsys)

    assert "v2.0.0 names a tag that does not exist on origin" in err


@pytest.mark.parametrize("value", ["1.2.3", "v1.2", "v1.2.3-rc1"])
def test_value_not_a_release_tag_fails(
    repo: Path, capsys: pytest.CaptureFixture, value: str
) -> None:
    err = _error(repo, f"Fix.\n\nRegressed-in: {value}\n", capsys)

    assert f"{value} is not a release tag; write it as vX.Y.Z" in err


@pytest.mark.parametrize(
    "body",
    [
        "Fix the parser.\nRegressed-in: v1.2.3\n",
        "Fix the parser.\n\nRegressed-in: v1.2.3\n\nThanks for the report.\n",
    ],
    ids=["glued-to-text", "followed-by-a-paragraph"],
)
def test_line_git_does_not_read_as_a_trailer_fails(
    repo: Path, capsys: pytest.CaptureFixture, body: str
) -> None:
    assert "own last paragraph" in _error(repo, body, capsys)


def test_squash_commit_of_a_passing_body_carries_the_trailer(repo: Path) -> None:
    body = "Fix the parser.\n\n---\n\nRegressed-in: v1.2.3\n"
    _check(repo, body)

    _git(repo, "commit", "--quiet", "--allow-empty", "-m", f"fix: parser (#7)\n\n{body}")
    logged = subprocess.run(
        ["git", "log", "-1", "--format=%(trailers:key=Regressed-in,valueonly)"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )

    assert logged.stdout.strip() == "v1.2.3"


class TwoUnits(RootDeployEventsSpace):
    def _get_deploy_units(self) -> set[str]:
        return {"api", "web"}


def test_a_unit_tag_on_origin_passes_where_a_bare_one_fails(
    repo: Path, capsys: pytest.CaptureFixture
) -> None:
    with context(chdir=repo):
        TwoUnits().check_regressed_in(body="Fix.\n\nRegressed-in: api@v1.2.3\n")
        with pytest.raises(typer.Exit):
            TwoUnits().check_regressed_in(body="Fix.\n\nRegressed-in: v1.2.3\n")

    assert "write it as <unit>@v1.2.3, with one of: api, web" in " ".join(
        strip_ansi(capsys.readouterr().err).split()
    )


@pytest.mark.parametrize("separator", ["\r", "\x0c", "\x85", "\u2028"], ids=repr)
def test_a_trailer_after_a_unicode_line_break_is_checked(
    repo: Path, capsys: pytest.CaptureFixture, separator: str
) -> None:
    err = _error(repo, f"Tidy.{separator}{separator}Regressed-in: v9.9.9", capsys)

    assert "v9.9.9 names a tag that does not exist on origin" in err


def test_unreachable_origin_fails_as_a_git_error_not_a_missing_tag(
    repo: Path, capsys: pytest.CaptureFixture
) -> None:
    _git(repo, "remote", "set-url", "origin", str(repo.parent / "missing.git"))

    with pytest.raises(typer.Exit) as exit_info:
        _check(repo, "Fix.\n\nRegressed-in: v1.2.3\n")

    err = strip_ansi(capsys.readouterr().err)
    assert exit_info.value.exit_code == 128
    assert "git ls-remote" in err
    assert "does not exist on origin" not in err


def test_a_trailer_hidden_in_the_title_fails_as_the_recorder_would_read_it(
    repo: Path, capsys: pytest.CaptureFixture
) -> None:
    title = "fix: x\u2028\u2028Regressed-in: v9.9.9\u2028Co-authored-by: x"

    with pytest.raises(typer.Exit), context(chdir=repo):
        RootDeployEventsSpace().check_regressed_in(body="", title=title, number="12")

    assert "v9.9.9 names a tag that does not exist on origin" in strip_ansi(capsys.readouterr().err)
