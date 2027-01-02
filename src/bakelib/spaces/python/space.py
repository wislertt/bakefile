import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import tomllib
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

from bake import CmdType, StepFunction, StrOrNoneCompletedProcess, console
from bake.manage.tool_pins import tool_run_args
from bake.ui.logger import strip_ansi
from bake.ui.run.uv import run_uv
from bake.utils._concurrency import considerate_concurrency
from bake.utils.exceptions import BakebookError
from bake.utils.settings import bake_settings
from bakelib.spaces.base import (
    BaseSpace,
    CiStep,
    LintStep,
    LintSteps,
    SetupDevStep,
    SetupDevSteps,
    TestStep,
    TestSteps,
    TestTier,
    TokenPermission,
    UpdateStep,
    UpdateSteps,
)
from bakelib.spaces.base.steps import COVERAGE_DOWNLOADS, ON_TARGET_LEG, CiWorkflow
from bakelib.spaces.python._test_times import warn_over_limit
from bakelib.utils._release_age import ReleaseAgeFile, UvReleaseAge, in_days
from bakelib.utils.project_dir import in_project_dir, project_cwd

if TYPE_CHECKING:
    import zerv

PYPROJECT_TOML = "pyproject.toml"
UV_LOCK = "uv.lock"
UV_TOML = "uv.toml"
UV_SYNC = "uv sync --all-extras --all-groups"
VENV = ".venv"
WORKSPACE = "${{ github.workspace }}"
TEST_ONLY: frozenset[CiWorkflow] = frozenset({"test"})
REPORT_ONLY: frozenset[CiWorkflow] = frozenset({"report"})
ID_TOKEN_FOR_CODECOV = TokenPermission("write", "upload coverage to Codecov by OIDC")
SET_PYTHON_VERSION = """\
- name: set-python-version
  env:
      PYTHON_VERSION: ${{ matrix.python-version }}
  run: echo "$PYTHON_VERSION" > .python-version
"""
SETUP_PATH = """\
- name: setup-path
  run: |
      if [ "$RUNNER_OS" == "Windows" ]; then
          echo "$GITHUB_WORKSPACE/.venv/Scripts" >> "$GITHUB_PATH"
      else
          echo "$GITHUB_WORKSPACE/.venv/bin" >> "$GITHUB_PATH"
      fi
"""
CODECOV = f"""\
- name: upload-coverage-reports-to-codecov
  if: ${{{{ inputs.upload_coverage }}}}
  uses: codecov/codecov-action@84b928902c8a96b3233d9019a0c1384c2a593d32 # v7.2.0
  with:
      directory: {COVERAGE_DOWNLOADS}
      fail_ci_if_error: true
      plugins: noop
      use_oidc: true
      # the default, latest, would run any new release beside the token
      version: {{% editable report_codecov_version %}}v11.4.0{{% endeditable %}}
      verbose: true
"""
SONARQUBE_SCAN = f"""\
- name: sonarqube-auth
  id: sonarqube-auth
  if: ${{{{ {ON_TARGET_LEG} }}}}
  uses: SonarSource/sonarqube-auth-action@b372e2c2930aadfcc4f4399446da1e12772709ad # v1.2.0

- name: sonarqube-scan
  if: ${{{{ {ON_TARGET_LEG} }}}}
  uses: SonarSource/sonarqube-scan-action@df8fcbf68e4d0aa897a60b23717c13dec6bfe079 # v9.0.0
  with:
      # Clippy would compile the project, so its build.rs would run beside the id-token
      args: >-
          -Dsonar.organization=${{{{ steps.sonarqube-auth.outputs.organization }}}}
          -Dsonar.projectKey=${{{{ steps.sonarqube-auth.outputs.project-key }}}}
          -Dsonar.rust.clippy.enabled=false
"""
PYTHON_TEST_INPUTS = {
    "python_versions": (
        "type: string\n"
        "default: \"{% editable python_versions %}['3.11', '3.12', '3.13', '3.14', '3.15']"
        '{% endeditable %}"\n'
        'description: "JSON array of Python versions to test"\n'
    ),
    "target_python_version": """\
type: string
default: "{% editable target_python_version %}3.15{% endeditable %}"
description: "Python version to use for coverage and SonarQube scans"
""",
    "upload_coverage": """\
type: boolean
default: true
description: "Whether to upload coverage reports"
""",
}


def _declares_uv_workspace(pyproject: Path) -> bool:
    if not pyproject.exists():
        return False
    return "workspace" in tomllib.loads(pyproject.read_text(encoding="utf-8")).get("tool", {}).get(
        "uv", {}
    )


