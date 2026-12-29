import json
import logging
from pathlib import Path

import pytest

from bake.ui.logger import setup_logging
from bake.ui.look import MARKS
from bake.utils.constants import CMD_BAKEFILE, CMD_INIT, DEFAULT_FILE_NAME
from tests.conftest import RunCli
from tests.utils.cli import get_error_label
from tests.utils.found_python import finds_python_of


class TestBakefilePip:
    def inner_test_pip_cli_list(self, run_cli: RunCli, project_folder: Path) -> None:
        setup_logging(level_per_module={"": logging.DEBUG}, is_pretty_log=False)
        result = run_cli(
            command=CMD_BAKEFILE, dir_path=project_folder, args=["pip", "list", "--format=json"]
        )

        assert result.exit_code == 0, result.err
        # Check that python version is shown
        assert any(
            line.startswith(f"{MARKS.start} Using Python 3.") for line in result.err.splitlines()
        )

        packages = json.loads(result.out)
        package_names = {package["name"] for package in packages}
        assert "bakefile" in package_names
        assert "pydantic" in package_names
        assert "typer" in package_names

    @pytest.mark.slow
    def test_list_with_inline_metadata(self, empty_project_folder: Path, run_cli: RunCli) -> None:
        self.inner_test_pip_cli_list(run_cli=run_cli, project_folder=empty_project_folder)

    def test_list_with_uv_project(self, uv_project_folder: Path, run_cli: RunCli) -> None:
        self.inner_test_pip_cli_list(run_cli=run_cli, project_folder=uv_project_folder)

    def test_error_no_bakefile(self, tmp_path: Path, run_cli: RunCli) -> None:
        result = run_cli(command=CMD_BAKEFILE, dir_path=tmp_path, args=["pip", "list"])

        assert result.exit_code == 1
        assert get_error_label() in result.err
        assert "Bakefile not found at" in result.err

    def test_invalid_uv_args(
        self,
        empty_project_folder_no_inline: Path,
        run_cli: RunCli,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        finds = finds_python_of(empty_project_folder_no_inline / DEFAULT_FILE_NAME)
        monkeypatch.setattr("bake.manage.run_uv.find_python_path", finds)
        setup_logging(level_per_module={"": logging.DEBUG}, is_pretty_log=False)
        result = run_cli(
            command=CMD_BAKEFILE,
            dir_path=empty_project_folder_no_inline,
            args=["pip", "list", "--xx"],
        )

        assert result.exit_code == 2
        assert "unexpected argument '--xx' found" in result.err


class TestBakefileAdd:
    def inner_test_add_cli(self, run_cli: RunCli, project_folder: Path) -> None:
        setup_logging(level_per_module={"": logging.DEBUG}, is_pretty_log=False)
        result = run_cli(
            command=CMD_BAKEFILE, dir_path=project_folder, args=["add", "typing-extensions"]
        )

        assert result.exit_code == 0, result.err
        assert "Resolved" in result.err
        assert "packages" in result.err

    def test_with_inline_metadata(self, empty_project_folder: Path, run_cli: RunCli) -> None:
        self.inner_test_add_cli(run_cli=run_cli, project_folder=empty_project_folder)

    def test_no_inline_metadata(
        self, empty_project_folder_no_inline: Path, run_cli: RunCli
    ) -> None:
        result = run_cli(
            command=CMD_BAKEFILE, dir_path=empty_project_folder_no_inline, args=["add", "requests"]
        )

        assert result.exit_code == 1
        assert get_error_label() in result.err
        assert "requires PEP 723 inline metadata" in result.err
        assert "add-inline" in result.err

    def test_error_no_bakefile(self, tmp_path: Path, run_cli: RunCli) -> None:
        result = run_cli(command=CMD_BAKEFILE, dir_path=tmp_path, args=["add", "requests"])

        assert result.exit_code == 1
        assert get_error_label() in result.err
        assert "Bakefile not found at" in result.err


class TestBakefileLock:
    def inner_test_lock_cli(self, run_cli: RunCli, project_folder: Path) -> None:
        setup_logging(level_per_module={"": logging.DEBUG}, is_pretty_log=False)
        result = run_cli(command=CMD_BAKEFILE, dir_path=project_folder, args=["lock", "--upgrade"])

        assert result.exit_code == 0, result.err
        # Check that lock was created
        assert "Resolved" in result.err or "Locked" in result.err

    def test_the_options_reach_uv(self, tmp_path: Path, run_cli: RunCli) -> None:
        run_cli(command=CMD_BAKEFILE, dir_path=tmp_path, args=[CMD_INIT, "--inline"])
        result = run_cli(
            command=CMD_BAKEFILE, dir_path=tmp_path, args=["--dry-run", "lock", "--upgrade"]
        )

        assert result.exit_code == 0, result.err
        assert "uv lock --script bakefile.py --upgrade" in result.err

    @pytest.mark.slow
    def test_with_inline_metadata(self, empty_project_folder: Path, run_cli: RunCli) -> None:
        self.inner_test_lock_cli(run_cli=run_cli, project_folder=empty_project_folder)

    def test_no_inline_metadata(
        self, empty_project_folder_no_inline: Path, run_cli: RunCli
    ) -> None:
        result = run_cli(
            command=CMD_BAKEFILE, dir_path=empty_project_folder_no_inline, args=["lock"]
        )

        assert result.exit_code == 1
        assert get_error_label() in result.err
        assert "requires PEP 723 inline metadata" in result.err
        assert "add-inline" in result.err

    def test_error_no_bakefile(self, tmp_path: Path, run_cli: RunCli) -> None:
        result = run_cli(command=CMD_BAKEFILE, dir_path=tmp_path, args=["lock"])

        assert result.exit_code == 1
        assert get_error_label() in result.err
        assert "Bakefile not found at" in result.err


class TestBakefileSync:
    def inner_test_sync_cli(self, run_cli: RunCli, project_folder: Path) -> None:
        setup_logging(level_per_module={"": logging.DEBUG}, is_pretty_log=False)
        result = run_cli(
            command=CMD_BAKEFILE, dir_path=project_folder, args=["sync", "--upgrade", "--reinstall"]
        )

        assert result.exit_code == 0, result.err
        # Check that sync was successful
        assert "Resolved" in result.err
        assert "packages" in result.err

    def test_the_options_reach_uv(self, tmp_path: Path, run_cli: RunCli) -> None:
        run_cli(command=CMD_BAKEFILE, dir_path=tmp_path, args=[CMD_INIT, "--inline"])
        result = run_cli(
            command=CMD_BAKEFILE,
            dir_path=tmp_path,
            args=["--dry-run", "sync", "--upgrade", "--reinstall"],
        )

        assert result.exit_code == 0, result.err
        assert "uv sync --script bakefile.py --upgrade --reinstall" in result.err

    @pytest.mark.slow
    def test_with_inline_metadata(self, empty_project_folder: Path, run_cli: RunCli) -> None:
        self.inner_test_sync_cli(run_cli=run_cli, project_folder=empty_project_folder)

    def test_no_inline_metadata(
        self, empty_project_folder_no_inline: Path, run_cli: RunCli
    ) -> None:
        result = run_cli(
            command=CMD_BAKEFILE, dir_path=empty_project_folder_no_inline, args=["sync"]
        )

        assert result.exit_code == 1
        assert get_error_label() in result.err
        assert "requires PEP 723 inline metadata" in result.err
        assert "add-inline" in result.err

    def test_error_no_bakefile(self, tmp_path: Path, run_cli: RunCli) -> None:
        result = run_cli(command=CMD_BAKEFILE, dir_path=tmp_path, args=["sync"])

        assert result.exit_code == 1
        assert get_error_label() in result.err
        assert "Bakefile not found at" in result.err
