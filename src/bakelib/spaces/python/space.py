import importlib.util
from collections.abc import Callable
from pathlib import Path

import zerv

from bake._params import VerboseBoolOption
from bake.ui.logger import strip_ansi
from bakelib._params import DurationsOption
from bakelib.spaces.base import BaseSpace

VENV_BIN = Path.cwd() / ".venv" / "bin"


class PythonSpace(BaseSpace):
    @staticmethod
    def _get_python_version() -> str | None:
        path = Path(".python-version")
        if not path.exists():
            return None
        return path.read_text().strip()

    def _get_github_actions_jobs(self) -> set[str]:
        return super()._get_github_actions_jobs() | {"python-test", "python-pre-commit"}

    def _get_required_cli_tools(self) -> dict[str, set[Path] | None]:
        tools = super()._get_required_cli_tools()
        tools["python"] = {VENV_BIN}  # local - should be from venv
        tools[".venv/bin/python"] = {VENV_BIN}
        return tools

    def _lint_fast(self) -> None:
        super()._lint_fast()

        self.ctx.run(
            "uv run toml-sort --sort-inline-arrays --in-place "
            "--sort-first=project,dependency-groups pyproject.toml"
        )
        self.ctx.run("uv run ruff format --exit-non-zero-on-format .")
        self.ctx.run("uv run ruff check --fix --exit-non-zero-on-fix .")
        self.ctx.run("uv run ty check --error-on-warning --no-progress .")
        self.ctx.run("uv run deptry .")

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

    def _setup_tools(self) -> None:
        super()._setup_tools()
        self.ctx.run("uv python upgrade")

    def _setup_project(self) -> None:
        super()._setup_project()
        self.ctx.run("uv sync --all-extras --all-groups --frozen")

    def _update_project(self) -> None:
        super()._update_project()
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
        self.ctx.run(f"uv version {zerv.render(version=value, output_format='pep440')}")

    def _determine_new_version(
        self,
        version: str | None,
        version_format: zerv.OutputFormat = "pep440",
        schema: zerv.StandardSchema | None = None,
    ) -> str:
        return super()._determine_new_version(
            version=version, version_format=version_format, schema=schema
        )