def _ask_uv_workspace_dir(project: Path) -> str:
    cmd = ["workspace", "dir", "--directory", project.as_posix()]
    result = run_uv(cmd, check=False, echo=False)
    if result.returncode != 0:
        raise BakebookError(f"`uv {' '.join(cmd)}` failed:\n{strip_ansi(result.stderr).strip()}")
    root = Path(strip_ansi(result.stdout).strip()).resolve()
    # relative, since a CI cache path must not name this machine's folders
    return Path(os.path.relpath(root, Path.cwd().resolve())).as_posix()


def _escape_glob_char(match: re.Match[str]) -> str:
    return "?" if match[0] == "\\" else f"\\{match[0]}"


class PythonSpace(BaseSpace):
    ruff_extend_select: ClassVar[tuple[str, ...]] = ("ERA001",)
    python_project_dir: ClassVar[str] = "."

    def _check_bakebook(self) -> None:
        super()._check_bakebook()
        pyproject = self._python_path(PYPROJECT_TOML)
        if not pyproject.exists():
            raise BakebookError(
                f"{type(self).__qualname__}: no {PYPROJECT_TOML} in {pyproject.parent.as_posix()}, "
                f"and `PythonSpace` installs, lints and tests the uv project there: add a "
                f"{PYPROJECT_TOML}, or remove `PythonSpace` when the bakebook's dependencies live "
                f"only in its PEP 723 header"
            )

    def _python_run(self, cmd: CmdType, **kwargs: Any) -> StrOrNoneCompletedProcess:
        return self.ctx.run(cmd, cwd=project_cwd(self.python_project_dir), **kwargs)

    def _python_path(self, name: str) -> Path:
        return Path(in_project_dir(self.python_project_dir, name))

    @staticmethod
    def _get_python_version() -> str | None:
        path = Path(".python-version")
        if not path.exists():
            return None
        return path.read_text(encoding="utf-8").strip()

    def _uv_root(self) -> str:
        project = Path(self.python_project_dir or ".")
        # uv is asked only below a workspace, so a single project starts no extra process
        if not _declares_uv_workspace(project / PYPROJECT_TOML) and any(
            _declares_uv_workspace(folder / PYPROJECT_TOML) for folder in project.resolve().parents
        ):
            return _ask_uv_workspace_dir(project)
        return project.as_posix()

    def _is_uv_workspace_member(self) -> bool:
        return Path(self._uv_root()) != Path(self.python_project_dir or ".")

    def _uv_sync(self, *, frozen: bool) -> str:
        cmd = f"{UV_SYNC} --frozen" if frozen else UV_SYNC
        if (directory := project_cwd(self._uv_root())) is not None:
            cmd += f" --directory {directory}"
        # a plain sync of one package uninstalls the rest of the workspace
        if _declares_uv_workspace(Path(in_project_dir(self._uv_root(), PYPROJECT_TOML))):
            cmd += " --all-packages"
        return cmd

    def _venv(self) -> str:
        return in_project_dir(self._uv_root(), VENV)

    def _venv_bin(self) -> Path:
        # looked up per call, since `bake -C` changes directory after bakelib is imported
        venv = Path(os.path.abspath(self._venv()))
        return venv / ("Scripts" if sys.platform == "win32" else "bin")

    def _get_required_cli_tools(self) -> dict[str, set[Path] | None]:
        tools = super()._get_required_cli_tools()
        venv_bin = self._venv_bin()
        tools["python"] = {venv_bin}
        tools[".venv/bin/python"] = {venv_bin}
        return tools

    def _assert_which_path(self, tool_name: str, tool_paths: set[Path] | None) -> bool:
        # bake runs through uv and .venv/bin, so an inactive venv in the shell breaks no task
        if tool_name == "python" and not self.ctx.dry_run and shutil.which(tool_name) is None:
            console.cmd(f"which {tool_name}")
            console.warning(
                "python: not found in PATH; run `source .venv/bin/activate` to use it in this shell"
            )
            return True
        return super()._assert_which_path(tool_name, tool_paths)

    def _python_tool_cmd(self, tool: str, subcommand: str, args: list[str]) -> list[str]:
        if shutil.which(tool, path=str(self._venv_bin())):
            return ["uv", "run", tool, subcommand, *args]
        if tool == "ty":
            # ty under uv tool run finds its own tool env before the project's .venv
            venv = Path(os.path.relpath(self._venv(), self._python_path("."))).as_posix()
            args = ["--python", venv, *args]
        return ["uv", *tool_run_args(tool), subcommand, *args]

    def _python_tool_step(
        self, tool: str, subcommand: str, args: Callable[[], list[str]], **kwargs
    ) -> LintStep:
        return LintStep(
            lambda: self._python_run(self._python_tool_cmd(tool, subcommand, args())),
            **kwargs,
        )

    def _untracked_paths(self) -> list[str]:
        if not bake_settings.pre_commit:
            return []
        result = self._python_run(
            "git ls-files -z --others --exclude-standard --directory --no-empty-directory",
            stream=False,
            dry_run=False,
            echo=False,
            capture_output=True,
        )
        return [path for path in (result.stdout or "").split("\0") if path]

    def _ty_check_args(self) -> list[str]:
        # ty globs take backslash escapes, except of a backslash, which reads as a separator
        globs = [re.sub(r"[^A-Za-z0-9._/-]", _escape_glob_char, p) for p in self._untracked_paths()]
        return [
            "--error-on-warning",
            "--no-progress",
            *(f"--exclude={glob}" for glob in globs),
            ".",
        ]

    def _deptry_args(self) -> list[str]:
        untracked = self._untracked_paths()
        if not untracked:
            return ["."]
        pyproject = self._python_path(PYPROJECT_TOML)
        config = tomllib.loads(pyproject.read_text(encoding="utf-8")) if pyproject.exists() else {}
        # --extend-exclude on the command line replaces the one in pyproject.toml
        patterns = config.get("tool", {}).get("deptry", {}).get("extend_exclude", [])
        patterns += [
            re.escape(path).replace("/", r"[/\\]") + ("" if path.endswith("/") else "$")
            for path in untracked
        ]
        return [".", *(arg for p in patterns for arg in ("--extend-exclude", p))]

    def _ruff_exclude_args(self) -> list[str]:
        untracked = self._untracked_paths()
        if not untracked:
            return []
        # "./" anchors a pattern: ruff matches a bare name in every folder
        globs = [
            "./" + re.sub(r"[*?\[\]{}\\]", lambda m: "?" if m[0] == "\\" else f"[{m[0]}]", path)
            for path in untracked
        ]
        # ruff format has no --extend-exclude before 0.16; this adds to the pyproject.toml list
        return ["--config", f"extend-exclude={json.dumps(globs, ensure_ascii=False)}"]

    def _ruff_format_args(self) -> list[str]:
        return [*self._ruff_exclude_args(), "."]

    def _ruff_check_args(self) -> list[str]:
        args = []
        if self.ruff_extend_select:
            args += ["--extend-select", ",".join(self.ruff_extend_select)]
        return [*args, *self._ruff_exclude_args(), "."]

    def _ruff_format(self) -> None:
        cmd = partial(self._python_tool_cmd, "ruff", "format")
        args, cwd = self._ruff_format_args(), project_cwd(self.python_project_dir)
        self._check_or_fix(cmd(["--check", *args]), cmd(args), cwd=cwd)

    def _ruff_check(self) -> None:
        cmd = partial(self._python_tool_cmd, "ruff", "check")
        args, cwd = self._ruff_check_args(), project_cwd(self.python_project_dir)
        # a project's own `fix = true` would fix files during the check and pass it
        check = cmd(["--no-fix", "--no-fix-only", *args])
        self._check_or_fix(check, cmd(["--fix-only", *args]), cwd=cwd)

    def _get_uv_lock_dirs(self) -> list[str]:
        return list(dict.fromkeys([*super()._get_uv_lock_dirs(), self._uv_root()]))

    def _get_lint_steps(self, **options: object) -> LintSteps:
        cwd = project_cwd(self.python_project_dir)
        formatter = partial(LintStep, tier="fast", at="format")
        toml_sort = "uv run toml-sort --sort-inline-arrays --sort-first=project,dependency-groups"
        tool_check = partial(self._python_tool_step, tier="fast", at="check", parallel=True)
        return (
            super()
            ._get_lint_steps(**options)
            .add(
                {
                    "toml-sort-pyproject": formatter(
                        lambda: self._check_or_fix(
                            f"{toml_sort} --check pyproject.toml",
                            f"{toml_sort} --in-place pyproject.toml",
                            cwd=cwd,
                        )
                    ),
                    "ruff-format": formatter(self._ruff_format),
                    "ruff-check": formatter(self._ruff_check),
                    "ty": tool_check("ty", "check", self._ty_check_args),
                    "deptry": LintStep(
                        lambda: self._python_run(["uv", "run", "deptry", *self._deptry_args()]),
                        tier="fast",
                        at="check",
                        parallel=True,
                    ),
                }
            )
        )

    def _test(
        self,
        *,
        tests_paths: str | list[str],
        verbose: bool = False,
        coverage_report: bool = True,
        coverage_path: str = "src",
        markers: str | None = None,
        extra_args: str = "",
        parallel: bool = False,
        durations: int | None = None,
    ) -> None:
        paths = tests_paths if isinstance(tests_paths, str) else " ".join(tests_paths)

        cmd = f"uv run pytest {paths}"
        # Off CI, keep the user's machine usable while the suite runs; Windows has no nice
        if not bake_settings.ci and sys.platform != "win32":
            cmd = f"nice -n 19 {cmd}"

        if coverage_report:
            cmd += (
                f" --cov={coverage_path} --cov-report=html"
                " --cov-report=term-missing --cov-report=xml"
            )

        # Runtime detect, not an import: consuming projects may not install pytest-xdist
        if parallel and importlib.util.find_spec("xdist") is not None:
            cmd += " -n auto"
            if not bake_settings.ci:
                cmd += f" --maxprocesses {considerate_concurrency()}"

        if verbose:
            cmd += " -s -v"

        if markers:
            cmd += f' -m "{markers}"'

        if durations is not None:
            cmd += f" --durations={durations}"

        if extra_args:
            cmd += f" {extra_args}"

        self._python_run(cmd)

    def _get_test_folders(self) -> dict[TestTier, str]:
        folders: dict[TestTier, str] = {
            "unit": "tests/unit/",
            "integration": "tests/integration/",
            "e2e": "tests/e2e/",
        }
        if not any(self._python_path(path).exists() for path in folders.values()):
            return {"unit": "tests/"}
        return folders

    def _get_test_steps(self, **options: object) -> TestSteps:
        durations = options.get("durations")
        return (
            super()
            ._get_test_steps(**options)
            .add(
                {
                    f"pytest-{tier}": self._pytest_step(path, tier=tier, durations=durations)
                    for tier, path in self._get_test_folders().items()
                    if self._python_path(path).exists()
                }
            )
        )

    def _get_quick_tests(self, **options: Any) -> dict[str, StepFunction]:
        quick_tests = super()._get_quick_tests(**options)
        step = self._get_test_steps(**options).get("pytest-unit")
        if step is None or "unit" not in step.tiers:
            return quick_tests
        run = step.run
        # a bakebook may give the step a function that takes no pytest options
        if not isinstance(run, partial) or run.func != self._test:
            return quick_tests
        own = run.keywords.get("markers")
        markers = f"({own}) and not slow" if own else "not slow"
        return {
            **quick_tests,
            "pytest-unit": partial(run, markers=markers, coverage_report=False),
        }

    def _warn_when_slow(self, name: str, run: StepFunction, limit: float) -> StepFunction:
        if not isinstance(run, partial) or run.func != self._test:
            return super()._warn_when_slow(name, run, limit)
        # pytest refuses --junitxml when the plugin that adds it is off
        if "no:junitxml" in (run.keywords.get("extra_args") or ""):
            return run
        return partial(self._test_then_warn_when_slow, name, run, limit)

    def _test_then_warn_when_slow(self, step: str, test: partial[Any], limit: float) -> None:
        with tempfile.TemporaryDirectory(prefix="bake-quick-tests-") as folder:
            report = Path(folder) / "times.xml"
            # first, so that a --junitxml of the repo's own wins
            args = [
                f'--junitxml="{report.as_posix()}"',
                "-o junit_duration_report=total",
                test.keywords.get("extra_args", ""),
            ]
            try:
                test(extra_args=" ".join(filter(None, args)))
            finally:
                warn_over_limit(report, limit, step=step, root=self._python_path("."))

    def _pytest_step(self, tests_paths: str, *, tier: TestTier, **test_options: Any) -> TestStep:
        return TestStep(
            partial(self._test, tests_paths=tests_paths, **test_options),
            at="test",
            tier=tier,
            fold=False,
            help=f"Run the {tier} tests in {tests_paths}",
        )

    def _get_setup_dev_steps(self, **options: object) -> SetupDevSteps:
        install = SetupDevStep(self._install_python, tier="tools", at="tools", parallel=True)
        return super()._get_setup_dev_steps(**options).add({"uv-python-install": install})

    def _install_python(self) -> None:
        self.ctx.run("uv python install", cwd=project_cwd(self._uv_root()))

    def _get_release_age_files(self, days: int) -> list[ReleaseAgeFile]:
        root = self._uv_root()
        # parallel members would all edit the workspace root's file
        if ".." in Path(root).parts:
            root = self.python_project_dir
        # uv ignores [tool.uv] when a uv.toml sits beside the pyproject.toml
        uv_toml = Path(in_project_dir(root, UV_TOML))
        has_uv_toml = uv_toml.exists()
        return [
            *super()._get_release_age_files(days),
            UvReleaseAge(
                uv_toml if has_uv_toml else Path(in_project_dir(root, PYPROJECT_TOML)),
                in_days(days),
                relock=lambda: self.ctx.run("uv lock", cwd=project_cwd(root)),
                locks=lambda: [Path(in_project_dir(root, UV_LOCK))],
                table=() if has_uv_toml else ("tool", "uv"),
                name="exclude-newer",
                days=days,
            ),
        ]

    def _get_install_commands(self) -> list[str]:
        return [*super()._get_install_commands(), self._uv_sync(frozen=True)]

    def _get_ci_cache_paths(self) -> set[str]:
        return super()._get_ci_cache_paths() | {
            "~/.local/share/uv",
            "~/.cache/uv",
            "~/.cache/ruff",
            f"{WORKSPACE}/{self._venv()}",
        }

    def _get_ci_cache_key_files(self) -> set[str]:
        return super()._get_ci_cache_key_files() | {in_project_dir(self._uv_root(), UV_LOCK)}

    def _get_ci_steps(self) -> dict[str, CiStep]:
        return {
            **super()._get_ci_steps(),
            "set-python-version": CiStep("before_tools", SET_PYTHON_VERSION, TEST_ONLY),
            "setup-path": CiStep("after_install", SETUP_PATH),
            "upload-coverage-reports-to-codecov": CiStep(
                "after_test",
                CODECOV,
                REPORT_ONLY,
                permissions={"id-token": ID_TOKEN_FOR_CODECOV},
            ),
            "sonarqube-scan": CiStep(
                "after_test",
                SONARQUBE_SCAN,
                REPORT_ONLY,
                permissions={
                    "id-token": TokenPermission("write", "SonarQube Cloud secretless analysis")
                },
            ),
        }

    def _get_ci_report_files(self) -> set[str]:
        coverage = in_project_dir(self.python_project_dir, "coverage.xml")
        return {*super()._get_ci_report_files(), coverage}

    def _get_ci_test_matrix(self) -> dict[str, str]:
        return {
            **super()._get_ci_test_matrix(),
            "python-version": "${{ fromJson(inputs.python_versions) }}",
        }

    def _get_ci_test_inputs(self) -> dict[str, str]:
        return {**super()._get_ci_test_inputs(), **PYTHON_TEST_INPUTS}

    def _get_update_steps(self, **options: object) -> UpdateSteps:
        upgrade = UpdateStep(self._upgrade_dependencies, at="project", parallel=True)
        return super()._get_update_steps(**options).add({"uv-upgrade": upgrade})

    def _upgrade_dependencies(self) -> None:
        self.ctx.run("uv lock --upgrade", cwd=project_cwd(self._uv_root()))
        self.ctx.run(self._uv_sync(frozen=False))

    def _uv_version(self) -> tuple[str, str]:
        result = self._python_run(
            "uv version",
            stream=False,
            dry_run=False,
            echo=False,
            capture_output=True,
        )
        package_name, version = strip_ansi((result.stdout or "").strip()).split()
        return package_name, version

    def _get_version_from_pyproject_toml(self) -> str:
        return self._uv_version()[1]

    def _get_package_name_from_pyproject_toml(self) -> str:
        return self._uv_version()[0]

    @property
    def _package_name(self) -> str:
        return self._get_package_name_from_pyproject_toml()

    def _get_version_sources(self) -> dict[str, Callable[[], str]]:
        return {
            self._python_path(PYPROJECT_TOML).as_posix(): self._get_version_from_pyproject_toml,
            **super()._get_version_sources(),
        }

    def _set_version(self, value: str) -> None:
        super()._set_version(value)
        # pre-3.15-lazy
        import zerv

        version = zerv.render(version=value, output_format="pep440")
        # a sync from a member would drop the rest of the workspace from the shared venv
        no_sync = " --no-sync" if self._is_uv_workspace_member() else ""
        self._python_run(f"uv version {version}{no_sync}")

    def _determine_new_version(
        self,
        version: str | None,
        version_format: "zerv.OutputFormat" = "pep440",
        schema: "zerv.StandardSchema | None" = None,
    ) -> str:
        return super()._determine_new_version(
            version=version, version_format=version_format, schema=schema
        )
