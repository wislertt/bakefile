import json
from pathlib import Path

import pytest
import typer

from bake import context
from bake.ui.logger import strip_ansi
from bakelib.spaces.node import BunSpace, NpmSpace
from tests.utils.runs import Run

_PACKAGE_JSON = {"name": "pkg", "version": "1.2.3", "scripts": {"test": "node --test"}}


class SubfolderBunSpace(BunSpace):
    node_project_dir = "nodejs"


class SubfolderNpmSpace(NpmSpace):
    node_project_dir = "nodejs"


@pytest.fixture
def package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    package = tmp_path / "nodejs"
    package.mkdir()
    (package / "package.json").write_text(json.dumps(_PACKAGE_JSON, indent=4) + "\n")
    monkeypatch.chdir(tmp_path)
    return package


@pytest.mark.parametrize(
    ("space_cls", "manager"), [(SubfolderBunSpace, "bun"), (SubfolderNpmSpace, "npm")]
)
class TestSubfolderPackage:
    def test_scripts_run_in_the_project_folder(
        self, space_cls: type[BunSpace], manager: str, package: Path, runs: list[Run]
    ) -> None:
        with context(chdir=package.parent, dry_run=True):
            space_cls().test()

        assert runs == [Run(f"{manager} run test", "nodejs")]

    def test_update_runs_in_the_project_folder(
        self, space_cls: type[BunSpace], manager: str, package: Path, runs: list[Run]
    ) -> None:
        with context(chdir=package.parent, dry_run=True):
            space_cls().update(no_tiers=True, include=[f"{manager}-update"])

        assert runs == [Run(f"{manager} update", "nodejs")]


class TestInstall:
    def test_bun_installs_the_project_folder(self, package: Path) -> None:
        with context(chdir=package.parent):
            space = SubfolderBunSpace()
            local, ci = space._get_install_commands(), space._get_ci_install_commands()

        assert "bun install --frozen-lockfile --cwd nodejs" in local
        assert "bun install --frozen-lockfile --cwd nodejs --ignore-scripts" in ci

    def test_npm_installs_the_project_folder(self, package: Path) -> None:
        with context(chdir=package.parent):
            space = SubfolderNpmSpace()
            local, ci = space._get_install_commands(), space._get_ci_install_commands()

        assert "npm ci --prefix nodejs" in local
        assert "npm ci --prefix nodejs --ignore-scripts" in ci


class TestStrayLockfiles:
    @pytest.mark.parametrize("where", ["nodejs", "."])
    def test_fails_on_an_npm_lockfile_in_or_above_the_project_folder(
        self, package: Path, where: str, capsys: pytest.CaptureFixture
    ) -> None:
        (package.parent / where / "package-lock.json").write_text("{}\n")

        with context(chdir=package.parent), pytest.raises(typer.Exit):
            SubfolderBunSpace()._fail_on_stray_lockfiles()

        expected = Path(where, "package-lock.json").as_posix()
        assert f"`{expected}` is a npm lockfile" in strip_ansi(capsys.readouterr().err)

    def test_passes_with_its_own_lockfile_above_the_project_folder(self, package: Path) -> None:
        (package.parent / "bun.lock").write_text("{}\n")

        with context(chdir=package.parent):
            SubfolderBunSpace()._fail_on_stray_lockfiles()


class TestCiCache:
    def test_bun_caches_and_hashes_the_project_folder(self, package: Path) -> None:
        (package / "bun.lock").write_text("{}\n")

        with context(chdir=package.parent):
            space = SubfolderBunSpace()
            paths, key_files = space._get_ci_cache_paths(), space._get_ci_cache_key_files()

        assert {"~/.bun/install/cache", "nodejs/node_modules"} <= paths
        assert "node_modules" not in paths
        assert {"nodejs/bun.lock", "nodejs/package.json"} <= key_files
        assert not {"bun.lock", "package.json"} & key_files

    def test_bun_finds_a_workspace_lockfile_above_the_project_folder(self, package: Path) -> None:
        (package.parent / "bun.lock").write_text("{}\n")

        with context(chdir=package.parent):
            space = SubfolderBunSpace()
            paths, key_files = space._get_ci_cache_paths(), space._get_ci_cache_key_files()

        assert "node_modules" in paths
        assert {"bun.lock", "nodejs/package.json"} <= key_files

    def test_npm_hashes_the_project_folder(self, package: Path) -> None:
        (package.parent / "package-lock.json").write_text("{}\n")

        with context(chdir=package.parent):
            key_files = SubfolderNpmSpace()._get_ci_cache_key_files()

        assert {"package-lock.json", "nodejs/package.json"} <= key_files


@pytest.mark.parametrize(("space_cls", "config"), [(BunSpace, "bunfig.toml"), (NpmSpace, ".npmrc")])
class TestReleaseAgeFolder:
    # npm and bun read only the workspace root's file, so a line in the member does nothing
    @pytest.mark.parametrize(
        ("workspaces", "folder"),
        [
            (["packages/*"], "."),
            (["./packages/a/"], "."),
            ({"packages": ["packages/**"]}, "."),
            (["packages/*", "!packages/a"], "packages/a"),
            (["apps/*"], "packages/a"),
            (None, "packages/a"),
        ],
        ids=["glob", "exact", "yarn-style", "excluded", "another-folder", "no-workspace"],
    )
    def test_the_line_goes_where_the_package_manager_reads_it(
        self,
        space_cls: type[BunSpace],
        config: str,
        workspaces: object,
        folder: str,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        runs: list[Run],
    ) -> None:
        monkeypatch.chdir(tmp_path)
        member = Path("packages/a")
        member.mkdir(parents=True)
        (member / "package.json").write_text('{"name": "a"}')
        if workspaces is not None:
            Path("package.json").write_text(json.dumps({"workspaces": workspaces}))

        attrs = {"node_project_dir": "packages/a", "release_age_days": 1}
        space = type("MemberSpace", (space_cls,), attrs)()

        with context(chdir=tmp_path):
            space.setup_dev(no_tiers=True, include=["release-age"])
            space.lint(no_tiers=True, include=["release-age"])

        assert [path.parent for path in Path().rglob(config)] == [Path(folder)]
        assert [run.cwd for run in runs] == ["packages/a"]
