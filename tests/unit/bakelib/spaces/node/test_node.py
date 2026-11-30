import json
from pathlib import Path

import pytest

from bake import Context
from bake.ui.logger import strip_ansi
from bakelib.spaces.node import BaseNodeSpace, BunSpace, NpmSpace
from tests.utils.cli import exit_code


def _package_json(tmp_path: Path, scripts: dict[str, str]) -> None:
    (tmp_path / "package.json").write_text(json.dumps({"name": "site", "scripts": scripts}))


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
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


@pytest.mark.parametrize("command", ["test", "build"])
def test_command_without_its_script_is_not_available(
    command: str, project: Path, mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    _package_json(project, {"lint": "eslint ."})
    with mock_ctx:
        assert exit_code(getattr(BunSpace(), command)) == 1
    assert f"Command '{command}' is not available" in _err(capsys)


def test_lint_without_a_lint_script_runs_only_the_base_checks(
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
    [(BunSpace, "bun install --frozen-lockfile"), (NpmSpace, "npm ci")],
)
@pytest.mark.usefixtures("project")
def test_setup_dev_installs_from_the_lockfile(
    space_cls: type[BunSpace | NpmSpace],
    install: str,
    mock_ctx: Context,
    capsys: pytest.CaptureFixture,
) -> None:
    with mock_ctx:
        space_cls().setup_dev(fast=2)
    assert install in _err(capsys)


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


def test_gitignore_gains_the_node_template(project: Path, mock_ctx: Context) -> None:
    with mock_ctx:
        mock_ctx.obj.dry_run = False
        BunSpace(bake_manage_content=True).managed_content_sync()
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
    _package_json(project, {"lint": "eslint ."})
    (project / stray).write_text("")
    with mock_ctx:
        assert exit_code(lambda: space_cls().lint()) == 1
    err = _err(capsys)
    assert stray in err
    assert "run lint" not in err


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
