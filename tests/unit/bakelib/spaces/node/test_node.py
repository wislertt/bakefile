import io
import json
from pathlib import Path

import pytest

from bake import Context
from bake.ui.logger import strip_ansi
from bakelib import PythonLibSpace
from bakelib.spaces.node import BaseNodeSpace, BunSpace, NpmSpace
from tests.utils.cli import exit_code
from tests.utils.misc import write_pyproject
from tests.utils.runs import Run
from tests.utils.stepped import invoke


def _package_json(tmp_path: Path, scripts: dict[str, str]) -> None:
    (tmp_path / "package.json").write_text(json.dumps({"name": "site", "scripts": scripts}))


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(BaseNodeSpace, "release_age_days", None)
    write_pyproject(tmp_path)
    return tmp_path


def _err(capsys: pytest.CaptureFixture) -> str:
    return strip_ansi(capsys.readouterr().err)


@pytest.mark.parametrize(("space_cls", "runner"), [(BunSpace, "bun run"), (NpmSpace, "npm run")])
def test_lint_runs_the_package_json_lint_script(
    space_cls: type[BunSpace | NpmSpace],
    runner: str,
    project: Path,
    mock_ctx: Context,
    capsys: pytest.CaptureFixture,
) -> None:
    _package_json(project, {"lint": "eslint ."})
    with mock_ctx:
        space_cls().lint()
    assert f"{runner} lint" in _err(capsys)


@pytest.mark.parametrize("command", ["test", "build"])
@pytest.mark.parametrize(("space_cls", "runner"), [(BunSpace, "bun run"), (NpmSpace, "npm run")])
def test_command_forwards_to_its_package_json_script(
    space_cls: type[BunSpace | NpmSpace],
    runner: str,
    command: str,
    project: Path,
    mock_ctx: Context,
    capsys: pytest.CaptureFixture,
) -> None:
    _package_json(project, {command: "vitest"})
    with mock_ctx:
        getattr(space_cls(), command)()
    assert f"{runner} {command}" in _err(capsys)


def _planned_steps(output: str) -> list[str]:
    return [line.split()[0] for line in strip_ansi(output).splitlines() if " yes " in line]


def test_build_plan_shows_the_build_script_step(project: Path, real_ctx: Context) -> None:
    _package_json(project, {"build": "vite build"})

    result = invoke(BunSpace(), ["build", "--plan"], real_ctx)

    assert result.exit_code == 0, result.output
    assert _planned_steps(result.output) == ["build-script"]


def test_build_runs_the_build_script_step(
    project: Path, real_ctx: Context, runs: list[Run]
) -> None:
    _package_json(project, {"build": "vite build"})

    result = invoke(BunSpace(), ["build"], real_ctx)

    assert result.exit_code == 0, result.output
    assert runs == [Run("bun run build", None)]


def test_build_without_its_script_has_nothing_to_run(
    project: Path, mock_ctx: Context, runs: list[Run]
) -> None:
    _package_json(project, {"lint": "eslint ."})

    result = invoke(BunSpace(), ["build"], mock_ctx)

    assert result.exit_code == 0, result.output
    assert "Nothing to run: no step of build is selected." in strip_ansi(result.output)
    assert runs == []


class BunFirst(BunSpace, PythonLibSpace):
    pass


class LibraryFirst(PythonLibSpace, BunSpace):
    pass


@pytest.mark.parametrize("space_cls", [BunFirst, LibraryFirst])
def test_build_with_a_library_space_has_the_build_script_and_library_steps(
    space_cls: type[BunSpace], project: Path, real_ctx: Context
) -> None:
    _package_json(project, {"build": "vite build"})

    result = invoke(space_cls(), ["build", "--version", "1.2.3", "--plan"], real_ctx)

    assert result.exit_code == 0, result.output
    assert _planned_steps(result.output) == ["build-script", "clean-dist", "uv-build"]


def test_test_script_is_a_unit_step_that_keeps_its_output(
    project: Path, real_ctx: Context, terminal: io.StringIO, runs: list[Run]
) -> None:
    _package_json(project, {"test": "vitest"})

    result = invoke(BunSpace(), ["test"], real_ctx)

    assert result.exit_code == 0, result.output
    assert runs == [Run("bun run test", None)]
    assert strip_ansi(terminal.getvalue()).splitlines()[:2] == ["test", "● test-script"]


def test_test_without_its_script_has_nothing_to_run(
    project: Path, mock_ctx: Context, runs: list[Run]
) -> None:
    _package_json(project, {"lint": "eslint ."})

    result = invoke(BunSpace(), ["test"], mock_ctx)

    assert result.exit_code == 0, result.output
    assert "Nothing to run: no step of test is selected." in strip_ansi(result.output)
    assert runs == []


@pytest.mark.parametrize(("space_cls", "runner"), [(BunSpace, "bun run"), (NpmSpace, "npm run")])
def test_lint_runs_the_package_json_typecheck_script(
    space_cls: type[BunSpace | NpmSpace],
    runner: str,
    project: Path,
    mock_ctx: Context,
    capsys: pytest.CaptureFixture,
) -> None:
    _package_json(project, {"lint": "eslint .", "typecheck": "tsc --noEmit"})
    with mock_ctx:
        space_cls().lint()
    err = _err(capsys)
    assert f"{runner} lint" in err
    assert f"{runner} typecheck" in err


