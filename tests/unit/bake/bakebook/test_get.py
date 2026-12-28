from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from bake import Bakebook
from bake.bakebook.get import (
    get_bakebook_from_module,
    get_bakebook_from_target_dir_path,
    get_target_dir_path,
    load_module,
    resolve_bakefile_path,
    validate_bakebook,
)
from bake.ui.run import RunError
from bake.utils.constants import DEFAULT_BAKEBOOK_NAME, DEFAULT_FILE_NAME
from bake.utils.exceptions import BakebookError, BakefileNotFoundError, ProjectSyncedError
from bake.utils.settings import bake_settings


class TestGetTargetDirPath:
    def test_get_target_dir_path_valid(self, tmp_path: Path) -> None:
        result = get_target_dir_path(chdir=tmp_path, create_if_not_exist=False)
        assert result == tmp_path.resolve()

    def test_get_target_dir_path_with_create(self, tmp_path: Path) -> None:
        new_dir = tmp_path / "new" / "nested" / "dir"
        result = get_target_dir_path(new_dir, create_if_not_exist=True)

        assert new_dir.exists()
        assert result == new_dir.resolve()

    @pytest.mark.parametrize(
        "chdir",
        [Path("/nonexistent/path/12345")],
    )
    def test_get_target_dir_path_invalid_path(self, chdir: Path) -> None:
        with pytest.raises(BakebookError):
            get_target_dir_path(chdir=chdir, create_if_not_exist=False)

    def test_get_target_dir_path_not_a_directory(self, tmp_path: Path) -> None:
        file_path = tmp_path / "file.txt"
        file_path.write_text("test")

        with pytest.raises(BakebookError):
            get_target_dir_path(chdir=file_path, create_if_not_exist=False)


class TestResolveBakefilePath:
    def test_resolve_bakefile_path_valid(self, tmp_path: Path) -> None:
        file_path = tmp_path / "test.py"
        file_path.write_text("print('test')")

        result = resolve_bakefile_path(tmp_path, "test.py")
        assert result.path == file_path.resolve()

    def test_resolve_bakefile_path_not_found(self, tmp_path: Path) -> None:
        file_name = "nonexistent.py"
        bakefile_path = resolve_bakefile_path(tmp_path, file_name).path
        assert bakefile_path == tmp_path / file_name

    def test_resolve_bakefile_path_chdir_not_a_directory(self, tmp_path: Path) -> None:
        file_path = tmp_path / "file.txt"
        file_path.write_text("")

        with pytest.raises(BakefileNotFoundError, match="Not a directory"):
            resolve_bakefile_path(file_path, DEFAULT_FILE_NAME)


class TestLoadModule:
    def test_load_module_valid(self, tmp_path: Path) -> None:
        module_path = tmp_path / "test_module.py"
        module_path.write_text("value = 42")

        module = load_module(module_path)
        assert hasattr(module, "value")
        assert module.value == 42

    def test_load_module_accepts_a_relative_path(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "sub").mkdir()
        (tmp_path / "sub" / DEFAULT_FILE_NAME).write_text("value = 42")
        monkeypatch.chdir(tmp_path)

        module = load_module(Path("sub") / DEFAULT_FILE_NAME)

        assert module.value == 42

    def test_load_module_none_spec(self, tmp_path: Path) -> None:
        module_path = tmp_path / "test_module.py"
        module_path.write_text("value = 42")

        with (
            patch(
                "bake.bakebook.get.importlib.util.spec_from_file_location",
                return_value=None,
            ),
            pytest.raises(BakebookError, match="Failed to load"),
        ):
            load_module(module_path)

    def test_load_module_none_loader(self, tmp_path: Path) -> None:
        module_path = tmp_path / "test_module.py"
        module_path.write_text("value = 42")

        mock_spec = MagicMock()
        mock_spec.loader = None

        with (
            patch(
                "bake.bakebook.get.importlib.util.spec_from_file_location",
                return_value=mock_spec,
            ),
            pytest.raises(BakebookError, match="Failed to load"),
        ):
            load_module(module_path)

    def test_an_inline_bakefile_that_fails_to_import_is_not_synced_again(
        self, tmp_path: Path
    ) -> None:
        bakefile_path = tmp_path / DEFAULT_FILE_NAME
        header = '# /// script\n# dependencies = ["bakefile"]\n# ///\n'
        bakefile_path.write_text(f"{header}import nonexistent_module")

        with (
            patch("bake.ui.run.main.subprocess.Popen") as popen,
            patch("bake.ui.run.main.subprocess.run") as run,
            pytest.raises(BakebookError, match="No module named 'nonexistent_module'"),
        ):
            load_module(bakefile_path)

        popen.assert_not_called()
        run.assert_not_called()

    def test_load_module_generic_exception_raises_bakebook_error(self, tmp_path: Path) -> None:
        module_path = tmp_path / "test_module.py"
        module_path.write_text("raise ValueError('test error')")

        with pytest.raises(BakebookError, match="Failed get bakebook from"):
            load_module(module_path)


class TestValidateBakebook:
    def test_validate_bakebook_valid(self) -> None:
        bakebook = Bakebook()
        result = validate_bakebook(bakebook, "test")
        assert result is bakebook

    def test_validate_bakebook_invalid_type(self) -> None:
        with pytest.raises(BakebookError):
            validate_bakebook("not_a_typer", "test")


