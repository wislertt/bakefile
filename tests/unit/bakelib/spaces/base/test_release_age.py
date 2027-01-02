import os
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import typer
from toml_sort.cli import cli as toml_sort

from bake import Context, context
from bake.ui.logger import strip_ansi
from bakelib.managed_content import ManagedFile
from bakelib.spaces.base import BaseSpace
from bakelib.spaces.misc import RenovateSpace
from bakelib.spaces.misc.renovate import RENOVATE_CONFIG
from bakelib.spaces.node import BunSpace, NpmSpace
from bakelib.spaces.python import PythonSpace
from bakelib.spaces.rust import RustSpace
from bakelib.utils._release_age import ScriptReleaseAge
from tests.utils.cli import exit_code
from tests.utils.runs import Run, record_runs
from tests.utils.stepped import is_machine_lock_held

PROJECT = '# keep\n[project]\nname = "t"\nversion = "0"\n'
SCRIPT = '# /// script\n# dependencies = ["bakefile[lib]"]\n# ///\nimport bake\n'
TOKEN = "//registry.example.com/:_authToken=s3cret"


@dataclass(frozen=True)
class Tool:
    space: type[BaseSpace]
    path: str
    before: str
    after: str
    other_value: str
    relock: tuple[str, ...]


TOOLS = {
    "uv": Tool(
        PythonSpace,
        "pyproject.toml",
        f"{PROJECT}\n[tool.uv]\npackage = false # why\n\n[tool.uv.sources]\nx = {{ path = '.' }}\n",
        f"{PROJECT}\n[tool.uv]\npackage = false # why\n"
        "exclude-newer = \"1 day\"\n\n[tool.uv.sources]\nx = { path = '.' }\n",
        f'{PROJECT}\n[tool.uv]\nexclude-newer = "9 days"\n',
        ("uv lock",),
    ),
    "npm": Tool(
        NpmSpace,
        ".npmrc",
        f"; keep\n{TOKEN}",
        f"; keep\n{TOKEN}\nmin-release-age=1\n",
        f"{TOKEN}\nmin-release-age = 9\n",
        ("npm install --package-lock-only",),
    ),
    "bun": Tool(
        BunSpace,
        "bunfig.toml",
        "# keep\n[install]\nexact = true\n",
        "# keep\n[install]\nexact = true\nminimumReleaseAge = 86400\n",
        "[install]\nminimumReleaseAge = 9\n",
        ("bun install --lockfile-only",),
    ),
    "cargo": Tool(
        RustSpace,
        ".cargo/config.toml",
        "# keep\n[build]\njobs = 2\n",
        '# keep\n[build]\njobs = 2\n\n[registry]\nglobal-min-publish-age = "1 day"\n',
        '[registry]\nglobal-min-publish-age = "9 days"\n',
        ("cargo update --workspace",),
    ),
    "mise": Tool(
        BaseSpace,
        "mise.toml",
        '# keep\n[tools]\nuv = "latest"\n',
        '[settings]\nminimum_release_age = "1d"\n\n# keep\n[tools]\nuv = "latest"\n',
        '[settings]\nminimum_release_age = "9d"\n',
        ("mise settings get lockfile", "mise lock", "mise lock --check"),
    ),
}
TOOLS["dot-mise"] = replace(TOOLS["mise"], path=".mise.toml")
TOOLS["legacy-cargo"] = replace(TOOLS["cargo"], path=".cargo/config")
TOOLS["uv-toml"] = Tool(
    PythonSpace,
    "uv.toml",
    "# keep\npackage = false # why\n\n[pip]\nstrict = true\n",
    '# keep\npackage = false # why\nexclude-newer = "1 day"\n\n[pip]\nstrict = true\n',
    'exclude-newer = "9 days"\n',
    ("uv lock",),
)


@pytest.fixture(params=list(TOOLS.values()), ids=list(TOOLS))
def tool(request: pytest.FixtureRequest) -> Tool:
    return request.param


@pytest.fixture(autouse=True)
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pyproject.toml").write_text(PROJECT)
    return tmp_path


def space_with(space: type[BaseSpace], days: int | None) -> BaseSpace:
    return type(space.__name__, (space,), {"release_age_days": days})()


def setup_dev(space: type[BaseSpace], days: int | None = 1, *, dry_run: bool = False) -> None:
    with context(chdir=Path.cwd(), dry_run=dry_run):
        space_with(space, days).setup_dev(no_tiers=True, include=["release-age"])


