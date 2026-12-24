import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any, ClassVar

import typer

from bake import CmdType, Step, Steps, StrOrNoneCompletedProcess, console, style
from bakelib.spaces.base import (
    LintStep,
    LintSteps,
    TestStep,
    TestSteps,
    UpdateStep,
    UpdateSteps,
)
from bakelib.spaces.base._build import _BuildSpace
from bakelib.utils._release_age import (
    SECONDS_PER_DAY,
    NpmrcReleaseAge,
    ReleaseAgeFile,
    TomlReleaseAge,
)
from bakelib.utils.dry_run import echo_would_set_version
from bakelib.utils.project_dir import find_up, folder_and_parents, in_project_dir, project_cwd

LOCKFILES: dict[str, str] = {
    "bun.lock": "bun",
    "bun.lockb": "bun",
    "package-lock.json": "npm",
    "npm-shrinkwrap.json": "npm",
    "pnpm-lock.yaml": "pnpm",
    "yarn.lock": "yarn",
}

BUN_INSTALL = "bun install --frozen-lockfile"
NPM_INSTALL = "npm ci"
PACKAGE_JSON = "package.json"
BUN_LOCK = "bun.lock"
NPM_LOCK = "package-lock.json"
NODE_MODULES = "node_modules"
_VERSION_FIELD = re.compile(r'"version"\s*:\s*(?P<value>"(?:[^"\\]|\\.)*")')


IGNORE_SCRIPTS = "--ignore-scripts"


def _install_segment(package_manager: str, subcommands: str) -> re.Pattern[str]:
    return re.compile(
        rf"(?P<install>(?<![\w./-]){package_manager}\s+(?:{subcommands})(?![\w-])[^;&|\n]*?)"
        r"(?P<end>\s*(?:[;&|\n]|$))"
    )


_BUN_INSTALL_SEGMENT = _install_segment("bun", "install|i|add")
_NPM_INSTALL_SEGMENT = _install_segment("npm", "ci|install|i")


def _skipping_lifecycle_scripts(commands: list[str], segment: re.Pattern[str]) -> list[str]:
    # a compromised dependency's lifecycle scripts would run with the CI runner's secrets
    def add_flag(match: re.Match[str]) -> str:
        if IGNORE_SCRIPTS in match["install"].split():
            return match[0]
        return f"{match['install']} {IGNORE_SCRIPTS}{match['end']}"

    return [segment.sub(add_flag, command) for command in commands]


def _with_version(content: str, version: str) -> str | None:
    # the first "version" key may belong to a nested object, so each one is tried in turn
    expected = {**json.loads(content), "version": version}
    for match in _VERSION_FIELD.finditer(content):
        start, end = match.span("value")
        candidate = f"{content[:start]}{json.dumps(version)}{content[end:]}"
        if json.loads(candidate) == expected:
            return candidate
    return None


def _workspace_members(root: Path) -> set[Path]:
    package_json = root / PACKAGE_JSON
    if not package_json.exists():
        return set()
    patterns = json.loads(package_json.read_text(encoding="utf-8")).get("workspaces", [])
    if isinstance(patterns, dict):
        patterns = patterns.get("packages", [])
    members: set[Path] = set()
    for pattern in patterns:
        folders = set(root.glob(pattern.removeprefix("!")))
        members = members - folders if pattern.startswith("!") else members | folders
    return members


