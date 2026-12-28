import subprocess
from pathlib import Path
from typing import Any

import pytest
import typer

from bake import Context, context
from bake.ui.logger import strip_ansi
from bakelib.spaces.deploy_events import RootDeployEventsSpace
from bakelib.spaces.deploy_events.regressed_in import squash_message, unit_and_tag
from bakelib.utils.data_branch import UPLOAD_PACK
from tests.utils.git import without_git_options
from tests.utils.runs import captured
from tests.utils.stepped import invoke


class FakeGit:
    def __init__(self, trailers: str = "", remote_tags: tuple[str, ...] = ()) -> None:
        self.trailers = trailers
        self.remote_tags = remote_tags
        self.commands: list[list[str]] = []
        self.parsed: list[str] = []
        self.stalled = False

    def run(self, cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess:
        cmd = without_git_options(cmd)
        self.commands.append(cmd)
        if "interpret-trailers" in cmd:
            self.parsed.append(Path(cmd[-1]).read_text(encoding="utf-8"))
            stdout = self.trailers
        elif self.stalled and (timeout := kwargs.get("timeout")) is not None:
            raise subprocess.TimeoutExpired(kwargs.get("echo_cmd") or cmd, timeout)
        else:
            asked = {arg for arg in cmd if arg.startswith("refs/tags/")}
            stdout = "".join(
                f"{'0' * 40}\trefs/tags/{tag}\n{'1' * 40}\trefs/tags/{tag}^{{}}\n"
                for tag in self.remote_tags
                if f"refs/tags/{tag}" in asked
            )
        return captured(cmd, 0, stdout)


@pytest.fixture
def git(monkeypatch: pytest.MonkeyPatch) -> FakeGit:
    fake = FakeGit()
    monkeypatch.setattr(Context, "run", fake.run)
    return fake


def _check(tmp_path: Path, body: str) -> None:
    with context(chdir=tmp_path):
        RootDeployEventsSpace().check_regressed_in(body=body)


def _fails(tmp_path: Path, body: str, capsys: pytest.CaptureFixture) -> str:
    with pytest.raises(typer.Exit) as exit_info:
        _check(tmp_path, body)
    assert exit_info.value.exit_code == 1
    return strip_ansi(capsys.readouterr().err)


def test_body_with_no_trailer_passes_without_running_git(tmp_path: Path, git: FakeGit) -> None:
    _check(tmp_path, "Fix the parser.\n\nIt mentions regressions only in prose.")

    assert git.commands == []


def test_trailer_naming_a_tag_on_origin_passes(
    tmp_path: Path, git: FakeGit, capsys: pytest.CaptureFixture
) -> None:
    git.trailers = "Regressed-in: v1.2.3\n"
    git.remote_tags = ("v1.2.3",)

    _check(tmp_path, "Fix the parser.\n\nRegressed-in: v1.2.3\n")

    assert "v1.2.3" in strip_ansi(capsys.readouterr().err)


def test_trailers_are_read_by_git_as_a_commit_message_reads_them(
    tmp_path: Path, git: FakeGit
) -> None:
    git.trailers = "Regressed-in: v1.2.3\n"
    git.remote_tags = ("v1.2.3",)

    _check(tmp_path, "Fix the parser.\n\nRegressed-in: v1.2.3\n")

    parse, ls_remote = git.commands
    assert parse[:4] == ["git", "interpret-trailers", "--parse", "--no-divider"]
    assert ls_remote == ["git", "ls-remote", "--tags", UPLOAD_PACK, "origin", "refs/tags/v1.2.3"]


def test_missing_tag_fails_naming_it(
    tmp_path: Path, git: FakeGit, capsys: pytest.CaptureFixture
) -> None:
    git.trailers = "Regressed-in: v9.9.9\n"

    err = _fails(tmp_path, "Fix.\n\nRegressed-in: v9.9.9\n", capsys)

    assert "v9.9.9" in err
    assert "does not exist on origin" in err


def test_a_stalled_tag_lookup_stops_at_the_time_limit(tmp_path: Path, git: FakeGit) -> None:
    git.trailers = "Regressed-in: v1.2.3\n"
    git.stalled = True

    with pytest.raises(
        subprocess.TimeoutExpired, match=r"git ls-remote --tags .* timed out after 60 seconds"
    ):
        _check(tmp_path, "Fix.\n\nRegressed-in: v1.2.3\n")


@pytest.mark.parametrize("value", ["1.2.3", "v1.2", "v1.2.3-rc1", "v1.2.\u0663"])
def test_value_not_a_release_tag_fails_naming_the_form(
    tmp_path: Path, git: FakeGit, capsys: pytest.CaptureFixture, value: str
) -> None:
    git.trailers = f"Regressed-in: {value}\n"

    err = _fails(tmp_path, f"Fix.\n\nRegressed-in: {value}\n", capsys)

    assert value in err
    assert "vX.Y.Z" in err
    assert not any("ls-remote" in cmd for cmd in git.commands)


@pytest.mark.parametrize(
    "body",
    [
        "Fix the parser.\nRegressed-in: v1.2.3\n",
        "Fix the parser.\n\nRegressed-in: v1.2.3\n\nThanks for the report.\n",
    ],
    ids=["glued-to-text", "followed-by-a-paragraph"],
)
def test_line_git_does_not_read_as_a_trailer_fails(
    tmp_path: Path, git: FakeGit, capsys: pytest.CaptureFixture, body: str
) -> None:
    git.trailers = ""

    err = _fails(tmp_path, body, capsys)

    assert "own last paragraph" in err


def test_trailer_paragraphs_github_appends_are_cut_as_the_recorder_cuts_them(
    tmp_path: Path, git: FakeGit
) -> None:
    git.trailers = "Regressed-in: v1.2.3\n"
    git.remote_tags = ("v1.2.3",)

    _check(
        tmp_path,
        "Fix.\n\nRegressed-in: v1.2.3\n\nCo-authored-by: A <a@example.com>\n\n"
        "Signed-off-by: B <b@example.com>\n",
    )

    assert git.parsed == ["Fix.\n\nRegressed-in: v1.2.3\n"]


def test_two_trailers_naming_two_tags_on_origin_pass(
    tmp_path: Path, git: FakeGit, capsys: pytest.CaptureFixture
) -> None:
    git.trailers = "Regressed-in: v1.2.3\nRegressed-in: v1.3.0\n"
    git.remote_tags = ("v1.2.3", "v1.3.0")

    _check(tmp_path, "Fix.\n\nRegressed-in: v1.2.3\nRegressed-in: v1.3.0\n")

    assert "v1.2.3, v1.3.0" in strip_ansi(capsys.readouterr().err)


def test_one_of_two_tags_missing_fails_naming_only_it(
    tmp_path: Path, git: FakeGit, capsys: pytest.CaptureFixture
) -> None:
    git.trailers = "Regressed-in: v1.2.3\nRegressed-in: v1.3.0\n"
    git.remote_tags = ("v1.2.3",)

    err = _fails(tmp_path, "Fix.\n\nRegressed-in: v1.2.3\nRegressed-in: v1.3.0\n", capsys)

    assert "v1.3.0" in err
    assert "v1.2.3" not in err


def test_body_is_read_from_the_pr_body_variable(
    tmp_path: Path, git: FakeGit, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PR_BODY", "Fix.\nRegressed-in: v1.2.3\n")

    ctx = context(chdir=tmp_path)
    with ctx:
        result = invoke(RootDeployEventsSpace(), ["check-regressed-in"], ctx)

    assert result.exit_code == 1
    assert git.commands[0][1] == "interpret-trailers"


class TwoUnits(RootDeployEventsSpace):
    def _get_deploy_units(self) -> set[str]:
        return {"web", "api", "services/db"}


def _check_units(tmp_path: Path, body: str) -> None:
    with context(chdir=tmp_path):
        TwoUnits().check_regressed_in(body=body)


@pytest.mark.parametrize("value", ["v1.2.3", "default@v1.2.3"])
def test_one_unit_takes_a_bare_tag_or_its_own_unit(
    tmp_path: Path, git: FakeGit, capsys: pytest.CaptureFixture, value: str
) -> None:
    git.trailers = f"Regressed-in: {value}\n"
    git.remote_tags = ("v1.2.3",)

    _check(tmp_path, f"Fix.\n\nRegressed-in: {value}\n")

    assert value in strip_ansi(capsys.readouterr().err)
    assert git.commands[-1][-1] == "refs/tags/v1.2.3"


def test_one_unit_refuses_another_unit_naming_its_own(
    tmp_path: Path, git: FakeGit, capsys: pytest.CaptureFixture
) -> None:
    git.trailers = "Regressed-in: api@v1.2.3\n"

    err = _fails(tmp_path, "Fix.\n\nRegressed-in: api@v1.2.3\n", capsys)

    assert "not a Deploy unit of this repo: default" in err
    assert not any("ls-remote" in cmd for cmd in git.commands)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("v1.2.3", "names no Deploy unit, and this repo has several; write it as <unit>@v1.2.3"),
        ("db@v1.2.3", "names 'db', not a Deploy unit of this repo: api, services/db, web"),
        ("services/web@v1.2.3", "names 'services/web', not a Deploy unit of this repo"),
        ("api@1.2.3", "is not a release tag"),
        ("api@v1.2.3-rc.1", "is not a release tag"),
        ("a@b@v1.2.3", "is not a release tag"),
    ],
)
def test_several_units_refuse_a_bare_tag_an_unknown_unit_and_a_bad_tag(
    tmp_path: Path, git: FakeGit, capsys: pytest.CaptureFixture, value: str, expected: str
) -> None:
    git.trailers = f"Regressed-in: {value}\n"

    with pytest.raises(typer.Exit):
        _check_units(tmp_path, f"Fix.\n\nRegressed-in: {value}\n")

    err = strip_ansi(capsys.readouterr().err)
    assert expected in " ".join(err.split())


