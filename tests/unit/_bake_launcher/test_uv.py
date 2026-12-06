import importlib.util
import os
import subprocess
import sys
import sysconfig
from importlib.machinery import ModuleSpec
from pathlib import Path

import pytest
import uv

from _bake_launcher import uv as launcher_uv
from _bake_launcher.uv import find_uv_bin, uv_env, uv_runner

UV_EXE = "uv" + (sysconfig.get_config_var("EXE") or "")


@pytest.fixture
def no_scripts_dirs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    empty = tmp_path / "empty-scripts"
    empty.mkdir()
    # every scheme points at one empty folder, so only the uv package's location can match
    monkeypatch.setattr(sysconfig, "get_path", lambda *_args, **_kwargs: str(empty))
    return empty


def _uv_package_at(monkeypatch: pytest.MonkeyPatch, sys_path_entry: str, root: Path) -> None:
    (root / "uv").mkdir(parents=True)
    (root / "uv" / "__init__.py").write_text("")
    monkeypatch.delitem(sys.modules, "uv", raising=False)
    monkeypatch.syspath_prepend(sys_path_entry)
    importlib.invalidate_caches()


def _uv_binary(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    binary = folder / UV_EXE
    binary.write_text("")
    return binary


def test_finds_the_same_uv_as_the_uv_package() -> None:
    assert find_uv_bin() == uv.find_uv_bin()


def test_finds_uv_beside_a_pip_target_install(
    no_scripts_dirs: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _ = no_scripts_dirs
    target = tmp_path / "target"
    _uv_package_at(monkeypatch, str(target), target)
    binary = _uv_binary(target / "bin")

    assert find_uv_bin() == str(binary)


def _uv_spec(monkeypatch: pytest.MonkeyPatch, location: str | None) -> None:
    real_find_spec = importlib.util.find_spec

    def find_spec(name: str, package: str | None = None) -> ModuleSpec | None:
        if name != "uv":
            return real_find_spec(name, package)
        if location is None:
            return None
        spec = ModuleSpec("uv", None, is_package=True)
        spec.submodule_search_locations = [location]
        return spec

    monkeypatch.setattr(importlib.util, "find_spec", find_spec)


def test_without_uv_anywhere_names_every_folder_it_searched_once(
    no_scripts_dirs: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _uv_spec(monkeypatch, None)

    with pytest.raises(FileNotFoundError) as exc_info:
        find_uv_bin()

    assert str(exc_info.value) == f"Could not find the uv binary in: {no_scripts_dirs}"


def test_a_package_too_close_to_the_root_for_a_prefix_is_only_searched_beside(
    no_scripts_dirs: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # a `pip install --target /opt` install: no lib/python*/site-packages above it
    shallow = Path(tmp_path.anchor) / "opt" / "uv"
    _uv_spec(monkeypatch, str(shallow))

    with pytest.raises(FileNotFoundError) as exc_info:
        find_uv_bin()

    beside = shallow.parent / "bin"
    assert str(exc_info.value) == f"Could not find the uv binary in: {no_scripts_dirs}, {beside}"


def test_uv_env_forces_colors_when_enabled_without_overriding_the_user(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.setenv("CLICOLOR_FORCE", "0")

    env = uv_env(colors_enabled=True)

    assert env["FORCE_COLOR"] == "1"
    assert env["CLICOLOR_FORCE"] == "0"


def test_uv_env_leaves_colors_alone_when_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.delenv("CLICOLOR_FORCE", raising=False)

    env = uv_env(colors_enabled=False)

    assert "FORCE_COLOR" not in env
    assert "CLICOLOR_FORCE" not in env


def test_uv_env_marks_uv_nested_and_drops_internal_variables(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("_BAKE_REINVOKED", "1")

    env = uv_env(colors_enabled=False)

    assert "_BAKE_REINVOKED" not in env
    assert env["_BAKE_NESTED"] == "1"
    assert env["UV_NO_PROGRESS"] == "1"


def test_uv_runner_runs_the_found_uv_captured_in_the_given_folder(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[tuple[list[str], dict]] = []

    def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, 0, stdout="/py\n", stderr="")

    monkeypatch.setattr(launcher_uv.subprocess, "run", fake_run)
    run_uv = uv_runner(colors_enabled=False)

    result = run_uv(["python", "find"], tmp_path)

    assert result.stdout == "/py\n"
    [(argv, kwargs)] = calls
    assert argv == [find_uv_bin(), "python", "find"]
    assert kwargs["cwd"] == tmp_path
    assert kwargs["capture_output"] is True
    assert kwargs["check"] is False
    assert kwargs["env"]["_BAKE_NESTED"] == "1"
    assert os.environ.get("_BAKE_NESTED") is None
