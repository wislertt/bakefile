from pathlib import Path

import pytest

from bake import Context
from bake.ui.logger import strip_ansi
from bakelib import BunSpace, NpmSpace, PythonSpace, RustSpace
from bakelib.spaces.base import BaseSpace
from tests.utils.misc import write_pyproject

UV_SYNC = "uv sync --all-extras --all-groups --frozen"
BUN_INSTALL = "bun install --frozen-lockfile"
NPM_CI = "npm ci"
BUN_CI_INSTALL = "bun install --frozen-lockfile --ignore-scripts"
NPM_CI_INSTALL = "npm ci --ignore-scripts"


class PythonBunSpace(PythonSpace, BunSpace): ...


class PythonRustSpace(PythonSpace, RustSpace): ...


class GivenInstallSpace(BaseSpace):
    install: str = ""

    def _get_install_commands(self) -> list[str]:
        return [self.install]


class GivenInstallBunSpace(GivenInstallSpace, BunSpace): ...


class GivenInstallNpmSpace(GivenInstallSpace, NpmSpace): ...


@pytest.fixture(autouse=True)
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    write_pyproject(tmp_path)
    return tmp_path


def _setup_dev_lines(
    space: BaseSpace, mock_ctx: Context, capsys: pytest.CaptureFixture
) -> list[str]:
    with mock_ctx:
        space.setup_dev(fast=2)
    err = strip_ansi(capsys.readouterr().err)
    return [line.removeprefix("❯ ") for line in err.splitlines()]  # noqa: RUF001


def _installs_run(lines: list[str]) -> list[str]:
    return [
        line
        for line in lines
        if line in {UV_SYNC, BUN_INSTALL, NPM_CI, BUN_CI_INSTALL, NPM_CI_INSTALL}
    ]


@pytest.mark.parametrize(
    ("space_cls", "installs"),
    [
        (BaseSpace, []),
        (PythonSpace, [UV_SYNC]),
        (BunSpace, [BUN_INSTALL]),
        (NpmSpace, [NPM_CI]),
        (RustSpace, []),
        (PythonBunSpace, [BUN_INSTALL, UV_SYNC]),
    ],
)
def test_setup_dev_runs_the_install_commands_in_base_order(
    space_cls: type[BaseSpace],
    installs: list[str],
    mock_ctx: Context,
    capsys: pytest.CaptureFixture,
) -> None:
    space = space_cls()
    assert space._get_install_commands() == installs
    assert _installs_run(_setup_dev_lines(space, mock_ctx, capsys)) == installs


@pytest.mark.parametrize(
    ("space_cls", "installs"),
    [
        (BaseSpace, []),
        (PythonSpace, [UV_SYNC]),
        (BunSpace, [BUN_CI_INSTALL]),
        (NpmSpace, [NPM_CI_INSTALL]),
        (PythonBunSpace, [BUN_CI_INSTALL, UV_SYNC]),
    ],
)
def test_ci_installs_skip_dependency_lifecycle_scripts(
    space_cls: type[BaseSpace], installs: list[str]
) -> None:
    assert space_cls()._get_ci_install_commands() == installs


def test_a_changed_install_command_reaches_ci() -> None:
    class NoExtrasSpace(PythonSpace):
        def _get_install_commands(self) -> list[str]:
            return ["uv sync --all-groups --frozen"]

    assert NoExtrasSpace()._get_ci_install_commands() == ["uv sync --all-groups --frozen"]


@pytest.mark.parametrize(
    ("space_cls", "install", "ci_install"),
    [
        (
            GivenInstallBunSpace,
            "bun install --frozen-lockfile --cwd nodejs",
            "bun install --frozen-lockfile --cwd nodejs --ignore-scripts",
        ),
        (
            GivenInstallBunSpace,
            "bun i && bun add left-pad; bun run build",
            "bun i --ignore-scripts && bun add left-pad --ignore-scripts; bun run build",
        ),
        (
            GivenInstallNpmSpace,
            "npm install --prefix web",
            "npm install --prefix web --ignore-scripts",
        ),
        (
            GivenInstallNpmSpace,
            "npm i\nnpm ci && npm install-test",
            "npm i --ignore-scripts\nnpm ci --ignore-scripts && npm install-test",
        ),
    ],
)
def test_a_changed_node_install_command_still_skips_lifecycle_scripts_in_ci(
    space_cls: type[GivenInstallSpace], install: str, ci_install: str
) -> None:
    assert space_cls(install=install)._get_ci_install_commands() == [ci_install]


@pytest.mark.parametrize(
    ("space_cls", "install"),
    [
        (GivenInstallBunSpace, "bun install --ignore-scripts --frozen-lockfile --cwd nodejs"),
        (GivenInstallNpmSpace, "npm ci --ignore-scripts --prefix web"),
    ],
)
def test_a_node_install_command_already_skipping_lifecycle_scripts_is_unchanged(
    space_cls: type[GivenInstallSpace], install: str
) -> None:
    assert space_cls(install=install)._get_ci_install_commands() == [install]


def test_a_changed_install_command_reaches_setup_dev(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    class NoExtrasSpace(PythonSpace):
        def _get_install_commands(self) -> list[str]:
            return ["uv sync --all-groups --frozen"]

    lines = _setup_dev_lines(NoExtrasSpace(), mock_ctx, capsys)
    assert "uv sync --all-groups --frozen" in lines
    assert UV_SYNC not in lines


@pytest.mark.parametrize(
    ("space_cls", "cache_paths", "cache_key_files"),
    [
        (BaseSpace, set(), set()),
        (
            PythonSpace,
            {"~/.local/share/uv", "~/.cache/uv", "~/.cache/ruff", "${{ github.workspace }}/.venv"},
            {"uv.lock"},
        ),
        (BunSpace, {"~/.bun/install/cache", "node_modules"}, {"bun.lock", "package.json"}),
        (NpmSpace, {"~/.npm"}, {"package-lock.json", "package.json"}),
        (
            RustSpace,
            {"~/.cargo/registry/index", "~/.cargo/registry/cache", "~/.cargo/git/db", "target"},
            {"Cargo.lock"},
        ),
    ],
)
def test_each_stack_declares_its_ci_cache(
    space_cls: type[BaseSpace], cache_paths: set[str], cache_key_files: set[str]
) -> None:
    space = space_cls()
    assert space._get_ci_cache_paths() == cache_paths
    assert space._get_ci_cache_key_files() == cache_key_files


def test_two_stacks_combine_their_ci_cache() -> None:
    space = PythonRustSpace()
    assert {"uv.lock", "Cargo.lock"} == space._get_ci_cache_key_files()
    assert {"~/.cache/uv", "target"} <= space._get_ci_cache_paths()