def test_several_units_take_one_line_per_unit_on_origin(
    tmp_path: Path, git: FakeGit, capsys: pytest.CaptureFixture
) -> None:
    lines = "Regressed-in: api@v1.2.3\nRegressed-in: services/db@v1.2.3\n"
    git.trailers = lines
    git.remote_tags = ("v1.2.3",)

    _check_units(tmp_path, f"Fix.\n\n{lines}")

    assert "api@v1.2.3, services/db@v1.2.3" in strip_ansi(capsys.readouterr().err)
    assert git.commands[-1] == [
        "git",
        "ls-remote",
        "--tags",
        UPLOAD_PACK,
        "origin",
        "refs/tags/v1.2.3",
    ]


def test_a_unit_tag_missing_on_origin_fails_naming_the_value(
    tmp_path: Path, git: FakeGit, capsys: pytest.CaptureFixture
) -> None:
    git.trailers = "Regressed-in: api@v9.9.9\n"

    with pytest.raises(typer.Exit):
        _check_units(tmp_path, "Fix.\n\nRegressed-in: api@v9.9.9\n")

    assert "api@v9.9.9 names a tag that does not exist on origin" in strip_ansi(
        capsys.readouterr().err
    )


@pytest.mark.parametrize(
    ("value", "split"),
    [
        ("v1.2.3", (None, "v1.2.3")),
        ("api@v1.2.3", ("api", "v1.2.3")),
        ("services/api@v1.2.3", ("services/api", "v1.2.3")),
        ("a@b@v1.2.3", ("a", "b@v1.2.3")),
    ],
)
def test_a_value_splits_into_its_unit_and_tag(value: str, split: tuple[str | None, str]) -> None:
    assert unit_and_tag(value) == split


