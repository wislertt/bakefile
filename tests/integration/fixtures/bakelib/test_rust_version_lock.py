import shutil
import subprocess
from pathlib import Path

import pytest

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
