import importlib.util
import shutil
import sys
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from bake import console
from bake._params import VerboseBoolOption
from bake.manage.tool_pins import tool_run_args
from bake.ui.logger import strip_ansi
from bakelib._params import DurationsOption
from bakelib.spaces.base import (
    BaseSpace,
    CiStep,
    LintStep,
    LintSteps,
    SetupDevStep,
    SetupDevSteps,
    UpdateStep,
    UpdateSteps,
)
from bakelib.spaces.base.steps import CiWorkflow

if TYPE_CHECKING:
    import zerv

TEST_ONLY: frozenset[CiWorkflow] = frozenset({"test"})
# a fork's pull request gets no secrets, so the uploads skip it
OWN_REPO = (
    "(github.event_name == 'push' "
    "|| github.event.pull_request.head.repo.full_name == github.repository)"
)
ON_TARGET = "runner.os == 'Linux' && matrix.python-version == inputs.target_python_version"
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
  if: ${{{{ inputs.upload_coverage && {OWN_REPO} }}}}
  uses: codecov/codecov-action@303a32d7a59b442fa8d48b6a1cc6825c09c847a5 # v7.1.1
  with:
      fail_ci_if_error: true
      token: ${{{{ secrets.CODECOV_TOKEN }}}}
      verbose: true
"""
SONARQUBE_SCAN = f"""\
- name: sonarqube-scan
  if: ${{{{ {ON_TARGET} && {OWN_REPO} }}}}
  uses: SonarSource/sonarqube-scan-action@70bad232163b09d998ea0707ee80c0ec80798c16 # v8.5.1
  env:
      SONAR_TOKEN: ${{{{ secrets.SONAR_TOKEN }}}}
"""
PYTHON_TEST_INPUTS = {
    "python_versions": (
        "type: string\n"
        "default: \"{% editable python_versions %}['3.11', '3.12', '3.13', '3.14', '3.15']"
        '{% endeditable %}" # (editable)\n'
        'description: "JSON array of Python versions to test"\n'
    ),
    "target_python_version": """\
type: string
default: "{% editable target_python_version %}3.15{% endeditable %}" # (editable)
description: "Python version to use for coverage and SonarQube scans"
""",
    "upload_coverage": """\