@pytest.mark.parametrize("separator", ["\r", "\x0c", "\x85", "\u2028"], ids=repr)
def test_a_trailer_after_any_line_break_the_recorder_reads_is_checked(
    tmp_path: Path, git: FakeGit, capsys: pytest.CaptureFixture, separator: str
) -> None:
    git.trailers = "Regressed-in: v9.9.9\n"

    err = _fails(tmp_path, f"Tidy.{separator}{separator}Regressed-in: v9.9.9", capsys)

    assert "v9.9.9 names a tag that does not exist on origin" in err
    assert git.parsed == ["Tidy.\n\nRegressed-in: v9.9.9\n"]


def test_every_git_call_raises_on_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeGit(trailers="Regressed-in: v1.2.3\n", remote_tags=("v1.2.3",))
    checks: list[object] = []

    def run(_self: Context, cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess:
        checks.append(kwargs.get("check"))
        return fake.run(cmd, **kwargs)

    monkeypatch.setattr(Context, "run", run)

    _check(tmp_path, "Fix the parser.\n\nRegressed-in: v1.2.3\n")

    assert checks == [True, True]


def test_a_trailer_in_the_title_is_checked_as_the_squash_message_carries_it(
    tmp_path: Path, git: FakeGit, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PR_TITLE", "fix: x\u2028\u2028Regressed-in: v1.0.0\u2028Co-authored-by: x")
    monkeypatch.setenv("PR_NUMBER", "12")
    monkeypatch.setenv("PR_BODY", "")
    git.trailers = "Regressed-in: v1.0.0\nCo-authored-by: x (#12)\n"

    ctx = context(chdir=tmp_path)
    with ctx:
        result = invoke(RootDeployEventsSpace(), ["check-regressed-in"], ctx)

    assert result.exit_code == 1
    assert git.parsed == ["fix: x\n\nRegressed-in: v1.0.0\nCo-authored-by: x (#12)\n"]


@pytest.mark.parametrize(
    ("title", "number", "body", "message"),
    [
        ("", None, "Fix.", "Fix."),
        ("fix: x", "7", "", "fix: x (#7)"),
        ("fix: x", "7", "Fix.", "fix: x (#7)\n\nFix."),
        ("fix: x", None, "Fix.", "fix: x\n\nFix."),
    ],
    ids=["body-only", "title-only", "both", "no-number"],
)
def test_the_squash_message_joins_title_number_and_body(
    title: str, number: str | None, body: str, message: str
) -> None:
    assert squash_message(title, body, number=number) == message
