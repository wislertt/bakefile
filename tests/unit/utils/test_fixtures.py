import subprocess
from collections.abc import Callable, Generator
from pathlib import Path

import pytest

from bake.steps import machine_lock
from bake.utils.settings import bake_settings
from tests.utils import fixtures, script_env

SCRIPT = "# /// script\n# dependencies = []\n# ///\n"


@pytest.mark.parametrize("run", [1, 2])
def test_each_test_gets_its_own_empty_folders(
    run: int,
    isolate_home: Path,
    isolate_global_config_dir: Path,
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    locks_dir = machine_lock.machine_locks_dir()
    folders = {isolate_home, isolate_global_config_dir, locks_dir}

    assert bake_settings.bake_config_dir == isolate_global_config_dir
    assert len(folders) == 3
    for folder in folders:
        assert folder.is_relative_to(tmp_path_factory.getbasetemp())
        assert list(folder.iterdir()) == []
        (folder / f"left-by-run-{run}").touch()


@pytest.fixture
def cleaned_after_the_test(monkeypatch: pytest.MonkeyPatch) -> Generator[list[Path]]:
    expected: list[Path] = []
    cleaned: list[Path] = []
    monkeypatch.setattr(fixtures, "remove_script_envs_under", cleaned.append)
    yield expected
    assert cleaned == expected


def test_the_script_envs_of_a_tmp_path_are_removed_after_the_test(
    cleaned_after_the_test: list[Path], tmp_path: Path
) -> None:
    cleaned_after_the_test.append(tmp_path)


def test_the_script_envs_of_a_tmp_path_asked_for_during_the_test_are_removed_too(
    cleaned_after_the_test: list[Path], request: pytest.FixtureRequest
) -> None:
    cleaned_after_the_test.append(request.getfixturevalue("tmp_path"))


@pytest.fixture
def uv_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    cache = tmp_path / "cache"

    def fake_uv(args: list[str], *, cwd: Path | None = None, **_: object) -> object:
        # uv keeps the script env of <folder>/bakefile.py at <folder's name> in this fake
        found = cache if cwd is None else cache / "environments-v2" / cwd.name / "bin" / "python"
        return subprocess.CompletedProcess(args, 0, stdout=f"{found}\n", stderr="")

    monkeypatch.setattr(script_env, "run_uv", fake_uv)
    return cache / "environments-v2"


def test_only_the_script_envs_of_standalone_bakefiles_are_removed(
    uv_cache: Path, tmp_path: Path, new_folder: Callable[[str], Path]
) -> None:
    root = new_folder("root")
    contents = {root: SCRIPT, root / "inner": SCRIPT, root / ".hidden": SCRIPT, root / "plain": ""}
    for folder, content in contents.items():
        folder.mkdir(exist_ok=True)
        (folder / "bakefile.py").write_text(content)
        (uv_cache / folder.name / "bin").mkdir(parents=True)
    (root / "a-file").touch()

    script_env.remove_script_envs_under(root)

    assert [env.name for env in uv_cache.iterdir()] == ["plain"]
    script_env.remove_script_envs_under(tmp_path / "gone")