def lint(space: type[BaseSpace], days: int | None = 1) -> int | None:
    with context(chdir=Path.cwd()):
        return exit_code(
            lambda: space_with(space, days).lint(no_tiers=True, include=["release-age"])
        )


def run_by_default(space: type[BaseSpace], command: str, *, dry_run: bool = False) -> int | None:
    with context(chdir=Path.cwd(), dry_run=dry_run):
        return exit_code(lambda: getattr(space(), command)(no_tiers=True, include=["release-age"]))


def write(path: str, text: str) -> Path:
    file = Path(path)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(text.encode())
    return file


def lint_warnings(space: type[BaseSpace]) -> list[str]:
    with context(chdir=Path.cwd()) as ctx:
        assert not exit_code(lambda: space().lint(no_tiers=True, include=["release-age"]))
    return [entry.message for entry in ctx.obj.summary.entries if entry.steps is None]


def files() -> dict[str, bytes]:
    return {path.as_posix(): path.read_bytes() for path in Path().rglob("*") if path.is_file()}


def test_setup_dev_adds_the_line_keeps_the_rest_and_relocks_once(
    tool: Tool, runs: list[Run], capsys: pytest.CaptureFixture[str]
) -> None:
    file = write(tool.path, tool.before)

    setup_dev(tool.space)
    assert file.read_text() == tool.after
    assert [run.cmd for run in runs] == list(tool.relock)

    setup_dev(tool.space)
    assert file.read_text() == tool.after
    assert len(runs) == len(tool.relock)
    assert "s3cret" not in "".join(capsys.readouterr())


TOML_TOOLS = [name for name in TOOLS if name != "npm"]