type: boolean
default: true
description: "Whether to upload coverage reports"
""",
}


class PythonSpace(BaseSpace):
    ruff_extend_select: ClassVar[tuple[str, ...]] = ("ERA001",)

    @staticmethod
    def _get_python_version() -> str | None:
        path = Path(".python-version")
        if not path.exists():
            return None
        return path.read_text().strip()

    @staticmethod
    def _venv_bin() -> Path:
        # looked up per call, since `bake -C` changes directory after bakelib is imported
        return Path.cwd() / ".venv" / ("Scripts" if sys.platform == "win32" else "bin")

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

    def _python_tool_cmd(self, tool: str, subcommand: str, args: str) -> str:
        if shutil.which(tool, path=str(self._venv_bin())):
            return f"uv run {tool} {subcommand} {args}"
        if tool == "ty":
            # ty under uv tool run finds its own tool env before the project's .venv
            args = f"--python .venv {args}"
        return " ".join(["uv", *tool_run_args(tool), subcommand, args])

    def _python_tool_step(self, tool: str, subcommand: str, args: str, **kwargs) -> LintStep:
        return LintStep(
            lambda: self.ctx.run(self._python_tool_cmd(tool, subcommand, args)), **kwargs
        )

    def _ruff_check_args(self) -> str:
        args = ["--fix", "--exit-non-zero-on-fix"]
        if self.ruff_extend_select:
            args += ["--extend-select", ",".join(self.ruff_extend_select)]
        return " ".join([*args, "."])

    def _get_lint_steps(self) -> LintSteps:
        formatter = partial(self._command_lint_step, tier="fast", at="format")
        check = partial(self._command_lint_step, tier="fast", at="check", parallel=True)
        tool_formatter = partial(self._python_tool_step, tier="fast", at="format")
        tool_check = partial(self._python_tool_step, tier="fast", at="check", parallel=True)
        return (
            super()
            ._get_lint_steps()
            .add(
                {
                    "toml-sort-pyproject": formatter(
                        "uv run toml-sort --sort-inline-arrays --in-place "
                        "--sort-first=project,dependency-groups pyproject.toml"
                    ),
                    "ruff-format": tool_formatter("ruff", "format", "--exit-non-zero-on-format ."),
                    "ruff-check": tool_formatter("ruff", "check", self._ruff_check_args()),
                    "ty": tool_check("ty", "check", "--error-on-warning --no-progress ."),
                    "deptry": check("uv run deptry ."),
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

        if coverage_report:
            cmd += (
                f" --cov={coverage_path} --cov-report=html"
                " --cov-report=term-missing --cov-report=xml"
            )

        # Runtime detect, not an import: consuming projects may not install pytest-xdist
        if parallel and importlib.util.find_spec("xdist") is not None:
            cmd += " -n auto"

        if verbose:
            cmd += " -s -v"

        if markers:
            cmd += f' -m "{markers}"'

        if durations is not None:
            cmd += f" --durations={durations}"

        if extra_args:
            cmd += f" {extra_args}"

        self.ctx.run(cmd)

    def test_integration(
        self,
        verbose: VerboseBoolOption = False,
    ) -> None:
        integration_tests_path = "tests/integration/"
        if Path(integration_tests_path).exists():
            tests_path = integration_tests_path
            self._test(tests_paths=tests_path, verbose=verbose)
        else:
            self._command_not_available("test_integration")

    def test(self, durations: DurationsOption = None) -> None:
        unit_tests_path = "tests/unit/"
        tests_path = unit_tests_path if Path(unit_tests_path).exists() else "tests/"
        self._test(tests_paths=tests_path, durations=durations)

    def test_all(self) -> None:
        unit_tests_path = "tests/unit/"
        if Path(unit_tests_path).exists():
            tests_path = "tests/"
            self._test(tests_paths=tests_path)
        else:
            self._command_not_available("test_all")

    def _get_setup_dev_steps(self) -> SetupDevSteps:
        upgrade = SetupDevStep(
            lambda: self.ctx.run("uv python upgrade"), tier="tools", at="tools", parallel=True
        )
        return super()._get_setup_dev_steps().add({"uv-python-upgrade": upgrade})

    def _get_install_commands(self) -> list[str]:
        return [*super()._get_install_commands(), "uv sync --all-extras --all-groups --frozen"]

    def _get_ci_cache_paths(self) -> set[str]:
        return super()._get_ci_cache_paths() | {
            "~/.local/share/uv",
            "~/.cache/uv",
            "~/.cache/ruff",
            "${{ github.workspace }}/.venv",
        }

    def _get_ci_cache_key_files(self) -> set[str]:
        return super()._get_ci_cache_key_files() | {"uv.lock"}

    def _get_ci_steps(self) -> dict[str, CiStep]:
        return {
            **super()._get_ci_steps(),
            "set-python-version": CiStep("before_tools", SET_PYTHON_VERSION, TEST_ONLY),
            "setup-path": CiStep("after_install", SETUP_PATH),
            "upload-coverage-reports-to-codecov": CiStep(
                "after_test", CODECOV, TEST_ONLY, frozenset({"CODECOV_TOKEN"})
            ),
            "sonarqube-scan": CiStep(
                "after_test", SONARQUBE_SCAN, TEST_ONLY, frozenset({"SONAR_TOKEN"})
            ),
        }

    def _get_ci_test_matrix(self) -> dict[str, str]:
        return {
            **super()._get_ci_test_matrix(),
            "python-version": "${{ fromJson(inputs.python_versions) }}",
        }

    def _get_ci_test_inputs(self) -> dict[str, str]:
        return {**super()._get_ci_test_inputs(), **PYTHON_TEST_INPUTS}

    def _get_update_steps(self) -> UpdateSteps:
        upgrade = UpdateStep(self._upgrade_dependencies, at="project", parallel=True)
        return super()._get_update_steps().add({"uv-upgrade": upgrade})

    def _upgrade_dependencies(self) -> None:
        self.ctx.run("uv lock --upgrade")
        self.ctx.run("uv sync --all-extras --all-groups")

    def _uv_version(self) -> tuple[str, str]:
        result = self.ctx.run(
            "uv version",
            stream=False,
            dry_run=False,
            echo=False,
            capture_output=True,
            clean_capture_output=False,  # parsed as tokens; ANSI stripped manually below
        )
        package_name, version = strip_ansi(result.stdout.strip()).split()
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
            "pyproject.toml": self._get_version_from_pyproject_toml,
            **super()._get_version_sources(),
        }

    def _set_version(self, value: str) -> None:
        super()._set_version(value)
        # pre-3.15-lazy
        import zerv

        self.ctx.run(f"uv version {zerv.render(version=value, output_format='pep440')}")

    def _determine_new_version(
        self,
        version: str | None,
        version_format: "zerv.OutputFormat" = "pep440",
        schema: "zerv.StandardSchema | None" = None,
    ) -> str:
        return super()._determine_new_version(
            version=version, version_format=version_format, schema=schema
        )