class RenamedScripts(BunSpace):
    lint_script = "lint:js"
    typecheck_script = "check-types"


def test_lint_runs_renamed_lint_and_typecheck_scripts(
    project: Path, mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    _package_json(
        project,
        {"lint": "x", "typecheck": "x", "lint:js": "eslint .", "check-types": "tsc"},
    )
    with mock_ctx:
        RenamedScripts().lint()
    runs = [line for line in _err(capsys).splitlines() if "bun run" in line]
    assert any("bun run lint:js" in line for line in runs)
    assert any("bun run check-types" in line for line in runs)
    assert not any(line.rstrip().endswith(("bun run lint", "bun run typecheck")) for line in runs)


class NoScripts(BunSpace):
    lint_script = None
    typecheck_script = None


def test_lint_skips_scripts_set_to_none(
    project: Path, mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    _package_json(project, {"lint": "eslint .", "typecheck": "tsc"})
    with mock_ctx:
        NoScripts().lint()
    assert "bun run" not in _err(capsys)


def test_lint_without_lint_or_typecheck_scripts_runs_only_the_base_checks(
    project: Path, mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    _package_json(project, {"test": "vitest"})
    with mock_ctx:
        BunSpace().lint()
    err = _err(capsys)
    assert "oxfmt" in err
    assert "bun run" not in err


@pytest.mark.parametrize(
    ("space_cls", "install"),
    [
        (BunSpace, "bun install --frozen-lockfile"),
        (NpmSpace, "npm ci"),
    ],
)
@pytest.mark.usefixtures("project")
def test_setup_dev_installs_from_the_lockfile_running_lifecycle_scripts(
    space_cls: type[BunSpace | NpmSpace],
    install: str,
    mock_ctx: Context,
    capsys: pytest.CaptureFixture,
) -> None:
    with mock_ctx:
        space_cls().setup_dev(fast=2)
    err = _err(capsys)
    assert install in err
    assert "--ignore-scripts" not in err


@pytest.mark.parametrize(
    ("space_cls", "upgrade"), [(BunSpace, "bun update"), (NpmSpace, "npm update")]
)
@pytest.mark.usefixtures("project")
def test_update_upgrades_dependencies(
    space_cls: type[BunSpace | NpmSpace],
    upgrade: str,
    mock_ctx: Context,
    capsys: pytest.CaptureFixture,
) -> None:
    with mock_ctx:
        space_cls().update(fast=2)
    assert upgrade in _err(capsys)


@pytest.mark.parametrize(("space_cls", "manager"), [(BunSpace, "bun"), (NpmSpace, "npm")])
def test_node_and_the_manager_are_required_tools(
    space_cls: type[BunSpace | NpmSpace], manager: str
) -> None:
    space = space_cls()
    assert "node" in space._get_mise_tools()
    tools = space._get_required_cli_tools()
    assert tools["node"] is None
    assert tools[manager] is None


class ManagedBunSpace(BunSpace):
    bake_manage_content = True


def test_gitignore_gains_the_node_template(project: Path, mock_ctx: Context) -> None:
    with mock_ctx:
        mock_ctx.obj.dry_run = False
        ManagedBunSpace().managed_content_sync()
    assert "# Node template from github/gitignore" in (project / ".gitignore").read_text()


@pytest.mark.parametrize(
    ("space_cls", "stray"),
    [
        (BunSpace, "package-lock.json"),
        (BunSpace, "pnpm-lock.yaml"),
        (BunSpace, "yarn.lock"),
        (NpmSpace, "bun.lock"),
        (NpmSpace, "bun.lockb"),
    ],
)
def test_lint_fails_on_another_managers_lockfile_naming_it(
    space_cls: type[BunSpace | NpmSpace],
    stray: str,
    project: Path,
    mock_ctx: Context,
    capsys: pytest.CaptureFixture,
) -> None:
    _package_json(project, {"typecheck": "tsc --noEmit"})
    (project / stray).write_text("")
    with mock_ctx:
        assert exit_code(lambda: space_cls().lint()) == 1
    assert stray in _err(capsys)


def test_lint_runs_the_formatters_before_the_stray_lockfile_check(
    project: Path, mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    _package_json(project, {"lint": "eslint ."})
    (project / "yarn.lock").write_text("")
    with mock_ctx:
        assert exit_code(lambda: BunSpace().lint()) == 1
    err = _err(capsys)
    assert err.index("oxfmt") < err.index("run lint") < err.index("yarn.lock")


@pytest.mark.parametrize(
    ("space_cls", "own"),
    [(BunSpace, "bun.lock"), (BunSpace, "bun.lockb"), (NpmSpace, "package-lock.json")],
)
def test_lint_passes_with_its_own_lockfile(
    space_cls: type[BunSpace | NpmSpace],
    own: str,
    project: Path,
    mock_ctx: Context,
) -> None:
    (project / own).write_text("")
    with mock_ctx:
        assert exit_code(lambda: space_cls().lint()) == 0


def test_base_node_space_requires_a_package_manager() -> None:
    with pytest.raises(NotImplementedError, match="BaseNodeSpace must implement _package_manager"):
        BaseNodeSpace()._package_manager()