class BaseNodeSpace(_BuildSpace):
    lint_script: ClassVar[str | None] = "lint"
    typecheck_script: ClassVar[str | None] = "typecheck"
    node_project_dir: ClassVar[str] = "."

    def _node_run(self, cmd: CmdType, **kwargs: Any) -> StrOrNoneCompletedProcess:
        return self.ctx.run(cmd, cwd=project_cwd(self.node_project_dir), **kwargs)

    def _node_path(self, name: str) -> Path:
        return Path(in_project_dir(self.node_project_dir, name))

    def _node_root(self) -> Path:
        # npm and bun read their config file only here, not in a workspace member
        project, *parents = folder_and_parents(self.node_project_dir)
        return next((root for root in parents if project in _workspace_members(root)), project)

    def _node_locks(self) -> list[Path]:
        manager = self._package_manager()
        return [self._node_root() / name for name, owner in LOCKFILES.items() if owner == manager]

    def _package_manager(self) -> str:
        self._method_not_available("_package_manager")

    def _get_gitignore_templates(self) -> set[str]:
        return super()._get_gitignore_templates() | {"Node"}

    def _get_mise_tools(self) -> set[str]:
        return super()._get_mise_tools() | {"node"}

    def _get_required_cli_tools(self) -> dict[str, set[Path] | None]:
        return {**super()._get_required_cli_tools(), "node": None}

    def _scripts(self) -> dict[str, str]:
        package_json = self._node_path(PACKAGE_JSON)
        if not package_json.exists():
            return {}
        return json.loads(package_json.read_text(encoding="utf-8")).get("scripts", {})

    def _get_version_from_package_json(self) -> str:
        return json.loads(self._node_path(PACKAGE_JSON).read_text(encoding="utf-8"))["version"]

    def _has_package_json_version(self) -> bool:
        package_json = self._node_path(PACKAGE_JSON)
        return package_json.exists() and "version" in json.loads(
            package_json.read_text(encoding="utf-8")
        )

    def _get_version_sources(self) -> dict[str, Callable[[], str]]:
        package_json_source = (
            {self._node_path(PACKAGE_JSON).as_posix(): self._get_version_from_package_json}
            if self._has_package_json_version()
            else {}
        )
        return {**package_json_source, **super()._get_version_sources()}

    def _set_version(self, value: str) -> None:
        super()._set_version(value)
        if self._has_package_json_version():
            self._set_version_in_package_json(value)

    def _set_version_in_package_json(self, version: str) -> None:
        # pre-3.15-lazy
        import zerv

        version = zerv.render(version=version, output_format="semver")
        package_json = self._node_path(PACKAGE_JSON)
        original_version = self._get_version_from_package_json()
        content = _with_version(package_json.read_text(encoding="utf-8"), version)
        if content is None:
            raise ValueError(f"{package_json.as_posix()} has no top-level version to set")
        if self.ctx.dry_run:
            echo_would_set_version(version, package_json)
            return
        package_json.write_text(content, encoding="utf-8")
        console.success(
            f"{package_json.as_posix()}: update version {original_version} => {version}",
            markup=False,
        )

    def _run_script(self, name: str) -> None:
        self._node_run(f"{self._package_manager()} run {name}")

    def _get_test_steps(self, **options: object) -> TestSteps:
        steps = super()._get_test_steps(**options)
        if "test" not in self._scripts():
            return steps
        return steps.add(
            {
                "test-script": TestStep(
                    lambda: self._run_script("test"),
                    at="test",
                    fold=False,
                    help="Run the package.json test script",
                )
            }
        )

    def _get_stack_build_steps(self) -> Steps[Step]:
        steps = super()._get_stack_build_steps()
        if "build" not in self._scripts():
            return steps
        return steps.add(
            {
                "build-script": Step(
                    lambda: self._run_script("build"), help="Run the package.json build script"
                )
            }
        )

    def _fail_on_stray_lockfiles(self) -> None:
        package_manager = self._package_manager()
        # a workspace keeps its lockfile above the package, so a stray one there counts too
        stray = [
            directory / name
            for directory in folder_and_parents(self.node_project_dir)
            for name, owner in LOCKFILES.items()
            if owner != package_manager and (directory / name).exists()
        ]
        if not stray:
            return
        for path in stray:
            console.error(
                f"{style.code(path.as_posix())} is a {LOCKFILES[path.name]} lockfile, but this "
                f"repo uses {package_manager} ({type(self).__name__}): delete it",
                highlight=False,
            )
        raise typer.Exit(1)

    def _get_lint_steps(self, **options: object) -> LintSteps:
        return (
            super()
            ._get_lint_steps(**options)
            .add(
                {
                    "stray-lockfiles": LintStep(
                        self._fail_on_stray_lockfiles,
                        tier="fast",
                        at="check",
                        parallel=True,
                        help="Fail on another package manager's lockfile",
                    ),
                    # the repo's own script may fix files, so it runs with the formatters
                    "lint-script": LintStep(
                        lambda: self._run_script_if_present(self.lint_script),
                        tier="fast",
                        at="format",
                        help="Run the package.json lint script, if any",
                    ),
                    "typecheck-script": LintStep(
                        lambda: self._run_script_if_present(self.typecheck_script),
                        tier="fast",
                        at="check",
                        parallel=True,
                        help="Run the package.json typecheck script, if any",
                    ),
                }
            )
        )

    def _run_script_if_present(self, name: str | None) -> None:
        if name and name in self._scripts():
            self._run_script(name)


