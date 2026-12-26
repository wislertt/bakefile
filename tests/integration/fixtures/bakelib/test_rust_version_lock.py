import shutil
import subprocess
from pathlib import Path

import pytest
import typer

from bake import context
from bakelib.spaces.rust import RustSpace
from tests.utils.machine_guard import MISE_FOLDERS
from tests.utils.misc import write_pyproject


@pytest.mark.skipif(shutil.which("cargo") is None, reason="needs cargo")
@pytest.mark.parametrize("allowed_machine_commands", [("cargo update --workspace",)])
def test_a_temporary_version_leaves_cargo_lock_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # the machine guard allows a named command only when mise's folders are in tmp_path too
    for name in MISE_FOLDERS:
        monkeypatch.setenv(name, str(tmp_path / name))
    write_pyproject(tmp_path)
    (tmp_path / "Cargo.toml").write_text('[workspace]\nresolver = "3"\nmembers = ["rust"]\n')
    (tmp_path / "rust" / "src").mkdir(parents=True)
    (tmp_path / "rust" / "src" / "lib.rs").write_text("")
    (tmp_path / "rust" / "Cargo.toml").write_text(
        '[package]\nname = "member"\nversion = "0.0.0"\nedition = "2024"\n'
    )
    lock = tmp_path / "Cargo.lock"
    subprocess.run(["cargo", "generate-lockfile", "--offline"], cwd=tmp_path, check=True)
    before = lock.read_text()
    monkeypatch.chdir(tmp_path)

    class Crate(RustSpace):
        rust_project_dir = "rust"

    with context(chdir=tmp_path), Crate()._version_bump_context("9.9.9"):
        # what a build does to the lock
        subprocess.run(["cargo", "metadata", "--offline", "-q"], check=True, capture_output=True)
        assert 'version = "9.9.9"' in lock.read_text()

    assert lock.read_text() == before


@pytest.mark.skipif(shutil.which("cargo") is None, reason="needs cargo")
@pytest.mark.parametrize("allowed_machine_commands", [("cargo update --workspace",)])
def test_a_failed_relock_leaves_the_manifest_at_its_old_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in MISE_FOLDERS:
        monkeypatch.setenv(name, str(tmp_path / name))
    write_pyproject(tmp_path)
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "lib.rs").write_text("")
    manifest = tmp_path / "Cargo.toml"
    manifest.write_text('[package]\nname = "crate"\nversion = "0.0.0"\nedition = "2024"\n')
    subprocess.run(["cargo", "generate-lockfile", "--offline"], cwd=tmp_path, check=True)
    # a path dependency that is not there, so cargo cannot resolve
    broken = manifest.read_text() + '\n[dependencies]\nabsent = { path = "absent" }\n'
    manifest.write_text(broken)
    monkeypatch.chdir(tmp_path)

    with context(chdir=tmp_path):
        space = RustSpace()
        with pytest.raises(typer.Exit), space._version_bump_context("9.9.9"):
            pass

    assert manifest.read_text() == broken
