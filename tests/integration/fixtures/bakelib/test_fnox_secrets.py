import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

from bake.ui.logger import strip_ansi
from tests.utils.startup_trace import installed_command

KEY = "DEMO_TOKEN"
DEFAULT_VALUE = "fake-default-value"
CI_VALUE = "fake-ci-value"
REPO_ROOT = Path(__file__).parents[4]

BAKEFILE = f"""
from bakelib import FnoxSpace


class DemoBakebook(FnoxSpace):
    fnox_secrets = ("{KEY}",)


bakebook = DemoBakebook()
"""


def _real_tool(name: str) -> Path:
    # a mise shim does not resolve under a scratch HOME
    mise = shutil.which("mise")
    assert mise is not None, "mise is not on PATH"
    found = subprocess.run(
        [mise, "which", name], cwd=REPO_ROOT, capture_output=True, text=True, check=False
    )
    assert found.returncode == 0, found.stderr
    return Path(found.stdout.strip())


@dataclass(frozen=True)
class FnoxProject:
    folder: Path
    env: dict[str, str]

    def run(self, *cmd: str, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            cmd,
            cwd=self.folder,
            env={**self.env, **env},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
            check=False,
        )

    def get_secret(self, *flags: str, **env: str) -> subprocess.CompletedProcess[str]:
        bake = str(installed_command("bake"))
        result = self.run(bake, *flags, "secret", "get", KEY, **env)
        assert result.returncode == 0, result.stderr
        return result


@pytest.fixture
def fnox_project(tmp_path: Path, isolate_virtual_env: None) -> FnoxProject:
    _ = isolate_virtual_env
    fnox, age_keygen = _real_tool("fnox"), _real_tool("age-keygen")
    home, folder = tmp_path / "home", tmp_path / "project"
    key_file = home / ".config" / "fnox" / "age.txt"
    key_file.parent.mkdir(parents=True)
    folder.mkdir()
    inherited = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith(("FNOX_", "BWS_", "BAKE_FNOX_")) and name != KEY
    }
    project = FnoxProject(
        folder,
        {
            **inherited,
            "HOME": str(home),
            "USERPROFILE": str(home),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "PATH": os.pathsep.join([str(fnox.parent), str(age_keygen.parent), os.environ["PATH"]]),
            "PYTHONIOENCODING": "utf-8",
        },
    )
    keygen = project.run(str(age_keygen), "-pq=false", "-o", str(key_file))
    assert keygen.returncode == 0, keygen.stderr
    recipient = project.run(str(age_keygen), "-y", str(key_file)).stdout.strip()
    (folder / "bakefile.py").write_text(BAKEFILE)
    (folder / "fnox.toml").write_text(
        f'[providers.age]\ntype = "age"\nkey_file = "{key_file.as_posix()}"\n'
        f'recipients = ["{recipient}"]\n'
    )
    for profile, value in (("default", DEFAULT_VALUE), ("ci", CI_VALUE)):
        stored = project.run(
            str(fnox), "--no-daemon", "-P", profile, "set", KEY, value, "--provider", "age"
        )
        assert stored.returncode == 0, stored.stderr
    assert "fake-" not in (folder / "fnox.toml").read_text()
    return project


@pytest.mark.parametrize(
    ("env", "expected"),
    [({}, DEFAULT_VALUE), ({"FNOX_PROFILE": "ci"}, CI_VALUE)],
    ids=["default", "ci"],
)
def test_secret_get_prints_the_value_of_the_active_profile(
    fnox_project: FnoxProject, env: dict[str, str], expected: str
) -> None:
    result = fnox_project.get_secret("-vv", **env)

    assert strip_ansi(result.stdout).strip() == expected
    assert "fake-" not in result.stderr


def test_secret_get_debug_log_never_shows_the_value(fnox_project: FnoxProject) -> None:
    for source in ("Cache miss", "Cache hit"):
        result = fnox_project.get_secret("-vvv")
        log = strip_ansi(result.stderr)

        assert strip_ansi(result.stdout).strip() == DEFAULT_VALUE
        assert f"{source} for key '{KEY}'" in log
        assert "fake-" not in log