class TestGetBakebookFromModule:
    def test_get_bakebook_from_module_valid_typer(self) -> None:
        import types

        module = types.ModuleType("test_module")
        module.bakebook = Bakebook()  # ty: ignore[missing-attribute]

        result = get_bakebook_from_module(module, DEFAULT_BAKEBOOK_NAME, Path("test.py"))
        assert isinstance(result, Bakebook)

    def test_get_bakebook_from_module_attribute_missing(self) -> None:
        import types

        module = types.ModuleType("test_module")

        with pytest.raises(BakebookError):
            get_bakebook_from_module(module, DEFAULT_BAKEBOOK_NAME, Path("test.py"))

    def test_get_bakebook_from_module_not_typer(self) -> None:
        import types

        module = types.ModuleType("test_module")
        module.bakebook = "not_a_typer_app"  # ty: ignore[missing-attribute]

        with pytest.raises(BakebookError):
            get_bakebook_from_module(module, DEFAULT_BAKEBOOK_NAME, Path("test.py"))


class TestGetBakebookFromTargetDirPath:
    def test_get_bakebook_from_target_dir_path_valid(self, tmp_path: Path) -> None:
        bakefile_path = tmp_path / DEFAULT_FILE_NAME
        bakefile_path.write_text("from bake import Bakebook\nbakebook = Bakebook()\n")

        result = get_bakebook_from_target_dir_path(bakefile_path, DEFAULT_BAKEBOOK_NAME)
        assert isinstance(result, Bakebook)

    def test_get_bakebook_from_target_dir_path_invalid_filename(self, tmp_path: Path) -> None:
        fake_path = tmp_path / "nonexistent.py"
        # load_module will fail because the file doesn't exist
        with pytest.raises((BakebookError, FileNotFoundError)):
            get_bakebook_from_target_dir_path(fake_path, DEFAULT_BAKEBOOK_NAME)


class TestSyncProjectAfterImportError:
    def test_a_sync_asks_for_a_fresh_process(self, tmp_path: Path) -> None:
        bakefile_path = tmp_path / DEFAULT_FILE_NAME
        bakefile_path.write_text("import nonexistent_module")

        with (
            patch("bake.bakebook.get.run_uv") as mock_run_uv,
            pytest.raises(ProjectSyncedError, match="No module named 'nonexistent_module'"),
        ):
            load_module(bakefile_path)

        mock_run_uv.assert_called_once_with(
            ("sync", "--frozen", "--inexact", "--all-groups", "--all-extras"),
            cwd=str(tmp_path),
            capture_output=True,
            stream=True,
            check=True,
            echo=True,
        )

    def test_an_import_error_after_the_sync_is_final(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
    ) -> None:
        bakefile_path = tmp_path / DEFAULT_FILE_NAME
        bakefile_path.write_text("import nonexistent_module")
        monkeypatch.setattr(bake_settings, "bake_project_synced", tmp_path.resolve())

        with (
            patch("bake.bakebook.get.run_uv") as mock_run_uv,
            pytest.raises(BakebookError, match="even after sync") as exc_info,
        ):
            load_module(bakefile_path)

        mock_run_uv.assert_not_called()
        assert isinstance(exc_info.value.__cause__, ImportError)
        assert "Failed to load bakebook after dependency sync" in capfd.readouterr().err

    def test_the_marker_names_the_project_behind_a_symlink(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        project = tmp_path / "project"
        project.mkdir()
        (project / DEFAULT_FILE_NAME).write_text("import nonexistent_module")
        link = tmp_path / "link"
        link.symlink_to(project, target_is_directory=True)
        monkeypatch.setattr(bake_settings, "bake_project_synced", project.resolve())

        with (
            patch("bake.bakebook.get.run_uv") as mock_run_uv,
            pytest.raises(BakebookError, match="even after sync"),
        ):
            load_module(link / DEFAULT_FILE_NAME)

        mock_run_uv.assert_not_called()

    def test_a_marker_naming_another_project_does_not_stop_the_sync(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        bakefile_path = tmp_path / DEFAULT_FILE_NAME
        bakefile_path.write_text("import nonexistent_module")
        monkeypatch.setattr(bake_settings, "bake_project_synced", tmp_path.resolve() / "other")

        with patch("bake.bakebook.get.run_uv") as mock_run_uv, pytest.raises(ProjectSyncedError):
            load_module(bakefile_path)

        mock_run_uv.assert_called_once()

    def test_a_failed_sync_raises_a_clean_bakebook_error(self, tmp_path: Path) -> None:
        bakefile_path = tmp_path / DEFAULT_FILE_NAME
        bakefile_path.write_text("import nonexistent_module")

        with (
            patch("bake.bakebook.get.run_uv", side_effect=RunError(2, "uv")),
            pytest.raises(BakebookError, match="No module named 'nonexistent_module'") as exc_info,
        ):
            load_module(bakefile_path)

        # no __cause__: cli prints one clean line instead of a traceback
        assert exc_info.value.__cause__ is None
        assert "Auto 'uv sync' failed" in str(exc_info.value)