class BunSpace(BaseNodeSpace):
    def _package_manager(self) -> str:
        return "bun"

    def _get_release_age_files(self, days: int) -> list[ReleaseAgeFile]:
        files = super()._get_release_age_files(days)
        if self._package_manager() != "bun":
            return files
        return [
            *files,
            TomlReleaseAge(
                self._node_root() / "bunfig.toml",
                days * SECONDS_PER_DAY,
                relock=lambda: self._node_run("bun install --lockfile-only"),
                locks=self._node_locks,
                table=("install",),
                name="minimumReleaseAge",
            ),
        ]

    def _bun_install(self) -> str:
        cwd = project_cwd(self.node_project_dir)
        return BUN_INSTALL if cwd is None else f"{BUN_INSTALL} --cwd {cwd}"

    def _get_install_commands(self) -> list[str]:
        return [*super()._get_install_commands(), self._bun_install()]

    def _get_ci_install_commands(self) -> list[str]:
        return _skipping_lifecycle_scripts(super()._get_ci_install_commands(), _BUN_INSTALL_SEGMENT)

    def _get_ci_cache_paths(self) -> set[str]:
        # bun installs a workspace into node_modules/ beside its bun.lock
        lock_dir = Path(find_up(self.node_project_dir, BUN_LOCK)).parent.as_posix()
        return super()._get_ci_cache_paths() | {
            "~/.bun/install/cache",
            in_project_dir(lock_dir, NODE_MODULES),
        }

    def _get_ci_cache_key_files(self) -> set[str]:
        return super()._get_ci_cache_key_files() | {
            find_up(self.node_project_dir, BUN_LOCK),
            self._node_path(PACKAGE_JSON).as_posix(),
        }

    def _get_update_steps(self, **options: object) -> UpdateSteps:
        update = UpdateStep(lambda: self._node_run("bun update"), at="project", parallel=True)
        return super()._get_update_steps(**options).add({"bun-update": update})


class NpmSpace(BaseNodeSpace):
    def _package_manager(self) -> str:
        return "npm"

    def _get_required_cli_tools(self) -> dict[str, set[Path] | None]:
        return {**super()._get_required_cli_tools(), "npm": None}

    def _get_release_age_files(self, days: int) -> list[ReleaseAgeFile]:
        files = super()._get_release_age_files(days)
        if self._package_manager() != "npm":
            return files
        return [
            *files,
            NpmrcReleaseAge(
                self._node_root() / ".npmrc",
                str(days),
                relock=lambda: self._node_run("npm install --package-lock-only"),
                locks=self._node_locks,
            ),
        ]

    def _npm_install(self) -> str:
        cwd = project_cwd(self.node_project_dir)
        return NPM_INSTALL if cwd is None else f"{NPM_INSTALL} --prefix {cwd}"

    def _get_install_commands(self) -> list[str]:
        return [*super()._get_install_commands(), self._npm_install()]

    def _get_ci_install_commands(self) -> list[str]:
        return _skipping_lifecycle_scripts(super()._get_ci_install_commands(), _NPM_INSTALL_SEGMENT)

    def _get_ci_cache_paths(self) -> set[str]:
        # npm ci deletes node_modules, so only the download cache is worth keeping
        return super()._get_ci_cache_paths() | {"~/.npm"}

    def _get_ci_cache_key_files(self) -> set[str]:
        return super()._get_ci_cache_key_files() | {
            find_up(self.node_project_dir, NPM_LOCK),
            self._node_path(PACKAGE_JSON).as_posix(),
        }

    def _get_update_steps(self, **options: object) -> UpdateSteps:
        update = UpdateStep(lambda: self._node_run("npm update"), at="project", parallel=True)
        return super()._get_update_steps(**options).add({"npm-update": update})