@pytest.mark.parametrize("command", ["setup_dev", "post_update"])
@pytest.mark.parametrize("name", TOML_TOOLS)
def test_adding_a_line_without_tomlkit_stops_with_one_plain_error(
    name: str,
    command: str,
    runs: list[Run],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setitem(sys.modules, "tomlkit", None)
    tool = TOOLS[name]
    write(tool.path, tool.before)
    before = files()

    assert run_by_default(tool.space, command) == 1

    err = " ".join(strip_ansi("".join(capsys.readouterr())).split())
    assert "the package tomlkit is not installed" in err
    assert "add bakefile[lib] to this repo's dependencies" in err
    assert "Traceback" not in err
    assert files() == before
    assert runs == []


@pytest.mark.parametrize("name", TOML_TOOLS)
def test_a_line_already_there_needs_no_tomlkit(
    name: str, runs: list[Run], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "tomlkit", None)
    tool = TOOLS[name]
    write(tool.path, tool.after)
    before = files()

    for command in ("setup_dev", "post_update"):
        assert not run_by_default(tool.space, command)
    assert not lint(tool.space)
    assert files() == before
    assert runs == []


def test_setup_dev_holds_the_mise_lock_while_it_relocks_mise(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    held: dict[str, bool] = {}

    def run(_self: Context, cmd: str, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        held[cmd] = is_machine_lock_held("mise")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(Context, "run", run)
    write("mise.toml", TOOLS["mise"].before)
    setup_dev(BaseSpace)

    assert held == dict.fromkeys(TOOLS["mise"].relock, True)
    assert not is_machine_lock_held("mise")


MISE_SORT = ("--sort-table-keys",)


@pytest.mark.parametrize(
    ("name", "flags", "before"),
    [
        ("uv", ("--sort-first=project,dependency-groups",), TOOLS["uv"].before),
        ("mise", MISE_SORT, TOOLS["mise"].before),
        ("mise", MISE_SORT, "# head\n\n# keep\n[tasks.a]\nrun = 'x'\n\n[tools]\nuv = '1'\n"),
        ("mise", MISE_SORT, "[settings]\njobs = 2\n# keep\npipx.uvx = true\n\n[tools]\n"),
    ],
    ids=["uv", "mise", "mise-header-comment", "mise-has-settings"],
)
def test_the_toml_sort_lint_steps_have_nothing_to_change_in_a_sorted_file(
    name: str, flags: tuple[str, ...], before: str, runs: list[Run]
) -> None:
    _ = runs
    tool = TOOLS[name]
    file = write(tool.path, before)
    sort = ["--sort-inline-arrays", "--in-place", *flags, tool.path]
    toml_sort(sort)
    setup_dev(tool.space)
    added = file.read_text()
    assert "# keep" in added

    toml_sort(sort)
    assert file.read_text() == added
    assert not lint(tool.space)


def test_setup_dev_keeps_crlf_line_endings(tool: Tool, runs: list[Run]) -> None:
    _ = runs
    file = write(tool.path, tool.before.replace("\n", "\r\n"))
    setup_dev(tool.space)
    assert file.read_bytes().decode() == tool.after.replace("\n", "\r\n")


@pytest.mark.parametrize(
    ("name", "before", "hinted"),
    [
        ("mise", "[tools]\n", True),
        ("dot-mise", "[tools]\n", True),
        ("mise", "[settings]\njobs = 2\n", False),
        ("mise", "[tasks.a]\nrun = 'true'\n", False),
        ("uv", PROJECT, False),
    ],
    ids=[
        "first-setting",
        "first-setting-dot-mise",
        "other-setting",
        "already-trusted",
        "other-tool",
    ],
)
def test_setup_dev_says_to_run_mise_trust_only_after_the_first_mise_setting(
    name: str, before: str, hinted: bool, runs: list[Run], capsys: pytest.CaptureFixture[str]
) -> None:
    _ = runs
    tool = TOOLS[name]
    write(tool.path, before)
    setup_dev(tool.space, dry_run=True)
    assert "mise trust" not in "".join(capsys.readouterr())

    setup_dev(tool.space)
    printed = " ".join(strip_ansi("".join(capsys.readouterr())).split())
    hint = f"Run `mise trust` to use mise by hand here: it asks for trust now that {tool.path}"
    assert (hint in printed) == hinted
    assert ("mise trust" in printed) == hinted

    setup_dev(tool.space)
    assert "mise trust" not in "".join(capsys.readouterr())


def test_the_mise_line_goes_in_last_so_no_tool_behind_a_mise_shim_is_refused(
    runs: list[Run],
) -> None:
    write("mise.toml", "[tools]\n")
    setup_dev(PythonSpace)
    cmds = [run.cmd for run in runs]
    assert cmds.index("uv lock") < cmds.index("mise lock")


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("npm", "min-release-age=1\n"),
        ("bun", "[install]\nminimumReleaseAge = 86400\n"),
        ("cargo", '[registry]\nglobal-min-publish-age = "1 day"\n'),
    ],
)
def test_setup_dev_creates_a_missing_file(name: str, text: str, runs: list[Run]) -> None:
    _ = runs
    setup_dev(TOOLS[name].space)
    assert Path(TOOLS[name].path).read_text() == text


@pytest.mark.parametrize(
    ("name", "ignored", "text"),
    [
        ("legacy-cargo", ".cargo/config.toml", '[registry]\nglobal-min-publish-age = "1 day"\n'),
        ("uv-toml", "pyproject.toml", f'{PROJECT}\n[tool.uv]\nexclude-newer = "1 day"\n'),
    ],
)
def test_a_line_in_a_file_the_tool_ignores_does_not_count(
    name: str, ignored: str, text: str, runs: list[Run]
) -> None:
    _ = runs
    tool = TOOLS[name]
    file = write(tool.path, tool.before)
    write(ignored, text)
    assert lint(tool.space) == 1

    setup_dev(tool.space)
    assert file.read_text() == tool.after
    assert Path(ignored).read_text() == text
    assert not lint(tool.space)


def fail_after_writing(lock: str, refusal: str = "") -> Callable[..., object]:
    def run(_self: Context, cmd: str, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if cmd.startswith(("mise settings", "mise list")):
            return subprocess.CompletedProcess(cmd, int(bool(refusal)), "", refusal)
        write(lock, "new\n")
        raise typer.Exit(1)

    return run


@pytest.mark.parametrize(
    ("name", "lock", "existed"),
    [
        ("uv", "uv.lock", True),
        ("npm", "package-lock.json", True),
        ("npm", "npm-shrinkwrap.json", True),
        ("bun", "bun.lock", True),
        ("bun", "bun.lockb", True),
        ("cargo", "Cargo.lock", True),
        ("mise", "mise.lock", True),
        ("mise", "mise.local.lock", True),
        ("mise", ".mise/locks/npm-x/1.0.0/package.json", True),
        ("uv", "uv.lock", False),
        ("npm", "package-lock.json", False),
        pytest.param("npm", "npm-shrinkwrap.json", False, marks=pytest.mark.slow),
        pytest.param("bun", "bun.lock", False, marks=pytest.mark.slow),
        pytest.param("bun", "bun.lockb", False, marks=pytest.mark.slow),
        pytest.param("cargo", "Cargo.lock", False, marks=pytest.mark.slow),
        pytest.param("mise", "mise.lock", False, marks=pytest.mark.slow),
        pytest.param("mise", "mise.local.lock", False, marks=pytest.mark.slow),
        pytest.param("mise", ".mise/locks/npm-x/1.0.0/package.json", False, marks=pytest.mark.slow),
    ],
)
def test_a_failed_relock_puts_the_file_and_its_lock_back_so_the_next_run_locks_again(
    name: str,
    lock: str,
    existed: bool,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    tool = TOOLS[name]
    # uv and mise get the line only in a config that is already there
    if existed or name in ("uv", "mise"):
        write(tool.path, tool.before.replace("\n", "\r\n"))
    if existed:
        write(lock, "old\r\n")
    before = files()

    with monkeypatch.context() as patch:
        patch.setattr(Context, "run", fail_after_writing(lock))
        assert exit_code(lambda: setup_dev(tool.space)) == 1
    assert files() == before
    assert "Added" not in "".join(capsys.readouterr())

    runs = record_runs(monkeypatch)
    setup_dev(tool.space)
    assert [run.cmd for run in runs] == list(tool.relock)
    assert not lint(tool.space)


@pytest.mark.parametrize("target_existed", [True, False], ids=["target-existed", "dangling"])
@pytest.mark.parametrize("replaced", [True, False], ids=["link-replaced", "link-written-through"])
def test_a_failed_relock_keeps_symlinks_and_puts_their_targets_back(
    target_existed: bool, replaced: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    links = {".npmrc": "shared-npmrc", "package-lock.json": "shared-lock"}
    for link, target in links.items():
        Path(link).symlink_to(target)
        if target_existed:
            write(target, "old\n")
    before = files()

    def run(_self: Context, _cmd: str, **_kwargs: object) -> None:
        for link in links:
            if replaced:
                Path(link).unlink()
            write(link, "new\n")
        raise typer.Exit(1)

    monkeypatch.setattr(Context, "run", run)
    assert exit_code(lambda: setup_dev(NpmSpace)) == 1
    assert {link: Path(link).readlink().as_posix() for link in links} == links
    assert files() == before


@pytest.mark.parametrize("target_existed", [True, False], ids=["live", "dangling"])
def test_a_failed_relock_points_a_moved_symlink_back_and_leaves_the_other_file_alone(
    target_existed: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock = Path("package-lock.json")
    lock.symlink_to("shared-lock")
    if target_existed:
        write("shared-lock", "old\n")
    write("other-lock", "other\n")
    before = files()

    def run(_self: Context, _cmd: str, **_kwargs: object) -> None:
        lock.unlink()
        lock.symlink_to("other-lock")
        raise typer.Exit(1)

    monkeypatch.setattr(Context, "run", run)
    assert exit_code(lambda: setup_dev(NpmSpace)) == 1
    assert lock.readlink() == Path("shared-lock")
    assert files() == before


def test_a_failed_relock_puts_a_script_and_its_lock_back(monkeypatch: pytest.MonkeyPatch) -> None:
    Path("pyproject.toml").unlink()
    script = write("bakefile.py", SCRIPT)
    monkeypatch.setattr(Context, "run", fail_after_writing("bakefile.py.lock"))
    with context(chdir=Path.cwd(), dry_run=False) as ctx:
        ctx.obj.bakefile_path = script
        space = space_with(BaseSpace, 1)
        assert exit_code(lambda: space.setup_dev(no_tiers=True, include=["release-age"])) == 1
    assert files() == {"bakefile.py": SCRIPT.encode()}


@pytest.mark.parametrize(
    ("refusal", "hinted"),
    [
        ("Config files in ~{sep}{cwd}{sep}mise.toml are not trusted.", True),
        ("Config files in ~/.config/mise/config.toml are not trusted.", False),
        ("no such tool", False),
        ("", False),
    ],
    ids=["untrusted", "another-config-untrusted", "other-error", "accepted"],
)
def test_a_failed_mise_relock_says_to_run_mise_trust_only_when_mise_refuses_the_config(
    refusal: str,
    hinted: bool,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    write("mise.toml", '[tasks.a]\nrun = "true"\n')
    monkeypatch.setattr(
        Context,
        "run",
        fail_after_writing("mise.lock", refusal.format(cwd=Path.cwd().name, sep=os.sep)),
    )
    assert exit_code(lambda: setup_dev(BaseSpace)) == 1
    printed = " ".join(strip_ansi("".join(capsys.readouterr())).split())
    assert ("Run `mise trust`, then run this again" in printed) == hinted


@pytest.mark.parametrize(
    ("bases", "written", "relock"),
    [
        ((NpmSpace, BunSpace), ".npmrc", "npm install --package-lock-only"),
        ((BunSpace, NpmSpace), "bunfig.toml", "bun install --lockfile-only"),
    ],
    ids=["npm-first", "bun-first"],
)
def test_only_the_package_manager_in_use_gets_the_line(
    bases: tuple[type[BaseSpace], ...], written: str, relock: str, runs: list[Run]
) -> None:
    setup_dev(type("BothNodeSpaces", bases, {}))
    assert [path for path in (".npmrc", "bunfig.toml") if Path(path).exists()] == [written]
    assert [run.cmd for run in runs] == [relock]


def test_an_existing_value_is_kept_and_lint_names_both(
    tool: Tool, runs: list[Run], capsys: pytest.CaptureFixture[str]
) -> None:
    file = write(tool.path, tool.other_value)
    setup_dev(tool.space)
    assert file.read_text() == tool.other_value
    assert runs == []
    capsys.readouterr()

    assert lint(tool.space) == 1
    output = " ".join(strip_ansi("".join(capsys.readouterr())).split())
    assert tool.path in output
    assert "9" in output
    assert "release_age_days = 1" in output
    assert "s3cret" not in output


def test_lint_passes_on_the_written_line_and_fails_without_it(
    tool: Tool, capsys: pytest.CaptureFixture[str]
) -> None:
    write(tool.path, tool.after)
    assert not lint(tool.space)
    capsys.readouterr()

    write(tool.path, tool.before)
    assert lint(tool.space) == 1
    output = strip_ansi("".join(capsys.readouterr()))
    assert tool.path in output
    assert "s3cret" not in output


def test_dry_run_writes_nothing(
    tool: Tool, runs: list[Run], capsys: pytest.CaptureFixture[str]
) -> None:
    _ = runs
    file = write(tool.path, tool.before)
    setup_dev(tool.space, dry_run=True)
    assert file.read_text() == tool.before
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "● Would add " in strip_ansi(captured.err)


def test_unset_adds_no_step(tool: Tool, mock_ctx: Context) -> None:
    with mock_ctx:
        space = space_with(tool.space, None)
        assert "release-age" not in space._get_setup_dev_steps()
        assert "release-age" not in space._get_lint_steps()
        assert "release-age" not in space._get_update_steps()


def test_by_default_update_adds_a_line_of_1_day_that_lint_only_warns_about(
    tool: Tool, runs: list[Run]
) -> None:
    file = write(tool.path, tool.before)
    [warning] = lint_warnings(tool.space)
    assert f"{tool.path}: " in warning
    assert "run `bake setup-dev --no-tiers --include release-age` to add it" in warning

    assert not run_by_default(tool.space, "post_update")
    assert file.read_text() == tool.after
    assert [run.cmd for run in runs] == list(tool.relock)
    assert lint_warnings(tool.space) == []


@pytest.mark.filterwarnings("ignore:Field name")
def test_a_delay_set_as_a_field_is_checked_strictly() -> None:
    class FieldSpace(PythonSpace):
        release_age_days: int | None = 5  # ty: ignore[incompatible-attribute-override]

    assert run_by_default(FieldSpace, "lint") == 1


def test_the_default_says_nothing_about_a_value_the_repo_has(
    tool: Tool, runs: list[Run], capsys: pytest.CaptureFixture[str]
) -> None:
    file = write(tool.path, tool.other_value)
    assert not run_by_default(tool.space, "post_update")
    assert not run_by_default(tool.space, "lint")
    assert file.read_text() == tool.other_value
    assert runs == []
    assert "Kept" not in "".join(capsys.readouterr())


def uv_lock(uploaded: datetime) -> str:
    return (
        'version = 1\n[[package]]\nname = "bakefile"\nversion = "0.0.151"\n'
        'source = { registry = "https://pypi.org/simple" }\n'
        f'wheels = [{{ url = "x", upload-time = "{uploaded:%Y-%m-%dT%H:%M:%SZ}" }}]\n'
    )


@pytest.mark.parametrize("script", [False, True], ids=["project", "script"])
def test_the_uv_line_waits_while_the_locked_bakefile_is_younger_than_the_delay(
    script: bool, runs: list[Run]
) -> None:
    if script:
        Path("pyproject.toml").unlink()
    path = write("bakefile.py", SCRIPT) if script else Path("pyproject.toml")
    lock = Path("bakefile.py.lock" if script else "uv.lock")
    space = BaseSpace if script else PythonSpace
    before = path.read_text()

    warnings: list[str] = []

    def run(command: str) -> int | None:
        with context(chdir=Path.cwd(), dry_run=False) as ctx:
            ctx.obj.bakefile_path = path if script else None
            code = exit_code(
                lambda: getattr(space(), command)(no_tiers=True, include=["release-age"])
            )
        warnings.extend(entry.message for entry in ctx.obj.summary.entries if entry.steps is None)
        return code

    lock.write_text(uv_lock(datetime.now(UTC) - timedelta(hours=23)))
    assert not run("post_update")
    assert path.read_text() == before
    assert runs == []
    assert not run("lint")
    [warning] = warnings
    assert "bakefile 0.0.151 is younger than 1 day" in warning

    lock.write_text(uv_lock(datetime.now(UTC) - timedelta(hours=25)))
    warnings.clear()
    assert not run("lint")
    assert "exclude-newer is missing" in warnings.pop()
    assert not run("post_update")
    assert 'exclude-newer = "1 day"' in path.read_text()
    assert not run("lint")
    assert warnings == []


NO_PUBLISH_TIME = """
[[package]]
name = "privpkg"
version = "1.0"
source = { registry = "https://example.com/simple" }
wheels = [{ url = "x" }]
"""
NOT_FROM_AN_INDEX = """
[[package]]
name = "gitpkg"
version = "1.0"
source = { git = "https://example.com/gitpkg" }

[[package]]
name = "urlpkg"
version = "1.0"
source = { url = "https://example.com/urlpkg.whl" }
wheels = [{ url = "x" }]
"""


@pytest.mark.parametrize("script", [False, True], ids=["project", "script"])
def test_the_uv_line_alone_waits_for_a_package_without_a_publish_time(
    script: bool, runs: list[Run]
) -> None:
    if script:
        Path("pyproject.toml").unlink()
    path = write("bakefile.py", SCRIPT) if script else Path("pyproject.toml")
    lock = Path("bakefile.py.lock" if script else "uv.lock")
    space = BaseSpace if script else PythonSpace
    write("mise.toml", TOOLS["mise"].before)
    before = path.read_text()

    def warnings(command: str) -> list[str]:
        with context(chdir=Path.cwd(), dry_run=False) as ctx:
            ctx.obj.bakefile_path = path if script else None
            getattr(space(), command)(no_tiers=True, include=["release-age"])
        return [entry.message for entry in ctx.obj.summary.entries if entry.steps is None]

    old = uv_lock(datetime.now(UTC) - timedelta(days=9)) + NOT_FROM_AN_INDEX
    # uv locks a package once per version when its markers split
    lock.write_text(old + NO_PUBLISH_TIME + NO_PUBLISH_TIME.replace("1.0", "2.0"))
    [warning] = warnings("post_update")
    assert "exclude-newer-package = { privpkg = false }" in warning
    assert path.read_text() == before
    assert Path("mise.toml").read_text() == TOOLS["mise"].after
    assert warnings("lint") == []

    exempt = "exclude-newer-package = { PrivPkg = false }\n"
    if script:
        path.write_text(before.replace("# ///\nimport", f"# [tool.uv]\n# {exempt}# ///\nimport"))
    else:
        path.write_text(f"{before}\n[tool.uv]\n{exempt}")
    runs.clear()
    assert warnings("post_update") == []
    assert 'exclude-newer = "1 day"' in path.read_text()
    assert len(runs) == 1


@pytest.mark.parametrize(
    ("name", "entry"),
    [
        ("uv", 'exclude-newer-package = { ruff = "0 days" }\n'),
        ("npm", "min-release-age-exclude[]=oxfmt\n"),
    ],
)
def test_a_hand_written_exemption_is_left_alone_and_passes_lint(
    name: str, entry: str, runs: list[Run]
) -> None:
    _ = runs
    tool = TOOLS[name]
    before = f"{PROJECT}\n[tool.uv]\n{entry}" if name == "uv" else entry
    file = write(tool.path, before)
    setup_dev(tool.space)
    assert file.read_text().startswith(before)
    assert not lint(tool.space)


@pytest.mark.parametrize(
    ("name", "entry", "step", "command"),
    [
        ("uv", '[tool.uv]\nexclude-newer-package = { ruff = "0 days" }\n', "uv-upgrade", "uv lock"),
        ("npm", "min-release-age-exclude[]=oxfmt\n", "npm-update", "npm update"),
        ("mise", "[tools]\noxfmt = 'latest'\n", "mise-upgrade", "mise upgrade"),
    ],
)
def test_update_leaves_a_one_off_exemption_to_the_tool(
    name: str,
    entry: str,
    step: str,
    command: str,
    runs: list[Run],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("bakelib.spaces.base._tools.add_missing_mise_tools", lambda *_: None)
    tool = TOOLS[name]
    file = write(tool.path, f"{PROJECT}\n{entry}" if name == "uv" else entry)
    Path("mise.lock").touch()
    setup_dev(tool.space)
    written = file.read_text()
    assert entry in written
    runs.clear()

    with context(chdir=Path.cwd(), dry_run=False):
        space_with(tool.space, 1).update(no_tiers=True, include=[step])

    commands = [run.cmd for run in runs]
    assert any(cmd.startswith(command) for cmd in commands)
    assert not [cmd for cmd in commands if "newer" in cmd or "age" in cmd]
    assert file.read_text() == written
    assert not lint(tool.space)


def test_the_line_goes_last_when_its_sorted_place_would_split_an_array(runs: list[Run]) -> None:
    _ = runs
    text = "[env]\nflags = [\n[true, false],\n]\n"
    file = write("mise.toml", text)
    setup_dev(BaseSpace)
    assert file.read_text() == f'{text}\n[settings]\nminimum_release_age = "1d"\n'


def test_a_file_the_line_cannot_be_added_to_is_kept_and_named(
    runs: list[Run], capsys: pytest.CaptureFixture[str]
) -> None:
    # tomlkit writes a key after a dotted table into that table
    text = "tool.x = 1\nname = 1\n"
    file = write("pyproject.toml", text)
    assert exit_code(lambda: setup_dev(PythonSpace)) == 1
    assert "cannot add [tool.uv] exclude-newer to pyproject.toml: add it by hand" in " ".join(
        strip_ansi("".join(capsys.readouterr())).split()
    )
    assert file.read_text() == text
    assert runs == []


def test_a_script_without_a_block_is_kept_and_named() -> None:
    script = write("bakefile.py", "import bake\n")
    file = ScriptReleaseAge(
        script,
        "1 day",
        relock=lambda: None,
        locks=list,
        table=("tool", "uv"),
        name="exclude-newer",
        days=1,
    )
    assert file.value() is None
    with pytest.raises(ValueError, match=r"bakefile\.py has no PEP 723 block"):
        file.add_line()
    assert script.read_text() == "import bake\n"


@pytest.mark.parametrize("failing", ["write", "relock"])
def test_a_failed_step_prints_no_other_npmrc_line(
    failing: str,
    runs: list[Run],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _ = runs
    write(".npmrc", f"{TOKEN}\nname=caf\xe9\n")

    def fail(*_args: object, **_kwargs: object) -> None:
        raise PermissionError(13, "Permission denied", ".npmrc")

    if failing == "write":
        monkeypatch.setattr(Path, "write_bytes", fail)
    else:
        monkeypatch.setattr(Context, "run", fail)
    assert exit_code(lambda: setup_dev(NpmSpace)) == 1
    printed = strip_ansi("".join(capsys.readouterr()))
    assert "Permission denied" in printed
    assert "s3cret" not in printed
    assert "caf" not in printed


@pytest.mark.parametrize("beside", [True, False], ids=["pyproject-beside", "script-alone"])
def test_a_script_gets_its_own_line_only_without_a_pyproject_beside_it(
    beside: bool, runs: list[Run]
) -> None:
    if not beside:
        Path("pyproject.toml").unlink()
    script = write("bakefile.py", SCRIPT)
    with context(chdir=Path.cwd(), dry_run=False) as ctx:
        ctx.obj.bakefile_path = script
        space_with(BaseSpace, 1).setup_dev(no_tiers=True, include=["release-age"])

    added = '#\n# [tool.uv]\n# exclude-newer = "1 day"\n'
    assert script.read_text() == (
        SCRIPT if beside else SCRIPT.replace("# ///\nimport", f"{added}# ///\nimport")
    )
    assert [run.cmd for run in runs] == ([] if beside else ["bakefile lock"])


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ('{\n    // minimumReleaseAge: "9 days"\n    minimumReleaseAge: "1 day",\n}\n', None),
        ('{\n    minimumReleaseAge: "1 day",\n    minimumReleaseAge: "9 days",\n}\n', 1),
        ('{\n    packageRules: [{ minimumReleaseAge: "1 day" }],\n}\n', 1),
    ],
    ids=["equal", "repo-value-wins", "only-in-a-package-rule"],
)
def test_lint_reads_the_top_level_renovate_delay(text: str, code: int | None) -> None:
    write(".github/renovate.json5", text)

    class ManagedRenovateSpace(RenovateSpace):
        bake_manage_content = True

    assert (lint(ManagedRenovateSpace) or None) == code


class SyncedRenovateSpace(RenovateSpace):
    bake_manage_content = True


class DetachedRenovateSpace(SyncedRenovateSpace):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        files = super()._get_managed_files()
        return {**files, RENOVATE_CONFIG: files[RENOVATE_CONFIG].detach()}


@pytest.mark.parametrize(
    ("space", "fix"),
    [
        (SyncedRenovateSpace, "run `bake mc sync` to add it"),
        (DetachedRenovateSpace, "add it by hand"),
    ],
    ids=["synced", "detached"],
)
def test_lint_names_the_sync_for_a_missing_renovate_delay_unless_the_file_is_detached(
    space: type[BaseSpace], fix: str, capsys: pytest.CaptureFixture[str]
) -> None:
    write(RENOVATE_CONFIG, "{\n}\n")
    assert lint(space) == 1
    output = " ".join(strip_ansi("".join(capsys.readouterr())).split())
    assert f"minimumReleaseAge is missing, but release_age_days = 1 needs '1 day': {fix} " in output
    assert bool(lint_warnings(space)) == (space is SyncedRenovateSpace)


def test_setup_dev_leaves_the_renovate_delay_to_the_managed_content_sync(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    write(RENOVATE_CONFIG, "{\n}\n")
    write("mise.toml", TOOLS["mise"].before)
    record_runs(monkeypatch)
    setup_dev(SyncedRenovateSpace)
    assert Path(RENOVATE_CONFIG).read_text() == "{\n}\n"
    assert Path("mise.toml").read_text() == TOOLS["mise"].after


def test_lint_skips_the_renovate_delay_when_the_bakebook_drops_the_file() -> None:
    class NoRenovateFileSpace(SyncedRenovateSpace):
        def _get_managed_files(self) -> dict[str, ManagedFile]:
            files = super()._get_managed_files()
            del files[RENOVATE_CONFIG]
            return files

    assert not lint(NoRenovateFileSpace)


@pytest.mark.parametrize(
    ("command", "step"), [("setup_dev", "mise-tools"), ("update", "mise-upgrade")]
)
def test_a_lock_ci_cannot_install_fails_the_mise_step_with_the_setting_unset(
    command: str,
    step: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    write("mise.toml", '[tools]\nuv = "latest"\n')
    monkeypatch.setattr("bakelib.utils._mise.add_missing_mise_tools", lambda *_: None)
    monkeypatch.setattr("bakelib.spaces.base._tools.add_missing_mise_tools", lambda *_: None)

    def run(self: Context, cmd: str, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        _ = self
        return subprocess.CompletedProcess(cmd, int(cmd == "mise lock --check"), "", "")

    monkeypatch.setattr(Context, "run", run)
    with context(chdir=Path.cwd(), dry_run=True):
        space = BaseSpace()
        code = exit_code(lambda: getattr(space, command)(no_tiers=True, include=[step]))
    assert code == 1
    assert "CI cannot install mise.lock" in " ".join(
        strip_ansi("".join(capsys.readouterr())).split()
    )
